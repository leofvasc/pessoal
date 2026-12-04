# Planejamento do sistema Tomo: identificação de livros por NFC

Este documento reúne as decisões tomadas para o desenvolvimento de um sistema web de gestão e identificação de uma biblioteca física por etiquetas NFC. Ele serve de especificação para o desenvolvimento no Claude Code. Os itens marcados como "a confirmar" ou "verificar" ainda dependem de decisão do responsável ou de checagem técnica antes de ser implementados.

## 1. Objetivo

O sistema permite identificar cada exemplar físico da biblioteca aproximando o celular de uma etiqueta NFC colada no livro. Cada etiqueta guarda um link exclusivo que abre a ficha daquele exemplar. Os dados ficam no servidor, de modo que uma ficha pode ser corrigida sem regravar a etiqueta. Duas cópias da mesma edição têm etiquetas e fichas distintas.

Além da consulta, o sistema oferece: conferência de estantes em sequência, localização de um livro específico, inventário de mudança da biblioteca com caixas identificadas por QR code, gestão de vários usuários com permissões diferentes, tour guiado de primeiro uso e uma seção de perguntas frequentes.

## 2. Nome e identidade visual

O nome provisório é **Tomo** (a confirmar pelo responsável antes de criar o projeto na Cloudflare, porque o nome do projeto define o endereço que será gravado nas etiquetas).

A identidade é apenas tipográfica. O logotipo usa a fonte **Fraunces** (Google Fonts, licença livre), escrito em caixa baixa ("tomo"), com o peso e os eixos variáveis ajustados para dar personalidade ao desenho. A interface usa uma fonte sem serifa neutra e legível para textos, formulários e tabelas. As fontes devem ser servidas pelo próprio projeto, sem depender de CDN externo.

Requisitos de legibilidade: nenhum texto da interface ou dos documentos impressos pode usar corpo pequeno. O texto corrido da interface deve ter no mínimo 16 px em telas de celular. O contraste deve atender ao nível AA das diretrizes WCAG. Botões e áreas de toque devem ter tamanho confortável para uso com uma mão, já que boa parte do uso será com o celular encostado em livros.

## 3. Hospedagem e arquitetura

O sistema roda inteiramente no plano gratuito da Cloudflare. As páginas ficam no Cloudflare Pages, a lógica de servidor no Pages Functions (que é cobrado como Workers) e o banco de dados no Cloudflare D1. Não haverá domínio próprio: o endereço será o gerado pela Cloudflare no formato nome-do-projeto.pages.dev.

Limites do plano gratuito, segundo a documentação da Cloudflare consultada em dezembro de 2026, que precisam ser respeitados no projeto. O Workers permite 100.000 requisições por dia e 10 ms de tempo de CPU por execução. O D1 permite 5 milhões de linhas lidas e 100.000 linhas gravadas por dia, 5 GB de armazenamento total e 10 bancos de dados. Ao atingir o limite diário, o D1 deixa de executar consultas e retorna erro até a virada do contador às 00h UTC (19h no horário do Acre).

Consequências para o projeto:

1. Toda operação pesada deve rodar no navegador, e não no servidor. Isso vale para a geração da folha A4 com QR code e para qualquer processamento de imagem.
2. O hash de senha precisa caber no limite de 10 ms de CPU. O Claude Code deve medir o custo do algoritmo escolhido (por exemplo, PBKDF2 pela Web Crypto) e ajustar o número de iterações, ou avaliar o Cloudflare Access como camada de autenticação (verificar condições do plano gratuito antes de decidir).
3. Quando uma requisição falhar por limite diário excedido, a interface deve exibir uma mensagem clara, informando que o serviço volta a funcionar após as 19h (horário do Acre).
4. O armazenamento de imagens de capa deve usar o Cloudflare R2 ou outra solução gratuita da própria Cloudflare. Verificar os limites gratuitos do R2 antes de implementar. Se não houver opção gratuita adequada, a capa fica opcional e é armazenada em tamanho reduzido.

Cuidados permanentes com o endereço, que devem constar da documentação entregue ao responsável:

1. Conferir o endereço pages.dev definitivo antes de gravar a primeira etiqueta, porque a Cloudflare pode acrescentar caracteres ao nome se ele já estiver em uso.
2. Nunca apagar nem renomear o projeto depois que houver etiquetas gravadas.
3. Em caso de mudança futura de hospedagem, manter o projeto pages.dev ativo apenas para redirecionar os links antigos.

