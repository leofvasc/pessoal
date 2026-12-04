# Decisões de implementação e pendências

Este documento registra as escolhas feitas onde o planejamento deixava margem, as diferenças em relação ao texto original e o que ainda depende do responsável ou de teste em aparelho real.

## Decisões tomadas

**Perfis cumulativos.** O planejamento lista o que cada perfil pode fazer, mas não diz se o Editor também faz conferências. Implementei os perfis em escada (Leitor, Conferente, Editor, Administrador), cada um com tudo o que o anterior pode. Se o responsável preferir um Editor que não confere estantes, a mudança fica concentrada em `functions/lib/routes.js`.

**Leituras do Leitor não são registradas.** Como o Leitor "não altera nada", quando ele abre uma ficha pela etiqueta o sistema não grava a leitura no histórico de onde o livro foi visto. Leituras de Conferente para cima são registradas.

**Hash de senha.** PBKDF2-SHA256 pela Web Crypto, com 30.000 iterações, medido em cerca de 4 ms de CPU, dentro do limite de 10 ms do plano gratuito. É bem menos que as 600.000 iterações recomendadas hoje pela OWASP para esse algoritmo; a compensação é o bloqueio de tentativas (5 erros por e-mail ou 20 por IP em 15 minutos bloqueiam por 15 minutos) e a senha mínima de 10 caracteres. O número de iterações fica gravado em cada senha e pode ser aumentado em `PBKDF2_ITERATIONS` sem invalidar as existentes. O Cloudflare Access não foi adotado: exigiria regra de exceção para as fichas públicas e não verifiquei as condições atuais do plano gratuito.

**Capas no D1.** As capas são reduzidas no navegador e guardadas no D1, com o R2 como opção. Motivo: não confirmei se a ativação do R2 exige cadastro de meio de pagamento, e o D1 comporta milhares de capas reduzidas.

**Etiqueta pendente.** Ao pedir a gravação, o sistema cria a etiqueta como "aguardando gravação". Ela é ativada quando a gravação pelo painel é confirmada, quando o usuário toca em "Já gravei a etiqueta" (aplicativo externo) ou, se ele esquecer, na primeira leitura. A ativação desativa automaticamente a etiqueta anterior do exemplar.

**Versão da folha da caixa.** A versão só aumenta quando a lista muda: reabrir e fechar a caixa sem incluir nem retirar livros mantém a versão. O QR code leva a versão no endereço (`/c/TOKEN?v=2`), e é assim que o sistema sabe que a folha colada está desatualizada.

**Livro lido numa caixa em que não estava.** Na conferência no destino, se o livro estava registrado em outra caixa, ou não estava encaixotado, ele é conferido assim mesmo e aparece no grupo "conferidos numa caixa diferente da registrada" do relatório.

**Limite diário.** Quando o D1 recusa a consulta por limite, a API devolve a mensagem das 19h. A detecção usa o texto do erro do D1, que não pude provocar de verdade; se a mensagem real da Cloudflare for diferente, o usuário verá "Erro interno" em vez do aviso. Quando o limite de 100 mil requisições do Workers é atingido, a Cloudflare responde antes do Tomo (erro 1027); a interface trata qualquer resposta 429 ou 503 sem conteúdo do Tomo como limite diário e mostra o mesmo aviso. As páginas e fontes estáticas continuam carregando, porque arquivos estáticos do Pages não contam nesse limite.

**Interface sem compilação.** JavaScript em módulos servidos diretamente, sem React nem etapa de build, para facilitar a manutenção. A única biblioteca de terceiros é o gerador de QR code (qrcode-generator, licença MIT), copiado para `public/js/vendor-qrcode.mjs`.

**Fontes.** Fraunces no logotipo e nos títulos, com os eixos SOFT, WONK e opsz ajustados; Atkinson Hyperlegible Next na interface, por ter sido desenhada para legibilidade. Ambas sob licença OFL, servidas pelo próprio projeto. Texto corrido em 18 px; nenhum texto abaixo de 16 px na tela; folha impressa com lista em 15 pt e rodapé em 13 pt.

## O que foi testado e o que não foi

Testado neste ambiente: a API inteira com 13 testes de ponta a ponta contra o servidor local (`npm test`), cobrindo as permissões de cada perfil em chamadas diretas, o CSRF, a geração e a substituição de etiquetas, a ficha pública com e sem login, a deduplicação e os três grupos da conferência, a busca ativa pela leitura contínua e pela ficha, as versões das caixas e o relatório da mudança, a proteção do último administrador, a auditoria, o bloqueio de login e as capas. A interface foi percorrida num Chromium automatizado, com um leitor NFC simulado, incluindo a gravação, a conferência, a busca, o enchimento de caixa e a folha A4 (uma caixa com 58 títulos longos gerou 5 folhas corretas).

Não testado, por depender de aparelho: a leitura e a gravação reais pela Web NFC no Chrome para Android, o `makeReadOnly` numa etiqueta real, a vibração e o som num celular, a abertura da ficha pela notificação do iPhone e a leitura do QR code impresso pela câmera. Esses testes correspondem à fase 9 do planejamento e precisam ser feitos com etiquetas reais antes de etiquetar o acervo.

## Pendências do responsável

1. Confirmar o nome do sistema e conferir o endereço pages.dev definitivo antes de gravar a primeira etiqueta.
2. Confirmar os quatro perfis e a escolha por perfis cumulativos.
3. Decidir se a lista de títulos impressa na folha da caixa é aceitável, já que ficará visível para quem manusear as caixas. Se não for, basta remover a lista em `sheet()` de `public/js/views/moves.js`; o QR code continua abrindo a lista mediante login.
4. Testar as etiquetas de menor alcance em livros reais.
5. Fazer os testes em Android e iPhone reais descritos acima.
