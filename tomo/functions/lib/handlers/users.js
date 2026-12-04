// Entrada, sessão, conta do usuário, gestão de usuários e auditoria.
import { json, HttpError, bad, notFound, conflict, str, int, readJson } from '../util.js';
import {
  hashPassword, verifyPassword, checkPasswordStrength, createSession, sessionCookie, clearCookie,
  checkLock, registerFailure, clearFailures, ROLES,
} from '../auth.js';
import { audit, auditStmt } from '../audit.js';

const iterations = (env) => Math.min(100000, Math.max(10000, Number(env.PBKDF2_ITERATIONS) || 30000));
// Hash fictício usado quando o e-mail não existe, para o tempo de resposta não revelar isso.
let dummyHash = null;

export async function login(ctx) {
  const body = await readJson(ctx.request);
  const email = String(body.email || '').trim().toLowerCase();
  const password = String(body.password || '');
  if (!email || !password) throw bad('Informe e-mail e senha.');
  const kEmail = 'email:' + email;
  const kIp = 'ip:' + ctx.ip;
  await checkLock(ctx.db, kEmail);
  await checkLock(ctx.db, kIp);

  const user = await ctx.db.prepare('SELECT id, name, email, role, active, password_hash, tours FROM users WHERE email = ?')
    .bind(email).first();
  let ok = false;
  if (user) {
    ok = await verifyPassword(password, user.password_hash);
  } else {
    dummyHash ||= await hashPassword('senha-ficticia-123', iterations(ctx.env));
    await verifyPassword(password, dummyHash);
  }
  if (!ok || !user.active) {
    await registerFailure(ctx.db, kEmail);
    await registerFailure(ctx.db, kIp);
    throw new HttpError(401, 'E-mail ou senha incorretos, ou usuário desativado.', 'credenciais');
  }
  await clearFailures(ctx.db, kEmail);
  const s = await createSession(ctx.db, user.id);
  return json(
    { user: publicUser(user), csrf: s.csrf },
    200,
    { 'set-cookie': sessionCookie(s.token, s.expires) },
  );
}

export async function logout(ctx) {
  if (ctx.session) await ctx.db.prepare('DELETE FROM sessions WHERE id_hash = ?').bind(ctx.session.sessionId).run();
  return json({ ok: true }, 200, { 'set-cookie': clearCookie() });
}

export async function me(ctx) {
  if (!ctx.user) return { user: null };
  return { user: ctx.user, csrf: ctx.session.csrf };
}