## 4. Usuários e permissões

O sistema terá vários usuários gerindo o mesmo acervo, com permissões diferentes. A proposta inicial, a confirmar pelo responsável, tem quatro perfis.

| Perfil | O que pode fazer |
|---|---|
| Administrador | Tudo, inclusive criar, editar e desativar usuários, definir perfis e alterar configurações gerais. |
| Editor | Cadastrar e editar livros, exemplares, locais e etiquetas; gravar e desativar etiquetas. |
| Conferente | Fazer sessões de conferência, localizar livros e operar inventários de mudança (abrir, encher, fechar e conferir caixas). Não altera o cadastro de livros. |
| Leitor | Consultar o acervo e as fichas completas. Não altera nada. |

Regras complementares. As permissões devem ser verificadas no servidor em toda requisição, e não apenas escondidas na interface. Deve haver pelo menos um administrador ativo; o sistema impede que o último administrador seja desativado ou rebaixado. Ações de alteração ficam registradas num histórico de auditoria com usuário, data, hora e descrição.

Autenticação: login com e-mail e senha, sessões com cookie HttpOnly, Secure e SameSite, proteção contra CSRF nas operações de escrita, limite de tentativas de login e opção de o administrador redefinir a senha de um usuário. Não há cadastro aberto: novos usuários são criados por um administrador.

## 5. Modelo de dados

Proposta de entidades. O Claude Code pode ajustar nomes e detalhes, mantendo a separação entre livro, exemplar e etiqueta.

| Entidade | Conteúdo principal |
|---|---|
| Usuário | Nome, e-mail, hash da senha, perfil, situação (ativo ou inativo), versão do tour concluída por tela. |
| Livro | Dados da edição: título (único campo obrigatório), autor, editora, edição, ano, ISBN, capa, observações. |
| Exemplar | Cópia física de um livro: livro ao qual pertence, código interno, local atual, situação (no acervo, emprestado, extraviado, baixado), observações. |
| Etiqueta | Token público do link, exemplar vinculado, número de série do chip (quando lido), situação (ativa ou desativada), datas de gravação e desativação, motivo da desativação. |
| Local | Estante, prateleira ou cômodo. Opcional, usado na conferência e na indicação de onde o livro foi visto por último. |
| Sessão de conferência | Usuário, local conferido (opcional), início, fim e leituras realizadas. |
| Leitura | Etiqueta lida, exemplar, sessão ou contexto, usuário e momento. Serve para registrar onde e quando cada exemplar foi visto por último. |
| Busca ativa | Usuário, exemplar procurado, início e situação (ativa, encontrada, encerrada). |
| Mudança | Nome, origem, destino, situação (em andamento ou concluída), datas. |
| Caixa | Mudança, número sequencial, token do QR code, situação (aberta, fechada, recebida, conferida), versão da lista, cômodo de destino (opcional). |
| Item da caixa | Caixa, exemplar, quem incluiu e quando, e se foi conferido no destino. |
| Auditoria | Usuário, ação, entidade afetada, data e hora. |

Regras principais. Um exemplar pode ter várias etiquetas ao longo do tempo, mas só uma ativa por vez. Ao desativar uma etiqueta, o histórico é mantido. Um exemplar não pode estar em duas caixas abertas ou fechadas da mesma mudança ao mesmo tempo.

## 6. Links públicos e segurança das etiquetas

O link gravado na etiqueta segue o formato https://nome-do-projeto.pages.dev/e/TOKEN. O token tem 10 caracteres aleatórios (letras e números), é gerado por um gerador criptograficamente seguro e pertence à etiqueta, e não ao exemplar. Isso permite desativar uma etiqueta perdida e vincular outra ao mesmo exemplar. Os tokens nunca podem ser sequenciais, para impedir que alguém percorra o acervo trocando números no endereço.

O caminho deve ser curto, porque o chip NTAG213 tem 144 bytes de memória de usuário. O link completo deve caber com folga.

O QR code das caixas segue o mesmo princípio, com o formato https://nome-do-projeto.pages.dev/c/TOKEN.

