# Caderno de requisitos do OCR Local: situação de cada item

Situação em 02/12/2026, versão 1.0.1. "Testado" significa coberto por `testes/teste_ocr.py` ou
`testes/teste_api.py` com PDFs fictícios gerados por `testes/gerar_casos.py`. Nenhum teste foi feito com autos
reais nem no Windows: o pacote Windows foi montado e conferido estaticamente, mas não executado (o Wine não
funciona no ambiente em que foi construído). A primeira rodada no Windows, com autos reais, é a validação que
falta.

| Item | Situação | Onde |
|---|---|---|
| 1. Folha imagem com só carimbo do e-SAJ e número da folha | atendido, testado | `classificacao.py` |
| 2. Folhas mistas (texto digitado e capturas de tela) | atendido, testado; ordem de leitura com limitação | `classificacao.py`, `reconhecimento.py` |
| 3. Não refazer OCR em texto bom; detectar texto embaralhado | atendido, testado | `classificacao.py`, `montagem.py` |
| 4. Imagem intacta e texto invisível palavra por palavra | atendido, testado (caixas 100% coincidentes) | `montagem.py` |
| 5. JSON com palavras, caixas, confiança e orientação | atendido, testado | `trabalhos.py` |
| 6. SHA-256 do original no PDF e no JSON | atendido, testado (inclusive no cofre da 1.3.1) | `montagem.py`, patch |
| 7. Carimbo vertical não gravado duas vezes | atendido, testado | `reconhecimento.py` |
| 8. Orientação automática, inclusive com carimbo horizontal | atendido, testado | `reconhecimento.py`, `montagem.py` |
| 9. Precisão em números; validação de CPF, CNPJ e processo | atendido em parte, testado | `numeros.py` |
| 10. Tabelas, telas e formulários na ordem certa | atendido em parte; testado só com formulário simples | `reconhecimento.py` |
| 11. Texto vertical de margem e carimbos | texto próprio: testado; carimbo dentro da imagem: implementado, sem teste | `reconhecimento.py` |
| 12. Acentos, hífens e espaços Unicode | atendido com limitação de fonte | `reconhecimento.py`, `montagem.py` |
| 13. Manuscritos e assinaturas sem inventar palavras | implementado; sem teste com manuscrito real | `reconhecimento.py` |
| 14. Nota por folha e lista de folhas duvidosas | atendido, testado; repassado pela 1.3.1 | `relatorio.py`, patch |
| 15. 100% offline | atendido | todo o programa |
| 16. Vários núcleos, progresso, cancelamento, retomada, cache | atendido, testado | `trabalhos.py` |
| 17. Sem conteúdo em log ou temporário fora da pasta escolhida | atendido, testado | `trabalhos.py`, `servidor.py` |
| 18. Funcionar com 8 GB | atendido por cálculo; pico medido de 540 MB por processo | `trabalhos.py` |
| 19. Versão do formato e validação no Pseudonimizador | atendido, testado | `docs/INTEGRACAO.md`, patch |

## Observações por item

**1.** A folha é tratada como digitalizada quando as imagens cobrem 60% ou mais da folha e o miolo de cada
imagem (descontada uma margem de 10%) tem menos de 60 caracteres de texto próprio. Carimbos de margem,
número de folha e rodapé de assinatura ficam fora do miolo e não contam. No PDF de teste, a 1.3.0 detectava 3
das 8 folhas digitalizadas; o classificador detecta as 8.

**2.** Só as imagens sem texto próprio recebem OCR. Limitação: o texto reconhecido da imagem fica, na ordem de
extração, depois do texto próprio da folha, e não intercalado na posição visual. Para o Pseudonimizador isso
afeta pouco, porque a busca de nomes e números é feita dentro da linha, mas um trecho que começa no texto
digitado e continua dentro da imagem não será reconhecido como uma coisa só.

**3.** Texto embaralhado: mesma regra da 1.3.0 (mais de 25% do texto em linhas com símbolos estranhos ou
palavras gigantes, sem palavras comuns do português). Nesse caso a folha é rasterizada na cópia, a 200 dpi,
com a mesma aparência, e o texto embaralhado é descartado, com os recursos de fonte da folha zerados. Sem
isso, o texto reconhecido herdava o mapa de caracteres quebrado (defeito encontrado e corrigido nos testes).
Também foi incluído um caso não previsto no caderno: folha digitalizada que já tem camada de OCR invisível
de má qualidade, feita por outro programa. Essa camada é substituída. Texto visível nunca é descartado.

**4.** Cada palavra é gravada com `render_mode=3`, ajustada à caixa do Tesseract. A conferência automática
compara as caixas do manifesto com `get_text("words")` da cópia.

**8.** A orientação combina a detecção do Tesseract (OSD) com a comparação das leituras: para cada
orientação, soma os caracteres lidos com confiança, ponderados pela proporção de palavras frequentes do
português. Só a confiança não basta, porque o Tesseract lê texto de cabeça para baixo com confiança alta e
sem sentido. Palavras sobre o texto próprio (carimbo horizontal) não contam na escolha. Girar exige vantagem
clara (1,5 vez) sobre a posição original, para que folhas sem português, como tabelas de códigos, não sejam
giradas à toa. Palavras que o Tesseract lê de lado por conta própria são descartadas da passagem principal,
porque ele não informa a direção delas de forma confiável. A folha endireitada tem a rotação embutida no
conteúdo (`/Rotate 0`), porque o Pseudonimizador supõe texto horizontal no espaço da folha (ver o achado na
pasta `integracao-pseudonimizador`).

