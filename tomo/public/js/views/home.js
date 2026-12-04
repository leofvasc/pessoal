import { h, clear } from '../dom.js';
import { state, can, api, ROLE_LABEL } from '../api.js';
import { nfcSupported } from '../nfc.js';

export async function render(main) {
  const tiles = [
    ['/acervo', 'Acervo', 'Pesquisar livros e abrir as fichas dos exemplares.', 'leitor', 'tile-acervo'],
    ['/livro/novo', 'Cadastrar livro', 'Registrar um livro novo e o primeiro exemplar.', 'editor', 'tile-novo'],
    ['/conferencia', 'Conferir estante', 'Passar o celular pelos livros de uma estante, em sequência.', 'conferente', 'tile-conferencia'],
    ['/localizar', 'Localizar livro', 'Procurar um livro específico entre as estantes.', 'conferente', 'tile-localizar'],
    ['/mudancas', 'Mudanças', 'Encaixotar, imprimir folhas das caixas e conferir no destino.', 'leitor', 'tile-mudancas'],
    ['/ajuda', 'Ajuda', 'Perguntas frequentes e tour de cada tela.', 'leitor', 'tile-ajuda'],
  ];
  let busca = null;
  if (can('conferente')) {
    try { busca = (await api.get('/buscas/ativa')).id; } catch { /* ignora */ }
  }
  clear(main,
    h('h1', null, `Olá, ${state.user.name.split(' ')[0]}`),
    h('p', { class: 'hint' }, `Perfil: ${ROLE_LABEL[state.user.role]}.`),
    busca ? h('div', { class: 'notice notice-info' }, 'Você tem uma busca de livro em andamento. ',
      h('a', { href: `/busca/${busca}` }, 'Continuar a busca')) : null,
    !nfcSupported && can('conferente') ? h('div', { class: 'notice notice-info', id: 'aviso-nfc' },
      'Este navegador não lê etiquetas NFC por dentro do Tomo. A conferência em sequência, a busca contínua e a gravação de etiquetas exigem o Chrome no Android. A consulta pela etiqueta funciona em qualquer celular com NFC.') : null,
    h('div', { class: 'tiles' }, tiles.filter((t) => can(t[3])).map(([href, title, text, , id]) =>
      h('a', { class: 'tile', href, id }, h('strong', null, title), h('span', null, text)))),
  );
}
