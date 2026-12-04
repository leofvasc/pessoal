// Etiquetas NFC, ficha pública e leituras.
import { bad, notFound, conflict, str, int, readJson, randomToken, TOKEN_RE, HttpError } from '../util.js';
import { auditStmt } from '../audit.js';
import { roleAtLeast } from '../auth.js';
import { coverUrl } from './books.js';
import { addToBox, checkInBox } from './moves.js';

export function tagUrl(ctx, token) {
  return `${ctx.url.origin}/e/${token}`;
}

// Cria (ou reaproveita) uma etiqueta pendente para o exemplar.
export async function createTag(ctx) {
  const copyId = int(ctx.params.id);
  const c = await ctx.db.prepare('SELECT c.id, b.title FROM copies c JOIN books b ON b.id = c.book_id WHERE c.id = ?').bind(copyId).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  let t = await ctx.db.prepare("SELECT id, token FROM tags WHERE copy_id = ? AND status = 'pendente' ORDER BY id DESC LIMIT 1").bind(copyId).first();
  if (!t) {
    let token;
    for (let i = 0; i < 5; i++) {
      token = randomToken(10);
      const exists = await ctx.db.prepare('SELECT 1 FROM tags WHERE token = ?').bind(token).first();
      if (!exists) break;
    }
    t = await ctx.db.prepare('INSERT INTO tags (token, copy_id) VALUES (?,?) RETURNING id, token').bind(token, copyId).first();
    await auditStmt(ctx.db, ctx.user, `gerou a etiqueta ${token} para o exemplar #${copyId} de "${c.title}"`, 'etiqueta', t.id).run();
  }
  return { id: t.id, token: t.token, url: tagUrl(ctx, t.token) };
}

// Ativa uma etiqueta pendente; a ativa anterior do mesmo exemplar é desativada.
function activationStmts(db, tag, user, serial, how) {
  return [
    db.prepare(
      `UPDATE tags SET status = 'desativada', deactivated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
              deactivation_reason = 'Substituída por nova etiqueta' WHERE copy_id = ? AND status = 'ativa' AND id <> ?`
    ).bind(tag.copy_id, tag.id),
    db.prepare(
      `UPDATE tags SET status = 'ativa', written_at = COALESCE(written_at, strftime('%Y-%m-%dT%H:%M:%fZ','now')),
              serial = COALESCE(?, serial) WHERE id = ?`
    ).bind(serial || null, tag.id),
    auditStmt(db, user, `ativou a etiqueta ${tag.token} (${how})`, 'etiqueta', tag.id),
  ];
}

export async function confirmWritten(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const tag = await ctx.db.prepare('SELECT * FROM tags WHERE id = ?').bind(id).first();
  if (!tag) throw notFound('Etiqueta não encontrada.');
  if (tag.status === 'desativada') throw conflict('Esta etiqueta está desativada.');
  const serial = str(body.serial, 64);
  if (serial) {
    const other = await ctx.db.prepare("SELECT t.id, t.copy_id FROM tags t WHERE t.serial = ? AND t.status = 'ativa' AND t.id <> ?").bind(serial, id).first();
    if (other) {
      // O mesmo chip foi regravado para outro exemplar: a etiqueta antiga deixa de valer.
      await ctx.db.prepare(
        `UPDATE tags SET status = 'desativada', deactivated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'),
                deactivation_reason = 'Chip regravado com outro link' WHERE id = ?`
      ).bind(other.id).run();
    }
  }
  await ctx.db.batch(activationStmts(ctx.db, tag, ctx.user, serial, body.metodo === 'externo' ? 'gravada por aplicativo externo' : 'gravada pelo painel'));
  return { ok: true };
}

export async function markReadOnly(ctx) {
  const id = int(ctx.params.id);
  const tag = await ctx.db.prepare('SELECT token FROM tags WHERE id = ?').bind(id).first();
  if (!tag) throw notFound('Etiqueta não encontrada.');
  await ctx.db.batch([
    ctx.db.prepare('UPDATE tags SET read_only = 1 WHERE id = ?').bind(id),
    auditStmt(ctx.db, ctx.user, `tornou somente leitura a etiqueta ${tag.token}`, 'etiqueta', id),
  ]);
  return { ok: true };
}

