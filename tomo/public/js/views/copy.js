import { h, clear, field, formData, toast, confirmDialog, promptDialog, dialog, fmtDate, emptyState } from '../dom.js';
import { api, can } from '../api.js';
import { go } from '../nav.js';
import { statusBadge, locationSelect } from './books.js';
import { nfcSupported, isIOS, writeTag, makeReadOnly } from '../nfc.js';
import { qrSvg } from '../qr.js';

const CONTEXT_LABEL = {
  consulta: 'Consulta pela etiqueta', conferencia: 'Conferência', busca: 'Busca',
  'caixa-encher': 'Encaixotado', 'caixa-conferir': 'Conferido no destino',
};
const TAG_LABEL = { ativa: 'Ativa', pendente: 'Aguardando gravação', desativada: 'Desativada' };

export function seenSummary(v, localRegistrado) {
  const items = [];
  items.push(h('li', null, h('strong', null, 'Local registrado: '), localRegistrado || 'nenhum'));
  if (v.ultima_leitura) {
    const l = v.ultima_leitura;
    items.push(h('li', null, h('strong', null, 'Última leitura: '),
      `${fmtDate(l.read_at)}, ${CONTEXT_LABEL[l.context] || l.context}`,
      l.location_name ? ` em ${l.location_name}` : '', l.box_number ? ` (caixa ${l.box_number})` : '',
      l.user_name ? `, por ${l.user_name}` : ''));
  }
  if (v.ultima_conferencia) {
    items.push(h('li', null, h('strong', null, 'Última conferência em que foi lido: '),
      `${fmtDate(v.ultima_conferencia.started_at, false)}${v.ultima_conferencia.location_name ? ', ' + v.ultima_conferencia.location_name : ''}`));
  }
  if (v.caixa) {
    items.push(h('li', null, h('strong', null, 'Caixa de mudança: '),
      h('a', { href: `/caixa/${v.caixa.id}` }, `caixa ${v.caixa.number}`), ` da mudança "${v.caixa.move_name}"`));
  }
  return h('ul', { style: { paddingLeft: '1.2em', margin: 0 } }, items);
}

export async function startSearch(copyId) {
  const r = await api.post('/buscas', { copy_id: copyId });
  go(`/busca/${r.id}`);
}

