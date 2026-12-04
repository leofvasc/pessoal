// Livros, exemplares, locais e capas.
import { bad, notFound, conflict, str, int, readJson, fold, randomToken } from '../util.js';
import { audit, auditStmt } from '../audit.js';

const BOOK_FIELDS = ['title', 'author', 'publisher', 'edition', 'year', 'isbn', 'notes'];
const COPY_STATUS = ['acervo', 'emprestado', 'extraviado', 'baixado'];
export const STATUS_LABEL = { acervo: 'No acervo', emprestado: 'Emprestado', extraviado: 'Extraviado', baixado: 'Baixado' };

function bookData(body, current = {}) {
  const d = {};
  for (const f of BOOK_FIELDS) {
    d[f] = body[f] !== undefined ? str(body[f], f === 'notes' ? 4000 : 300) : current[f] ?? null;
  }
  if (!d.title) throw bad('O título é obrigatório.');
  d.search = fold(`${d.title} ${d.author || ''} ${d.publisher || ''} ${d.isbn || ''}`);
  return d;
}

export function coverUrl(book) {
  return book.cover_key ? `/api/capas/${book.id}?v=${encodeURIComponent(book.cover_key)}` : null;
}

export async function listBooks(ctx) {
  const q = fold(ctx.url.searchParams.get('q') || '');
  const page = Math.max(1, Number(ctx.url.searchParams.get('pagina')) || 1);
  const per = 40;
  const terms = q.split(/\s+/).filter(Boolean).slice(0, 6);
  const where = terms.map(() => 'b.search LIKE ?').join(' AND ') || '1=1';
  const { results } = await ctx.db.prepare(
    `SELECT b.id, b.title, b.author, b.year, b.edition, b.cover_key,
            (SELECT COUNT(*) FROM copies c WHERE c.book_id = b.id AND c.status <> 'baixado') AS exemplares
       FROM books b WHERE ${where}
      ORDER BY b.title COLLATE NOCASE LIMIT ? OFFSET ?`
  ).bind(...terms.map((t) => `%${t}%`), per + 1, (page - 1) * per).all();
  return {
    livros: results.slice(0, per).map((b) => ({ ...b, capa: coverUrl(b) })),
    mais: results.length > per,
    pagina: page,
  };
}

export async function getBook(ctx) {
  const id = int(ctx.params.id);
  const b = await ctx.db.prepare('SELECT * FROM books WHERE id = ?').bind(id).first();
  if (!b) throw notFound('Livro não encontrado.');
  const { results: copies } = await ctx.db.prepare(
    `SELECT c.id, c.code, c.status, c.notes, c.last_seen_at, c.location_id, l.name AS location_name,
            (SELECT t.token FROM tags t WHERE t.copy_id = c.id AND t.status = 'ativa') AS tag_ativa,
            (SELECT t.token FROM tags t WHERE t.copy_id = c.id AND t.status = 'pendente' ORDER BY t.id DESC LIMIT 1) AS tag_pendente
       FROM copies c LEFT JOIN locations l ON l.id = c.location_id
      WHERE c.book_id = ? ORDER BY c.id`
  ).bind(id).all();
  delete b.search;
  return { livro: { ...b, capa: coverUrl(b) }, exemplares: copies };
}

export async function createBook(ctx) {
  const body = await readJson(ctx.request);
  const d = bookData(body);
  const r = await ctx.db.prepare(
    'INSERT INTO books (title, author, publisher, edition, year, isbn, notes, search) VALUES (?,?,?,?,?,?,?,?) RETURNING id'
  ).bind(d.title, d.author, d.publisher, d.edition, d.year, d.isbn, d.notes, d.search).first();
  const stmts = [auditStmt(ctx.db, ctx.user, `cadastrou o livro "${d.title}"`, 'livro', r.id)];
  let copyId = null;
  if (body.criar_exemplar) {
    const loc = int(body.location_id);
    const c = await ctx.db.prepare('INSERT INTO copies (book_id, code, location_id) VALUES (?,?,?) RETURNING id')
      .bind(r.id, str(body.code, 60), loc).first();
    copyId = c.id;
    stmts.push(auditStmt(ctx.db, ctx.user, `registrou o exemplar #${c.id} de "${d.title}"`, 'exemplar', c.id));
  }
  await ctx.db.batch(stmts);
  return { id: r.id, exemplar_id: copyId };
}

