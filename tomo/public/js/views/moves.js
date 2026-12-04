import { h, clear, field, formData, toast, confirmDialog, fmtDate, emptyState } from '../dom.js';
import { api, can, BOX_STATUS_LABEL, loadMe } from '../api.js';
import { go } from '../nav.js';
import { nfcSupported, startScan, unlockFeedback, feedback, MULTI_TAG_MSG } from '../nfc.js';
import { copyPicker } from './search.js';
import { qrSvg } from '../qr.js';

function boxBadge(st) {
  const cls = { aberta: 'badge-warn', fechada: '', recebida: 'badge-warn', conferida: 'badge-ok' }[st];
  return h('span', { class: `badge ${cls}` }, BOX_STATUS_LABEL[st]);
}

export async function list(main) {
  const { mudancas } = await api.get('/mudancas');
  const form = can('conferente') ? h('form', {
    class: 'card', id: 'nova-mudanca',
    onsubmit: async (e) => {
      e.preventDefault();
      try { const r = await api.post('/mudancas', formData(e.target)); go(`/mudanca/${r.id}`); } catch (ex) { toast(ex.message, 'erro'); }
    },
  },
  h('h2', null, 'Nova mudança'),
  field('Nome', h('input', { type: 'text', name: 'name', required: true, maxlength: 120, placeholder: 'Por exemplo: Mudança para o apartamento novo' })),
  h('div', { class: 'grid2' },
    field('Origem (opcional)', h('input', { type: 'text', name: 'origin', maxlength: 200 })),
    field('Destino (opcional)', h('input', { type: 'text', name: 'destination', maxlength: 200 }))),
  h('button', { class: 'btn btn-primary', type: 'submit' }, 'Criar mudança')) : null;
  clear(main,
    h('h1', null, 'Mudanças'),
    h('p', { class: 'hint' }, 'Inventário para mudar a biblioteca de lugar: encaixotar livro a livro, imprimir a folha de cada caixa e conferir tudo no destino.'),
    mudancas.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, mudancas.map((m) => h('li', null,
      h('a', { class: 'row-link', href: `/mudanca/${m.id}` }, h('span', { class: 'row-main' },
        h('span', { class: 'row-title' }, m.name),
        h('span', { class: 'row-sub' }, `${m.caixas} caixa(s) · ${m.itens} livro(s) encaixotado(s) · criada em ${fmtDate(m.created_at, false)}`)),
      h('span', { class: `badge ${m.status === 'concluida' ? 'badge-muted' : 'badge-warn'}` }, m.status === 'concluida' ? 'Concluída' : 'Em andamento')))))
      : emptyState('Nenhuma mudança registrada.'),
    form);
}

export async function detail(main, params) {
  const { mudanca: m, caixas } = await api.get(`/mudancas/${params.id}`);
  const open = m.status === 'andamento';
  const conf = can('conferente');
  clear(main,
    h('p', null, h('a', { href: '/mudancas' }, '← Mudanças')),
    h('h1', null, m.name),
    m.origin || m.destination ? h('p', { class: 'hint' }, [m.origin && `De: ${m.origin}`, m.destination && `Para: ${m.destination}`].filter(Boolean).join(' · ')) : null,
    !open ? h('div', { class: 'notice notice-info' }, 'Mudança concluída.') : null,
    h('div', { class: 'actions', id: 'mudanca-acoes' },
      open && conf ? h('button', { class: 'btn btn-primary', id: 'btn-nova-caixa', onclick: async () => {
        try { const r = await api.post(`/mudancas/${m.id}/caixas`); toast(`Caixa ${r.numero} aberta.`, 'ok'); go(`/caixa/${r.id}`); } catch (ex) { toast(ex.message, 'erro'); }
      } }, 'Abrir nova caixa') : null,
      h('a', { class: 'btn btn-secondary', id: 'btn-relatorio', href: `/mudanca/${m.id}/relatorio` }, 'Relatório da mudança')),
    h('h2', null, `Caixas (${caixas.length})`),
    caixas.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, caixas.map((b) => h('li', null,
      h('a', { class: 'row-link', href: `/caixa/${b.id}` },
        h('span', { class: 'row-main' },
          h('span', { class: 'row-title' }, `Caixa ${b.number}`),
          h('span', { class: 'row-sub' }, `${b.itens} livro(s)`, b.status === 'recebida' || b.status === 'conferida' ? ` · ${b.conferidos} conferido(s)` : '',
            b.destination_room ? ` · destino: ${b.destination_room}` : '', b.version ? ` · lista versão ${b.version}` : '')),
        boxBadge(b.status)))))
      : emptyState('Nenhuma caixa aberta ainda.'),
    conf ? h('div', { class: 'actions' }, h('button', { class: 'btn btn-ghost', onclick: async () => {
      const ok = await confirmDialog(open ? 'Concluir mudança' : 'Reabrir mudança',
        open ? 'Depois de concluída, as caixas não aceitam mais alterações. Você pode reabrir a mudança depois, se precisar.' : 'A mudança volta a aceitar alterações.',
        open ? 'Concluir' : 'Reabrir');
      if (!ok) return;
      await api.post(`/mudancas/${m.id}/concluir`, { reabrir: !open });
      go(location.pathname, { replace: true });
    } }, open ? 'Concluir mudança' : 'Reabrir mudança')) : null,
  );
}