export async function deactivateTag(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const reason = str(body.motivo, 200) || 'Desativada';
  const tag = await ctx.db.prepare('SELECT token, status FROM tags WHERE id = ?').bind(id).first();
  if (!tag) throw notFound('Etiqueta não encontrada.');
  if (tag.status === 'desativada') throw conflict('A etiqueta já está desativada.');
  await ctx.db.batch([
    ctx.db.prepare(
      `UPDATE tags SET status = 'desativada', deactivated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now'), deactivation_reason = ? WHERE id = ?`
    ).bind(reason, id),
    auditStmt(ctx.db, ctx.user, `desativou a etiqueta ${tag.token}: ${reason}`, 'etiqueta', id),
  ]);
  return { ok: true };
}

// Resolve um token. Uma etiqueta pendente lida pela primeira vez é ativada, porque a
// leitura prova que o link foi gravado (caso da gravação por aplicativo externo).
async function resolveToken(ctx, token, serial) {
  if (!TOKEN_RE.test(token || '')) return { estado: 'inexistente' };
  const row = await ctx.db.prepare(
    `SELECT t.id AS tag_id, t.token, t.status AS tag_status, t.serial, t.copy_id, t.deactivated_at, t.deactivation_reason,
            c.id, c.code, c.status, c.location_id, c.book_id, l.name AS location_name,
            b.title, b.author, b.publisher, b.edition, b.year, b.isbn, b.cover_key
       FROM tags t JOIN copies c ON c.id = t.copy_id JOIN books b ON b.id = c.book_id
       LEFT JOIN locations l ON l.id = c.location_id WHERE t.token = ?`
  ).bind(token).first();
  if (!row) return { estado: 'inexistente' };
  if (row.tag_status === 'desativada') return { estado: 'desativada', row };
  if (row.tag_status === 'pendente') {
    await ctx.db.batch(activationStmts(ctx.db, { id: row.tag_id, copy_id: row.copy_id, token: row.token }, ctx.user, serial, 'primeira leitura'));
  } else if (serial && !row.serial) {
    await ctx.db.prepare('UPDATE tags SET serial = ? WHERE id = ?').bind(serial, row.tag_id).run();
  }
  return { estado: 'ok', row };
}

function bookInfo(row) {
  return {
    titulo: row.title, autor: row.author, editora: row.publisher, edicao: row.edition, ano: row.year, isbn: row.isbn,
    capa: coverUrl({ id: row.book_id, cover_key: row.cover_key }),
  };
}