export async function updateBook(ctx) {
  const id = int(ctx.params.id);
  const cur = await ctx.db.prepare('SELECT * FROM books WHERE id = ?').bind(id).first();
  if (!cur) throw notFound('Livro não encontrado.');
  const d = bookData(await readJson(ctx.request), cur);
  await ctx.db.batch([
    ctx.db.prepare(
      `UPDATE books SET title=?, author=?, publisher=?, edition=?, year=?, isbn=?, notes=?, search=?,
              updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?`
    ).bind(d.title, d.author, d.publisher, d.edition, d.year, d.isbn, d.notes, d.search, id),
    auditStmt(ctx.db, ctx.user, `editou o livro "${d.title}"`, 'livro', id),
  ]);
  return { ok: true };
}

export async function deleteBook(ctx) {
  const id = int(ctx.params.id);
  const b = await ctx.db.prepare('SELECT title, cover_key FROM books WHERE id = ?').bind(id).first();
  if (!b) throw notFound('Livro não encontrado.');
  const n = await ctx.db.prepare('SELECT COUNT(*) AS n FROM copies WHERE book_id = ?').bind(id).first();
  if (n.n > 0) throw conflict('Este livro tem exemplares registrados. Para retirá-lo do acervo, marque os exemplares como baixados.');
  if (b.cover_key && b.cover_key.startsWith('r2:') && ctx.env.COVERS) await ctx.env.COVERS.delete(b.cover_key.slice(3));
  await ctx.db.batch([
    ctx.db.prepare('DELETE FROM covers WHERE book_id = ?').bind(id),
    ctx.db.prepare('DELETE FROM books WHERE id = ?').bind(id),
    auditStmt(ctx.db, ctx.user, `excluiu o livro "${b.title}"`, 'livro', id),
  ]);
  return { ok: true };
}

// ---------- Capas ----------
// O navegador reduz a imagem antes de enviar (largura máxima de 480 px, JPEG ou WebP).
const MAX_COVER = 300 * 1024;

export async function uploadCover(ctx) {
  const id = int(ctx.params.id);
  const mime = (ctx.request.headers.get('content-type') || '').split(';')[0];
  if (!['image/jpeg', 'image/webp', 'image/png'].includes(mime)) throw bad('Envie uma imagem JPEG, PNG ou WebP.');
  const b = await ctx.db.prepare('SELECT id, title, cover_key FROM books WHERE id = ?').bind(id).first();
  if (!b) throw notFound('Livro não encontrado.');
  const data = await ctx.request.arrayBuffer();
  if (data.byteLength > MAX_COVER) throw bad('Imagem grande demais. Tente outra foto.');
  if (data.byteLength < 100) throw bad('Imagem vazia.');
  let key;
  if (ctx.env.COVERS) {
    const objKey = `capa-${id}-${randomToken(6)}`;
    await ctx.env.COVERS.put(objKey, data, { httpMetadata: { contentType: mime } });
    if (b.cover_key && b.cover_key.startsWith('r2:')) await ctx.env.COVERS.delete(b.cover_key.slice(3));
    key = 'r2:' + objKey;
  } else {
    key = 'd1:' + randomToken(6);
    await ctx.db.prepare(
      'INSERT INTO covers (book_id, mime, data) VALUES (?,?,?) ON CONFLICT(book_id) DO UPDATE SET mime = excluded.mime, data = excluded.data'
    ).bind(id, mime, data).run();
  }
  await ctx.db.batch([
    ctx.db.prepare('UPDATE books SET cover_key = ? WHERE id = ?').bind(key, id),
    auditStmt(ctx.db, ctx.user, `alterou a capa de "${b.title}"`, 'livro', id),
  ]);
  return { capa: coverUrl({ id, cover_key: key }) };
}

export async function removeCover(ctx) {
  const id = int(ctx.params.id);
  const b = await ctx.db.prepare('SELECT title, cover_key FROM books WHERE id = ?').bind(id).first();
  if (!b) throw notFound('Livro não encontrado.');
  if (b.cover_key && b.cover_key.startsWith('r2:') && ctx.env.COVERS) await ctx.env.COVERS.delete(b.cover_key.slice(3));
  await ctx.db.batch([
    ctx.db.prepare('DELETE FROM covers WHERE book_id = ?').bind(id),
    ctx.db.prepare('UPDATE books SET cover_key = NULL WHERE id = ?').bind(id),
    auditStmt(ctx.db, ctx.user, `removeu a capa de "${b.title}"`, 'livro', id),
  ]);
  return { ok: true };
}

