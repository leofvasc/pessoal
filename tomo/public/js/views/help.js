// Ajuda: rever o tour e perguntas frequentes.
import { h, clear, field, toast } from '../dom.js';
import { can } from '../api.js';
import { go } from '../nav.js';
import { resetTour, TOUR_NAMES } from '../tour.js';

const SCREEN_PATH = {
  inicio: '/', acervo: '/acervo', 'livro-form': '/livro/novo', locais: '/locais', conferencia: '/conferencia',
  localizar: '/localizar', mudancas: '/mudancas', usuarios: '/usuarios', ajuda: '/ajuda', conta: '/conta',
};
const SCREEN_ROLE = { 'livro-form': 'editor', conferencia: 'conferente', localizar: 'conferente', usuarios: 'admin' };

// Cada resposta é uma lista de passos. "role" limita a pergunta a quem pode executar a função.
const FAQ = [
  ['Como cadastrar um livro?', 'editor', [
    'Abra "Acervo" e toque em "Cadastrar livro".',
    'Preencha o título. É o único campo obrigatório; autor, editora, edição, ano e ISBN podem ficar para depois.',
    'Deixe marcada a opção "Registrar já um exemplar deste livro" e escolha o local, se souber.',
    'Toque em "Cadastrar". O Tomo abre a ficha do exemplar, de onde a etiqueta pode ser gravada.',
  ]],
  ['Como registrar um exemplar?', 'editor', [
    'Abra a ficha do livro pelo "Acervo".',
    'Toque em "Registrar exemplar".',
    'Informe, se quiser, um código interno, o local e observações, e toque em "Registrar".',
    'Cada cópia física é um exemplar diferente, com etiqueta própria. Duas cópias da mesma edição têm fichas distintas.',
  ]],
  ['Como gravar uma etiqueta e torná-la somente leitura?', 'editor', [
    'Abra a ficha do exemplar e toque em "Gravar etiqueta".',
    'No Chrome para Android: toque em "Gravar na etiqueta" e encoste o celular na etiqueta, sem mexer, até a confirmação.',
    'Em seguida, o Tomo oferece "Tornar somente leitura". Confirme e encoste o celular de novo. É recomendado, porque impede que outra pessoa regrave a etiqueta com outro link.',
    'Atenção: a proteção é permanente. Depois dela, a etiqueta nunca mais poderá ser regravada.',
    'No iPhone ou em outro navegador: toque em "Copiar link" (ou leia o QR code mostrado) e grave pelo aplicativo NFC Tools, em "Escrever", "Adicionar registro", "URL". Depois toque em "Já gravei a etiqueta". O NFC Tools também oferece o bloqueio, em "Outros", "Bloquear a etiqueta".',
  ]],
  ['O que fazer com uma etiqueta perdida ou danificada?', 'editor', [
    'Abra a ficha do exemplar (pelo "Acervo").',
    'Em "Etiquetas", toque em "Desativar esta etiqueta" e informe o motivo. O link antigo passa a mostrar "Etiqueta desativada".',
    'Toque em "Gravar etiqueta" para gravar uma nova. O histórico das etiquetas anteriores é mantido.',
    'Se gravar uma etiqueta nova sem desativar a antiga, a antiga é desativada automaticamente.',
  ]],
  ['Como consultar um livro pelo celular?', null, [
    'Deixe o NFC ligado (no iPhone XS ou posterior ele já fica ligado).',
    'Encoste o topo do celular (iPhone) ou o meio das costas (Android) na etiqueta do livro.',
    'Toque na notificação que aparecer. A ficha abre no navegador com "Livro identificado".',
    'Sem login, a ficha mostra só os dados básicos. Com login, mostra local, situação e histórico.',
  ]],
  ['Como fazer uma sessão de conferência?', 'conferente', [
    'Use o Chrome no Android. Abra "Conferência".',
    'Escolha o local a conferir (opcional, mas permite saber o que falta) e toque em "Iniciar leitura". Na primeira vez, permita o uso do NFC.',
    'Passe o celular pelos livros, um de cada vez. Cada leitura vibra e emite um som curto; leituras repetidas são ignoradas.',
    'Mantenha a página aberta e a tela desbloqueada durante toda a sessão.',
    'Toque em "Encerrar e ver relatório". O relatório mostra os livros lidos, os esperados que não foram lidos e os lidos que estavam registrados em outro local. Estes podem ter o local atualizado com um toque.',
  ]],
  ['Como localizar um livro no Android?', 'conferente', [
    'Abra "Localizar livro", digite parte do título e toque em "Procurar este livro".',
    'Veja onde o livro foi visto por último e comece por lá.',
    'Toque em "Iniciar busca" e passe o celular pelas lombadas.',
    'Os outros livros aparecem discretamente na tela. Quando o procurado for lido, o celular vibra, toca um som e mostra uma tela verde.',
  ]],
  ['Como localizar um livro no iPhone?', 'conferente', [
    'Abra "Localizar livro", digite parte do título e toque em "Procurar este livro". A busca fica ativa na sua conta.',
    'Feche o navegador e aproxime o iPhone da etiqueta de um livro.',
    'Toque na notificação. A ficha abre em tela cheia: verde com "Encontrado" ou vermelha com "Não é este" e o título procurado.',
    'Feche a aba e repita no próximo livro. A busca termina sozinha quando o livro é encontrado, ou pelo botão "Encerrar busca".',
    'Limitações do iPhone: é preciso tocar na notificação a cada livro, não há vibração nem som, e o Safari pode acumular abas abertas (feche-as de vez em quando).',
  ]],
  ['Como criar uma mudança, encher, fechar e imprimir a folha da caixa?', 'conferente', [
    'Abra "Mudanças", preencha o nome e toque em "Criar mudança".',
    'Toque em "Abrir nova caixa". As caixas são numeradas em sequência.',
    'No Chrome para Android, toque em "Encher com o celular" e passe o celular por cada livro que entra na caixa. Em outros aparelhos, use "Incluir pelo título".',
    'Ao terminar, toque em "Fechar caixa". A folha só é liberada com a caixa fechada.',
    'Na folha, toque em "Imprimir" (ou salve em PDF) e cole a folha na caixa. Ela traz o QR code, o número em tamanho grande e a lista dos títulos.',
    'Se precisar mudar a caixa, use "Reabrir caixa". Se a lista mudar, a versão aumenta, e o Tomo avisa quando alguém ler uma folha antiga.',
  ]],
  ['Como conferir as caixas no destino?', 'conferente', [
    'Leia o QR code da folha com a câmera do celular e entre no Tomo, se pedido.',
    'Se a folha estiver desatualizada, o Tomo avisa e oferece a impressão da nova.',
    'No Chrome para Android, toque em "Conferir com o celular" e passe o celular por cada livro ao desembalar. Em outros aparelhos, use "Conferir pelo título" ou a ficha aberta pela etiqueta.',
    'A caixa passa a "Conferida" quando todos os livros dela forem lidos.',
    'Ao final, abra o "Relatório da mudança": livros não encaixotados, não conferidos e conferidos na caixa errada.',
  ]],
  ['Como usar a caixa pelo iPhone?', 'conferente', [
    'Abra a caixa e toque em "Usar esta caixa pela ficha da etiqueta".',
    'Aproxime o iPhone da etiqueta do livro e toque na notificação.',
    'Na ficha, toque em "Adicionar à caixa" (ao encaixotar) ou "Conferir na caixa" (no destino).',
  ]],
  ['O que significa "mais de uma etiqueta no alcance"?', null, [
    'O celular não escolhe entre várias etiquetas. Quando duas estão perto ao mesmo tempo, ou quando a leitura falha, nenhuma é lida.',
    'Aproxime o celular de um só livro, de preferência pelo ponto em que a etiqueta está colada.',
    'Em lombadas finas, incline o celular ou afaste um pouco o livro vizinho.',
    'Alternar a altura de colagem das etiquetas entre livros vizinhos reduz o problema.',
  ]],
  ['Por que algumas funções só funcionam no Chrome para Android?', null, [
    'A conferência em sequência, a busca contínua, o encaixotamento pela etiqueta e a gravação de etiquetas usam a Web NFC, que permite ao site ler etiquetas sem abrir nova aba.',
    'A Web NFC só existe no Chrome para Android.',
    'No iPhone, nenhum navegador a oferece, nem o Chrome, porque todos usam o motor do Safari por exigência da Apple.',
    'No iPhone, a consulta pela etiqueta funciona normalmente, e as demais funções têm alternativas: busca com um toque por livro e inclusão nas caixas pela ficha ou pelo título.',
  ]],
  ['O que fazer quando o sistema avisar que o limite diário foi atingido?', null, [
    'O Tomo roda no plano gratuito da Cloudflare, que tem limite diário de uso.',
    'Quando ele é atingido, o sistema para de responder até a virada do contador, às 00h UTC, que corresponde às 19h no horário do Acre.',
    'Nenhum dado é perdido. Aguarde até as 19h e tente de novo.',
    'Se o aviso se repetir com frequência, fale com o administrador.',
  ]],
  ['Como criar usuários e definir perfis?', 'admin', [
    'Abra "Usuários" e toque em "Criar usuário".',
    'Informe nome, e-mail, perfil e uma senha inicial de pelo menos 10 caracteres. Repasse a senha à pessoa por um canal seguro.',
    'Perfis: Leitor consulta; Conferente também faz conferências, buscas e mudanças; Editor também cadastra livros e grava etiquetas; Administrador também gerencia usuários.',
    'Para mudar o perfil, desativar alguém ou redefinir a senha, toque em "Editar" ao lado do nome.',
    'O sistema não permite desativar nem rebaixar o último administrador ativo.',
  ]],
  ['Como trocar minha senha?', null, [
    'Abra "Minha conta".',
    'Informe a senha atual e a nova duas vezes, e toque em "Alterar senha".',
    'Se esqueceu a senha, peça ao administrador que a redefina.',
  ]],
];

