// Tour de primeiro uso: balões por tela, adaptados ao perfil, com progresso salvo na conta.
// Para acrescentar balões numa versão futura, inclua passos com "since" maior: só eles
// serão mostrados a quem já concluiu a versão anterior daquela tela.
import { h } from './dom.js';
import { api, state, can } from './api.js';

export const TOURS = {
  inicio: [
    { title: 'Bem-vindo ao Tomo', text: 'O Tomo identifica cada livro da biblioteca pela etiqueta NFC colada nele. Estes balões mostram onde fica cada coisa. Feche-os pelo X quando quiser; eles podem ser revistos na Ajuda.', since: 1 },
    { sel: '#menu-btn', title: 'Menu', text: 'Todas as áreas ficam aqui: acervo, conferência, localizar livro, mudanças, locais e ajuda.', since: 1, mobile: true },
    { sel: '#nav', title: 'Menu', text: 'Todas as áreas ficam nesta barra: acervo, conferência, localizar livro, mudanças, locais e ajuda.', since: 1, desktop: true },
    { sel: '#tile-acervo', title: 'Acervo', text: 'Pesquise livros por título, autor, editora ou ISBN e abra a ficha de cada exemplar.', since: 1 },
    { sel: '#tile-novo', title: 'Cadastrar livro', text: 'Só o título é obrigatório. O primeiro exemplar pode ser registrado no mesmo formulário.', role: 'editor', since: 1 },
    { sel: '#tile-conferencia', title: 'Conferir estante', text: 'Passe o celular pelos livros de uma estante e veja o que está lá, o que falta e o que está fora do lugar. Exige o Chrome no Android.', role: 'conferente', since: 1 },
    { sel: '#tile-localizar', title: 'Localizar livro', text: 'Escolha um livro e passe o celular pelas lombadas até ele avisar que encontrou.', role: 'conferente', since: 1 },
    { title: 'Consulta pela etiqueta', text: 'Para consultar um livro, basta encostar o celular na etiqueta: a ficha abre sozinha no navegador, no Android ou no iPhone.', since: 1 },
  ],
  acervo: [
    { sel: '#busca-acervo', title: 'Pesquisar', text: 'Digite parte do título, do autor, da editora ou o ISBN. Acentos e maiúsculas não importam.', since: 1 },
    { sel: '#btn-novo-livro', title: 'Cadastrar livro', text: 'Abre o formulário de cadastro. Só o título é obrigatório.', role: 'editor', since: 1 },
  ],
  'livro-form': [
    { sel: '#campo-titulo', title: 'Título', text: 'É o único campo obrigatório. Os demais podem ser completados depois.', since: 1 },
    { sel: '#primeiro-exemplar', title: 'Primeiro exemplar', text: 'Livro é a edição; exemplar é a cópia física. Cada cópia recebe uma etiqueta própria. Marque esta opção para registrar já a primeira cópia.', since: 1 },
  ],
  livro: [
    { sel: '#livro-acoes', title: 'Dados e capa', text: 'Edite os dados da edição ou inclua uma foto da capa. A foto é reduzida no próprio celular antes do envio.', role: 'editor', since: 1 },
    { sel: '#btn-novo-exemplar', title: 'Registrar exemplar', text: 'Cada cópia física é um exemplar, com etiqueta e local próprios. Duas cópias da mesma edição têm fichas distintas.', role: 'editor', since: 1 },
  ],
  exemplar: [
    { sel: '#btn-gravar', title: 'Gravar etiqueta', text: 'Grava o link deste exemplar numa etiqueta NFC. No Chrome para Android a gravação é feita aqui mesmo; em outros aparelhos, copie o link para um aplicativo de gravação.', role: 'editor', since: 1 },
    { sel: '#btn-procurar', title: 'Procurar este livro', text: 'Inicia a busca: passe o celular pelas lombadas até o Tomo avisar que encontrou.', role: 'conferente', since: 1 },
    { sel: '#exemplar-visto', title: 'Onde foi visto', text: 'Mostra o local registrado, a última leitura e a caixa de mudança em que o livro está, se houver.', since: 1 },
    { sel: '#exemplar-etiquetas', title: 'Etiquetas', text: 'Histórico das etiquetas do exemplar. Se uma etiqueta se perder ou estragar, desative-a aqui e grave outra.', since: 1 },
  ],
  gravar: [
    { sel: '#btn-iniciar-gravacao', title: 'Gravar', text: 'Toque e encoste o celular na etiqueta. Mantenha-o parado até a confirmação.', since: 1 },
    { title: 'Proteção', text: 'Depois de gravar, o Tomo oferece tornar a etiqueta somente leitura. É recomendado, mas é permanente: a etiqueta não poderá mais ser regravada.', since: 1 },
  ],
  locais: [
    { sel: '#novo-local', title: 'Locais', text: 'Cadastre cômodos, estantes e prateleiras. Uma prateleira pode ficar dentro de uma estante.', role: 'editor', since: 1 },
    { title: 'Conferir um local', text: 'O botão "Conferir" ao lado de cada local inicia uma conferência já com aquele local escolhido.', role: 'conferente', since: 1 },
  ],
  conferencia: [
    { sel: '#conf-local', title: 'Local', text: 'Escolha a estante ou o cômodo a conferir. Assim o Tomo aponta o que faltou e o que estava fora do lugar.', since: 1 },
    { sel: '#btn-iniciar', title: 'Iniciar leitura', text: 'Depois de tocar, passe o celular pelos livros, um de cada vez. Cada leitura vibra e toca um som curto.', since: 1 },
    { sel: '#nfc-requerido', title: 'Somente no Chrome para Android', text: 'A leitura em sequência depende da Web NFC, que só existe no Chrome para Android.', since: 1 },
  ],
  'conferencia-sessao': [
    { sel: '#scanner', title: 'Leitura ativa', text: 'Mantenha a página aberta e a tela desbloqueada. Leituras repetidas do mesmo livro são ignoradas.', since: 1 },
    { sel: '#btn-encerrar', title: 'Encerrar', text: 'Mostra o relatório: livros lidos, esperados e não lidos, e lidos que estavam registrados em outro local.', since: 1 },
  ],
  localizar: [
    { sel: '#busca-exemplar', title: 'Escolha o livro', text: 'Digite parte do título e toque em "Procurar este livro".', since: 1 },
  ],
  busca: [
    { sel: '#busca-visto', title: 'Onde procurar', text: 'Comece pelo local registrado, pela última conferência ou pela caixa de mudança indicada aqui.', since: 1 },
    { sel: '#btn-iniciar-busca', title: 'Iniciar busca', text: 'Passe o celular pelas lombadas. Os outros livros aparecem discretamente; o procurado dispara vibração, som e uma tela verde.', since: 1 },
    { sel: '#busca-iphone', title: 'No iPhone', text: 'Toque na notificação de cada etiqueta. A ficha mostra em tela cheia se é ou não o livro procurado.', since: 1 },
  ],
  mudancas: [
    { title: 'Inventário de mudança', text: 'Crie uma mudança, abra caixas numeradas, passe o celular por cada livro que entra, feche a caixa e imprima a folha com QR code. No destino, leia o QR e confira livro a livro.', since: 1 },
    { sel: '#nova-mudanca', title: 'Nova mudança', text: 'Dê um nome, como "Mudança para o apartamento novo".', role: 'conferente', since: 1 },
  ],
  mudanca: [
    { sel: '#btn-nova-caixa', title: 'Abrir caixa', text: 'Cada caixa recebe o próximo número da sequência.', role: 'conferente', since: 1 },
    { sel: '#btn-relatorio', title: 'Relatório', text: 'Mostra livros não encaixotados, não conferidos no destino e conferidos na caixa errada.', since: 1 },
  ],
  caixa: [
    { sel: '#btn-ler-caixa', title: 'Leitura pela etiqueta', text: 'No Chrome para Android, passe o celular por cada livro. Cada um é vinculado à caixa (ou conferido, no destino).', role: 'conferente', since: 1 },
    { sel: '#caixa-manual', title: 'Pelo título', text: 'Sem NFC no navegador, como no iPhone ou no computador, inclua ou confira os livros pesquisando o título.', role: 'conferente', since: 1 },
    { sel: '#btn-usar-caixa', title: 'Pela ficha da etiqueta', text: 'No iPhone, marque a caixa como em uso: ao abrir a ficha de um livro pela etiqueta, aparecerá o botão para adicioná-lo ou conferi-lo nesta caixa.', role: 'conferente', since: 1 },
    { sel: '#btn-fechar-caixa', title: 'Fechar caixa', text: 'A folha para impressão só é liberada depois de fechar. Se a caixa for reaberta e a lista mudar, a versão aumenta.', role: 'conferente', since: 1 },
  ],
  folha: [
    { title: 'Folha da caixa', text: 'Imprima e cole na caixa. O QR code abre a lista da caixa, inclusive pela câmera do iPhone, mediante login. A versão da lista aparece no rodapé.', since: 1 },
  ],
  usuarios: [
    { sel: '#novo-usuario', title: 'Criar usuário', text: 'Não há cadastro aberto: cada pessoa é criada aqui, com perfil e senha inicial.', since: 1 },
    { sel: '#lista-usuarios', title: 'Editar', text: 'Altere o perfil, desative o acesso ou redefina a senha. O último administrador ativo não pode ser rebaixado nem desativado.', since: 1 },
  ],
  ajuda: [
    { sel: '#rever-tour', title: 'Rever o tour', text: 'Escolha uma tela para rever os balões dela, ou reveja o tour completo.', since: 1 },
  ],
  conta: [
    { sel: '#conta-dados', title: 'Sua conta', text: 'Seus dados e seu perfil. Para trocar a senha, use o formulário abaixo.', since: 1 },
  ],
};