Gravação e proteção das etiquetas. Após gravar o link, o painel oferece a opção de tornar a etiqueta somente leitura (função makeReadOnly da Web NFC, disponível no Chrome 100 ou superior para Android). Como a operação é permanente, ela exige uma confirmação explícita com aviso de que a etiqueta não poderá mais ser regravada. A recomendação ao usuário é ativar essa proteção, para impedir que terceiros regravem a etiqueta com outro link.

## 7. Funções

### 7.1 Consulta individual

É o uso mais comum e funciona no Android e no iPhone. A pessoa encosta o celular no livro, o sistema operacional abre o link da etiqueta e o navegador mostra a ficha.

A página do exemplar destaca o título e a confirmação visual "Livro identificado". Mostra também autor, editora, edição, ano, ISBN e capa. Sem login, exibe apenas essa ficha básica. Com login, exibe os dados completos conforme o perfil (local, situação, histórico de leituras) e as ações permitidas.

Situações de erro com mensagem clara: etiqueta desativada (informar que foi substituída ou desativada), token inexistente e exemplar baixado ou extraviado.

Limitação técnica a respeitar: quando a página é aberta diretamente pela etiqueta, o navegador ainda não registrou nenhuma interação do usuário e bloqueia vibração e som automáticos. A confirmação na consulta individual é, portanto, apenas visual.

### 7.2 Sessão de conferência

Disponível apenas no Chrome para Android, porque depende da Web NFC. Em outros navegadores, a tela informa que a função exige Chrome no Android.

Funcionamento. O usuário opcionalmente escolhe o local a conferir e toca em "Iniciar leitura", o que concede a permissão de NFC e conta como interação do usuário. Em seguida, passa o celular pelos livros, um de cada vez. A cada etiqueta lida, o sistema identifica o exemplar sem abrir nova aba, emite uma vibração curta e um som breve, e acrescenta o livro à lista da sessão. Leituras repetidas da mesma etiqueta na mesma sessão são ignoradas (deduplicação por token e por número de série). Ao encerrar, o sistema mostra três grupos: livros lidos, livros esperados naquele local que não foram lidos e livros lidos que estavam registrados em outro local. O usuário pode atualizar o local dos livros do terceiro grupo com um toque.

Condições exigidas pela Web NFC, que a interface deve explicar quando necessário: a página precisa estar visível e a tela desbloqueada durante toda a sessão.

Leitura falha ou com várias etiquetas no alcance: o celular não escolhe uma etiqueta entre várias, e a leitura pode falhar quando duas lombadas finas estão próximas. Nesse caso, a interface mostra a mensagem "Nenhuma etiqueta lida ou mais de uma etiqueta no alcance. Aproxime o celular de um só livro."

### 7.3 Localizar livro

O usuário escolhe um livro no acervo e toca em "Procurar este livro". Antes de começar, a tela mostra onde o livro foi visto por último: o local registrado, a última sessão de conferência em que foi lido ou a caixa de mudança em que está. Isso reduz a área de procura.

No Chrome para Android, a busca usa a Web NFC em leitura contínua. Cada etiqueta lida é comparada com o livro procurado. Se não for ele, o sistema mostra discretamente o título lido e continua. Ao encontrar, dispara vibração, som e uma tela de destaque.

No iPhone (versão reduzida, a mais útil possível dentro das limitações do iOS): a busca fica registrada como ativa na conta do usuário. A cada etiqueta lida, o iPhone mostra a notificação do sistema e, ao tocar nela, a página do exemplar abre e verifica se há uma busca ativa. Se houver, mostra em tela cheia, legível de relance, "Encontrado" com fundo verde ou "Não é este" com o título que ainda está sendo procurado. A busca se encerra sozinha quando o livro é encontrado ou quando o usuário a encerra. Limitações a informar na FAQ: é preciso tocar na notificação a cada livro, não há vibração nem som, e o Safari pode acumular abas abertas. Nenhum navegador do iPhone, inclusive o Chrome, oferece a Web NFC, porque todos usam o motor WebKit por exigência da App Store.

A mesma lógica de busca ativa também funciona no Android quando a etiqueta é lida fora da sessão contínua.

### 7.4 Inventário de mudança

Serve para mudar a biblioteca física de lugar e conferir se todos os livros foram encaixotados e se todos chegaram ao destino.

Fluxo na origem. O usuário cria uma mudança e abre caixas, numeradas em sequência. Para encher uma caixa, ele a seleciona (pela lista ou lendo o QR code, se a folha já existir) e passa o celular por cada livro que entra nela. Cada livro lido é vinculado à caixa. Ao terminar, o usuário fecha a caixa no sistema. Só então o sistema gera a folha A4 para impressão.