function readingStmt(db, row, user, context, extra = {}) {
  return [
    db.prepare('INSERT INTO readings (tag_id, copy_id, user_id, context, session_id, box_id, location_id) VALUES (?,?,?,?,?,?,?)')
      .bind(row.tag_id ?? null, row.id, user.id, context, extra.session_id ?? null, extra.box_id ?? null, extra.location_id ?? null),
    db.prepare("UPDATE copies SET last_seen_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(row.id),
  ];
}

// Ficha aberta pela etiqueta (/e/TOKEN). Sem sessão: só a ficha básica.
export async function publicTag(ctx) {
  const r = await resolveToken(ctx, ctx.params.token);
  if (r.estado === 'inexistente') {
    return { estado: 'inexistente' };
  }
  const logged = !!ctx.user;
  if (r.estado === 'desativada') {
    return {
      estado: 'desativada',
      motivo: r.row.deactivation_reason,
      desativada_em: r.row.deactivated_at,
      livro: logged ? bookInfo(r.row) : null,
      exemplar_id: logged ? r.row.id : null,
    };
  }
  const row = r.row;
  const out = { estado: row.status === 'acervo' || row.status === 'emprestado' ? 'ok' : row.status, livro: bookInfo(row) };
  if (!logged) return out;

  const user = ctx.user;
  out.exemplar = { id: row.id, codigo: row.code, situacao: row.status, local: row.location_name };
  const stmts = [];
  if (roleAtLeast(user.role, 'conferente')) stmts.push(...readingStmt(ctx.db, row, user, 'consulta', { location_id: row.location_id }));

  // Busca ativa (versão do iPhone e leitura fora da sessão contínua).
  const busca = await ctx.db.prepare(
    `SELECT s.id, s.copy_id, b.title FROM searches s JOIN copies c ON c.id = s.copy_id JOIN books b ON b.id = c.book_id
      WHERE s.user_id = ? AND s.status = 'ativa' ORDER BY s.id DESC LIMIT 1`
  ).bind(user.id).first();
  if (busca) {
    const achou = busca.copy_id === row.id;
    out.busca = { id: busca.id, encontrado: achou, procurado: busca.title };
    if (achou) {
      stmts.push(ctx.db.prepare("UPDATE searches SET status = 'encontrada', ended_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(busca.id));
    }
  }

  // Caixa em uso pelo usuário (inventário de mudança pelo iPhone).
  if (user.active_box_id && roleAtLeast(user.role, 'conferente')) {
    const bx = await ctx.db.prepare(
      `SELECT bx.id, bx.number, bx.status, bx.move_id, m.name AS move_name,
              (SELECT box_id FROM box_items WHERE move_id = bx.move_id AND copy_id = ?) AS item_box,
              (SELECT checked_box_id FROM box_items WHERE move_id = bx.move_id AND copy_id = ?) AS item_checked
         FROM boxes bx JOIN moves m ON m.id = bx.move_id WHERE bx.id = ? AND m.status = 'andamento'`
    ).bind(row.id, row.id, user.active_box_id).first();
    if (bx) {
      out.caixa = {
        id: bx.id, numero: bx.number, mudanca: bx.move_name, modo: user.active_box_mode, situacao: bx.status,
        ja_na_caixa: bx.item_box === bx.id, ja_conferido: bx.item_checked === bx.id,
      };
    }
  }
  if (stmts.length) await ctx.db.batch(stmts);
  return out;
}

// Leitura feita dentro do sistema (Web NFC): conferência, busca e caixas.
export async function scan(ctx) {
  const body = await readJson(ctx.request);
  const serial = str(body.serial, 64);
  const contexto = body.contexto;
  const refId = int(body.id);
  const r = await resolveToken(ctx, String(body.token || ''), serial);
  if (r.estado === 'inexistente') return { resultado: 'desconhecida' };
  if (r.estado === 'desativada') return { resultado: 'desativada', livro: { titulo: r.row.title }, motivo: r.row.deactivation_reason };
  const row = r.row;
  const livro = { titulo: row.title, autor: row.author };
  const exemplar = { id: row.id, codigo: row.code, situacao: row.status, local: row.location_name, local_id: row.location_id };

  if (contexto === 'conferencia') {
    const s = await ctx.db.prepare('SELECT * FROM check_sessions WHERE id = ?').bind(refId).first();
    if (!s) throw notFound('Sessão de conferência não encontrada.');
    if (s.finished_at) throw conflict('Esta sessão já foi encerrada.');
    if (s.user_id !== ctx.user.id && ctx.user.role !== 'admin') throw new HttpError(403, 'Esta sessão pertence a outro usuário.', 'proibido');
    const dup = await ctx.db.prepare('SELECT 1 FROM readings WHERE session_id = ? AND copy_id = ?').bind(refId, row.id).first();
    if (dup) return { resultado: 'duplicada', livro, exemplar };
    await ctx.db.batch(readingStmt(ctx.db, row, ctx.user, 'conferencia', { session_id: refId, location_id: s.location_id ?? row.location_id }));
    const fora = s.location_id != null && row.location_id !== s.location_id;
    return { resultado: 'ok', livro, exemplar, fora_do_local: fora };
  }

  if (contexto === 'busca') {
    const s = await ctx.db.prepare('SELECT * FROM searches WHERE id = ? AND user_id = ?').bind(refId, ctx.user.id).first();
    if (!s) throw notFound('Busca não encontrada.');
    const achou = s.copy_id === row.id;
    const stmts = readingStmt(ctx.db, row, ctx.user, 'busca', { location_id: row.location_id });
    if (achou && s.status === 'ativa') {
      stmts.push(ctx.db.prepare("UPDATE searches SET status = 'encontrada', ended_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(refId));
    }
    await ctx.db.batch(stmts);
    return { resultado: achou ? 'encontrado' : 'outro', livro, exemplar };
  }

  if (contexto === 'caixa-encher') {
    const res = await addToBox(ctx, refId, row.id);
    await ctx.db.batch(readingStmt(ctx.db, row, ctx.user, 'caixa-encher', { box_id: refId }));
    return { ...res, livro, exemplar };
  }

  if (contexto === 'caixa-conferir') {
    const res = await checkInBox(ctx, refId, row.id);
    await ctx.db.batch(readingStmt(ctx.db, row, ctx.user, 'caixa-conferir', { box_id: refId }));
    return { ...res, livro, exemplar };
  }

  if (contexto === 'identificar') {
    // Usado na gravação: descobrir se o chip já tem um link do Tomo.
    return { resultado: 'ok', livro, exemplar };
  }
  throw bad('Contexto de leitura inválido.');
}
