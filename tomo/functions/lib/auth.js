// Senhas, sessões e permissões.
import { b64url, fromB64url, timingSafeEqual, randomToken, sha256, now, HttpError, forbidden } from './util.js';

// ---------- Senhas (PBKDF2-SHA256 pela Web Crypto) ----------
// Formato guardado: pbkdf2$<iterações>$<sal>$<hash>. As iterações ficam no próprio
// registro, de modo que o valor pode ser alterado sem invalidar senhas antigas.

export async function hashPassword(password, iterations) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const hash = await derive(password, salt, iterations);
  return `pbkdf2$${iterations}$${b64url(salt)}$${b64url(hash)}`;
}

export async function verifyPassword(password, stored) {
  const [alg, it, saltS, hashS] = String(stored).split('$');
  if (alg !== 'pbkdf2') return false;
  const hash = await derive(password, fromB64url(saltS), Number(it));
  return timingSafeEqual(hash, fromB64url(hashS));
}

async function derive(password, salt, iterations) {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations }, key, 256);
  return new Uint8Array(bits);
}

export function checkPasswordStrength(pw) {
  if (typeof pw !== 'string' || pw.length < 10) {
    throw new HttpError(400, 'A senha precisa ter pelo menos 10 caracteres.', 'invalido');
  }
  if (pw.length > 200) throw new HttpError(400, 'Senha longa demais.', 'invalido');
}

// ---------- Sessões ----------
export const COOKIE = 'tomo_sessao';
const SESSION_DAYS = 30;

export async function createSession(db, userId) {
  const token = randomToken(10) + randomToken(10) + randomToken(10) + randomToken(10);
  const csrf = randomToken(10) + randomToken(10);
  const expires = new Date(Date.now() + SESSION_DAYS * 86400e3).toISOString();
  await db.prepare('INSERT INTO sessions (id_hash, user_id, csrf, expires_at) VALUES (?,?,?,?)')
    .bind(await sha256(token), userId, csrf, expires).run();
  return { token, csrf, expires };
}

export function sessionCookie(token, expires) {
  return `${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Expires=${new Date(expires).toUTCString()}`;
}
export function clearCookie() {
  return `${COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0`;
}

export function readCookie(request) {
  const header = request.headers.get('cookie') || '';
  for (const part of header.split(/;\s*/)) {
    const i = part.indexOf('=');
    if (i > 0 && part.slice(0, i) === COOKIE) return part.slice(i + 1);
  }
  return null;
}

// Carrega o usuário da sessão (uma leitura com junção).
export async function loadSession(db, request) {
  const token = readCookie(request);
  if (!token || token.length > 100) return null;
  const idHash = await sha256(token);
  const row = await db.prepare(
    `SELECT s.id_hash, s.csrf, s.expires_at, u.id, u.name, u.email, u.role, u.active, u.tours,
            u.active_box_id, u.active_box_mode
       FROM sessions s JOIN users u ON u.id = s.user_id
      WHERE s.id_hash = ?`
  ).bind(idHash).first();
  if (!row) return null;
  if (row.expires_at < now() || !row.active) {
    await db.prepare('DELETE FROM sessions WHERE id_hash = ?').bind(idHash).run();
    return null;
  }
  return {
    sessionId: row.id_hash,
    csrf: row.csrf,
    user: {
      id: row.id, name: row.name, email: row.email, role: row.role,
      tours: safeJson(row.tours), active_box_id: row.active_box_id, active_box_mode: row.active_box_mode,
    },
  };
}

function safeJson(s) {
  try { return JSON.parse(s || '{}'); } catch { return {}; }
}

// ---------- Permissões ----------
// Os perfis são cumulativos: cada um pode tudo o que o anterior pode.
export const ROLES = ['leitor', 'conferente', 'editor', 'admin'];
export const ROLE_LABEL = { leitor: 'Leitor', conferente: 'Conferente', editor: 'Editor', admin: 'Administrador' };

export function roleAtLeast(role, min) {
  return ROLES.indexOf(role) >= ROLES.indexOf(min);
}

export function requireRole(ctx, min) {
  if (!ctx.user) throw new HttpError(401, 'Entre com seu e-mail e senha para continuar.', 'nao_autenticado');
  if (!roleAtLeast(ctx.user.role, min)) throw forbidden();
}

// ---------- Limite de tentativas de login ----------
// Por e-mail: 5 erros em 15 minutos bloqueiam a conta por 15 minutos.
// Por IP: 20 erros, para conter tentativas em várias contas sem travar uma casa inteira.
const MAX_FAILURES = { email: 5, ip: 20 };
const WINDOW_MIN = 15;
const LOCK_MIN = 15;

export async function checkLock(db, key) {
  const row = await db.prepare('SELECT locked_until FROM login_attempts WHERE key = ?').bind(key).first();
  if (row && row.locked_until && row.locked_until > now()) {
    throw new HttpError(429, `Muitas tentativas de entrada. Aguarde ${LOCK_MIN} minutos e tente de novo.`, 'bloqueado');
  }
}

export async function registerFailure(db, key) {
  const row = await db.prepare('SELECT failures, first_at FROM login_attempts WHERE key = ?').bind(key).first();
  const windowStart = new Date(Date.now() - WINDOW_MIN * 60e3).toISOString();
  let failures = 1;
  let first = now();
  if (row && row.first_at > windowStart) {
    failures = row.failures + 1;
    first = row.first_at;
  }
  const max = key.startsWith('ip:') ? MAX_FAILURES.ip : MAX_FAILURES.email;
  const locked = failures >= max ? new Date(Date.now() + LOCK_MIN * 60e3).toISOString() : null;
  await db.prepare(
    `INSERT INTO login_attempts (key, failures, first_at, locked_until) VALUES (?,?,?,?)
     ON CONFLICT(key) DO UPDATE SET failures = excluded.failures, first_at = excluded.first_at, locked_until = excluded.locked_until`
  ).bind(key, failures, first, locked).run();
}

export async function clearFailures(db, key) {
  await db.prepare('DELETE FROM login_attempts WHERE key = ?').bind(key).run();
}