export async function report(main, params) {
  const r = await api.get(`/mudancas/${params.id}/relatorio`);
  const group = (id, title, items, sub) => h('div', { class: 'card', id },
    h('h2', null, `${title} (${items.length})`),
    items.length ? h('ul', { class: 'list' }, items.map((c) => h('li', { style: { padding: '10px 0' } },
      h('a', { href: `/exemplar/${c.id}` }, c.title), h('span', { class: 'row-sub' }, sub(c)))))
      : emptyState('Nenhum.'));
  clear(main,
    h('p', null, h('a', { href: `/mudanca/${params.id}` }, `← ${r.mudanca.name}`)),
    h('h1', null, 'Relatório da mudança'),
    group('rel-nao-encaixotados', 'Livros do acervo que não foram encaixotados', r.nao_encaixotados, (c) => `Local registrado: ${c.location_name || 'nenhum'}`),
    group('rel-nao-conferidos', 'Encaixotados e ainda não conferidos no destino', r.nao_conferidos, (c) => `Estava na caixa ${c.caixa}`),
    group('rel-caixa-errada', 'Conferidos numa caixa diferente da registrada', r.caixa_errada,
      (c) => c.caixa_registrada ? `Registrado na caixa ${c.caixa_registrada}, conferido na caixa ${c.caixa_conferida}` : `Não estava encaixotado; conferido na caixa ${c.caixa_conferida}`),
    h('div', { class: 'actions no-print' }, h('button', { class: 'btn btn-secondary', onclick: () => window.print() }, 'Imprimir relatório')),
  );
}

// Leitura do QR code colado na caixa.
export async function byToken(main, params, query) {
  const r = await api.get(`/caixas/token/${encodeURIComponent(params.token)}`);
  const v = Number(query.get('v'));
  go(`/caixa/${r.id}${v && v !== r.versao_atual ? `?folha=${v}` : ''}`, { replace: true });
}

