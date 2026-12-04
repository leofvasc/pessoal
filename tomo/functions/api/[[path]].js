// Ponto de entrada único da API (/api/*). Cada rota declara o perfil mínimo exigido;
// a verificação acontece aqui, no servidor, em toda requisição.
import { json, HttpError } from '../lib/util.js';
import { loadSession, requireRole } from '../lib/auth.js';
import { routes } from '../lib/routes.js';

const compiled = routes.map((r) => {
  const keys = [];
  const re = new RegExp('^' + r.path.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '$');
  return { ...r, re, keys };
});

export async function onRequest(context) {
  const { request, env } = context;
  const url = new URL(request.url);
  const path = url.pathname.replace(/^\/api/, '') || '/';
  const method = request.method.toUpperCase();

  try {
    let match = null;
    let pathMatched = false;
    for (const r of compiled) {
      const m = path.match(r.re);
      if (!m) continue;
      pathMatched = true;
      if (r.method !== method) continue;
      match = { r, params: Object.fromEntries(r.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])])) };
      break;
    }
    if (!match) throw new HttpError(pathMatched ? 405 : 404, 'Endereço da API inexistente.', 'nao_encontrado');

    const session = await loadSession(env.DB, request);
    const ctx = {
      request, env, url, db: env.DB, params: match.params,
      user: session ? session.user : null,
      session,
      ip: request.headers.get('cf-connecting-ip') || 'local',
    };

    if (method !== 'GET') {
      // Proteção contra CSRF: escrita só com corpo JSON (exige preflight entre sites)
      // e, havendo sessão, com o cabeçalho X-CSRF-Token igual ao da sessão.
      const ct = request.headers.get('content-type') || '';
      if (!ct.startsWith('application/json') && !match.r.binary) {
        throw new HttpError(415, 'Formato de requisição não aceito.', 'invalido');
      }
      if (session && !match.r.noCsrf && request.headers.get('x-csrf-token') !== session.csrf) {
        throw new HttpError(403, 'A sessão expirou ou a página está desatualizada. Recarregue a página.', 'csrf');
      }
    }

    if (match.r.role !== 'publico') requireRole(ctx, match.r.role);
    const result = await match.r.handler(ctx);
    if (result instanceof Response) return result;
    return json(result ?? { ok: true });
  } catch (err) {
    return errorResponse(err);
  }
}

export function errorResponse(err) {
  if (err instanceof HttpError) {
    return json({ erro: err.message, codigo: err.code, ...(err.extra || {}) }, err.status);
  }
  const msg = String((err && err.message) || err);
  // O D1 recusa consultas quando o limite diário do plano gratuito é atingido.
  if (/limit|exceeded|quota|too many requests/i.test(msg)) {
    return json({
      erro: 'O limite diário de uso gratuito foi atingido. O Tomo volta a funcionar após as 19h (horário do Acre).',
      codigo: 'limite_diario',
    }, 503);
  }
  if (/UNIQUE constraint failed/i.test(msg)) {
    return json({ erro: 'Já existe um registro com esses dados.', codigo: 'conflito' }, 409);
  }
  console.error(err && err.stack ? err.stack : msg);
  return json({ erro: 'Erro interno. Tente de novo em instantes.', codigo: 'erro_interno' }, 500);
}