export async function detail(main, params) {
  const { exemplar: c, etiquetas, leituras, visto, busca_ativa } = await api.get(`/exemplares/${params.id}`);
  const editor = can('editor');
  const active = etiquetas.find((t) => t.status === 'ativa');
  const pending = etiquetas.find((t) => t.status === 'pendente');

  const editForm = editor ? h('form', {
    class: 'card', id: 'exemplar-form',
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        await api.post(`/exemplares/${c.id}`, formData(e.target));
        toast('Exemplar atualizado.', 'ok');
        go(location.pathname, { replace: true });
      } catch (ex) { toast(ex.message, 'erro'); }
    },
  },
  h('h2', null, 'Dados do exemplar'),
  h('div', { class: 'grid2' },
    field('Situação', h('select', { name: 'status' }, ['acervo', 'emprestado', 'extraviado', 'baixado'].map((s) =>
      h('option', { value: s, selected: s === c.status }, { acervo: 'No acervo', emprestado: 'Emprestado', extraviado: 'Extraviado', baixado: 'Baixado' }[s])))),
    field('Local', await locationSelect('location_id', c.location_id))),
  field('Código interno', h('input', { type: 'text', name: 'code', value: c.code || '', maxlength: 60 })),
  field('Observações', h('textarea', { name: 'notes', maxlength: 2000 }, c.notes || '')),
  h('button', { class: 'btn btn-primary', type: 'submit' }, 'Salvar')) : null;

  clear(main,
    h('p', null, h('a', { href: `/livro/${c.book_id}` }, `← ${c.title}`)),
    h('h1', null, c.title),
    h('p', null, `Exemplar ${c.code || '#' + c.id} `, statusBadge(c.status)),
    can('conferente') ? h('div', { class: 'actions', id: 'exemplar-acoes' },
      busca_ativa
        ? h('a', { class: 'btn btn-primary', href: `/busca/${busca_ativa}` }, 'Continuar a busca deste livro')
        : h('button', { class: 'btn btn-primary', id: 'btn-procurar', onclick: () => startSearch(c.id).catch((ex) => toast(ex.message, 'erro')) }, 'Procurar este livro'),
      editor ? h('a', { class: 'btn btn-secondary', id: 'btn-gravar', href: `/exemplar/${c.id}/etiqueta` },
        active ? 'Gravar etiqueta substituta' : pending ? 'Concluir gravação da etiqueta' : 'Gravar etiqueta') : null) : null,
    h('div', { class: 'card', id: 'exemplar-visto' }, h('h2', null, 'Onde foi visto por último'), seenSummary(visto, c.location_name)),
    editForm || h('div', { class: 'card' }, h('dl', { class: 'facts' },
      h('dt', null, 'Local'), h('dd', null, c.location_name || 'Sem local definido'),
      c.notes ? [h('dt', null, 'Observações'), h('dd', null, c.notes)] : null)),
    h('div', { class: 'card', id: 'exemplar-etiquetas' },
      h('h2', null, 'Etiquetas'),
      etiquetas.length ? h('ul', { class: 'list' }, etiquetas.map((t) => h('li', { style: { padding: '10px 0' } },
        h('div', null, h('strong', null, TAG_LABEL[t.status]), t.read_only ? ' · somente leitura' : '',
          t.serial ? ` · chip ${t.serial}` : ''),
        h('div', { class: 'row-sub' }, `Link: /e/${t.token}`,
          t.written_at ? ` · gravada em ${fmtDate(t.written_at, false)}` : '',
          t.deactivated_at ? ` · desativada em ${fmtDate(t.deactivated_at, false)}: ${t.deactivation_reason}` : ''),
        editor && t.status !== 'desativada' ? h('button', { class: 'btn btn-ghost', onclick: () => deactivate(t) }, 'Desativar esta etiqueta') : null)))
        : emptyState('Este exemplar ainda não tem etiqueta.')),
    h('div', { class: 'card' }, h('h2', null, 'Histórico de leituras'),
      leituras.length ? h('ul', { class: 'list' }, leituras.map((l) => h('li', { style: { padding: '8px 0' } },
        `${fmtDate(l.read_at)} · ${CONTEXT_LABEL[l.context] || l.context}`,
        l.location_name ? ` · ${l.location_name}` : '', l.box_number ? ` · caixa ${l.box_number}` : '',
        l.user_name ? ` · ${l.user_name}` : '')))
        : emptyState('Nenhuma leitura registrada.')),
  );
}

async function deactivate(t) {
  const motivo = await promptDialog('Desativar etiqueta',
    'Motivo (por exemplo: perdida, danificada, regravada). O link deixará de abrir a ficha.', 'Perdida');
  if (motivo === null) return;
  try {
    await api.post(`/etiquetas/${t.id}/desativar`, { motivo });
    toast('Etiqueta desativada. Grave uma nova para o exemplar.', 'ok');
    go(location.pathname, { replace: true });
  } catch (ex) { toast(ex.message, 'erro'); }
}