Folha A4 da caixa. Gerada no navegador, para impressão direta ou para salvar em PDF. Conteúdo, e somente ele: um QR code grande, o número da caixa em corpo grande, legível de longe, e a lista com os títulos dos livros que estão dentro. A folha traz também uma indicação discreta da versão da lista (por exemplo, "versão 2"). Se a lista não couber sem reduzir a legibilidade, ela continua numa segunda folha, mantendo a primeira com o QR code e o número em destaque. O QR code aponta para a página da caixa, que exige login. Assim, até a câmera do iPhone abre a lista da caixa sem aplicativo.

Reabertura de caixa. Se uma caixa fechada for reaberta para incluir ou retirar livros, a versão da lista aumenta. Ao ser lido um QR code de folha com versão anterior, o sistema avisa que a folha colada está desatualizada e oferece a impressão da nova folha.

Fluxo no destino. O usuário lê o QR code da caixa e, ao desembalar, passa o celular por cada livro. O sistema marca cada item como conferido e a caixa como conferida quando todos os itens forem lidos.

Relatório da mudança, com três grupos: livros do acervo que não foram encaixotados; livros encaixotados que não foram conferidos no destino, com a indicação da caixa em que estavam; e livros conferidos numa caixa diferente da registrada.

Leitura no iPhone. Como a Web NFC não existe no iPhone, a inclusão e a conferência de livros nas caixas pelo iPhone devem oferecer uma alternativa: busca do livro pelo título e seleção manual, ou abertura da ficha pela etiqueta com um botão "Adicionar à caixa aberta" ou "Conferir nesta caixa" quando houver uma caixa ativa para o usuário.

O responsável aceitou as limitações da leitura em sequência. A conferência é feita livro a livro, ao encaixotar e ao desembalar, e não com a caixa fechada.

### 7.5 Cadastro e gestão do acervo

Painel com login, responsivo para celular, tablet e computador. Funções: cadastrar, pesquisar e editar livros; registrar exemplares; cadastrar locais; vincular etiquetas; desativar etiquetas perdidas ou danificadas e vincular outra ao mesmo exemplar.

O título é o único campo obrigatório. Os demais podem ser preenchidos depois. Não haverá busca automática de dados por ISBN.

Gravação de etiquetas. No Chrome para Android, o painel grava o link diretamente na etiqueta pela Web NFC, com a opção de tornar a etiqueta somente leitura (seção 6). Em outros dispositivos, o painel permite copiar o link e mostra um QR code com o link, para gravação por aplicativo externo, como o NFC Tools. Ao gravar pelo painel, o sistema registra o número de série do chip.

### 7.6 Tour de primeiro uso

No primeiro acesso de cada usuário, o sistema apresenta balões explicativos, cada um com um X para fechar, ensinando onde fica cada elemento, para que serve e como usar. O tour deve ser adaptado ao perfil (um leitor não vê balões sobre funções de edição) e dividido por tela, sendo exibido na primeira vez que o usuário abre cada área.

A marcação de tour concluído fica salva na conta do usuário, e não no navegador, para não se repetir ao trocar de aparelho. Se o conteúdo do tour mudar em versões futuras, o sistema pode reapresentar apenas as partes novas.

Na ficha pública aberta pela etiqueta, sem login, não há tour.

### 7.7 Ajuda e perguntas frequentes

Uma área de ajuda reúne o botão "Rever o tour", que reinicia o tour da tela escolhida ou o tour completo, e as perguntas frequentes, com respostas passo a passo sobre as principais funções. Perguntas mínimas a cobrir: como cadastrar um livro; como registrar um exemplar; como gravar uma etiqueta e torná-la somente leitura; o que fazer com uma etiqueta perdida ou danificada; como consultar um livro pelo celular; como fazer uma sessão de conferência; como localizar um livro no Android e no iPhone; como criar uma mudança, encher, fechar e imprimir a folha da caixa; como conferir as caixas no destino; o que significa "mais de uma etiqueta no alcance"; por que algumas funções só funcionam no Chrome para Android; o que fazer quando o sistema avisar que o limite diário foi atingido; como criar usuários e definir perfis.

## 8. Compatibilidade

