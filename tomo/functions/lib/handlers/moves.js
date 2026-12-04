// Inventário de mudança: mudanças, caixas, itens e relatório.
import { bad, notFound, conflict, str, int, readJson, randomToken } from '../util.js';
import { audit, auditStmt } from '../audit.js';

export async function listMoves(ctx) {
  const { results } = await ctx.db.prepare(
    `SELECT m.*, (SELECT COUNT(*) FROM boxes b WHERE b.move_id = m.id) AS caixas,
            (SELECT COUNT(*) FROM box_items i WHERE i.move_id = m.id AND i.box_id IS NOT NULL) AS itens
       FROM moves m ORDER BY m.status, m.id DESC`
  ).all();
  return { mudancas: results };
}

export async function createMove(ctx) {
  const body = await readJson(ctx.request);
  const name = str(body.name, 120);
  if (!name) throw bad('Dê um nome à mudança.');
  const r = await ctx.db.prepare('INSERT INTO moves (name, origin, destination, created_by) VALUES (?,?,?,?) RETURNING id')
    .bind(name, str(body.origin, 200), str(body.destination, 200), ctx.user.id).first();
  await audit(ctx.db, ctx.user, `criou a mudança "${name}"`, 'mudanca', r.id);
  return { id: r.id };
}

async function getMoveRow(db, id) {
  const m = await db.prepare('SELECT * FROM moves WHERE id = ?').bind(id).first();
  if (!m) throw notFound('Mudança não encontrada.');
  return m;
}

export async function getMove(ctx) {
  const id = int(ctx.params.id);
  const m = await getMoveRow(ctx.db, id);
  const { results: caixas } = await ctx.db.prepare(
    `SELECT b.id, b.number, b.status, b.version, b.dirty, b.destination_room,
            (SELECT COUNT(*) FROM box_items i WHERE i.box_id = b.id) AS itens,
            (SELECT COUNT(*) FROM box_items i WHERE i.box_id = b.id AND i.checked_box_id IS NOT NULL) AS conferidos
       FROM boxes b WHERE b.move_id = ? ORDER BY b.number`
  ).bind(id).all();
  return { mudanca: m, caixas };
}

export async function finishMove(ctx) {
  const id = int(ctx.params.id);
  const m = await getMoveRow(ctx.db, id);
  const body = await readJson(ctx.request);
  const status = body.reabrir ? 'andamento' : 'concluida';
  await ctx.db.batch([
    ctx.db.prepare(`UPDATE moves SET status = ?, finished_at = ${status === 'concluida' ? "strftime('%Y-%m-%dT%H:%M:%fZ','now')" : 'NULL'} WHERE id = ?`).bind(status, id),
    auditStmt(ctx.db, ctx.user, `${status === 'concluida' ? 'concluiu' : 'reabriu'} a mudança "${m.name}"`, 'mudanca', id),
  ]);
  return { ok: true };
}

export async function moveReport(ctx) {
  const id = int(ctx.params.id);
  const m = await getMoveRow(ctx.db, id);
  const { results: naoEncaixotados } = await ctx.db.prepare(
    `SELECT c.id, c.code, b.title, b.author, l.name AS location_name
       FROM copies c JOIN books b ON b.id = c.book_id LEFT JOIN locations l ON l.id = c.location_id
      WHERE c.status = 'acervo'
        AND NOT EXISTS (SELECT 1 FROM box_items i WHERE i.move_id = ? AND i.copy_id = c.id AND i.box_id IS NOT NULL)
      ORDER BY b.title COLLATE NOCASE`
  ).bind(id).all();
  const { results: naoConferidos } = await ctx.db.prepare(
    `SELECT c.id, c.code, b.title, b.author, bx.number AS caixa, bx.id AS caixa_id
       FROM box_items i JOIN copies c ON c.id = i.copy_id JOIN books b ON b.id = c.book_id JOIN boxes bx ON bx.id = i.box_id
      WHERE i.move_id = ? AND i.checked_box_id IS NULL ORDER BY bx.number, b.title COLLATE NOCASE`
  ).bind(id).all();
  const { results: caixaErrada } = await ctx.db.prepare(
    `SELECT c.id, c.code, b.title, b.author, rb.number AS caixa_registrada, cb.number AS caixa_conferida
       FROM box_items i JOIN copies c ON c.id = i.copy_id JOIN books b ON b.id = c.book_id
       LEFT JOIN boxes rb ON rb.id = i.box_id JOIN boxes cb ON cb.id = i.checked_box_id
      WHERE i.move_id = ? AND (i.box_id IS NULL OR i.box_id <> i.checked_box_id)
      ORDER BY cb.number, b.title COLLATE NOCASE`
  ).bind(id).all();
  return { mudanca: m, nao_encaixotados: naoEncaixotados, nao_conferidos: naoConferidos, caixa_errada: caixaErrada };
}

