import { h, clear, field, formData, toast, confirmDialog, emptyState } from '../dom.js';
import { api, can, STATUS_LABEL } from '../api.js';
import { go } from '../nav.js';

export function thumb(url, title) {
  return url
    ? h('img', { class: 'thumb', src: url, alt: '', loading: 'lazy' })
    : h('span', { class: 'thumb thumb-empty', 'aria-hidden': 'true' }, (title || '?').trim()[0]?.toUpperCase() || '?');
}

export function statusBadge(s) {
  const cls = { acervo: 'badge-ok', emprestado: 'badge-warn', extraviado: 'badge-err', baixado: 'badge-muted' }[s] || '';
  return h('span', { class: `badge ${cls}` }, STATUS_LABEL[s] || s);
}

export async function locationSelect(name, value, { allowEmpty = true, emptyLabel = 'Sem local definido' } = {}) {
  const { locais } = await api.get('/locais');
  return h('select', { name },
    allowEmpty ? h('option', { value: '' }, emptyLabel) : null,
    locais.filter((l) => l.active || l.id === value).map((l) =>
      h('option', { value: l.id, selected: l.id === value }, l.label)));
}

export async function list(main, _p, query) {
  let q = query.get('q') || '';
  let page = Number(query.get('pagina')) || 1;
  const results = h('div', { 'aria-live': 'polite' });
  const input = h('input', { type: 'search', id: 'busca-acervo', value: q, placeholder: 'Título, autor, editora ou ISBN', autocomplete: 'off' });
  let timer;
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => { q = input.value; page = 1; load(); }, 350);
  });

  async function load() {
    const params = new URLSearchParams();
    if (q) params.set('q', q);
    if (page > 1) params.set('pagina', page);
    history.replaceState(null, '', '/acervo' + (params.toString() ? '?' + params : ''));
    const r = await api.get('/livros?' + params);
    clear(results,
      r.livros.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, r.livros.map((b) => h('li', null,
        h('a', { class: 'row-link', href: `/livro/${b.id}` },
          thumb(b.capa, b.title),
          h('span', { class: 'row-main' },
            h('span', { class: 'row-title' }, b.title),
            h('span', { class: 'row-sub' }, [b.author, b.year].filter(Boolean).join(' · ') || 'Sem autor informado')),
          h('span', { class: 'badge' }, b.exemplares === 1 ? '1 exemplar' : `${b.exemplares} exemplares`)))))
        : emptyState(q ? 'Nenhum livro encontrado para esta pesquisa.' : 'Nenhum livro cadastrado ainda.'),
      (page > 1 || r.mais) ? h('div', { class: 'pager' },
        page > 1 ? h('button', { class: 'btn btn-secondary', onclick: () => { page--; load(); } }, 'Anterior') : null,
        r.mais ? h('button', { class: 'btn btn-secondary', onclick: () => { page++; load(); } }, 'Próxima') : null) : null);
  }

  clear(main,
    h('div', { class: 'section-head' }, h('h1', { style: { margin: 0 } }, 'Acervo'),
      can('editor') ? h('a', { class: 'btn btn-primary', href: '/livro/novo', id: 'btn-novo-livro' }, 'Cadastrar livro') : null),
    field('Pesquisar no acervo', input),
    results);
  await load();
}