export const TOUR_NAMES = {
  inicio: 'Início', acervo: 'Acervo', 'livro-form': 'Cadastro de livro', livro: 'Ficha do livro', exemplar: 'Ficha do exemplar',
  gravar: 'Gravação de etiqueta', locais: 'Locais', conferencia: 'Conferência', 'conferencia-sessao': 'Leitura da conferência',
  localizar: 'Localizar livro', busca: 'Busca em andamento', mudancas: 'Mudanças', mudanca: 'Mudança', caixa: 'Caixa',
  folha: 'Folha da caixa', usuarios: 'Usuários', ajuda: 'Ajuda', conta: 'Minha conta',
};

function versionOf(screen) {
  return Math.max(0, ...(TOURS[screen] || []).map((s) => s.since || 1));
}

function visible(el) {
  if (!el) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
}

let current = null;

// Interrompe o tour ao trocar de tela, sem marcá-lo como concluído.
export function endTour() {
  if (current) current.end(false);
}

export function runTour(screen) {
  if (!state.user || current) return;
  const all = TOURS[screen];
  if (!all) return;
  const version = versionOf(screen);
  const done = (state.user.tours || {})[screen] || 0;
  if (done >= version) return;
  const wide = matchMedia('(min-width: 1200px)').matches;
  const steps = all.filter((s) => (s.since || 1) > done && (!s.role || can(s.role))
    && !(s.mobile && wide) && !(s.desktop && !wide)
    && (!s.sel || visible(document.querySelector(s.sel))));
  if (!steps.length) { save(screen, version); return; }
  // Pequena espera para a tela terminar de desenhar.
  setTimeout(() => show(screen, steps, version), 250);
}

