# Integração do OCR Local no Pseudonimizador (proposta de versão 1.3.1)

Esta pasta contém a alteração do Pseudonimizador 1.3.0 que o integra ao OCR Local e corrige dois defeitos
encontrados nos testes. O patch não muda o número de versão (`__init__.py`, `LEIA-ME.txt` e
`build/instalador.nsi`); isso fica para quando a 1.3.1 for montada.

## Arquivos

`pseudonimizador-1.3.0-para-1.3.1.patch` é a diferença em relação ao código-fonte 1.3.0 e se aplica na raiz
do código com `patch -p1`. A pasta `arquivos/` traz os mesmos arquivos já alterados, para quem preferir copiar.
São três arquivos novos (`ocr_local.py`, `ocr_local_cliente.py`, `classificacao_folhas.py`) e três alterados
(`motor.py`, `ocr.py`, `gui/janela.py`). Nenhuma dependência nova: tudo usa PyMuPDF e a biblioteca padrão.

## O que muda

**Integração por API.** Se o OCR Local estiver instalado, o botão "Aplicar OCR…" o usa: envia o caminho do
PDF, mostra o progresso e o tempo restante na própria barra do Pseudonimizador, permite cancelar e, ao
final, carrega a cópia e repassa as folhas giradas, duvidosas, com trechos ilegíveis e com números a
conferir, além do nome do relatório. Se o OCR Local não estiver instalado, nada muda: o OCR próprio é usado.

**Vínculo pelo hash do original (item 6).** Se o PDF veio do OCR Local, o cofre usa o SHA-256 do original. O
registro de auditoria guarda o hash do original e o da cópia (`_vinculo_ocr`).

**Detecção leve de folhas que são imagem.** `ocr.paginas_sem_texto` e `motor.paginas_sem_texto` passam a usar
o mesmo classificador do OCR Local, só PyMuPDF, sem Tesseract. Folha imagem com carimbo do e-SAJ, número de
folha ou rodapé de assinatura como único texto passa a ser avisada como "sem texto". Era o erro que fazia 299
de 436 folhas passarem por "com texto". O OCR interno também passa a tratar essas folhas.

**Validação do PDF escolhido (item 19).** Ao escolher o PDF, a janela mostra avisos sobre formato do OCR Local
desconhecido, folhas que continuam sem texto depois do OCR, texto aparentemente fora de ordem e folhas a
conferir segundo o manifesto.

**Correção de vazamento no OCR interno.** Este é o ponto mais importante do patch, independente do OCR Local.

## O defeito de vazamento da 1.3.0

No OCR interno da 1.3.0 (`ocr.py`), a função `_inserir_linha` aplicava `derotation_matrix` a caixas que o
`get_textpage_ocr` já devolve no espaço da folha não girada. Em folha com `/Rotate`, inclusive as que o próprio
OCR endireita com `set_rotation`, a camada de texto invisível ficava longe da imagem. O PDF de saída do
Pseudonimizador usa essa camada para posicionar as tarjas; elas caíam numa área vazia, e os dados continuavam
visíveis na imagem.

Reprodução com dados fictícios: folha digitalizada de cabeça para baixo, OCR da 1.3.0, análise e saída em PDF.
A camada de texto do PDF pseudonimizado não contém nenhum dado real, mas a imagem da mesma folha, lida por
OCR, mostra os sete dados de teste: CPF, telefone, placa, CNPJ, número de contrato, nome e endereço. A saída
em DOCX não é afetada, porque usa só o texto.

A correção: as caixas são usadas como vêm, a palavra é gravada no sentido da linha de base da folha, e a
rotação é embutida no conteúdo depois da gravação (`remove_rotation`), para que o texto fique horizontal no
espaço da folha, que é o que a saída em PDF supõe. Depois da correção, nenhum dado fica legível na imagem.

Recomendação: quem usou a saída em **PDF** da 1.3.0 com folhas que o botão "Aplicar OCR" endireitou deve
conferir esses PDFs antes de compartilhá-los. Folhas com texto próprio e `/Rotate` não são afetadas: nelas a
1.3.0 posiciona as tarjas corretamente (testado).

## Como testar

Com o código da 1.3.1 em `<pasta>/src` e os arquivos de idioma em `<tessdata>`:

```bash
OCRLOCAL_TESSDATA=<tessdata> PSEUDO_SRC=<pasta>/src python ocr-local/testes/teste_ocr.py
```

O teste gera os PDFs fictícios, processa-os no OCR Local, passa a cópia pela análise e pela saída em PDF do
Pseudonimizador e confere três coisas: nenhum dado real no texto, nenhum dado real legível na imagem (OCR nas
quatro orientações) e, na 1.3.1, o vínculo pelo hash do original e a detecção das folhas com carimbo. A janela
também foi testada sem tela física (PySide6 em modo offscreen): carregar o PDF, aplicar o OCR pelo OCR Local e
receber os avisos.
