# OCR Local e Pseudonimizador: contrato de integração (formato `ocr-local/1`)

Este documento descreve o que o OCR Local entrega, como outro programa o chama e o que o Pseudonimizador
deve conferir ao receber o resultado. A versão do formato é `ocr-local/1`. Ela só muda quando um campo
existente muda de sentido ou deixa de existir; campos novos não mudam a versão, e quem lê deve ignorar
campos que não conhece.

## 1. Dois modos de integração

O primeiro modo dispensa qualquer alteração no Pseudonimizador. O usuário processa o PDF no OCR Local e abre
no Pseudonimizador o arquivo `<nome>_OCR.pdf`. Funciona com a 1.3.0, porque a cópia tem a mesma estrutura que
o botão "Aplicar OCR" da 1.3.0 já produzia: imagem original intacta e texto invisível palavra por palavra,
cada palavra na caixa em que foi reconhecida.

O segundo modo é a API local, usada pelo Pseudonimizador 1.3.1 (patch nesta pasta). O botão "Aplicar OCR…"
envia o caminho do PDF ao OCR Local, acompanha o progresso na própria janela do Pseudonimizador, recebe o
manifesto e carrega a cópia. Se o OCR Local não estiver rodando, o Pseudonimizador o inicia sem abrir janela.
Se não estiver instalado, o Pseudonimizador usa o próprio OCR, como antes.

### Botão "Abrir no Pseudonimizador" (desde a 1.0.3)

A janela do OCR Local mostra esse botão quando encontra o Pseudonimizador (chave
`HKCU\Software\Pseudonimizador`, valor `Pasta`) e o executa assim:

```
"<Pasta>\python\pythonw.exe" -m pseudonimizador "<caminho do _OCR.pdf>"
```

O Pseudonimizador precisa aceitar esse argumento: carregar o PDF depois do desbloqueio do cofre e, se já
estiver aberto, receber o caminho na janela existente (por exemplo, com `QLocalServer`/`QLocalSocket`), em vez
de só avisar que o programa já está aberto. Até a versão que fizer isso (prevista como 1.3.1, conferida pelo
`DisplayVersion` do desinstalador), o botão abre o Pseudonimizador e a janela do OCR Local diz qual arquivo
escolher.

## 2. Arquivos de saída

Para um original `X.pdf`, o OCR Local grava na pasta de destino (por padrão, a do original):

| Arquivo | Conteúdo | Tem texto do documento? |
|---|---|---|
| `X_OCR.pdf` | cópia com a camada de texto | sim |
| `X_OCR.ocr.json` | manifesto (seção 4) | sim (palavras e números a conferir) |
| `X_OCR.relatorio.html` | folhas a conferir, para leitura humana | não |
| `X_OCR.parcial.jsonl` | arquivo oculto de retomada; existe só durante o trabalho ou depois de cancelamento | sim |

Nada com conteúdo do documento é gravado fora dessa pasta. O original não é aberto para gravação.

## 3. Marcas gravadas no próprio PDF

O dicionário de informações do PDF (`/Info`) recebe quatro chaves:

| Chave | Valor |
|---|---|
| `/OCRLocal_Formato` | `ocr-local/1` |
| `/OCRLocal_SHA256Original` | SHA-256 do PDF original, em hexadecimal minúsculo |
| `/OCRLocal_Versao` | versão do programa (`1.0.0`) |
| `/OCRLocal_Manifesto` | nome do arquivo `.ocr.json` |

O SHA-256 do original é o vínculo do item 6: o cofre do Pseudonimizador identifica o documento pelo hash do
arquivo analisado, e a cópia com OCR tem outro hash. Na 1.3.1, `motor.extrair` usa o hash do original quando
a marca existe e é válida, e guarda os dois hashes em `metadados["_vinculo_ocr"]`. Reprocessar o original,
com ou sem OCR, mantém os mesmos marcadores.

Todas as folhas da cópia têm `/Rotate 0`. Folhas que eram exibidas giradas ou que foram endireitadas têm a
rotação embutida no conteúdo, com a mesma aparência. O motivo está no item 8 de `REQUISITOS.md`.

## 4. Manifesto (`X_OCR.ocr.json`)

```json
{
  "formato": "ocr-local/1",
  "completo": true,
  "programa": {"nome": "OCR Local", "versao": "1.0.0", "modelo": "preciso", "tesseract": "5.5.4"},
  "criado_em": "2026-12-02T17:14:20",
  "original": {"arquivo": "X.pdf", "sha256": "…", "folhas": 10},
  "resultado": {"arquivo": "X_OCR.pdf", "sha256": "…"},
  "coordenadas": "pontos PDF no espaço da folha do arquivo resultado, origem no canto superior esquerdo …",
  "palavra": ["x0", "y0", "x1", "y1", "texto", "confianca_0_100", "direcao_da_linha_graus"],
  "resumo": {
    "folhas": 10, "folhas_com_ocr": 9, "folhas_com_texto_proprio": 1, "folhas_vazias": [6],
    "por_situacao": {"texto": 1, "digitalizada": 6, "mista": 1, "ilegivel": 1, "ocr_ruim": 1, "vazia": 0},
    "duvidosas": [], "giradas": [2, 3, 8, 10], "sem_resultado": [], "com_trechos_ilegiveis": [10],
    "com_numeros_a_conferir": [1, 2], "falhas": [], "nota_media": 95.2
  },
  "folhas": [
    {"folha": 1, "situacao": "digitalizada", "motivo": "imagem com carimbo, número de folha ou rodapé …",
     "ocr": "feito", "nota": 95, "confianca_media": 95.4, "qualidade_texto": 0.24,
     "palavras_gravadas": 99, "palavras_baixa_confianca": 1, "dpi": 300, "segundos": 2.1,
     "rotacao_corrigida": null, "rotacao_embutida": null, "rasterizada": false,
     "camada_anterior_removida": false, "trechos_ilegiveis": [[x0, y0, x1, y1]],
     "numeros_a_conferir": [{"tipo": "CPF", "texto": "…", "caixa": [x0, y0, x1, y1]}],
     "alertas": ["numeros_a_conferir"],
     "palavras": [[60.2, 81.6, 96.0, 91.7, "PODER", 97, 0]]}
  ]
}
```