// Pública: a capa aparece na ficha aberta pela etiqueta.
export async function getCover(ctx) {
  const id = int(ctx.params.id);
  const b = await ctx.db.prepare('SELECT cover_key FROM books WHERE id = ?').bind(id).first();
  if (!b || !b.cover_key) throw notFound('Sem capa.');
  const cache = { 'cache-control': 'public, max-age=31536000, immutable' };
  if (b.cover_key.startsWith('r2:')) {
    if (!ctx.env.COVERS) throw notFound('Sem capa.');
    const obj = await ctx.env.COVERS.get(b.cover_key.slice(3));
    if (!obj) throw notFound('Sem capa.');
    return new Response(obj.body, { headers: { 'content-type': obj.httpMetadata?.contentType || 'image/jpeg', ...cache } });
  }
  const c = await ctx.db.prepare('SELECT mime, data FROM covers WHERE book_id = ?').bind(id).first();
  if (!c) throw notFound('Sem capa.');
  return new Response(new Uint8Array(c.data), { headers: { 'content-type': c.mime, ...cache } });
}

// ---------- Locais ----------
export async function listLocations(ctx) {
  const { results } = await ctx.db.prepare(
    `SELECT l.id, l.name, l.kind, l.parent_id, l.notes, l.active, p.name AS parent_name,
            (SELECT COUNT(*) FROM copies c WHERE c.location_id = l.id AND c.status = 'acervo') AS exemplares
       FROM locations l LEFT JOIN locations p ON p.id = l.parent_id
      ORDER BY l.active DESC, COALESCE(p.name, l.name) COLLATE NOCASE, l.parent_id IS NOT NULL, l.name COLLATE NOCASE`
  ).all();
  return { locais: results.map((l) => ({ ...l, active: !!l.active, label: l.parent_name ? `${l.parent_name} › ${l.name}` : l.name })) };
}

const KINDS = ['comodo', 'estante', 'prateleira', 'outro'];
function locationData(body, cur = {}) {
  const name = body.name !== undefined ? str(body.name, 120) : cur.name;
  if (!name) throw bad('O nome do local é obrigatório.');
  const kind = body.kind !== undefined ? body.kind : cur.kind || 'estante';
  if (!KINDS.includes(kind)) throw bad('Tipo de local inválido.');
  const parent = body.parent_id !== undefined ? int(body.parent_id) : cur.parent_id ?? null;
  const notes = body.notes !== undefined ? str(body.notes, 1000) : cur.notes ?? null;
  const active = body.active !== undefined ? (body.active ? 1 : 0) : cur.active ?? 1;
  return { name, kind, parent, notes, active };
}

export async function createLocation(ctx) {
  const d = locationData(await readJson(ctx.request));
  const r = await ctx.db.prepare('INSERT INTO locations (name, kind, parent_id, notes) VALUES (?,?,?,?) RETURNING id')
    .bind(d.name, d.kind, d.parent, d.notes).first();
  await audit(ctx.db, ctx.user, `cadastrou o local "${d.name}"`, 'local', r.id);
  return { id: r.id };
}

export async function updateLocation(ctx) {
  const id = int(ctx.params.id);
  const cur = await ctx.db.prepare('SELECT * FROM locations WHERE id = ?').bind(id).first();
  if (!cur) throw notFound('Local não encontrado.');
  const d = locationData(await readJson(ctx.request), cur);
  if (d.parent === id) throw bad('Um local não pode estar dentro dele mesmo.');
  await ctx.db.batch([
    ctx.db.prepare('UPDATE locations SET name=?, kind=?, parent_id=?, notes=?, active=? WHERE id=?')
      .bind(d.name, d.kind, d.parent, d.notes, d.active, id),
    auditStmt(ctx.db, ctx.user, `editou o local "${d.name}"`, 'local', id),
  ]);
  return { ok: true };
}

// ---------- Exemplares ----------
export async function createCopy(ctx) {
  const bookId = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const b = await ctx.db.prepare('SELECT title FROM books WHERE id = ?').bind(bookId).first();
  if (!b) throw notFound('Livro não encontrado.');
  const r = await ctx.db.prepare('INSERT INTO copies (book_id, code, location_id, notes) VALUES (?,?,?,?) RETURNING id')
    .bind(bookId, str(body.code, 60), int(body.location_id), str(body.notes, 2000)).first();
  await audit(ctx.db, ctx.user, `registrou o exemplar #${r.id} de "${b.title}"`, 'exemplar', r.id);
  return { id: r.id };
}

export async function updateCopy(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const c = await ctx.db.prepare('SELECT c.*, b.title FROM copies c JOIN books b ON b.id = c.book_id WHERE c.id = ?').bind(id).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  const code = body.code !== undefined ? str(body.code, 60) : c.code;
  const loc = body.location_id !== undefined ? int(body.location_id) : c.location_id;
  const notes = body.notes !== undefined ? str(body.notes, 2000) : c.notes;
  const status = body.status !== undefined ? body.status : c.status;
  if (!COPY_STATUS.includes(status)) throw bad('Situação inválida.');
  const changes = [];
  if (status !== c.status) changes.push(`situação para "${STATUS_LABEL[status]}"`);
  if (loc !== c.location_id) changes.push('local');
  if (code !== c.code) changes.push('código');
  if (notes !== c.notes) changes.push('observações');
  await ctx.db.batch([
    ctx.db.prepare("UPDATE copies SET code=?, location_id=?, notes=?, status=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?")
      .bind(code, loc, notes, status, id),
    auditStmt(ctx.db, ctx.user, `editou o exemplar #${id} de "${c.title}": ${changes.join(', ') || 'sem mudanças'}`, 'exemplar', id),
  ]);
  return { ok: true };
}