**9.** Três mecanismos. (a) Correção de confusões só em contexto numérico: em palavra com 70% ou mais de
dígitos, "O" e "o" viram 0, "l", "I" e "|" viram 1; em placas, a mesma troca nas posições numéricas ("NEH3l53"
passa a "NEH3153"). (b) Junção de pedaços vizinhos que, juntos, formam CPF, CNPJ ou número de processo. (c)
Validação por dígito verificador de CPF, CNPJ e processo (módulo 97, Resolução CNJ nº 65/2008). Se não fecha,
tenta as confusões amplas (S/5, B/8, Z/2) e, se ainda não fechar, relê a caixa a 400 dpi só com dígitos; se
nada fechar, o número vai para o relatório. Chassi: 17 caracteres, sem I, O ou Q (ISO 3779); I e O viram 1 e 0;
tamanho diferente é sinalizado. (d) Desde a 1.0.1, CPF, CNPJ e processo que fecham o dígito verificador mas foram
lidos com pontuação trocada ("529,982,247-25") são reescritos na forma padrão, que é a que o Pseudonimizador
procura; os dígitos não mudam. Limitação: números sem padrão fixo (contrato, protocolo) separados por espaço
não são juntados, porque não há como saber se o espaço é erro.

**10.** As palavras são agrupadas em linhas visuais, da esquerda para a direita, o que mantém rótulo e valor
juntos em formulários e telas de sistema. Quando o Tesseract encontra dois ou mais blocos altos lado a lado
(texto corrido em colunas), a ordem dele, coluna por coluna, é mantida. Tabelas complexas e telas de sistema
reais não foram testadas.

**11.** Carimbo vertical que é texto próprio do PDF (e-SAJ) é preservado e tem prioridade. Carimbo vertical que
faz parte da imagem digitalizada é procurado nas quatro faixas de margem: onde há tinta e a leitura principal
não achou nada com segurança, a faixa é relida girada nos dois sentidos. Essa parte não tem caso de teste.

**12.** O texto é normalizado em NFC e gravado como o Tesseract o reconheceu. Limitação: a fonte da camada
invisível é a Helvetica padrão do PDF (a mesma da 1.3.0), que cobre o Latin-1 e os traços e aspas do
Windows-1252. Caracteres fora disso, como o hífen inseparável U+2011, não são gravados corretamente. O
Tesseract raramente os produz.

**13.** Palavra com confiança abaixo de 40 e com forma de rabisco (símbolos, sem vogais) não é gravada: a área
vai para o manifesto como trecho ilegível, sem texto. Palavra de baixa confiança com forma de palavra ou de
número é gravada e contada como de baixa confiança, porque em cópias ruidosas o Tesseract dá confiança baixa
a palavras certas, inclusive telefones, e descartá-las tirava esses dados da camada de texto (o que os faria
escapar da troca). Consequência: num manuscrito, uma leitura errada com forma de palavra pode ser gravada; ela
pesa na nota da folha. Os limites foram escolhidos por critério, não calibrados com manuscritos reais.

**16.** Cada folha roda num processo auxiliar separado, com limite de 240 s. A folha que passa disso é
interrompida e tentada de novo a 200 dpi; se falhar de novo, vai para o relatório, e o trabalho continua.
Testado com limite artificial de 0,05 s: o trabalho termina sem travar. O progresso é gravado folha a folha
no arquivo de retomada; reenviar o mesmo PDF continua de onde parou (testado: cancelamento com 10 de 30
folhas, retomada aproveitando as 10). Cache: se a saída completa do mesmo original, com o mesmo modelo, já
existe e não foi alterada (hash conferido), ela é reaproveitada. Desempenho no ambiente de construção (4
núcleos, 3 processos, cópias limpas): cerca de 0,7 s por folha; em cópia simulada ruidosa e densa (cerca de 400
palavras por folha), cerca de 2,2 s por folha. Na 1.0.1, a orientação passou a ser decidida pela detecção do
Tesseract com uma só leitura em resolução cheia; a 1.0.0 relia em até cinco orientações as folhas com
confiança média abaixo de 75, o que é comum em cópias reais. Em cópias reais, ruidosas, o tempo será
maior; a 1.3.0 levava 13 s por folha no servidor de teste, num só núcleo.

**17.** O registro técnico (`%LOCALAPPDATA%\OCRLocal\erros_tecnicos.log`) guarda só o tipo do erro e as linhas
do programa, nunca a mensagem, que pode conter nome de arquivo. O servidor não registra os acessos. Um PDF
arrastado para a janela do navegador precisa ser recebido como conteúdo (o navegador não informa o caminho):
ele é gravado como arquivo oculto na pasta de saída escolhida e apagado ao final. Por isso o botão "Escolher
PDF…" (janela nativa do Windows) é o caminho recomendado: o resultado fica ao lado do original e nenhuma
cópia é feita.

**18.** O número de processos é o menor entre núcleos menos um, quatro, e (memória livre − 1 GB) / 700 MB. Pico
medido: 540 MB por processo, 1,5 GB com três processos. Num computador de 8 GB com 4 GB livres, isso dá até
4 processos.

## Achado fora do caderno: defeitos da 1.3.0 encontrados nos testes

Ao rodar a saída em PDF da 1.3.0 sobre folhas giradas, apareceu um vazamento: numa folha que o próprio OCR da
1.3.0 endireitou, o PDF pseudonimizado mostra na imagem nome, CPF, endereço, telefone e CNPJ, e as tarjas
caem numa área vazia. A camada de texto sai limpa, e por isso a conferência só de texto não detectava o
problema. A correção está no patch 1.3.1 e é descrita em `integracao-pseudonimizador/LEIA-ME.md`. Desde então,
o teste de compatibilidade lê a imagem de cada folha do PDF pseudonimizado, nas quatro orientações, e falha se
algum dado real estiver legível.
