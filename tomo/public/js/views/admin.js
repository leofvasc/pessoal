import { h, clear, field, formData, toast, fmtDate, promptDialog, emptyState } from '../dom.js';
import { api, state, ROLE_LABEL } from '../api.js';
import { go } from '../nav.js';

const ROLE_HELP = {
  admin: 'Tudo, inclusive usuários, perfis e configurações.',
  editor: 'Cadastra e edita livros, exemplares, locais e etiquetas; grava e desativa etiquetas.',
  conferente: 'Faz conferências, localiza livros e opera mudanças. Não altera o cadastro.',
  leitor: 'Consulta o acervo e as fichas completas. Não altera nada.',
};

function roleSelect(value) {
  return h('select', { name: 'role' }, ['leitor', 'conferente', 'editor', 'admin'].map((r) =>
    h('option', { value: r, selected: r === value }, `${ROLE_LABEL[r]}: ${ROLE_HELP[r]}`)));
}

export async function users(main) {
  const { usuarios } = await api.get('/usuarios');
  const reload = () => go('/usuarios', { replace: true });
  const createForm = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      try { await api.post('/usuarios', formData(e.target)); toast('Usuário criado. Informe a senha a ele por um canal seguro.', 'ok'); reload(); }
      catch (ex) { toast(ex.message, 'erro'); }
    },
  },
  h('div', { class: 'grid2' },
    field('Nome', h('input', { type: 'text', name: 'name', required: true, maxlength: 120 })),
    field('E-mail', h('input', { type: 'email', name: 'email', required: true, autocomplete: 'off' }))),
  field('Perfil', roleSelect('leitor')),
  field('Senha inicial', h('input', { type: 'text', name: 'password', required: true, minlength: 10, autocomplete: 'new-password' }), 'Pelo menos 10 caracteres. A pessoa pode trocá-la depois em "Minha conta".'),
  h('button', { class: 'btn btn-primary', type: 'submit' }, 'Criar usuário'));

  clear(main,
    h('h1', null, 'Usuários'),
    h('p', { class: 'hint' }, 'Os perfis são cumulativos: cada um pode tudo o que o anterior pode. Deve haver sempre pelo menos um administrador ativo.'),
    h('details', { class: 'card', id: 'novo-usuario' }, h('summary', { style: { fontWeight: 700, cursor: 'pointer', minHeight: '44px' } }, 'Criar usuário'),
      h('div', { style: { marginTop: '12px' } }, createForm)),
    h('ul', { class: 'list card', style: { padding: '4px 14px' }, id: 'lista-usuarios' }, usuarios.map((u) => {
      const holder = h('div');
      const li = h('li', { style: { padding: '12px 0' } },
        h('div', { style: { display: 'flex', gap: '12px', alignItems: 'center', flexWrap: 'wrap' } },
          h('span', { class: 'row-main' },
            h('span', { class: 'row-title' }, u.name, u.id === state.user.id ? ' (você)' : ''),
            h('span', { class: 'row-sub' }, `${u.email} · ${ROLE_LABEL[u.role]}`)),
          h('span', { class: `badge ${u.active ? 'badge-ok' : 'badge-muted'}` }, u.active ? 'Ativo' : 'Inativo'),
          h('button', { class: 'btn btn-ghost', onclick: () => {
            if (holder.childNodes.length) { clear(holder); return; }
            clear(holder, h('form', {
              class: 'card', style: { marginTop: '10px' },
              onsubmit: async (e) => {
                e.preventDefault();
                try { await api.post(`/usuarios/${u.id}`, formData(e.target)); toast('Usuário atualizado.', 'ok'); reload(); }
                catch (ex) { toast(ex.message, 'erro'); }
              },
            },
            field('Nome', h('input', { type: 'text', name: 'name', value: u.name, required: true })),
            field('Perfil', roleSelect(u.role)),
            h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'active', checked: u.active }), 'Usuário ativo'),
            h('div', { class: 'actions' },
              h('button', { class: 'btn btn-primary', type: 'submit' }, 'Salvar'),
              h('button', { class: 'btn btn-secondary', type: 'button', onclick: async () => {
                const pw = await promptDialog(`Redefinir senha de ${u.name}`, 'Nova senha (mínimo de 10 caracteres). As sessões abertas dessa pessoa serão encerradas.');
                if (!pw) return;
                try { await api.post(`/usuarios/${u.id}/senha`, { password: pw }); toast('Senha redefinida.', 'ok'); }
                catch (ex) { toast(ex.message, 'erro'); }
              } }, 'Redefinir senha'))));
          } }, 'Editar')),
        holder);
      return li;
    })),
  );
}

export async function audit(main, _p, query) {
  const page = Number(query.get('pagina')) || 1;
  const r = await api.get(`/auditoria?pagina=${page}`);
  clear(main,
    h('h1', null, 'Auditoria'),
    h('p', { class: 'hint' }, 'Registro das alterações feitas no sistema, da mais recente para a mais antiga.'),
    r.registros.length ? h('div', { class: 'table-wrap card' }, h('table', { class: 'data' },
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Data e hora'), h('th', { scope: 'col' }, 'Usuário'), h('th', { scope: 'col' }, 'Ação'))),
      h('tbody', null, r.registros.map((a) => h('tr', null,
        h('td', null, fmtDate(a.at)), h('td', null, a.user_name || 'Sistema'), h('td', null, a.action))))))
      : emptyState('Nenhum registro.'),
    h('div', { class: 'pager' },
      page > 1 ? h('a', { class: 'btn btn-secondary', href: `/auditoria?pagina=${page - 1}` }, 'Mais recentes') : null,
      r.mais ? h('a', { class: 'btn btn-secondary', href: `/auditoria?pagina=${page + 1}` }, 'Mais antigos') : null),
  );
}
