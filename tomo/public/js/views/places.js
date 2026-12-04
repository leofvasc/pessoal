import { h, clear, field, formData, toast, emptyState } from '../dom.js';
import { api, can } from '../api.js';
import { go } from '../nav.js';

const KIND = { comodo: 'Cômodo', estante: 'Estante', prateleira: 'Prateleira', outro: 'Outro' };

function placeForm(locais, l = {}, onDone) {
  return h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      const d = formData(e.target);
      d.active = l.id ? d.active : true;
      try {
        if (l.id) await api.post(`/locais/${l.id}`, d); else await api.post('/locais', d);
        toast(l.id ? 'Local atualizado.' : 'Local cadastrado.', 'ok');
        onDone();
      } catch (ex) { toast(ex.message, 'erro'); }
    },
  },
  h('div', { class: 'grid2' },
    field('Nome', h('input', { type: 'text', name: 'name', value: l.name || '', required: true, maxlength: 120 }), 'Por exemplo: Estante 3, Sala, Prateleira de cima.'),
    field('Tipo', h('select', { name: 'kind' }, Object.entries(KIND).map(([k, v]) => h('option', { value: k, selected: (l.kind || 'estante') === k }, v)))),
    field('Fica dentro de (opcional)', h('select', { name: 'parent_id' }, h('option', { value: '' }, 'Nenhum'),
      locais.filter((p) => p.id !== l.id && !p.parent_id).map((p) => h('option', { value: p.id, selected: p.id === l.parent_id }, p.name))))),
  field('Observações', h('input', { type: 'text', name: 'notes', value: l.notes || '', maxlength: 1000 })),
  l.id ? h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'active', checked: l.active }), 'Local em uso') : null,
  h('button', { class: 'btn btn-primary', type: 'submit' }, l.id ? 'Salvar' : 'Cadastrar local'));
}

export async function list(main) {
  const { locais } = await api.get('/locais');
  const editor = can('editor');
  const reload = () => go('/locais', { replace: true });
  clear(main,
    h('h1', null, 'Locais'),
    h('p', { class: 'hint' }, 'Cômodos, estantes e prateleiras. Os locais são usados na conferência e para saber onde cada livro deveria estar.'),
    editor ? h('details', { class: 'card', id: 'novo-local' }, h('summary', { style: { fontWeight: 700, cursor: 'pointer', minHeight: '44px' } }, 'Cadastrar novo local'),
      h('div', { style: { marginTop: '12px' } }, placeForm(locais, {}, reload))) : null,
    locais.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, locais.map((l) => {
      const item = h('li', { style: { padding: '12px 0' } },
        h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
          h('span', { class: 'row-main' },
            h('span', { class: 'row-title' }, l.label, l.active ? '' : ' (fora de uso)'),
            h('span', { class: 'row-sub' }, `${KIND[l.kind]} · ${l.exemplares} exemplar(es) no acervo`)),
          can('conferente') ? h('a', { class: 'btn btn-secondary', href: `/conferencia?local=${l.id}` }, 'Conferir') : null,
          editor ? h('button', { class: 'btn btn-ghost', onclick: () => {
            const holder = item.querySelector('.edit-holder');
            if (holder.childNodes.length) clear(holder); else clear(holder, placeForm(locais, l, reload));
          } }, 'Editar') : null),
        h('div', { class: 'edit-holder' }));
      return item;
    })) : emptyState('Nenhum local cadastrado.'),
  );
}