export async function detail(main, params) {
  const { livro: b, exemplares } = await api.get(`/livros/${params.id}`);
  const editor = can('editor');
  const coverInput = h('input', { type: 'file', accept: 'image/*', class: 'visually-hidden', id: 'capa-arquivo' });
  coverInput.addEventListener('change', async () => {
    const file = coverInput.files[0];
    if (!file) return;
    try {
      const blob = await shrinkImage(file);
      await api.upload(`/livros/${b.id}/capa`, blob);
      toast('Capa atualizada.', 'ok');
      go(location.pathname, { replace: true });
    } catch (ex) { toast(ex.message, 'erro'); }
  });

  const facts = [['Autor', b.author], ['Editora', b.publisher], ['Edição', b.edition], ['Ano', b.year], ['ISBN', b.isbn]]
    .filter(([, v]) => v);

  clear(main,
    h('p', null, h('a', { href: '/acervo' }, '← Acervo')),
    h('div', { class: 'card', style: { display: 'flex', gap: '18px', flexWrap: 'wrap' } },
      b.capa ? h('img', { src: b.capa, alt: `Capa de ${b.title}`, style: { width: '120px', borderRadius: '6px', alignSelf: 'flex-start' } }) : null,
      h('div', { style: { flex: '1 1 260px' } },
        h('h1', null, b.title),
        facts.length ? h('dl', { class: 'facts' }, facts.map(([k, v]) => [h('dt', null, k), h('dd', null, v)])) : h('p', { class: 'hint' }, 'Só o título foi preenchido. Os demais dados podem ser completados depois.'),
        b.notes ? h('p', { style: { marginTop: '12px', whiteSpace: 'pre-wrap' } }, b.notes) : null)),
    editor ? h('div', { class: 'actions', id: 'livro-acoes' },
      h('a', { class: 'btn btn-secondary', href: `/livro/${b.id}/editar` }, 'Editar dados'),
      h('label', { class: 'btn btn-secondary', for: 'capa-arquivo', style: { margin: 0 } }, b.capa ? 'Trocar capa' : 'Incluir capa'),
      coverInput,
      b.capa ? h('button', { class: 'btn btn-ghost', onclick: async () => {
        if (!(await confirmDialog('Remover capa', 'A imagem da capa será apagada.', 'Remover', true))) return;
        await api.post(`/livros/${b.id}/capa/remover`);
        go(location.pathname, { replace: true });
      } }, 'Remover capa') : null) : null,
    h('div', { class: 'section-head' }, h('h2', null, 'Exemplares'),
      editor ? h('button', { class: 'btn btn-primary', id: 'btn-novo-exemplar', onclick: () => addCopy(b) }, 'Registrar exemplar') : null),
    exemplares.length ? h('ul', { class: 'list card', style: { padding: '4px 14px' } }, exemplares.map((c) => h('li', null,
      h('a', { class: 'row-link', href: `/exemplar/${c.id}` },
        h('span', { class: 'row-main' },
          h('span', { class: 'row-title' }, `Exemplar ${c.code || '#' + c.id}`),
          h('span', { class: 'row-sub' }, c.location_name || 'Sem local definido',
            ' · ', c.tag_ativa ? 'com etiqueta' : c.tag_pendente ? 'etiqueta aguardando gravação' : 'sem etiqueta')),
        statusBadge(c.status)))))
      : emptyState('Nenhum exemplar registrado. Registre um exemplar para poder vincular uma etiqueta.'),
    editor && !exemplares.length ? h('div', { class: 'actions' }, h('button', { class: 'btn btn-ghost', onclick: async () => {
      if (!(await confirmDialog('Excluir livro', `Excluir "${b.title}" do cadastro? Esta ação não pode ser desfeita.`, 'Excluir', true))) return;
      try { await api.post(`/livros/${b.id}/excluir`); toast('Livro excluído.', 'ok'); go('/acervo'); } catch (ex) { toast(ex.message, 'erro'); }
    } }, 'Excluir livro')) : null,
  );
}

async function addCopy(b) {
  const sel = await locationSelect('location_id', null);
  const d = document.createElement('dialog');
  d.className = 'dialog';
  const close = () => { d.close(); d.remove(); };
  const form = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      try {
        const r = await api.post(`/livros/${b.id}/exemplares`, formData(form));
        close();
        toast('Exemplar registrado.', 'ok');
        go(`/exemplar/${r.id}`);
      } catch (ex) { toast(ex.message, 'erro'); }
    },
  },
  h('h2', null, 'Registrar exemplar'),
  h('p', null, `Nova cópia física de "${b.title}".`),
  field('Código interno (opcional)', h('input', { type: 'text', name: 'code', maxlength: 60 }), 'Se ficar em branco, o exemplar é identificado pelo número.'),
  field('Local', sel),
  field('Observações (opcional)', h('textarea', { name: 'notes', maxlength: 2000 })),
  h('div', { class: 'dialog-actions' },
    h('button', { type: 'button', class: 'btn btn-secondary', onclick: close }, 'Cancelar'),
    h('button', { type: 'submit', class: 'btn btn-primary' }, 'Registrar')));
  d.append(form);
  d.addEventListener('cancel', (e) => { e.preventDefault(); close(); });
  document.body.append(d);
  d.showModal();
}

