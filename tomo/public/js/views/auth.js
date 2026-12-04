import { h, clear, field, formData, toast } from '../dom.js';
import { api, state, loadMe, ROLE_LABEL } from '../api.js';
import { go } from '../nav.js';

export async function login(main, _p, query) {
  const volta = query.get('volta') || '/';
  const safeVolta = volta.startsWith('/') && !volta.startsWith('//') ? volta : '/';
  if (state.user) { go(safeVolta, { replace: true }); return; }
  const err = h('div', { role: 'alert' });
  const btn = h('button', { class: 'btn btn-primary btn-block', type: 'submit' }, 'Entrar');
  const form = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      btn.disabled = true;
      clear(err);
      try {
        const r = await api.post('/entrar', formData(form));
        state.user = r.user;
        state.csrf = r.csrf;
        go(safeVolta, { replace: true });
      } catch (ex) {
        clear(err, h('div', { class: 'notice notice-err' }, ex.message));
        btn.disabled = false;
      }
    },
  },
  field('E-mail', h('input', { type: 'email', name: 'email', autocomplete: 'username', required: true, inputmode: 'email' })),
  field('Senha', h('input', { type: 'password', name: 'password', autocomplete: 'current-password', required: true })),
  err, btn);
  clear(main,
    h('span', { class: 'logo logo-big', 'aria-hidden': 'true' }, 'tomo'),
    h('h1', { class: 'visually-hidden' }, 'Entrar no Tomo'),
    h('div', { class: 'card', style: { maxWidth: '460px', margin: '16px auto' } },
      h('p', null, 'Entre com o e-mail e a senha fornecidos pelo administrador.'), form,
      h('p', { class: 'hint', style: { marginTop: '16px' } }, 'Esqueceu a senha? Peça ao administrador que a redefina.')),
  );
  form.querySelector('input').focus();
}

export async function account(main) {
  const u = state.user;
  const msg = h('div', { role: 'status' });
  const form = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      const d = formData(form);
      clear(msg);
      if (d.nova !== d.repetir) { clear(msg, h('div', { class: 'notice notice-err' }, 'A nova senha e a repetição não conferem.')); return; }
      try {
        await api.post('/eu/senha', { atual: d.atual, nova: d.nova });
        form.reset();
        toast('Senha alterada. As outras sessões foram encerradas.', 'ok');
      } catch (ex) {
        clear(msg, h('div', { class: 'notice notice-err' }, ex.message));
      }
    },
  },
  field('Senha atual', h('input', { type: 'password', name: 'atual', autocomplete: 'current-password', required: true })),
  field('Nova senha', h('input', { type: 'password', name: 'nova', autocomplete: 'new-password', required: true, minlength: 10 }), 'Pelo menos 10 caracteres. Uma frase curta é mais fácil de lembrar e mais segura.'),
  field('Repita a nova senha', h('input', { type: 'password', name: 'repetir', autocomplete: 'new-password', required: true, minlength: 10 })),
  msg,
  h('button', { class: 'btn btn-primary', type: 'submit' }, 'Alterar senha'));
  clear(main,
    h('h1', null, 'Minha conta'),
    h('div', { class: 'card', id: 'conta-dados' }, h('dl', { class: 'facts' },
      h('dt', null, 'Nome'), h('dd', null, u.name),
      h('dt', null, 'E-mail'), h('dd', null, u.email),
      h('dt', null, 'Perfil'), h('dd', null, ROLE_LABEL[u.role]))),
    h('h2', null, 'Alterar senha'),
    h('div', { class: 'card' }, form),
  );
  await loadMe().catch(() => {});
}