As coordenadas são as mesmas que `page.get_text("words")` devolve no PyMuPDF para o arquivo resultado. A
conferência automática (testes) exige que pelo menos 97% das palavras do manifesto coincidam com as
extraídas do PDF; no conjunto de teste, coincidem 100%. A direção da linha usa a convenção de
`insert_text(rotate=…)`: 0 da esquerda para a direita, 90 de baixo para cima, 180 invertido, 270 de cima
para baixo.

Situações possíveis de uma folha: `texto` (texto próprio bom, sem OCR), `digitalizada`, `mista` (texto
digitado e imagem colada; só a imagem recebe OCR), `ilegivel` (texto embaralhado por fonte sem mapa de
caracteres; a folha é rasterizada e lida pela imagem), `ocr_ruim` (camada de OCR anterior invisível e ruim,
substituída) e `vazia`. Alertas possíveis: `baixa_confianca` (nota abaixo de 70), `trechos_ilegiveis`
(palavras com confiança abaixo de 40, descartadas em vez de gravadas), `numeros_a_conferir` (CPF, CNPJ ou
processo que não fecha o dígito verificador; chassi com tamanho errado), `girada`, `sem_resultado` e `falha`.

A nota da folha vai de 0 a 100: a confiança média das palavras, reduzida pela proporção de palavras de
baixa confiança. Folhas em branco não recebem nota nem alerta.

## 5. API local

O servidor escuta só em `127.0.0.1`, na porta 48765 (ou na seguinte livre). O arquivo
`%LOCALAPPDATA%\OCRLocal\servidor.json` informa `url`, `porta`, `chave`, `formato` e `pid` do servidor em
execução. Toda chamada, exceto `GET /api/v1/saude`, exige `Authorization: Bearer <chave>`. O cabeçalho
`Host` precisa ser `127.0.0.1:<porta>` ou `localhost:<porta>`, e um `Origin` de outro endereço é recusado.
O servidor não responde a CORS, então páginas da internet abertas no navegador não conseguem chamá-lo.

| Método e caminho | Função |
|---|---|
| `GET /api/v1/saude` | programa, versão, formato, se está pronto e se está ocupado |
| `POST /api/v1/trabalhos` com JSON `{"caminho", "pasta_destino"?, "modelo"?}` | novo trabalho a partir do caminho do arquivo |
| `POST /api/v1/trabalhos?nome=X.pdf` com corpo `application/pdf` | novo trabalho a partir do conteúdo (janela do navegador) |
| `GET /api/v1/trabalhos` | lista dos trabalhos da sessão |
| `GET /api/v1/trabalhos/{id}` | estado, progresso, etapa, tempo restante, resumo, caminhos de saída |
| `GET /api/v1/trabalhos/{id}/manifesto` | manifesto JSON |
| `GET /api/v1/trabalhos/{id}/pdf` | PDF resultado |
| `POST /api/v1/trabalhos/{id}/cancelar` | cancela (o que já foi reconhecido fica guardado para retomada) |
| `DELETE /api/v1/trabalhos/{id}` | tira um trabalho concluído da lista (não apaga arquivos) |
| `POST /api/v1/encerrar` | encerra o servidor |

Estados de um trabalho: `na_fila`, `examinando`, `reconhecendo`, `gravando`, `concluido`, `reaproveitado`
(o mesmo original já tinha saída completa com o mesmo modelo), `cancelado` e `erro`.

O cliente de referência é `src/ocrlocal/cliente.py`, só com a biblioteca padrão. O Pseudonimizador 1.3.1 usa
uma cópia dele (`ocr_local_cliente.py`). Exemplo:

```python
from ocrlocal.cliente import ClienteOCR
c = ClienteOCR.conectar()                       # inicia o OCR Local sem janela, se preciso
t = c.enviar(r"C:\autos\processo.pdf")
final = c.aguardar(t["id"], progresso=lambda f, msg: print(f"{f:.0%} {msg}"))
manifesto = c.manifesto(t["id"])
```

## 6. O que o Pseudonimizador confere ao receber o PDF (item 19)

Na 1.3.1, ao escolher um PDF, `ocr_local.validar()` confere quatro coisas e mostra avisos na janela. Se o PDF
traz um formato do OCR Local que a versão não conhece, pede atualização. Se, depois do OCR, ainda há folhas
que são imagem sem texto (exceto as que o manifesto diz estarem em branco), lista essas folhas. Se o texto
de uma folha parece fora de ordem (muitas voltas para cima entre linhas consecutivas da mesma coluna),
avisa que nomes divididos entre linhas podem não ser encontrados. E repassa as folhas a conferir do
manifesto. A detecção de folhas que são imagem usa o mesmo classificador do OCR Local
(`classificacao_folhas.py`, só PyMuPDF, sem Tesseract), de modo que o Pseudonimizador continua avisando
"esta folha é imagem e não foi lida" quando o usuário esquece o OCR.

Os arquivos `classificacao_folhas.py` e `ocr_local_cliente.py` do Pseudonimizador são cópias de
`src/ocrlocal/classificacao.py` e `src/ocrlocal/cliente.py`. Quando um deles mudar no OCR Local, a cópia deve
ser atualizada no Pseudonimizador.