export async function box(main, params, query) {
  const data = await api.get(`/caixas/${params.id}`);
  const b = data.caixa;
  const conf = can('conferente') && b.move_status === 'andamento';
  const printed = Number(query.get('folha'));
  const reload = () => go(`/caixa/${b.id}`, { replace: true });
  let stop = null;

  const items = h('ul', { class: 'list', id: 'caixa-itens' });
  const itemsTitle = h('h2');
  const renderItems = (list, extras = []) => {
    clear(itemsTitle, `Livros na caixa (${list.length})`);
    clear(items, list.length || extras.length ? [
      list.map((i) => h('li', { style: { padding: '10px 0', display: 'flex', gap: '10px', alignItems: 'center', flexWrap: 'wrap' } },
        h('span', { class: 'row-main' }, h('a', { href: `/exemplar/${i.copy_id}` }, i.title), i.author ? h('span', { class: 'row-sub' }, i.author) : null),
        b.status !== 'aberta' ? (i.checked_box_id === b.id ? h('span', { class: 'badge badge-ok' }, 'Conferido')
          : i.checked_box_id ? h('span', { class: 'badge badge-warn' }, 'Conferido em outra caixa') : h('span', { class: 'badge badge-muted' }, 'Não conferido')) : null,
        conf && b.status === 'aberta' ? h('button', { class: 'btn btn-ghost', onclick: async () => {
          await api.post(`/caixas/${b.id}/itens/${i.copy_id}/remover`); reload();
        } }, 'Retirar') : null)),
      extras.map((i) => h('li', { style: { padding: '10px 0' } }, h('a', { href: `/exemplar/${i.copy_id}` }, i.title), ' ',
        h('span', { class: 'badge badge-warn' }, i.caixa_registrada ? `era da caixa ${i.caixa_registrada}` : 'não estava encaixotado'))),
    ] : h('li', null, emptyState('A caixa está vazia.')));
  };
  renderItems(data.itens, data.de_outras_caixas);

  const mode = b.status === 'aberta' ? 'encher' : 'conferir';
  const lastRead = h('p', { class: 'last-read', 'aria-live': 'assertive' }, mode === 'encher' ? 'Passe o celular por cada livro que entra na caixa.' : 'Passe o celular por cada livro ao desembalar.');
  const msg = h('div', { 'aria-live': 'polite' });
  const scanner = h('div', { class: 'scanner' }, h('div', { class: 'pulse', 'aria-hidden': 'true' }), lastRead);
  const seen = new Set();

  function showResult(r) {
    const t = r.livro?.titulo || '';
    const map = {
      ok: [mode === 'encher' ? `Na caixa: ${t}` : `Conferido: ${t}`, 'ok'],
      duplicada: [`Já registrado: ${t}`, 'repeat'],
      em_outra_caixa: [`${t} já está na caixa ${r.caixa_registrada}. Retire-o de lá antes.`, 'warn'],
      outra_caixa: [`${t} estava registrado na caixa ${r.caixa_registrada}. Conferido aqui assim mesmo.`, 'warn'],
      nao_encaixotado: [`${t} não tinha sido encaixotado. Registrado nesta caixa.`, 'warn'],
      desativada: ['Etiqueta desativada.', 'warn'],
      desconhecida: ['Etiqueta não reconhecida pelo Tomo.', 'warn'],
    };
    const [text, kind] = map[r.resultado] || ['Leitura registrada.', 'ok'];
    feedback[kind]();
    clear(lastRead, text);
    if (r.caixa_conferida) {
      feedback.found();
      clear(msg, h('div', { class: 'notice notice-ok' }, `Todos os livros da caixa ${b.number} foram conferidos.`));
    }
  }

  async function refreshItems() {
    const d = await api.get(`/caixas/${b.id}`);
    renderItems(d.itens, d.de_outras_caixas);
  }

  async function onTag({ token, serial }) {
    if (!token) { feedback.warn(); clear(lastRead, 'Etiqueta sem link do Tomo.'); return; }
    if (seen.has(token)) { feedback.repeat(); return; }
    seen.add(token);
    try {
      const r = await api.post('/leitura', { token, serial, contexto: mode === 'encher' ? 'caixa-encher' : 'caixa-conferir', id: b.id });
      if (r.resultado === 'em_outra_caixa') seen.delete(token);
      showResult(r);
      await refreshItems();
    } catch (ex) {
      seen.delete(token);
      feedback.warn();
      clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
    }
  }

  const scanBtn = h('button', { class: 'btn btn-primary btn-huge', id: 'btn-ler-caixa', onclick: async () => {
    unlockFeedback();
    scanBtn.disabled = true;
    try {
      if (mode === 'conferir' && b.status === 'fechada') await api.post(`/caixas/${b.id}/receber`);
      stop = await startScan({ onTag, onError: () => { feedback.warn(); clear(msg, h('div', { class: 'notice notice-warn' }, MULTI_TAG_MSG)); } });
      scanner.classList.add('on');
      scanBtn.hidden = true;
    } catch (ex) { scanBtn.disabled = false; clear(msg, h('div', { class: 'notice notice-err' }, ex.message)); }
  } }, mode === 'encher' ? 'Encher com o celular' : 'Conferir com o celular');

  const manual = conf ? copyPicker({
    label: mode === 'encher' ? 'Incluir pelo título' : 'Conferir pelo título',
    actionLabel: mode === 'encher' ? 'Incluir' : 'Conferir',
    id: 'caixa-manual',
    onPick: async (c, input) => {
      try {
        const r = await api.post(`/caixas/${b.id}/${mode === 'encher' ? 'itens' : 'conferir'}`, { copy_id: c.id });
        showResult({ ...r, livro: { titulo: c.title } });
        input.value = '';
        input.dispatchEvent(new Event('input'));
        await refreshItems();
      } catch (ex) { toast(ex.message, 'erro'); }
    },
  }) : null;

  const inUse = data.em_uso;
  const useBtn = conf && b.status !== 'conferida' ? h('button', { class: 'btn btn-secondary', id: 'btn-usar-caixa', onclick: async () => {
    await api.post('/eu/caixa', inUse ? { box_id: null } : { box_id: b.id, modo: mode });
    await loadMe();
    toast(inUse ? 'A ficha da etiqueta não oferecerá mais esta caixa.' : `Ao abrir a ficha de um livro pela etiqueta, aparecerá o botão para ${mode === 'encher' ? 'adicionar à' : 'conferir na'} caixa ${b.number}.`, 'ok');
    reload();
  } }, inUse ? 'Deixar de usar pela ficha da etiqueta' : 'Usar esta caixa pela ficha da etiqueta (iPhone)') : null;

  clear(main,
    h('p', null, h('a', { href: `/mudanca/${b.move_id}` }, `← ${b.move_name}`)),
    h('h1', null, `Caixa ${b.number} `, boxBadge(b.status)),
    printed && printed !== b.version ? h('div', { class: 'notice notice-warn', id: 'folha-desatualizada' },
      h('strong', null, 'A folha colada nesta caixa está desatualizada. '),
      `Ela traz a versão ${printed} da lista, e a atual é a versão ${b.version}. `,
      h('a', { href: `/caixa/${b.id}/folha` }, 'Imprimir a folha nova')) : null,
    b.version ? h('p', { class: 'hint' }, `Lista na versão ${b.version}${b.dirty && b.status === 'aberta' ? ' (alterada desde a última impressão)' : ''}.`) : null,
    conf && b.status === 'aberta' ? [
      nfcSupported ? [scanner, msg, scanBtn] : h('div', { class: 'notice notice-info' }, 'Sem leitura NFC neste navegador: inclua os livros pelo título abaixo ou pela ficha aberta na etiqueta.'),
      manual,
      h('div', { class: 'actions' },
        h('button', { class: 'btn btn-primary', id: 'btn-fechar-caixa', onclick: async () => {
          if (!(await confirmDialog('Fechar caixa', 'Depois de fechada, a caixa pode ter a folha impressa. Para incluir ou retirar livros, será preciso reabri-la.', 'Fechar caixa'))) return;
          try { const r = await api.post(`/caixas/${b.id}/fechar`); toast(`Caixa fechada. Lista na versão ${r.versao}.`, 'ok'); go(`/caixa/${b.id}/folha`); } catch (ex) { toast(ex.message, 'erro'); }
        } }, 'Fechar caixa'),
        useBtn),
    ] : null,
    b.status !== 'aberta' ? h('div', { class: 'actions', id: 'caixa-acoes' },
      h('a', { class: 'btn btn-secondary', href: `/caixa/${b.id}/folha` }, 'Folha para impressão'),
      conf && b.status === 'fechada' ? h('button', { class: 'btn btn-ghost', onclick: async () => {
        if (!(await confirmDialog('Reabrir caixa', 'Se a lista mudar, a versão aumenta e a folha colada ficará desatualizada.', 'Reabrir'))) return;
        await api.post(`/caixas/${b.id}/reabrir`); reload();
      } }, 'Reabrir caixa') : null) : null,
    conf && b.status !== 'aberta' ? [
      h('h2', null, 'Conferência no destino'),
      nfcSupported ? [scanner, msg, scanBtn] : h('div', { class: 'notice notice-info' }, 'Sem leitura NFC neste navegador: confira os livros pelo título abaixo ou pela ficha aberta na etiqueta.'),
      manual,
      useBtn ? h('div', { class: 'actions' }, useBtn) : null,
    ] : null,
    h('div', { class: 'card' }, itemsTitle, items),
  );
  return () => { if (stop) stop(); };
}

