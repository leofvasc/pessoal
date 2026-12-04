import { h, clear, field, toast, fmtDate, emptyState } from '../dom.js';
import { api, state } from '../api.js';
import { go } from '../nav.js';
import { locationSelect } from './books.js';
import { nfcSupported, startScan, unlockFeedback, feedback, MULTI_TAG_MSG } from '../nfc.js';

export function nfcRequired() {
  return h('div', { class: 'notice notice-warn', id: 'nfc-requerido' },
    h('strong', null, 'Esta função exige o Chrome no Android. '),
    'Ela depende da leitura de etiquetas NFC pelo navegador (Web NFC), que só existe no Chrome para Android. No iPhone, nenhum navegador oferece esse recurso. Consulte a Ajuda para alternativas.');
}

export async function start(main, _p, query) {
  const preset = Number(query.get('local')) || null;
  const sel = await locationSelect('location_id', preset, { emptyLabel: 'Sem local (apenas registrar o que for lido)' });
  sel.id = 'conf-local';
  const { sessoes } = await api.get('/conferencias');
  const btn = h('button', { class: 'btn btn-primary btn-huge', id: 'btn-iniciar', disabled: !nfcSupported }, 'Iniciar leitura');
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    unlockFeedback(); // dentro do toque: libera som e vibração
    try {
      const r = await api.post('/conferencias', { location_id: sel.value || null });
      history.replaceState(null, '', `/conferencia/${r.id}`);
      const data = await api.get(`/conferencias/${r.id}`);
      await live(main, data.sessao, true);
    } catch (ex) {
      toast(ex.message, 'erro');
      btn.disabled = false;
    }
  });
  clear(main,
    h('h1', null, 'Conferência de estante'),
    nfcSupported ? null : nfcRequired(),
    h('p', null, 'Escolha o local a conferir, toque em "Iniciar leitura" e passe o celular pelos livros, um de cada vez. Ao encerrar, o Tomo mostra o que foi lido, o que faltou e o que estava registrado em outro lugar.'),
    field('Local a conferir', sel, 'Opcional. Sem local, a sessão só registra os livros lidos.'),
    btn,
    h('h2', { style: { marginTop: '32px' } }, 'Sessões recentes'),
    sessoes.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, sessoes.map((s) => h('li', null,
      h('a', { class: 'row-link', href: `/conferencia/${s.id}` }, h('span', { class: 'row-main' },
        h('span', { class: 'row-title' }, s.location_name || 'Sem local definido'),
        h('span', { class: 'row-sub' }, `${fmtDate(s.started_at)} · ${s.user_name} · ${s.lidos} lido(s)${s.finished_at ? '' : ' · em andamento'}`))))))
      : emptyState('Nenhuma sessão ainda.'),
  );
}

export async function session(main, params) {
  const data = await api.get(`/conferencias/${params.id}`);
  if (data.sessao.finished_at || data.sessao.user_id !== state.user.id) return report(main, data);
  return live(main, data.sessao, false, data.lidos);
}

