// Comunicação com o servidor.
export const state = { user: null, csrf: null };

export class ApiError extends Error {
  constructor(status, data) {
    super((data && data.erro) || 'Não foi possível concluir a operação.');
    this.status = status;
    this.code = data && data.codigo;
    this.data = data || {};
  }
}

export const DAILY_LIMIT_MSG =
  'O limite diário de uso gratuito foi atingido. O Tomo volta a funcionar após as 19h (horário do Acre).';

async function request(method, path, body, opts = {}) {
  const headers = {};
  if (method !== 'GET') {
    headers['content-type'] = opts.contentType || 'application/json';
    if (state.csrf) headers['x-csrf-token'] = state.csrf;
  }
  let res;
  try {
    res = await fetch('/api' + path, {
      method,
      headers,
      credentials: 'same-origin',
      body: body === undefined ? undefined : opts.raw ? body : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, { erro: 'Sem conexão com o servidor. Verifique a internet e tente de novo.', codigo: 'rede' });
  }
  const ct = res.headers.get('content-type') || '';
  let data = null;
  if (ct.includes('application/json')) data = await res.json().catch(() => null);
  if (res.ok && data) return data;
  // Sem JSON: a Cloudflare recusou antes de chegar ao Tomo (por exemplo, o limite
  // diário de 100 mil requisições do Workers, erro 1027, com status 429).
  if (!data && (res.status === 429 || res.status === 503)) {
    data = { erro: DAILY_LIMIT_MSG, codigo: 'limite_diario' };
  }
  const err = new ApiError(res.status, data);
  if (err.code === 'limite_diario') showDailyLimit();
  if (err.status === 401 && state.user) {
    state.user = null;
    window.dispatchEvent(new CustomEvent('tomo:sessao-expirada'));
  }
  throw err;
}

export const api = {
  get: (p) => request('GET', p),
  post: (p, b = {}) => request('POST', p, b),
  upload: (p, blob) => request('POST', p, blob, { raw: true, contentType: blob.type }),
};

export async function loadMe() {
  const r = await api.get('/eu');
  state.user = r.user;
  state.csrf = r.csrf || null;
  return r.user;
}

function showDailyLimit() {
  const el = document.getElementById('limite');
  if (el) el.hidden = false;
}

export function can(min) {
  const order = ['leitor', 'conferente', 'editor', 'admin'];
  return !!state.user && order.indexOf(state.user.role) >= order.indexOf(min);
}

export const ROLE_LABEL = { leitor: 'Leitor', conferente: 'Conferente', editor: 'Editor', admin: 'Administrador' };
export const STATUS_LABEL = { acervo: 'No acervo', emprestado: 'Emprestado', extraviado: 'Extraviado', baixado: 'Baixado' };
export const BOX_STATUS_LABEL = { aberta: 'Aberta', fechada: 'Fechada', recebida: 'Recebida', conferida: 'Conferida' };