function save(screen, version) {
  state.user.tours = { ...(state.user.tours || {}), [screen]: version };
  api.post('/eu/tour', { tela: screen, versao: version }).catch(() => {});
}

function show(screen, steps, version) {
  let i = 0;
  const backdrop = h('div', { class: 'tour-backdrop' });
  const hl = h('div', { class: 'tour-hl', 'aria-hidden': 'true' });
  const pop = h('div', { class: 'tour-pop', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tour-title' });
  current = { end };
  document.body.append(backdrop, hl, pop);

  function end(persist = true) {
    backdrop.remove(); hl.remove(); pop.remove();
    window.removeEventListener('resize', place);
    document.removeEventListener('keydown', onKey);
    current = null;
    if (persist) save(screen, version);
  }
  function onKey(e) { if (e.key === 'Escape') end(); }

  function place() {
    const step = steps[i];
    const el = step.sel ? document.querySelector(step.sel) : null;
    const narrow = window.innerWidth < 640;
    if (el) {
      const r = el.getBoundingClientRect();
      Object.assign(hl.style, { display: 'block', top: `${r.top - 6}px`, left: `${r.left - 6}px`, width: `${r.width + 12}px`, height: `${r.height + 12}px` });
      backdrop.style.background = 'transparent';
      const ph = pop.offsetHeight;
      let top = r.bottom + 14;
      if (top + ph > window.innerHeight - 8) top = Math.max(8, r.top - ph - 14);
      if (narrow) {
        Object.assign(pop.style, { left: '12px', right: '12px', top: `${top}px`, bottom: '', transform: '' });
      } else {
        const left = Math.min(Math.max(12, r.left), window.innerWidth - pop.offsetWidth - 12);
        Object.assign(pop.style, { left: `${left}px`, top: `${top}px`, right: '', bottom: '', transform: '' });
      }
    } else {
      hl.style.display = 'none';
      backdrop.style.background = '';
      Object.assign(pop.style, { left: '50%', top: '50%', right: '', bottom: '', transform: 'translate(-50%, -50%)' });
    }
  }

  function render() {
    const step = steps[i];
    const el = step.sel ? document.querySelector(step.sel) : null;
    if (el) el.scrollIntoView({ block: 'center', behavior: 'instant' });
    pop.replaceChildren(
      h('button', { class: 'tour-x', type: 'button', 'aria-label': 'Fechar o tour', onclick: () => end() }, '×'),
      h('h2', { id: 'tour-title' }, step.title),
      h('p', null, step.text),
      h('div', { class: 'tour-foot' },
        h('span', { class: 'tour-count' }, `${i + 1} de ${steps.length}`),
        h('span', { style: { display: 'flex', gap: '8px' } },
          i > 0 ? h('button', { class: 'btn btn-secondary', type: 'button', onclick: () => { i--; render(); } }, 'Voltar') : null,
          h('button', { class: 'btn btn-primary', type: 'button', onclick: () => { if (i < steps.length - 1) { i++; render(); } else end(); } },
            i < steps.length - 1 ? 'Próximo' : 'Entendi'))));
    requestAnimationFrame(place);
    pop.querySelector('.btn-primary').focus();
  }

  window.addEventListener('resize', place);
  document.addEventListener('keydown', onKey);
  render();
}

// Reinicia o tour de uma tela (ou de todas) para ser exibido de novo.
export async function resetTour(screen) {
  const r = await api.post('/eu/tour', screen ? { reiniciar: true, tela: screen } : { reiniciar: true });
  state.user.tours = r.tours;
}
