# OCR Local

Reconhecimento de texto de PDFs digitalizados, sem internet, para Windows. Produz a cópia `<nome>_OCR.pdf`
que o Pseudonimizador de PDF consome, com manifesto (`.ocr.json`) e relatório por folha (`.relatorio.html`).
Faz parte do mesmo ecossistema do Pseudonimizador: o OCR roda num programa separado, mais leve, e o
Pseudonimizador 1.3.1 o chama por uma API local. Instruções para o usuário em `LEIA-ME.txt`.

## Estrutura

| Caminho | Função |
|---|---|
| `src/ocrlocal/classificacao.py` | decide, folha a folha, o que precisa de OCR (só PyMuPDF; copiado para o Pseudonimizador) |
| `src/ocrlocal/reconhecimento.py` | reconhece uma folha com o Tesseract (tesserocr): orientação, margens, números, ordem de leitura |
| `src/ocrlocal/numeros.py` | correção e validação de CPF, CNPJ, processo, placa e chassi |
| `src/ocrlocal/montagem.py` | grava a camada de texto invisível, o vínculo com o original e a rotação embutida |
| `src/ocrlocal/trabalhos.py` | fila, processos auxiliares com limite de tempo, retomada, cache, manifesto |
| `src/ocrlocal/relatorio.py` | relatório HTML por folha, sem texto do documento |
| `src/ocrlocal/servidor.py` | servidor local (127.0.0.1): janela no navegador e API |
| `src/ocrlocal/cliente.py` | cliente da API, só biblioteca padrão (copiado para o Pseudonimizador) |
| `src/ocrlocal/dialogos.py` | janelas nativas do Windows para escolher arquivo e pasta |
| `src/ocrlocal/app.py` | ponto de entrada (`-m ocrlocal`, `--servico`, `processar`) |
| `src/ocrlocal/recursos/interface.html` | janela no navegador |
| `testes/` | gerador de PDFs fictícios e testes de regressão |
| `build/` | montagem da pasta Windows e instalador NSIS |
| `docs/INTEGRACAO.md` | formato `ocr-local/1`, manifesto e API |
| `docs/REQUISITOS.md` | situação de cada item do caderno de requisitos |
| `integracao-pseudonimizador/` | patch da 1.3.0 para a 1.3.1 e explicação |

## Por que um servidor local com janela no navegador

O peso que travava a 1.4.0 não vinha da interface, e sim do OCR rodando no mesmo processo da janela, sem
limite de tempo por folha. Aqui cada folha roda num processo auxiliar, que pode ser interrompido sem derrubar o
programa. O servidor local serve ao mesmo tempo a janela e a API do Pseudonimizador, e dispensa uma
biblioteca gráfica: o pacote tem 139 MB, contra 292 MB do Pseudonimizador, e o instalador tem 43 MB. A janela
no navegador herda a acessibilidade do navegador (leitores de tela, zoom, contraste).

## Testes

Exigem Python 3.12 ou posterior com `pymupdf==1.26.7` e `tesserocr==2.13.0`, e uma pasta com
`por.traineddata` e `osd.traineddata`.

```bash
OCRLOCAL_TESSDATA=/caminho/tessdata python testes/teste_ocr.py
```

```bash
OCRLOCAL_TESSDATA=/caminho/tessdata python testes/teste_api.py
```

Com `PSEUDO_SRC=/caminho/do/pseudonimizador/src`, `teste_ocr.py` também passa a cópia pela análise e pela
saída em PDF do Pseudonimizador e confere, pelo texto e pela imagem, que nenhum dado real sobra.

## Montagem do instalador

```bash
python3 build/montar.py <pasta_downloads> <pasta_saida>
```

```bash
makensis -DORIGEM="<pasta_saida>/OCR Local" -DSAIDA=Instalar-OCR-Local-1.0.0.exe build/instalador.nsi
```

A lista do que a pasta de downloads deve conter, com a origem de cada arquivo, está no início de
`build/montar.py`.