export async function edit(main, params) {
  const isNew = !params.id;
  const b = isNew ? {} : (await api.get(`/livros/${params.id}`)).livro;
  const err = h('div', { role: 'alert' });
  const input = (name, attrs = {}) => h('input', { type: 'text', name, value: b[name] || '', maxlength: 300, ...attrs });
  const form = h('form', {
    onsubmit: async (e) => {
      e.preventDefault();
      clear(err);
      const d = formData(form);
      try {
        if (isNew) {
          const r = await api.post('/livros', d);
          toast('Livro cadastrado.', 'ok');
          go(r.exemplar_id ? `/exemplar/${r.exemplar_id}` : `/livro/${r.id}`);
        } else {
          await api.post(`/livros/${b.id}`, d);
          toast('Dados salvos.', 'ok');
          go(`/livro/${b.id}`);
        }
      } catch (ex) { clear(err, h('div', { class: 'notice notice-err' }, ex.message)); }
    },
  },
  field('Título (obrigatório)', input('title', { required: true, id: 'campo-titulo' })),
  h('div', { class: 'grid2' },
    field('Autor', input('author')),
    field('Editora', input('publisher')),
    field('Edição', input('edition'), 'Por exemplo: 3ª edição revista.'),
    field('Ano', input('year', { inputmode: 'numeric', maxlength: 10 })),
    field('ISBN', input('isbn', { inputmode: 'numeric', maxlength: 20 }))),
  field('Observações', h('textarea', { name: 'notes', maxlength: 4000 }, b.notes || '')),
  isNew ? h('fieldset', { class: 'card', id: 'primeiro-exemplar', style: { border: '1px solid var(--line)' } },
    h('legend', { style: { fontWeight: 700, padding: '0 6px' } }, 'Primeiro exemplar'),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', name: 'criar_exemplar', checked: true }), 'Registrar já um exemplar deste livro'),
    field('Local', await locationSelect('location_id', null)),
    field('Código interno (opcional)', h('input', { type: 'text', name: 'code', maxlength: 60 }))) : null,
  err,
  h('div', { class: 'actions' },
    h('a', { class: 'btn btn-secondary', href: isNew ? '/acervo' : `/livro/${b.id}` }, 'Cancelar'),
    h('button', { class: 'btn btn-primary', type: 'submit' }, isNew ? 'Cadastrar' : 'Salvar')));
  clear(main, h('h1', null, isNew ? 'Cadastrar livro' : 'Editar livro'),
    isNew ? h('p', { class: 'hint' }, 'Só o título é obrigatório. Os demais dados podem ser preenchidos depois.') : null,
    form);
  form.querySelector('#campo-titulo').focus();
}

// Reduz a foto no navegador antes do envio (largura máxima de 480 px).
export async function shrinkImage(file) {
  const bmp = await createImageBitmap(file).catch(() => null);
  if (!bmp) throw new Error('Não foi possível ler esta imagem. Tente uma foto em JPEG ou PNG.');
  const scale = Math.min(1, 480 / bmp.width);
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(bmp.width * scale);
  canvas.height = Math.round(bmp.height * scale);
  canvas.getContext('2d').drawImage(bmp, 0, 0, canvas.width, canvas.height);
  for (const q of [0.82, 0.7, 0.55, 0.4]) {
    const blob = await new Promise((r) => canvas.toBlob(r, 'image/jpeg', q));
    if (blob && blob.size <= 280 * 1024) return blob;
  }
  throw new Error('A imagem continua grande demais mesmo reduzida.');
}