export async function createBox(ctx) {
  const moveId = int(ctx.params.id);
  const m = await getMoveRow(ctx.db, moveId);
  if (m.status !== 'andamento') throw conflict('A mudança está concluída.');
  const body = await readJson(ctx.request);
  const last = await ctx.db.prepare('SELECT MAX(number) AS n FROM boxes WHERE move_id = ?').bind(moveId).first();
  const number = (last.n || 0) + 1;
  const r = await ctx.db.prepare('INSERT INTO boxes (move_id, number, token, destination_room) VALUES (?,?,?,?) RETURNING id')
    .bind(moveId, number, randomToken(10), str(body.destination_room, 120)).first();
  await audit(ctx.db, ctx.user, `abriu a caixa ${number} da mudança "${m.name}"`, 'caixa', r.id);
  return { id: r.id, numero: number };
}

async function getBoxRow(db, id) {
  const b = await db.prepare('SELECT b.*, m.name AS move_name, m.status AS move_status FROM boxes b JOIN moves m ON m.id = b.move_id WHERE b.id = ?').bind(id).first();
  if (!b) throw notFound('Caixa não encontrada.');
  return b;
}

export async function getBox(ctx) {
  const id = int(ctx.params.id);
  const b = await getBoxRow(ctx.db, id);
  const { results: itens } = await ctx.db.prepare(
    `SELECT i.copy_id, i.checked_box_id, i.added_at, c.code, b.title, b.author, u.name AS added_by_name
       FROM box_items i JOIN copies c ON c.id = i.copy_id JOIN books b ON b.id = c.book_id
       LEFT JOIN users u ON u.id = i.added_by
      WHERE i.box_id = ? ORDER BY b.title COLLATE NOCASE`
  ).bind(id).all();
  const { results: deOutras } = await ctx.db.prepare(
    `SELECT i.copy_id, c.code, b.title, rb.number AS caixa_registrada
       FROM box_items i JOIN copies c ON c.id = i.copy_id JOIN books b ON b.id = c.book_id LEFT JOIN boxes rb ON rb.id = i.box_id
      WHERE i.checked_box_id = ? AND (i.box_id IS NULL OR i.box_id <> ?)`
  ).bind(id, id).all();
  return {
    caixa: { ...b, link: `${ctx.url.origin}/c/${b.token}?v=${b.version}` },
    itens,
    de_outras_caixas: deOutras,
    em_uso: ctx.user.active_box_id === id ? ctx.user.active_box_mode : null,
  };
}

// Leitura do QR code colado na caixa: /c/TOKEN?v=VERSÃO
export async function boxByToken(ctx) {
  const b = await ctx.db.prepare('SELECT id, version FROM boxes WHERE token = ?').bind(ctx.params.token).first();
  if (!b) throw notFound('Caixa não encontrada. Confira se o QR code pertence a este sistema.');
  return { id: b.id, versao_atual: b.version };
}