| Função | Chrome no Android | iPhone (qualquer navegador) | Computador |
|---|---|---|---|
| Consulta individual pela etiqueta | Sim | Sim (iPhone XS ou posterior, pela notificação do sistema) | Não lê NFC |
| Sessão de conferência | Sim | Não | Não |
| Localizar livro | Sim, contínuo, com vibração e som | Versão reduzida, um toque por livro, só visual | Não |
| Inventário de mudança | Sim | Por seleção manual ou pela ficha aberta na etiqueta | Por seleção manual |
| Leitura do QR code da caixa | Sim (câmera) | Sim (câmera do sistema) | Não se aplica |
| Gravação de etiquetas | Sim, pelo painel | Por aplicativo externo | Não |
| Cadastro e gestão | Sim | Sim | Sim |

## 9. Orientações sobre as etiquetas (para a documentação do usuário)

Etiquetas usadas: NTAG213, com 144 bytes de memória de usuário. O responsável vai procurar uma etiqueta de alcance menor, para reduzir a leitura de lombadas vizinhas. O alcance depende do tamanho da antena da etiqueta e do celular e não pode ser configurado por software.

Recomendações: testar poucas unidades em livros reais, inclusive nos de lombada mais fina, antes de etiquetar o acervo; alternar a altura de colagem entre livros vizinhos; em livros raros ou de valor, não colar a etiqueta diretamente no papel do livro, e sim num marcador ou ex-libris solto, ou na sobrecapa; conferir a autenticidade do chip com o aplicativo NXP TagInfo.

## 10. Fora do escopo

Ficam fora desta versão: leitura UHF e leitores externos; busca automática de dados por ISBN; domínio próprio; aplicativo nativo para iPhone ou Android; leitura NFC pelo computador.

## 11. Fases de desenvolvimento

1. Base do projeto: estrutura no Cloudflare Pages com Pages Functions e D1, migrações do banco, identidade tipográfica, layout responsivo e página de erro para limite diário excedido.
2. Usuários e permissões: login, sessões, perfis, verificação de permissões no servidor, gestão de usuários pelo administrador e auditoria.
3. Acervo: cadastro e pesquisa de livros, exemplares e locais, e armazenamento de capas.
4. Etiquetas e consulta individual: geração de tokens, gravação pela Web NFC com opção de somente leitura, alternativa de cópia do link, desativação e substituição de etiquetas, e página pública do exemplar.
5. Sessão de conferência: leitura contínua, deduplicação, alertas, tratamento de erro e relatório.
6. Localizar livro: busca contínua no Android, versão reduzida no iPhone e indicação de onde o livro foi visto por último.
7. Inventário de mudança: mudanças, caixas, inclusão de livros, fechamento, folha A4 com QR code e versão, conferência no destino e relatório.
8. Tour e ajuda: balões por tela e perfil, progresso salvo na conta, área de ajuda, "Rever o tour" e perguntas frequentes.
9. Testes e entrega: testes em Android e iPhone reais, testes de permissões, revisão de legibilidade e documentação de publicação e uso para o responsável.

## 12. Critérios de aceitação

O sistema estará pronto quando: uma etiqueta gravada abrir a ficha correta no Android e no iPhone; uma etiqueta desativada mostrar a mensagem adequada; a sessão de conferência ler livros em sequência sem duplicar registros e gerar o relatório com os três grupos; a localização de livro alertar com vibração e som no Android e exibir o resultado em tela cheia no iPhone; a folha A4 só puder ser gerada com a caixa fechada e mostrar o QR code, o número legível de longe e a lista dos livros; a reabertura de caixa alterar a versão e o sistema avisar sobre folhas desatualizadas; o relatório da mudança apontar livros não encaixotados, não conferidos e conferidos na caixa errada; cada perfil acessar somente o que lhe é permitido, inclusive em chamadas diretas ao servidor; o tour aparecer uma única vez por usuário e por tela e puder ser revisto pela área de ajuda; e todo o sistema funcionar dentro do plano gratuito da Cloudflare.

## 13. Pendências do responsável

Antes ou durante o desenvolvimento, o responsável deve: confirmar o nome do sistema e conferir o endereço pages.dev resultante; confirmar os quatro perfis de permissão propostos; definir se a lista de títulos impressa na folha da caixa é aceitável, considerando que ficará visível para quem manusear as caixas; e testar as etiquetas de menor alcance antes de etiquetar o acervo.
