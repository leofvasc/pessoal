// Sessões de conferência e buscas ativas (localizar livro).
import { notFound, conflict, int, readJson, HttpError, bad } from '../util.js';
import { auditStmt } from '../audit.js';
import { lastSeen } from './books.js';

export async function createSession(ctx) {
  const body = await readJson(ctx.request);
  const loc = int(body.location_id);
  if (loc) {
    const l = await ctx.db.prepare('SELECT id FROM locations WHERE id = ?').bind(loc).first();
    if (!l) throw notFound('Local não encontrado.');
  }
  // Encerra sessões abertas do mesmo usuário, para não acumular.
  await ctx.db.prepare("UPDATE check_sessions SET finished_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE user_id = ? AND finished_at IS NULL")
    .bind(ctx.user.id).run();
  const r = await ctx.db.prepare('INSERT INTO check_sessions (user_id, location_id) VALUES (?,?) RETURNING id').bind(ctx.user.id, loc).first();
  return { id: r.id };
}

export async function listSessions(ctx) {
  const { results } = await ctx.db.prepare(
    `SELECT s.id, s.started_at, s.finished_at, l.name AS location_name, u.name AS user_name,
            (SELECT COUNT(*) FROM readings r WHERE r.session_id = s.id) AS lidos
       FROM check_sessions s LEFT JOIN locations l ON l.id = s.location_id JOIN users u ON u.id = s.user_id
      ORDER BY s.id DESC LIMIT 20`
  ).all();
  return { sessoes: results };
}

export async function getSession(ctx) {
  const id = int(ctx.params.id);
  const s = await ctx.db.prepare(
    `SELECT s.*, l.name AS location_name, u.name AS user_name FROM check_sessions s
       LEFT JOIN locations l ON l.id = s.location_id JOIN users u ON u.id = s.user_id WHERE s.id = ?`
  ).bind(id).first();
  if (!s) throw notFound('Sessão não encontrada.');
  const { results: lidos } = await ctx.db.prepare(
    `SELECT c.id, c.code, c.location_id, l.name AS location_name, b.title, b.author, r.read_at
       FROM readings r JOIN copies c ON c.id = r.copy_id JOIN books b ON b.id = c.book_id
       LEFT JOIN locations l ON l.id = c.location_id
      WHERE r.session_id = ? ORDER BY r.id`
  ).bind(id).all();
  let faltando = [];
  if (s.location_id) {
    const r = await ctx.db.prepare(
      `SELECT c.id, c.code, b.title, b.author, c.last_seen_at FROM copies c JOIN books b ON b.id = c.book_id
        WHERE c.location_id = ? AND c.status = 'acervo'
          AND NOT EXISTS (SELECT 1 FROM readings r WHERE r.session_id = ? AND r.copy_id = c.id)
        ORDER BY b.title COLLATE NOCASE`
    ).bind(s.location_id, id).all();
    faltando = r.results;
  }
  const outroLocal = s.location_id ? lidos.filter((c) => c.location_id !== s.location_id) : [];
  return { sessao: s, lidos, faltando, outro_local: outroLocal };
}

export async function finishSession(ctx) {
  const id = int(ctx.params.id);
  const s = await ctx.db.prepare('SELECT user_id FROM check_sessions WHERE id = ?').bind(id).first();
  if (!s) throw notFound('Sessão não encontrada.');
  if (s.user_id !== ctx.user.id && ctx.user.role !== 'admin') throw new HttpError(403, 'Esta sessão pertence a outro usuário.', 'proibido');
  await ctx.db.prepare("UPDATE check_sessions SET finished_at = COALESCE(finished_at, strftime('%Y-%m-%dT%H:%M:%fZ','now')) WHERE id = ?").bind(id).run();
  return { ok: true };
}

// Atualiza para o local da sessão os livros lidos que estavam registrados em outro local.
export async function relocate(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const s = await ctx.db.prepare('SELECT s.location_id, l.name FROM check_sessions s JOIN locations l ON l.id = s.location_id WHERE s.id = ?').bind(id).first();
  if (!s) throw conflict('Esta sessão não tem local definido.');
  const ids = Array.isArray(body.exemplares) ? body.exemplares.map(int).filter(Boolean).slice(0, 500) : [];
  if (!ids.length) throw bad('Nenhum exemplar indicado.');
  const stmts = [];
  for (const cid of ids) {
    // Só move o que de fato foi lido nesta sessão.
    stmts.push(ctx.db.prepare(
      `UPDATE copies SET location_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')
        WHERE id = ? AND EXISTS (SELECT 1 FROM readings r WHERE r.session_id = ? AND r.copy_id = ?)`
    ).bind(s.location_id, cid, id, cid));
  }
  stmts.push(auditStmt(ctx.db, ctx.user, `atualizou para "${s.name}" o local de ${ids.length} exemplar(es) na conferência #${id}`, 'conferencia', id));
  await ctx.db.batch(stmts);
  return { ok: true };
}

// ---------- Busca ativa ----------
export async function createSearch(ctx) {
  const body = await readJson(ctx.request);
  const copyId = int(body.copy_id);
  const c = await ctx.db.prepare('SELECT c.id FROM copies c WHERE c.id = ?').bind(copyId).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  await ctx.db.prepare("UPDATE searches SET status = 'encerrada', ended_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE user_id = ? AND status = 'ativa'")
    .bind(ctx.user.id).run();
  const r = await ctx.db.prepare('INSERT INTO searches (user_id, copy_id) VALUES (?,?) RETURNING id').bind(ctx.user.id, copyId).first();
  return { id: r.id };
}

export async function getSearch(ctx) {
  const id = int(ctx.params.id);
  const s = await ctx.db.prepare(
    `SELECT s.*, b.title, b.author, c.code, c.location_id, l.name AS location_name, c.book_id
       FROM searches s JOIN copies c ON c.id = s.copy_id JOIN books b ON b.id = c.book_id
       LEFT JOIN locations l ON l.id = c.location_id WHERE s.id = ? AND s.user_id = ?`
  ).bind(id, ctx.user.id).first();
  if (!s) throw notFound('Busca não encontrada.');
  return { busca: s, visto: await lastSeen(ctx.db, s.copy_id) };
}

export async function activeSearch(ctx) {
  const s = await ctx.db.prepare("SELECT id FROM searches WHERE user_id = ? AND status = 'ativa' ORDER BY id DESC LIMIT 1").bind(ctx.user.id).first();
  return { id: s ? s.id : null };
}

export async function closeSearch(ctx) {
  const id = int(ctx.params.id);
  await ctx.db.prepare("UPDATE searches SET status = 'encerrada', ended_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ? AND user_id = ? AND status = 'ativa'")
    .bind(id, ctx.user.id).run();
  return { ok: true };
}