// Tela de leitura contínua.
async function live(main, s, autoStart, already = []) {
  const seenTokens = new Set();
  const seenSerials = new Set();
  const seenCopies = new Set(already.map((c) => c.id));
  let count = already.length;
  let stop = null;
  let queue = Promise.resolve();

  const lastRead = h('p', { class: 'last-read', 'aria-live': 'assertive' }, count ? `${count} livro(s) já lido(s) nesta sessão.` : 'Nenhum livro lido ainda.');
  const msg = h('div', { 'aria-live': 'polite' });
  const feed = h('ol', { class: 'feed', reversed: true },
    already.slice().reverse().map((c, i) => h('li', null, h('span', { class: 'n' }, `${already.length - i}.`), c.title)));
  const scanner = h('div', { class: 'scanner', id: 'scanner' }, h('div', { class: 'pulse', 'aria-hidden': 'true' }), lastRead);
  const startBtn = h('button', { class: 'btn btn-primary btn-huge', onclick: begin }, autoStart ? 'Iniciar leitura' : 'Retomar leitura');
  const endBtn = h('button', { class: 'btn btn-secondary btn-huge', id: 'btn-encerrar', onclick: finish }, 'Encerrar e ver relatório');

  function onTag({ token, serial }) {
    if (!token) { feedback.warn(); clear(msg, h('div', { class: 'notice notice-warn' }, 'Esta etiqueta não contém um link do Tomo.')); return; }
    if (seenTokens.has(token) || (serial && seenSerials.has(serial))) { feedback.repeat(); return; }
    seenTokens.add(token);
    if (serial) seenSerials.add(serial);
    queue = queue.then(() => send(token, serial));
  }

  async function send(token, serial) {
    try {
      const r = await api.post('/leitura', { token, serial, contexto: 'conferencia', id: s.id });
      if (r.resultado === 'ok' || r.resultado === 'duplicada') {
        if (r.resultado === 'duplicada' || seenCopies.has(r.exemplar.id)) { feedback.repeat(); return; }
        seenCopies.add(r.exemplar.id);
        count++;
        feedback.ok();
        clear(lastRead, r.livro.titulo);
        clear(msg, r.fora_do_local ? h('div', { class: 'notice notice-warn' }, `Registrado em outro local: ${r.exemplar.local || 'sem local'}.`) : null);
        feed.prepend(h('li', null, h('span', { class: 'n' }, `${count}.`), r.livro.titulo, r.fora_do_local ? h('span', { class: 'badge badge-warn' }, 'outro local') : null));
      } else if (r.resultado === 'desativada') {
        feedback.warn();
        clear(msg, h('div', { class: 'notice notice-warn' }, `Etiqueta desativada (${r.livro.titulo}). Substitua-a pela tela do exemplar.`));
      } else {
        feedback.warn();
        clear(msg, h('div', { class: 'notice notice-warn' }, 'Etiqueta não reconhecida pelo Tomo.'));
      }
    } catch (ex) {
      seenTokens.delete(token);
      if (serial) seenSerials.delete(serial);
      feedback.warn();
      clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
    }
  }

  async function begin() {
    unlockFeedback();
    startBtn.disabled = true;
    try {
      stop = await startScan({
        onTag,
        onError: () => { feedback.warn(); clear(msg, h('div', { class: 'notice notice-warn' }, MULTI_TAG_MSG)); },
      });
      scanner.classList.add('on');
      startBtn.hidden = true;
      clear(msg, h('div', { class: 'notice notice-info' }, 'Leitura ativa. Mantenha esta página aberta e a tela desbloqueada.'));
    } catch (ex) {
      startBtn.disabled = false;
      clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
    }
  }

  async function finish() {
    if (stop) stop();
    endBtn.disabled = true;
    await queue;
    try {
      await api.post(`/conferencias/${s.id}/encerrar`);
      go(`/conferencia/${s.id}`, { replace: true });
    } catch (ex) { toast(ex.message, 'erro'); endBtn.disabled = false; }
  }

  const onVisibility = () => {
    if (document.hidden) return;
    if (stop) clear(msg, h('div', { class: 'notice notice-info' }, 'A leitura fica suspensa enquanto a tela está bloqueada ou o Chrome está em segundo plano. Ela já voltou.'));
  };
  document.addEventListener('visibilitychange', onVisibility);

  clear(main,
    h('h1', null, s.location_name ? `Conferindo: ${s.location_name}` : 'Conferência sem local'),
    nfcSupported ? null : nfcRequired(),
    scanner, msg, startBtn, endBtn,
    h('h2', { style: { marginTop: '24px' } }, 'Lidos nesta sessão'), feed);

  if (autoStart && nfcSupported) await begin();
  return () => { if (stop) stop(); document.removeEventListener('visibilitychange', onVisibility); };
}

function bookItem(c, extra) {
  return h('li', { style: { padding: '10px 0' } },
    h('a', { href: `/exemplar/${c.id}` }, c.title), c.author ? h('span', { class: 'row-sub' }, c.author) : null, extra);
}

function report(main, data) {
  const s = data.sessao;
  const relocateAll = async (ids) => {
    try {
      await api.post(`/conferencias/${s.id}/realocar`, { exemplares: ids });
      toast(`Local atualizado para ${s.location_name}.`, 'ok');
      go(location.pathname, { replace: true });
    } catch (ex) { toast(ex.message, 'erro'); }
  };
  clear(main,
    h('p', null, h('a', { href: '/conferencia' }, '← Conferência')),
    h('h1', null, `Relatório da conferência`),
    h('p', null, `${s.location_name || 'Sem local definido'} · ${fmtDate(s.started_at)} · ${s.user_name}`,
      s.finished_at ? '' : h('span', { class: 'badge badge-warn' }, ' em andamento')),
    h('div', { class: 'card', id: 'grupo-lidos' }, h('h2', null, `Livros lidos (${data.lidos.length})`),
      data.lidos.length ? h('ul', { class: 'list' }, data.lidos.map((c) => bookItem(c))) : emptyState('Nenhum livro lido.')),
    s.location_id ? h('div', { class: 'card', id: 'grupo-faltando' }, h('h2', null, `Esperados neste local e não lidos (${data.faltando.length})`),
      data.faltando.length ? h('ul', { class: 'list' }, data.faltando.map((c) => bookItem(c,
        h('span', { class: 'row-sub' }, c.last_seen_at ? `Visto por último em ${fmtDate(c.last_seen_at, false)}` : 'Nunca lido'))))
        : emptyState('Nenhum livro faltando.')) : null,
    s.location_id ? h('div', { class: 'card', id: 'grupo-outro-local' }, h('h2', null, `Lidos aqui, mas registrados em outro local (${data.outro_local.length})`),
      data.outro_local.length ? [
        h('button', { class: 'btn btn-primary btn-block', onclick: () => relocateAll(data.outro_local.map((c) => c.id)) },
          `Mover todos para ${s.location_name}`),
        h('ul', { class: 'list' }, data.outro_local.map((c) => bookItem(c,
          h('div', { style: { display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' } },
            h('span', { class: 'row-sub' }, `Registrado em: ${c.location_name || 'sem local'}`),
            h('button', { class: 'btn btn-ghost', onclick: () => relocateAll([c.id]) }, 'Atualizar local'))))),
      ] : emptyState('Nenhum.')) : h('p', { class: 'hint' }, 'Sem local definido, a sessão não compara com o que era esperado.'),
    h('div', { class: 'actions' }, h('a', { class: 'btn btn-secondary', href: '/conferencia' }, 'Nova conferência')),
  );
}
