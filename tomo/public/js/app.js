// Inicialização, navegação e estrutura das telas.
import { h, clear, toast } from './dom.js';
import { state, loadMe, api, can, ROLE_LABEL } from './api.js';
import { runTour, endTour } from './tour.js';
import * as home from './views/home.js';
import * as auth from './views/auth.js';
import * as books from './views/books.js';
import * as copy from './views/copy.js';
import * as places from './views/places.js';
import * as check from './views/check.js';
import * as search from './views/search.js';
import * as moves from './views/moves.js';
import * as admin from './views/admin.js';
import * as pub from './views/public.js';
import * as help from './views/help.js';

// role: perfil mínimo; 'publico' dispensa login. tour: nome da tela no tour.
const ROUTES = [
  ['/', home.render, 'leitor', 'inicio'],
  ['/entrar', auth.login, 'publico'],
  ['/conta', auth.account, 'leitor', 'conta'],
  ['/acervo', books.list, 'leitor', 'acervo'],
  ['/livro/novo', books.edit, 'editor', 'livro-form'],
  ['/livro/:id', books.detail, 'leitor', 'livro'],
  ['/livro/:id/editar', books.edit, 'editor', 'livro-form'],
  ['/exemplar/:id', copy.detail, 'leitor', 'exemplar'],
  ['/exemplar/:id/etiqueta', copy.writeTagView, 'editor', 'gravar'],
  ['/locais', places.list, 'leitor', 'locais'],
  ['/conferencia', check.start, 'conferente', 'conferencia'],
  ['/conferencia/:id', check.session, 'conferente', 'conferencia-sessao'],
  ['/localizar', search.pick, 'conferente', 'localizar'],
  ['/busca/:id', search.run, 'conferente', 'busca'],
  ['/mudancas', moves.list, 'leitor', 'mudancas'],
  ['/mudanca/:id', moves.detail, 'leitor', 'mudanca'],
  ['/mudanca/:id/relatorio', moves.report, 'leitor'],
  ['/caixa/:id', moves.box, 'leitor', 'caixa'],
  ['/caixa/:id/folha', moves.sheet, 'leitor', 'folha'],
  ['/c/:token', moves.byToken, 'leitor'],
  ['/e/:token', pub.tag, 'publico'],
  ['/usuarios', admin.users, 'admin', 'usuarios'],
  ['/auditoria', admin.audit, 'admin'],
  ['/ajuda', help.render, 'leitor', 'ajuda'],
].map(([path, view, role, tour]) => {
  const keys = [];
  const re = new RegExp('^' + path.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; }) + '/?$');
  return { path, view, role, tour, re, keys };
});

let cleanup = null;
const main = document.getElementById('conteudo');

export function navigate(to, { replace = false } = {}) {
  if (replace) history.replaceState(null, '', to);
  else history.pushState(null, '', to);
  route();
}
window.tomoNavigate = navigate;

async function route() {
  if (typeof cleanup === 'function') {
    try { cleanup(); } catch { /* ignora */ }
  }
  cleanup = null;
  document.querySelectorAll('dialog.dialog').forEach((d) => d.remove());
  endTour();
  document.querySelectorAll('.fullscreen').forEach((d) => d.remove());
  const url = new URL(location.href);
  const path = url.pathname;
  let match = null;
  for (const r of ROUTES) {
    const m = path.match(r.re);
    if (m) { match = { r, params: Object.fromEntries(r.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])])) }; break; }
  }
  const isPublic = match && match.r.role === 'publico';
  renderChrome(!isPublic || (state.user && match.r.view !== auth.login));
  if (!match) {
    clear(main, h('h1', null, 'Página não encontrada'), h('p', null, h('a', { href: '/' }, 'Voltar ao início')));
    return;
  }
  if (!isPublic && !state.user) {
    navigate('/entrar?volta=' + encodeURIComponent(path + url.search), { replace: true });
    return;
  }
  if (!isPublic && !can(match.r.role)) {
    clear(main, h('h1', null, 'Acesso não permitido'), h('p', null, 'Seu perfil não permite abrir esta tela.'), h('p', null, h('a', { href: '/' }, 'Voltar ao início')));
    return;
  }
  main.className = '';
  clear(main, h('p', { class: 'empty' }, 'Carregando…'));
  try {
    cleanup = await match.r.view(main, match.params, url.searchParams);
  } catch (err) {
    clear(main, h('h1', null, 'Não foi possível abrir esta tela'), h('div', { class: 'notice notice-err' }, err.message),
      h('p', null, h('a', { href: '/' }, 'Voltar ao início')));
    return;
  }
  updateNav(path);
  if (match.r.tour && state.user) runTour(match.r.tour);
}

const NAV = [
  ['/', 'Início', 'leitor'],
  ['/acervo', 'Acervo', 'leitor'],
  ['/conferencia', 'Conferência', 'conferente'],
  ['/localizar', 'Localizar livro', 'conferente'],
  ['/mudancas', 'Mudanças', 'leitor'],
  ['/locais', 'Locais', 'leitor'],
  ['/usuarios', 'Usuários', 'admin'],
  ['/auditoria', 'Auditoria', 'admin'],
  ['/ajuda', 'Ajuda', 'leitor'],
  ['/conta', 'Minha conta', 'leitor'],
];

function renderChrome(show) {
  const top = document.getElementById('topbar');
  top.hidden = !show || !state.user;
  if (top.hidden) return;
  const nav = document.getElementById('nav');
  clear(nav,
    NAV.filter(([, , role]) => can(role)).map(([href, label]) => h('a', { href, 'data-nav': href }, label)),
    h('div', { class: 'nav-user' }, `${state.user.name} · ${ROLE_LABEL[state.user.role]}`),
    h('a', { href: '#', onclick: logout }, 'Sair'));
}

function updateNav(path) {
  document.querySelectorAll('#nav a[data-nav]').forEach((a) => {
    const href = a.getAttribute('data-nav');
    const active = href === '/' ? path === '/' : path.startsWith(href);
    if (active) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  closeMenu();
}

function closeMenu() {
  document.getElementById('nav').classList.remove('open');
  document.getElementById('menu-btn').setAttribute('aria-expanded', 'false');
}

async function logout(e) {
  e.preventDefault();
  try { await api.post('/sair'); } catch { /* ignora */ }
  state.user = null;
  state.csrf = null;
  navigate('/entrar');
}

document.getElementById('menu-btn').addEventListener('click', () => {
  const nav = document.getElementById('nav');
  const open = !nav.classList.contains('open');
  nav.classList.toggle('open', open);
  document.getElementById('menu-btn').setAttribute('aria-expanded', String(open));
});

// Links internos navegam sem recarregar a página.
document.addEventListener('click', (e) => {
  const a = e.target.closest('a');
  if (!a || a.target || a.hasAttribute('download') || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
  const href = a.getAttribute('href');
  if (!href || !href.startsWith('/') || href.startsWith('//') || href.startsWith('/api/')) return;
  e.preventDefault();
  navigate(href);
});
window.addEventListener('popstate', route);
window.addEventListener('tomo:sessao-expirada', () => {
  toast('Sua sessão terminou. Entre de novo.', 'erro');
  navigate('/entrar?volta=' + encodeURIComponent(location.pathname), { replace: true });
});

(async () => {
  try {
    await loadMe();
  } catch (err) {
    if (err.code === 'limite_diario') { /* o aviso já aparece no topo */ }
  }
  route();
})();