// ---------- Gravação de etiqueta ----------
export async function writeTagView(main, params) {
  const { exemplar: c, etiquetas } = await api.get(`/exemplares/${params.id}`);
  const tag = await api.post(`/exemplares/${c.id}/etiquetas`);
  const hasActive = etiquetas.some((t) => t.status === 'ativa');
  const status = h('div', { 'aria-live': 'assertive' });
  const area = h('div');

  const back = h('p', null, h('a', { href: `/exemplar/${c.id}` }, `← Voltar ao exemplar`));
  const intro = [
    h('h1', null, 'Gravar etiqueta'),
    h('p', null, h('strong', null, c.title), ` · exemplar ${c.code || '#' + c.id}`),
    hasActive ? h('div', { class: 'notice notice-warn' },
      'Este exemplar já tem uma etiqueta ativa. Ao gravar esta nova, a anterior será desativada automaticamente.') : null,
    h('div', { class: 'card' }, h('p', { style: { marginBottom: '4px' } }, h('strong', null, 'Link desta etiqueta:')),
      h('p', { style: { wordBreak: 'break-all', fontSize: '1.1rem', margin: 0 } }, tag.url)),
  ];

  if (nfcSupported) {
    const btn = h('button', { class: 'btn btn-primary btn-huge', id: 'btn-iniciar-gravacao', onclick: start }, 'Gravar na etiqueta');
    clear(area, btn);
    async function start() {
      btn.disabled = true;
      clear(status, h('div', { class: 'notice notice-info' }, 'Encoste o celular na etiqueta e mantenha-o parado até a confirmação.'));
      try {
        const res = await writeTag(tag.url, {
          onFound: () => clear(status, h('div', { class: 'notice notice-info' }, 'Etiqueta encontrada. Gravando… não afaste o celular.')),
          confirmOverwrite: (urls) => confirmDialog('A etiqueta já tem conteúdo',
            `Ela contém: ${urls.join(', ')}. Deseja substituir pelo link deste exemplar?`, 'Substituir', true),
        });
        await api.post(`/etiquetas/${tag.id}/gravada`, { serial: res.serial });
        navigator.vibrate?.(120);
        clear(status, h('div', { class: 'notice notice-ok' }, 'Etiqueta gravada e vinculada ao exemplar.'));
        offerReadOnly();
      } catch (ex) {
        clear(status, h('div', { class: 'notice notice-err' }, ex.message));
        btn.disabled = false;
      }
    }
    function offerReadOnly() {
      clear(area,
        h('div', { class: 'card', id: 'somente-leitura' },
          h('h2', null, 'Proteger a etiqueta (recomendado)'),
          h('p', null, 'Tornar a etiqueta somente leitura impede que outra pessoa a regrave com outro link. A proteção é permanente: depois dela, esta etiqueta nunca mais poderá ser regravada, nem por você.'),
          h('div', { class: 'actions' },
            h('button', { class: 'btn btn-primary', onclick: protect }, 'Tornar somente leitura'),
            h('a', { class: 'btn btn-secondary', href: `/exemplar/${c.id}` }, 'Agora não'))));
    }
    async function protect() {
      const ok = await dialog({
        title: 'Operação permanente',
        body: h('div', null,
          h('p', null, 'A etiqueta ficará bloqueada para sempre. Não será possível regravá-la nem corrigir o link.'),
          h('p', null, 'Se o link estiver errado, a única saída será trocar a etiqueta física.')),
        actions: [
          { label: 'Cancelar', value: false, class: 'btn-secondary' },
          { label: 'Bloquear etiqueta', value: true, class: 'btn-danger' },
        ],
      });
      if (!ok) return;
      clear(status, h('div', { class: 'notice notice-info' }, 'Encoste o celular na etiqueta de novo e mantenha-o parado.'));
      try {
        await makeReadOnly();
        await api.post(`/etiquetas/${tag.id}/somente-leitura`);
        clear(status, h('div', { class: 'notice notice-ok' }, 'Etiqueta protegida contra gravação.'));
        clear(area, h('a', { class: 'btn btn-primary btn-block', href: `/exemplar/${c.id}` }, 'Concluir'));
      } catch (ex) {
        clear(status, h('div', { class: 'notice notice-err' }, ex.message));
      }
    }
  } else {
    // Sem Web NFC: copiar o link ou ler o QR code com o aplicativo de gravação.
    clear(area,
      h('div', { class: 'notice notice-info' }, isIOS
        ? 'O iPhone não grava etiquetas pelo navegador. Use um aplicativo de gravação, como o NFC Tools: escolha "Escrever", "Adicionar registro", "URL" e cole o link abaixo.'
        : 'Este navegador não grava etiquetas. No Android, abra esta tela no Chrome. Em outros aparelhos, use um aplicativo de gravação, como o NFC Tools, com o link abaixo.'),
      h('div', { class: 'actions' },
        h('button', { class: 'btn btn-primary', onclick: async () => {
          try { await navigator.clipboard.writeText(tag.url); toast('Link copiado.', 'ok'); } catch { toast('Não foi possível copiar. Selecione o link e copie manualmente.', 'erro'); }
        } }, 'Copiar link')),
      h('div', { class: 'card', style: { textAlign: 'center' } },
        h('p', null, 'Ou leia este QR code com o celular que vai gravar a etiqueta:'),
        h('div', { style: { maxWidth: '240px', margin: '0 auto' } }, qrSvg(tag.url, { label: 'QR code com o link da etiqueta' }))),
      h('div', { class: 'card' },
        h('p', null, 'Depois de gravar, confirme aqui. Se esquecer, a etiqueta será ativada sozinha na primeira vez em que for lida.'),
        h('button', { class: 'btn btn-secondary btn-block', onclick: async () => {
          await api.post(`/etiquetas/${tag.id}/gravada`, { metodo: 'externo' });
          toast('Etiqueta ativada.', 'ok');
          go(`/exemplar/${c.id}`);
        } }, 'Já gravei a etiqueta')));
  }
  clear(main, back, intro, status, area);
  return () => writeTag.cancel?.();
}