export async function changeOwnPassword(ctx) {
  const body = await readJson(ctx.request);
  const row = await ctx.db.prepare('SELECT password_hash FROM users WHERE id = ?').bind(ctx.user.id).first();
  if (!(await verifyPassword(String(body.atual || ''), row.password_hash))) {
    throw bad('A senha atual está incorreta.');
  }
  checkPasswordStrength(body.nova);
  const hash = await hashPassword(body.nova, iterations(ctx.env));
  await ctx.db.batch([
    ctx.db.prepare("UPDATE users SET password_hash = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(hash, ctx.user.id),
    ctx.db.prepare('DELETE FROM sessions WHERE user_id = ? AND id_hash <> ?').bind(ctx.user.id, ctx.session.sessionId),
    auditStmt(ctx.db, ctx.user, 'alterou a própria senha', 'usuario', ctx.user.id),
  ]);
  return { ok: true };
}

// Tour: guarda, por tela, a versão concluída.
export async function saveTour(ctx) {
  const body = await readJson(ctx.request);
  const tours = { ...ctx.user.tours };
  if (body.reiniciar) {
    if (body.tela) delete tours[body.tela];
    else for (const k of Object.keys(tours)) delete tours[k];
  } else {
    const tela = str(body.tela, 40);
    const versao = int(body.versao);
    if (!tela || !versao) throw bad('Tela ou versão do tour ausente.');
    tours[tela] = Math.max(versao, tours[tela] || 0);
  }
  await ctx.db.prepare('UPDATE users SET tours = ? WHERE id = ?').bind(JSON.stringify(tours), ctx.user.id).run();
  return { tours };
}

// ---------- Gestão de usuários (administrador) ----------
function publicUser(u) {
  let tours = {};
  try { tours = typeof u.tours === 'string' ? JSON.parse(u.tours) : u.tours || {}; } catch { /* vazio */ }
  return { id: u.id, name: u.name, email: u.email, role: u.role, active: !!u.active, tours };
}

export async function listUsers(ctx) {
  const { results } = await ctx.db.prepare('SELECT id, name, email, role, active, created_at FROM users ORDER BY active DESC, name').all();
  return { usuarios: results.map((u) => ({ ...u, active: !!u.active })) };
}

function checkRole(role) {
  if (!ROLES.includes(role)) throw bad('Perfil inválido.');
  return role;
}

export async function createUser(ctx) {
  const body = await readJson(ctx.request);
  const name = str(body.name, 120);
  const email = str(body.email, 200)?.toLowerCase();
  if (!name || !email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw bad('Informe nome e um e-mail válido.');
  const role = checkRole(body.role);
  checkPasswordStrength(body.password);
  const exists = await ctx.db.prepare('SELECT id FROM users WHERE email = ?').bind(email).first();
  if (exists) throw conflict('Já existe um usuário com este e-mail.');
  const hash = await hashPassword(body.password, iterations(ctx.env));
  const r = await ctx.db.prepare('INSERT INTO users (name, email, password_hash, role) VALUES (?,?,?,?) RETURNING id')
    .bind(name, email, hash, role).first();
  await audit(ctx.db, ctx.user, `criou o usuário ${name} (${email}) com perfil ${role}`, 'usuario', r.id);
  return { id: r.id };
}

async function otherActiveAdmins(db, id) {
  const r = await db.prepare("SELECT COUNT(*) AS n FROM users WHERE role = 'admin' AND active = 1 AND id <> ?").bind(id).first();
  return r.n;
}

export async function updateUser(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  const u = await ctx.db.prepare('SELECT * FROM users WHERE id = ?').bind(id).first();
  if (!u) throw notFound('Usuário não encontrado.');
  const name = body.name !== undefined ? str(body.name, 120) : u.name;
  if (!name) throw bad('O nome é obrigatório.');
  const role = body.role !== undefined ? checkRole(body.role) : u.role;
  const active = body.active !== undefined ? (body.active ? 1 : 0) : u.active;
  const losesAdmin = u.role === 'admin' && u.active && (role !== 'admin' || !active);
  if (losesAdmin && (await otherActiveAdmins(ctx.db, id)) === 0) {
    throw conflict('É preciso manter pelo menos um administrador ativo. Promova outro usuário antes.');
  }
  const changes = [];
  if (name !== u.name) changes.push(`nome para "${name}"`);
  if (role !== u.role) changes.push(`perfil de ${u.role} para ${role}`);
  if (active !== u.active) changes.push(active ? 'reativado' : 'desativado');
  const stmts = [
    ctx.db.prepare("UPDATE users SET name = ?, role = ?, active = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?")
      .bind(name, role, active, id),
    auditStmt(ctx.db, ctx.user, `alterou o usuário ${u.email}: ${changes.join('; ') || 'sem mudanças'}`, 'usuario', id),
  ];
  if (!active || role !== u.role) stmts.push(ctx.db.prepare('DELETE FROM sessions WHERE user_id = ?').bind(id));
  await ctx.db.batch(stmts);
  return { ok: true };
}

export async function resetPassword(ctx) {
  const id = int(ctx.params.id);
  const body = await readJson(ctx.request);
  checkPasswordStrength(body.password);
  const u = await ctx.db.prepare('SELECT email FROM users WHERE id = ?').bind(id).first();
  if (!u) throw notFound('Usuário não encontrado.');
  const hash = await hashPassword(body.password, iterations(ctx.env));
  await ctx.db.batch([
    ctx.db.prepare("UPDATE users SET password_hash = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ?").bind(hash, id),
    ctx.db.prepare('DELETE FROM sessions WHERE user_id = ?').bind(id),
    ctx.db.prepare('DELETE FROM login_attempts WHERE key = ?').bind('email:' + u.email),
    auditStmt(ctx.db, ctx.user, `redefiniu a senha de ${u.email}`, 'usuario', id),
  ]);
  return { ok: true };
}

export async function listAudit(ctx) {
  const page = Math.max(1, Number(ctx.url.searchParams.get('pagina')) || 1);
  const per = 50;
  const { results } = await ctx.db.prepare(
    `SELECT a.id, a.action, a.entity, a.entity_id, a.details, a.at, u.name AS user_name
       FROM audit a LEFT JOIN users u ON u.id = a.user_id
      ORDER BY a.id DESC LIMIT ? OFFSET ?`
  ).bind(per + 1, (page - 1) * per).all();
  return { registros: results.slice(0, per), mais: results.length > per, pagina: page };
}