export async function closeBox(ctx) {
  const id = int(ctx.params.id);
  const b = await getBoxRow(ctx.db, id);
  if (b.status !== 'aberta') throw conflict('Só é possível fechar uma caixa aberta.');
  const n = await ctx.db.prepare('SELECT COUNT(*) AS n FROM box_items WHERE box_id = ?').bind(id).first();
  if (!n.n) throw conflict('A caixa está vazia. Inclua pelo menos um livro antes de fechá-la.');
  const newVersion = b.dirty ? b.version + 1 : b.version;
  await ctx.db.batch([
    ctx.db.prepare("UPDATE boxes SET status = 'fechada', version = ?, dirty = 0, closed_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(newVersion, id),
    ctx.db.prepare("UPDATE users SET active_box_id = NULL, active_box_mode = NULL WHERE active_box_id = ? AND active_box_mode = 'encher'").bind(id),
    auditStmt(ctx.db, ctx.user, `fechou a caixa ${b.number} da mudança "${b.move_name}" (versão ${newVersion} da lista)`, 'caixa', id),
  ]);
  return { ok: true, versao: newVersion };
}

export async function reopenBox(ctx) {
  const id = int(ctx.params.id);
  const b = await getBoxRow(ctx.db, id);
  if (b.status !== 'fechada') throw conflict('Só é possível reabrir uma caixa fechada que ainda não foi recebida no destino.');
  await ctx.db.batch([
    ctx.db.prepare("UPDATE boxes SET status = 'aberta' WHERE id = ?").bind(id),
    auditStmt(ctx.db, ctx.user, `reabriu a caixa ${b.number} da mudança "${b.move_name}"`, 'caixa', id),
  ]);
  return { ok: true };
}

export async function receiveBox(ctx) {
  const id = int(ctx.params.id);
  const b = await getBoxRow(ctx.db, id);
  if (b.status === 'aberta') throw conflict('A caixa ainda está aberta. Feche-a antes de conferir no destino.');
  if (b.status === 'fechada') {
    await ctx.db.batch([
      ctx.db.prepare("UPDATE boxes SET status = 'recebida' WHERE id = ?").bind(id),
      auditStmt(ctx.db, ctx.user, `recebeu a caixa ${b.number} da mudança "${b.move_name}"`, 'caixa', id),
    ]);
  }
  return { ok: true };
}

// Inclui um exemplar na caixa (por leitura NFC ou seleção manual).
export async function addToBox(ctx, boxId, copyId) {
  const b = await getBoxRow(ctx.db, boxId);
  if (b.move_status !== 'andamento') throw conflict('A mudança está concluída.');
  if (b.status !== 'aberta') throw conflict(`A caixa ${b.number} está ${b.status}. Reabra-a para incluir livros.`);
  const item = await ctx.db.prepare(
    'SELECT i.box_id, bx.number FROM box_items i LEFT JOIN boxes bx ON bx.id = i.box_id WHERE i.move_id = ? AND i.copy_id = ?'
  ).bind(b.move_id, copyId).first();
  if (item && item.box_id === boxId) return { resultado: 'duplicada' };
  if (item && item.box_id) {
    return { resultado: 'em_outra_caixa', caixa_registrada: item.number };
  }
  const stmts = [];
  if (item) {
    stmts.push(ctx.db.prepare('UPDATE box_items SET box_id = ?, added_by = ?, added_at = strftime(\'%Y-%m-%dT%H:%M:%fZ\',\'now\') WHERE move_id = ? AND copy_id = ?')
      .bind(boxId, ctx.user.id, b.move_id, copyId));
  } else {
    stmts.push(ctx.db.prepare('INSERT INTO box_items (move_id, box_id, copy_id, added_by) VALUES (?,?,?,?)').bind(b.move_id, boxId, copyId, ctx.user.id));
  }
  stmts.push(ctx.db.prepare('UPDATE boxes SET dirty = 1 WHERE id = ?').bind(boxId));
  await ctx.db.batch(stmts);
  return { resultado: 'ok' };
}

export async function addItem(ctx) {
  const boxId = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const copyId = int(body.copy_id);
  const c = await ctx.db.prepare('SELECT id FROM copies WHERE id = ?').bind(copyId).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  return addToBox(ctx, boxId, copyId);
}

export async function removeItem(ctx) {
  const boxId = int(ctx.params.id);
  const copyId = int(ctx.params.copyId);
  const b = await getBoxRow(ctx.db, boxId);
  if (b.status !== 'aberta') throw conflict('Reabra a caixa para retirar livros.');
  await ctx.db.batch([
    ctx.db.prepare('DELETE FROM box_items WHERE box_id = ? AND copy_id = ?').bind(boxId, copyId),
    ctx.db.prepare('UPDATE boxes SET dirty = 1 WHERE id = ?').bind(boxId),
  ]);
  return { ok: true };
}

// Confere um exemplar ao desembalar a caixa no destino.
export async function checkInBox(ctx, boxId, copyId) {
  const b = await getBoxRow(ctx.db, boxId);
  if (b.status === 'aberta') throw conflict(`A caixa ${b.number} ainda está aberta. Feche-a antes de conferir no destino.`);
  const item = await ctx.db.prepare(
    'SELECT i.id, i.box_id, i.checked_box_id, bx.number FROM box_items i LEFT JOIN boxes bx ON bx.id = i.box_id WHERE i.move_id = ? AND i.copy_id = ?'
  ).bind(b.move_id, copyId).first();
  if (item && item.checked_box_id === boxId) return { resultado: 'duplicada' };
  const stmts = [];
  let resultado;
  if (item) {
    stmts.push(ctx.db.prepare("UPDATE box_items SET checked_box_id = ?, checked_by = ?, checked_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?")
      .bind(boxId, ctx.user.id, item.id));
    resultado = item.box_id === boxId ? 'ok' : item.box_id ? 'outra_caixa' : 'nao_encaixotado';
  } else {
    stmts.push(ctx.db.prepare(
      "INSERT INTO box_items (move_id, box_id, copy_id, added_by, checked_box_id, checked_by, checked_at) VALUES (?,NULL,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
    ).bind(b.move_id, copyId, ctx.user.id, boxId, ctx.user.id));
    resultado = 'nao_encaixotado';
  }
  if (b.status === 'fechada') stmts.push(ctx.db.prepare("UPDATE boxes SET status = 'recebida' WHERE id = ?").bind(boxId));
  // Caixa conferida quando todos os itens registrados nela já foram lidos.
  stmts.push(ctx.db.prepare(
    `UPDATE boxes SET status = 'conferida' WHERE id = ?
       AND NOT EXISTS (SELECT 1 FROM box_items WHERE box_id = ? AND checked_box_id IS NULL)`
  ).bind(boxId, boxId));
  await ctx.db.batch(stmts);
  const after = await ctx.db.prepare('SELECT status FROM boxes WHERE id = ?').bind(boxId).first();
  return { resultado, caixa_registrada: item ? item.number : null, caixa_conferida: after.status === 'conferida' };
}

export async function checkItem(ctx) {
  const boxId = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const copyId = int(body.copy_id);
  const c = await ctx.db.prepare('SELECT id FROM copies WHERE id = ?').bind(copyId).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  const res = await checkInBox(ctx, boxId, copyId);
  await ctx.db.prepare("INSERT INTO readings (copy_id, user_id, context, box_id) VALUES (?,?,'caixa-conferir',?)").bind(copyId, ctx.user.id, boxId).run();
  return res;
}

// Caixa em uso pelo usuário: usada pela ficha aberta na etiqueta (iPhone).
export async function setActiveBox(ctx) {
  const body = await readJson(ctx.request);
  const boxId = int(body.box_id);
  if (!boxId) {
    await ctx.db.prepare('UPDATE users SET active_box_id = NULL, active_box_mode = NULL WHERE id = ?').bind(ctx.user.id).run();
    return { ok: true };
  }
  if (!['encher', 'conferir'].includes(body.modo)) throw bad('Modo inválido.');
  await getBoxRow(ctx.db, boxId);
  await ctx.db.prepare('UPDATE users SET active_box_id = ?, active_box_mode = ? WHERE id = ?').bind(boxId, body.modo, ctx.user.id).run();
  return { ok: true };
}
