// Pequenos utilitários de interface, sem dependências.

export function h(tag, attrs, ...children) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v === undefined || v === null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
      else if (k === 'html') el.innerHTML = v;
      else if (v === true) el.setAttribute(k, '');
      else el.setAttribute(k, v);
    }
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const c of children.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
}

export function clear(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

export const $ = (sel, root = document) => root.querySelector(sel);

// Mensagem breve no rodapé da tela.
let toastTimer;
export function toast(msg, kind = 'info') {
  const el = document.getElementById('toast');
  clear(el, msg);
  el.className = `toast toast-${kind} show`;
  el.setAttribute('role', kind === 'erro' ? 'alert' : 'status');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), kind === 'erro' ? 7000 : 3500);
}

// Janela de diálogo acessível. Devolve uma Promise com o valor escolhido.
export function dialog({ title, body, actions }) {
  return new Promise((resolve) => {
    const d = h('dialog', { class: 'dialog', 'aria-labelledby': 'dlg-title' });
    const close = (v) => { d.close(); d.remove(); resolve(v); };
    d.append(
      h('h2', { id: 'dlg-title' }, title),
      h('div', { class: 'dialog-body' }, body),
      h('div', { class: 'dialog-actions' },
        actions.map((a) => h('button', { type: 'button', class: `btn ${a.class || ''}`, onclick: () => close(a.value) }, a.label))),
    );
    d.addEventListener('cancel', (e) => { e.preventDefault(); close(undefined); });
    document.body.append(d);
    d.showModal();
  });
}

export function confirmDialog(title, text, okLabel = 'Confirmar', danger = false) {
  return dialog({
    title,
    body: h('p', null, text),
    actions: [
      { label: 'Cancelar', value: false, class: 'btn-secondary' },
      { label: okLabel, value: true, class: danger ? 'btn-danger' : 'btn-primary' },
    ],
  });
}

// Pergunta um texto curto.
export function promptDialog(title, label, value = '') {
  return new Promise((resolve) => {
    const input = h('input', { type: 'text', value, id: 'dlg-input' });
    const d = h('dialog', { class: 'dialog', 'aria-labelledby': 'dlg-title' });
    const close = (v) => { d.close(); d.remove(); resolve(v); };
    const form = h('form', { onsubmit: (e) => { e.preventDefault(); close(input.value.trim()); } },
      h('h2', { id: 'dlg-title' }, title),
      h('label', { for: 'dlg-input' }, label), input,
      h('div', { class: 'dialog-actions' },
        h('button', { type: 'button', class: 'btn btn-secondary', onclick: () => close(null) }, 'Cancelar'),
        h('button', { type: 'submit', class: 'btn btn-primary' }, 'Confirmar')));
    d.append(form);
    d.addEventListener('cancel', (e) => { e.preventDefault(); close(null); });
    document.body.append(d);
    d.showModal();
    input.focus();
  });
}

export function fmtDate(iso, withTime = true) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleString('pt-BR', withTime
    ? { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { day: '2-digit', month: '2-digit', year: 'numeric' });
}

// Campo de formulário com rótulo.
export function field(label, input, hint) {
  const id = input.id || 'f-' + Math.random().toString(36).slice(2, 8);
  input.id = id;
  return h('div', { class: 'field' },
    h('label', { for: id }, label),
    hint ? h('p', { class: 'hint', id: id + '-hint' }, hint) : null,
    input);
}

export function formData(form) {
  const out = {};
  for (const el of form.elements) {
    if (!el.name) continue;
    if (el.type === 'checkbox') out[el.name] = el.checked;
    else out[el.name] = el.value;
  }
  return out;
}

export function emptyState(text) {
  return h('p', { class: 'empty' }, text);
}
