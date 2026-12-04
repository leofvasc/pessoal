// Ficha aberta pela etiqueta (/e/TOKEN). Sem login mostra só a ficha básica.
import { h, clear, toast } from '../dom.js';
import { api, state, STATUS_LABEL } from '../api.js';
import { fullscreen } from './search.js';

export async function tag(main, params) {
  const r = await api.get(`/publico/e/${encodeURIComponent(params.token)}`);
  const loginLink = !state.user ? h('p', { style: { marginTop: '32px', textAlign: 'center' } },
    h('a', { href: `/entrar?volta=${encodeURIComponent(location.pathname)}` }, 'Entrar para ver os dados completos')) : null;
  const brand = h('a', { class: 'logo', href: state.user ? '/' : '#', style: { display: 'block', textAlign: 'center', margin: '8px 0 20px' } }, 'tomo');

  if (r.estado === 'inexistente') {
    clear(main, state.user ? null : brand,
      h('div', { class: 'notice notice-err' }, h('h1', null, 'Etiqueta não reconhecida'),
        h('p', { style: { margin: 0 } }, 'Este link não corresponde a nenhuma etiqueta do acervo. Confira se a etiqueta pertence a esta biblioteca.')),
      loginLink);
    return;
  }
  if (r.estado === 'desativada') {
    clear(main, state.user ? null : brand,
      h('div', { class: 'notice notice-warn' }, h('h1', null, 'Etiqueta desativada'),
        h('p', null, 'Esta etiqueta foi desativada ou substituída por outra e não identifica mais o livro.'),
        r.motivo ? h('p', { style: { margin: 0 } }, `Motivo registrado: ${r.motivo}.`) : null),
      r.livro ? h('p', null, `Ela pertencia a "${r.livro.titulo}". `, h('a', { href: `/exemplar/${r.exemplar_id}` }, 'Abrir o exemplar')) : null,
      loginLink);
    return;
  }

  const b = r.livro;
  const facts = [['Editora', b.editora], ['Edição', b.edicao], ['Ano', b.ano], ['ISBN', b.isbn]].filter(([, v]) => v);
  const ex = r.exemplar;
  const special = r.estado === 'baixado' || r.estado === 'extraviado';

  const boxArea = h('div');
  if (r.caixa) renderBox(boxArea, r.caixa, ex);

  clear(main,
    state.user ? null : brand,
    h('article', { class: 'ficha' },
      special
        ? h('div', { class: 'notice notice-warn', style: { textAlign: 'left' } },
          h('strong', null, `Exemplar registrado como ${r.estado}. `),
          r.estado === 'extraviado' ? 'Se você o encontrou, avise o responsável pela biblioteca.' : 'Ele foi retirado do acervo.')
        : h('div', { class: 'ident', role: 'status' }, h('span', { 'aria-hidden': 'true' }, '✓'), 'Livro identificado'),
      b.capa ? h('img', { class: 'cover', src: b.capa, alt: `Capa de ${b.titulo}` }) : null,
      h('h1', null, b.titulo),
      b.autor ? h('p', { class: 'author' }, b.autor) : null,
      facts.length ? h('dl', { class: 'facts' }, facts.map(([k, v]) => [h('dt', null, k), h('dd', null, v)])) : null),
    ex ? h('div', { class: 'card', style: { marginTop: '24px' } },
      h('dl', { class: 'facts' },
        h('dt', null, 'Exemplar'), h('dd', null, ex.codigo || '#' + ex.id),
        h('dt', null, 'Situação'), h('dd', null, STATUS_LABEL[ex.situacao]),
        h('dt', null, 'Local'), h('dd', null, ex.local || 'Sem local definido')),
      h('div', { class: 'actions' }, h('a', { class: 'btn btn-secondary', href: `/exemplar/${ex.id}` }, 'Abrir ficha completa'))) : null,
    boxArea,
    loginLink,
  );

  // Busca ativa: resultado em tela cheia, legível de relance.
  if (r.busca) {
    if (r.busca.encontrado) {
      fullscreen('found', 'Encontrado', r.busca.procurado);
    } else {
      fullscreen('notit', 'Não é este', `Este é: ${b.titulo}. Ainda procurando: ${r.busca.procurado}`);
    }
  }
}

function renderBox(area, cx, ex) {
  const enche = cx.modo === 'encher';
  const done = enche ? cx.ja_na_caixa : cx.ja_conferido;
  const btn = h('button', { class: 'btn btn-primary btn-huge', onclick: async () => {
    btn.disabled = true;
    try {
      const r = await api.post(`/caixas/${cx.id}/${enche ? 'itens' : 'conferir'}`, { copy_id: ex.id });
      const text = {
        ok: enche ? `Adicionado à caixa ${cx.numero}.` : `Conferido na caixa ${cx.numero}.`,
        duplicada: 'Já estava registrado.',
        em_outra_caixa: `Este livro já está na caixa ${r.caixa_registrada}.`,
        outra_caixa: `Estava registrado na caixa ${r.caixa_registrada}; conferido aqui assim mesmo.`,
        nao_encaixotado: 'Não tinha sido encaixotado; registrado nesta caixa.',
      }[r.resultado] || 'Registrado.';
      clear(area, h('div', { class: `notice ${r.resultado === 'ok' ? 'notice-ok' : 'notice-warn'}` }, text,
        r.caixa_conferida ? ' Todos os livros da caixa foram conferidos.' : ''),
      h('p', null, h('a', { href: `/caixa/${cx.id}` }, `Ver a caixa ${cx.numero}`)));
    } catch (e) { toast(e.message, 'erro'); btn.disabled = false; }
  } }, enche ? `Adicionar à caixa ${cx.numero}` : `Conferir na caixa ${cx.numero}`);
  clear(area, h('div', { class: 'card', id: 'ficha-caixa' },
    h('h2', null, `Caixa em uso: ${cx.numero} (${cx.mudanca})`),
    done ? h('div', { class: 'notice notice-ok' }, enche ? 'Este livro já está nesta caixa.' : 'Este livro já foi conferido nesta caixa.') : btn,
    h('p', { class: 'hint', style: { marginTop: '12px' } }, h('a', { href: `/caixa/${cx.id}` }, 'Abrir a caixa'))));
}