export async function render(main) {
  const screens = Object.keys(SCREEN_PATH).filter((s) => !SCREEN_ROLE[s] || can(SCREEN_ROLE[s]));
  const sel = h('select', { id: 'tour-tela' }, screens.map((s) => h('option', { value: s }, TOUR_NAMES[s])));
  clear(main,
    h('h1', null, 'Ajuda'),
    h('div', { class: 'card', id: 'rever-tour' },
      h('h2', null, 'Rever o tour'),
      field('Tela', sel),
      h('div', { class: 'actions' },
        h('button', { class: 'btn btn-primary', onclick: async () => {
          try { await resetTour(sel.value); go(SCREEN_PATH[sel.value]); } catch (e) { toast(e.message, 'erro'); }
        } }, 'Rever o tour desta tela'),
        h('button', { class: 'btn btn-secondary', onclick: async () => {
          try { await resetTour(null); toast('O tour será mostrado de novo em cada tela.', 'ok'); go('/'); } catch (e) { toast(e.message, 'erro'); }
        } }, 'Rever o tour completo'))),
    h('h2', null, 'Perguntas frequentes'),
    h('div', { class: 'card' }, FAQ.filter(([, role]) => !role || can(role)).map(([q, , steps]) =>
      h('details', { class: 'faq' }, h('summary', null, q), h('div', null, h('ol', null, steps.map((s) => h('li', null, s))))))),
  );
}
