import { h, clear, field, toast, emptyState } from '../dom.js';
import { api } from '../api.js';
import { go } from '../nav.js';
import { nfcSupported, isIOS, startScan, unlockFeedback, feedback, MULTI_TAG_MSG } from '../nfc.js';
import { seenSummary, startSearch } from './copy.js';
import { statusBadge } from './books.js';

// Campo de pesquisa de exemplares pelo título, reutilizado nas caixas de mudança.
export function copyPicker({ label = 'Título ou autor', actionLabel, onPick, id = 'busca-exemplar' }) {
  const out = h('div', { 'aria-live': 'polite' });
  const input = h('input', { type: 'search', id, autocomplete: 'off', placeholder: 'Digite parte do título' });
  let timer;
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (input.value.trim().length < 2) { clear(out); return; }
      try {
        const { exemplares } = await api.get('/exemplares?q=' + encodeURIComponent(input.value));
        clear(out, exemplares.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, exemplares.map((c) => h('li', { style: { padding: '10px 0', display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
          h('span', { class: 'row-main' }, h('span', { class: 'row-title' }, c.title),
            h('span', { class: 'row-sub' }, `Exemplar ${c.code || '#' + c.id} · ${c.location_name || 'sem local'}`)),
          statusBadge(c.status),
          h('button', { class: 'btn btn-secondary', onclick: () => onPick(c, input) }, actionLabel))))
          : emptyState('Nenhum exemplar encontrado.'));
      } catch (ex) { toast(ex.message, 'erro'); }
    }, 300);
  });
  return h('div', null, field(label, input), out);
}

export async function pick(main) {
  const active = (await api.get('/buscas/ativa')).id;
  clear(main,
    h('h1', null, 'Localizar livro'),
    active ? h('div', { class: 'notice notice-info' }, 'Há uma busca em andamento. ', h('a', { href: `/busca/${active}` }, 'Continuar')) : null,
    h('p', null, 'Escolha o livro procurado. Antes de começar, o Tomo mostra onde ele foi visto por último.'),
    copyPicker({ actionLabel: 'Procurar este livro', onPick: (c) => startSearch(c.id).catch((ex) => toast(ex.message, 'erro')) }),
  );
}

export function fullscreen(kind, title, text, onClose) {
  const el = h('div', { class: `fullscreen ${kind}`, role: 'alertdialog', 'aria-live': 'assertive' },
    h('div', { class: 'big' }, title),
    text ? h('div', { class: 'what' }, text) : null,
    h('button', { class: 'btn', onclick: () => { el.remove(); onClose?.(); } }, 'Fechar'));
  document.body.append(el);
  el.querySelector('button').focus();
  return el;
}

export async function run(main, params) {
  const { busca: s, visto } = await api.get(`/buscas/${params.id}`);
  let stop = null;
  const lastRead = h('p', { class: 'last-read', 'aria-live': 'polite' }, 'Nenhuma etiqueta lida ainda.');
  const msg = h('div', { 'aria-live': 'polite' });
  const scanner = h('div', { class: 'scanner', id: 'scanner' }, h('div', { class: 'pulse', 'aria-hidden': 'true' }), lastRead);
  const seen = new Set();
  let reads = 0;

  const close = async () => {
    if (stop) stop();
    await api.post(`/buscas/${s.id}/encerrar`).catch(() => {});
    toast('Busca encerrada.');
    go(`/exemplar/${s.copy_id}`, { replace: true });
  };

  async function onTag({ token }) {
    if (!token) { clear(lastRead, 'Etiqueta sem link do Tomo.'); return; }
    if (seen.has(token)) return;
    seen.add(token);
    try {
      const r = await api.post('/leitura', { token, contexto: 'busca', id: s.id });
      reads++;
      if (r.resultado === 'encontrado') {
        if (stop) stop();
        feedback.found();
        fullscreen('found', 'Encontrado', s.title, () => go(`/exemplar/${s.copy_id}`, { replace: true }));
      } else if (r.resultado === 'outro') {
        clear(lastRead, h('span', { class: 'row-sub' }, `Não é este: ${r.livro.titulo}`));
      } else {
        clear(lastRead, h('span', { class: 'row-sub' }, 'Etiqueta desativada ou não reconhecida.'));
      }
      clear(msg, h('p', { class: 'hint' }, `${reads} livro(s) verificado(s).`));
    } catch (ex) {
      seen.delete(token);
      clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
    }
  }

  const startBtn = h('button', { class: 'btn btn-primary btn-huge', id: 'btn-iniciar-busca', onclick: async () => {
    unlockFeedback();
    startBtn.disabled = true;
    try {
      stop = await startScan({ onTag, onError: () => clear(msg, h('div', { class: 'notice notice-warn' }, MULTI_TAG_MSG)) });
      scanner.classList.add('on');
      startBtn.hidden = true;
      clear(lastRead, 'Passe o celular pelas lombadas.');
    } catch (ex) {
      startBtn.disabled = false;
      clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
    }
  } }, 'Iniciar busca');

  const ended = s.status !== 'ativa';
  clear(main,
    h('p', null, h('a', { href: `/exemplar/${s.copy_id}` }, '← Exemplar')),
    h('h1', null, `Procurando: ${s.title}`),
    s.author ? h('p', { class: 'hint' }, s.author) : null,
    h('div', { class: 'card', id: 'busca-visto' }, h('h2', null, 'Onde foi visto por último'), seenSummary(visto, s.location_name)),
    ended ? h('div', { class: s.status === 'encontrada' ? 'notice notice-ok' : 'notice notice-info' },
      s.status === 'encontrada' ? 'Este livro foi encontrado.' : 'Esta busca foi encerrada.') : null,
    !ended && nfcSupported ? [scanner, msg, startBtn] : null,
    !ended && !nfcSupported ? h('div', { class: 'card', id: 'busca-iphone' },
      h('h2', null, isIOS ? 'Como procurar pelo iPhone' : 'Como procurar neste aparelho'),
      h('ol', null,
        h('li', null, 'Aproxime o topo do celular da etiqueta de um livro.'),
        h('li', null, 'Toque na notificação que aparecer.'),
        h('li', null, 'A ficha abre em tela cheia: fundo verde com "Encontrado" ou fundo vermelho com "Não é este".'),
        h('li', null, 'Feche a aba e repita no próximo livro. A busca termina sozinha quando o livro for encontrado.')),
      h('p', { class: 'hint' }, 'No iPhone não há vibração nem som, e cada livro exige um toque na notificação.')) : null,
    !ended ? h('div', { class: 'actions' }, h('button', { class: 'btn btn-secondary', onclick: close }, 'Encerrar busca')) : null,
  );
  return () => { if (stop) stop(); };
}