// Onde o exemplar foi visto por último: local registrado, última leitura e caixa de mudança.
export async function lastSeen(db, copyId) {
  const last = await db.prepare(
    `SELECT r.read_at, r.context, r.session_id, l.name AS location_name, u.name AS user_name, b.number AS box_number
       FROM readings r LEFT JOIN locations l ON l.id = r.location_id
       LEFT JOIN users u ON u.id = r.user_id LEFT JOIN boxes b ON b.id = r.box_id
      WHERE r.copy_id = ? ORDER BY r.id DESC LIMIT 1`
  ).bind(copyId).first();
  const lastSession = await db.prepare(
    `SELECT s.id, s.started_at, l.name AS location_name FROM readings r
       JOIN check_sessions s ON s.id = r.session_id LEFT JOIN locations l ON l.id = s.location_id
      WHERE r.copy_id = ? AND r.context = 'conferencia' ORDER BY r.id DESC LIMIT 1`
  ).bind(copyId).first();
  const box = await db.prepare(
    `SELECT bx.id, bx.number, bx.status, m.name AS move_name, m.id AS move_id
       FROM box_items i JOIN boxes bx ON bx.id = COALESCE(i.checked_box_id, i.box_id) JOIN moves m ON m.id = i.move_id
      WHERE i.copy_id = ? AND m.status = 'andamento' ORDER BY i.id DESC LIMIT 1`
  ).bind(copyId).first();
  return { ultima_leitura: last || null, ultima_conferencia: lastSession || null, caixa: box || null };
}

export async function getCopy(ctx) {
  const id = int(ctx.params.id);
  const c = await ctx.db.prepare(
    `SELECT c.*, l.name AS location_name, b.title, b.author, b.publisher, b.edition, b.year, b.isbn, b.cover_key
       FROM copies c JOIN books b ON b.id = c.book_id LEFT JOIN locations l ON l.id = c.location_id WHERE c.id = ?`
  ).bind(id).first();
  if (!c) throw notFound('Exemplar não encontrado.');
  const { results: tags } = await ctx.db.prepare(
    'SELECT id, token, serial, status, read_only, created_at, written_at, deactivated_at, deactivation_reason FROM tags WHERE copy_id = ? ORDER BY id DESC'
  ).bind(id).all();
  const { results: leituras } = await ctx.db.prepare(
    `SELECT r.read_at, r.context, l.name AS location_name, u.name AS user_name, bx.number AS box_number
       FROM readings r LEFT JOIN locations l ON l.id = r.location_id LEFT JOIN users u ON u.id = r.user_id
       LEFT JOIN boxes bx ON bx.id = r.box_id
      WHERE r.copy_id = ? ORDER BY r.id DESC LIMIT 15`
  ).bind(id).all();
  const busca = await ctx.db.prepare("SELECT id FROM searches WHERE user_id = ? AND copy_id = ? AND status = 'ativa'")
    .bind(ctx.user.id, id).first();
  return {
    exemplar: { ...c, capa: coverUrl({ id: c.book_id, cover_key: c.cover_key }) },
    etiquetas: tags,
    leituras,
    visto: await lastSeen(ctx.db, id),
    busca_ativa: busca ? busca.id : null,
  };
}

// Busca de exemplares pelo título (seleção manual no iPhone ou no computador).
export async function searchCopies(ctx) {
  const q = fold(ctx.url.searchParams.get('q') || '');
  const terms = q.split(/\s+/).filter(Boolean).slice(0, 6);
  if (!terms.length) return { exemplares: [] };
  const { results } = await ctx.db.prepare(
    `SELECT c.id, c.code, c.status, b.title, b.author, l.name AS location_name
       FROM copies c JOIN books b ON b.id = c.book_id LEFT JOIN locations l ON l.id = c.location_id
      WHERE ${terms.map(() => 'b.search LIKE ?').join(' AND ')} AND c.status <> 'baixado'
      ORDER BY b.title COLLATE NOCASE, c.id LIMIT 30`
  ).bind(...terms.map((t) => `%${t}%`)).all();
  return { exemplares: results };
}