// Folha A4: QR code grande, número da caixa e lista de títulos. Gerada no navegador.
export async function sheet(main, params) {
  const data = await api.get(`/caixas/${params.id}`);
  const b = data.caixa;
  main.className = 'wide';
  if (b.status === 'aberta') {
    clear(main, h('h1', null, `Caixa ${b.number}`),
      h('div', { class: 'notice notice-warn' }, 'A folha só pode ser gerada depois que a caixa for fechada.'),
      h('a', { class: 'btn btn-primary', href: `/caixa/${b.id}` }, 'Voltar à caixa'));
    return;
  }
  const titles = data.itens.map((i) => i.title);
  const tools = h('div', { class: 'no-print sheet-tools' },
    h('p', null, h('a', { href: `/caixa/${b.id}` }, `← Caixa ${b.number}`)),
    h('div', { class: 'notice notice-info' }, 'Use "Imprimir" e escolha a impressora ou "Salvar como PDF". Papel A4, sem margens extras.'),
    h('div', { class: 'actions' }, h('button', { class: 'btn btn-primary', onclick: () => window.print() }, 'Imprimir')));
  clear(main, tools, h('p', { class: 'empty no-print' }, 'Montando a folha…'));
  // Paginação medida: cada título entra na folha enquanto couber na altura da A4.
  // Assim, títulos longos nunca empurram texto para fora da página nem reduzem a letra.
  await document.fonts.ready;
  const measure = h('div', { class: 'sheet-measure', 'aria-hidden': 'true' });
  document.body.append(measure);
  const pages = [];
  const newPage = (first) => {
    const ol = h('ol', { class: 'sheet-list' });
    const foot = h('div', { class: 'sheet-cont' });
    const section = h('section', { class: 'sheet' },
      first ? h('div', { class: 'sheet-head' },
        h('div', null,
          h('div', { class: 'sheet-label' }, 'Caixa'),
          h('div', { class: 'sheet-number' }, String(b.number)),
          h('div', { class: 'sheet-meta' }, b.move_name),
          b.destination_room ? h('div', { class: 'sheet-meta' }, `Destino: ${b.destination_room}`) : null),
        h('div', { class: 'sheet-qr' }, qrSvg(b.link, { ecc: 'Q', label: `QR code da caixa ${b.number}` })))
        : h('div', { class: 'sheet-label sheet-label-cont' }, `Caixa ${b.number} · continuação`),
      ol, foot);
    measure.append(section);
    const page = { section, ol, foot };
    pages.push(page);
    return page;
  };
  let page = newPage(true);
  titles.forEach((t, i) => {
    const li = h('li', null, t);
    page.ol.append(li);
    if (page.section.scrollHeight > page.section.clientHeight + 1 && page.ol.children.length > 1) {
      li.remove();
      page = newPage(false);
      page.ol.setAttribute('start', String(i + 1));
      page.ol.append(li);
    }
  });
  pages.forEach((pg, i) => clear(pg.foot, `${titles.length} livro(s) · versão ${b.version} da lista · folha ${i + 1} de ${pages.length}`));
  measure.remove();
  clear(main, tools, h('div', { class: 'sheet-scroll' }, pages.map((pg) => pg.section)));
}
