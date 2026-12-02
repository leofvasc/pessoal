"""Reconhecimento óptico de caracteres (OCR) local para PDFs digitalizados.

Usa o mecanismo Tesseract que já vem compilado dentro do PyMuPDF/MuPDF; o programa só precisa do
arquivo de idioma (por.traineddata), distribuído na pasta "tessdata". Nada sai do computador.

Estratégia: a página original é mantida como está (mesma imagem, mesma aparência e mesmo tamanho de
arquivo) e o texto reconhecido é gravado por cima como texto invisível, linha a linha, na posição em que
aparece na imagem, palavra por palavra. Páginas que já têm texto selecionável não são tocadas.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Callable

from .motor import Cancelado

Progresso = Callable[[float, str], None]

MIN_CARACTERES = 20      # abaixo disso a página é tratada como "sem texto"
DPI = 300                # resolução usada no reconhecimento
IDIOMA = "por"


def pasta_tessdata() -> Path | None:
    """Localiza a pasta com por.traineddata (instalação, variável de ambiente ou pasta de desenvolvimento)."""
    candidatos = []
    if os.environ.get("PSEUDO_TESSDATA"):
        candidatos.append(Path(os.environ["PSEUDO_TESSDATA"]))
    raiz = Path(__file__).resolve().parents[2]
    candidatos += [raiz / "tessdata", Path(sys.prefix) / "tessdata"]
    if os.environ.get("TESSDATA_PREFIX"):
        candidatos.append(Path(os.environ["TESSDATA_PREFIX"]))
    for c in candidatos:
        if (c / f"{IDIOMA}.traineddata").is_file():
            return c
    return None


def disponivel() -> bool:
    return pasta_tessdata() is not None


def paginas_sem_texto(caminho: str, amostra: int = 0) -> tuple[list[int], int, int]:
    """Devolve (páginas sem texto, páginas verificadas, total). Com amostra > 0, verifica só essa quantidade,
    distribuída ao longo do arquivo (usado para dar uma resposta rápida ao escolher o PDF)."""
    import pymupdf
    with pymupdf.open(caminho) as d:
        total = d.page_count
        if amostra and total > amostra:
            passo = total / amostra
            indices = sorted({int(i * passo) for i in range(amostra)})
        else:
            indices = list(range(total))
        from .classificacao_folhas import classificar
        from .ocr_local import folhas_em_branco
        brancas = folhas_em_branco(caminho)     # folhas que o OCR Local já examinou e achou em branco
        vazias = [i + 1 for i in indices if i + 1 not in brancas
                  and classificar(d[i]).situacao in ("digitalizada", "mista", "ocr_ruim")]
    return vazias, len(indices), total


def _inserir_linha(pagina, texto: str, caixa, fonte) -> None:
    """Grava uma palavra em texto invisível (render_mode=3) ocupando exatamente a caixa reconhecida, para que
    a busca, a seleção e as tarjas da saída em PDF coincidam com a imagem.

    Correção da 1.3.1: as caixas do OCR (get_textpage_ocr) já vêm no espaço da folha NÃO girada; a 1.3.0
    aplicava a derotação de novo e, em folha com /Rotate (inclusive as endireitadas pelo próprio OCR), a
    camada de texto ficava longe da imagem e as tarjas do PDF de saída não cobriam os dados."""
    import pymupdf
    d = pagina.rotation % 360          # sentido da linha de base no espaço não girado (insert_text rotate)
    x0, y0, x1, y1 = caixa
    altura, largura = (y1 - y0, x1 - x0) if d in (0, 180) else (x1 - x0, y1 - y0)
    if altura <= 0 or largura <= 0:
        return
    tam = max(1.0, altura * 0.85)
    largura_natural = fonte.text_length(texto, fontsize=tam)
    if largura_natural <= 0:
        return
    escala = largura / largura_natural
    desc = altura * 0.2
    if d == 0:
        origem, mat = pymupdf.Point(x0, y1 - desc), pymupdf.Matrix(escala, 0, 0, 1, 0, 0)
    elif d == 180:
        origem, mat = pymupdf.Point(x1, y0 + desc), pymupdf.Matrix(escala, 0, 0, 1, 0, 0)
    elif d == 90:
        origem, mat = pymupdf.Point(x1 - desc, y1), pymupdf.Matrix(1, 0, 0, escala, 0, 0)
    else:
        origem, mat = pymupdf.Point(x0 + desc, y0), pymupdf.Matrix(1, 0, 0, escala, 0, 0)
    pagina.insert_text(origem, texto, fontsize=tam, fontname="helv", render_mode=3, rotate=d,
                       morph=(origem, mat))


# Palavras gramaticais muito frequentes em qualquer texto em português. Em texto reconhecido de lado ou de
# cabeça para baixo elas praticamente desaparecem, o que permite descobrir a orientação certa da página.
_FREQUENTES = set("""de da do das dos em no na nos nas um uma uns umas para por pelo pela pelos pelas com
sem que se não ao aos à às ou mas como mais foi ser são há seu sua seus suas este esta esse essa isso
qual quando onde nº art lei sob sobre entre até após ante contra ele ela eles elas fls""".split())


def _qualidade(linhas: list[str]) -> float:
    """Proporção de palavras gramaticais frequentes entre as palavras reconhecidas (palavras de duas letras ou mais;
    texto corrido em português fica entre 0,2 e 0,4; texto reconhecido na orientação errada fica perto de zero)."""
    palavras = [p.strip(".,;:!?()[]\"'«»“”-–—/").lower() for l in linhas for p in l.split()]
    palavras = [p for p in palavras if len(p) >= 2]
    if not palavras:
        return 0.0
    return sum(1 for p in palavras if p in _FREQUENTES) / len(palavras)


def _reconhecer(pagina, tess: str) -> list[tuple[str, list[tuple[str, tuple]]]]:
    """Reconhece a página e devolve as linhas, cada uma com o texto e as palavras com a respectiva caixa."""
    tp = pagina.get_textpage_ocr(flags=0, language=IDIOMA, dpi=DPI, full=True, tessdata=tess)
    linhas: dict[tuple[int, int], list[tuple[str, tuple]]] = {}
    for x0, y0, x1, y1, palavra, b, l, _w in pagina.get_text("words", textpage=tp, sort=False):
        if palavra.strip():
            linhas.setdefault((b, l), []).append((palavra, (x0, y0, x1, y1)))
    return [(" ".join(p for p, _ in ps), ps) for ps in linhas.values()]


def aplicar_ocr(origem: str, destino: str, progresso: Progresso | None = None,
                cancelar: Callable[[], bool] | None = None) -> dict:
    """Gera em `destino` uma cópia de `origem` com camada de texto nas páginas digitalizadas.

    Páginas que já têm texto não são alteradas. Quando o reconhecimento de uma página sai ruim, o programa
    testa a página girada (90, 180 e 270 graus) e fica com a orientação que produz o melhor texto; nesse
    caso a página passa a ser exibida na posição correta. Devolve um resumo do que foi feito.
    """
    import pymupdf
    tess = pasta_tessdata()
    if tess is None:
        raise RuntimeError("Os arquivos do OCR (tessdata/por.traineddata) não foram encontrados na pasta do "
                           "programa. Reinstale o programa.")
    if os.path.normcase(os.path.abspath(origem)) == os.path.normcase(os.path.abspath(destino)):
        raise ValueError("Escolha um nome diferente do PDF original para o arquivo com OCR.")
    t0 = time.time()
    tratadas: list[int] = []
    sem_resultado: list[int] = []
    giradas: list[int] = []
    duvidosas: list[int] = []
    with pymupdf.open(origem) as doc:
        if doc.needs_pass:
            raise ValueError("O PDF está protegido por senha. Remova a proteção antes de usar o programa.")
        total = doc.page_count
        from .classificacao_folhas import classificar
        alvo = [i for i in range(total) if classificar(doc[i]).situacao == "digitalizada"]
        if not alvo:
            return {"destino": None, "tratadas": [], "sem_resultado": [], "giradas": [], "duvidosas": [],
                    "total": total, "duracao": time.time() - t0}
        fonte = pymupdf.Font("helv")
        for n, i in enumerate(alvo):
            if cancelar and cancelar():
                raise Cancelado()
            if progresso:
                progresso(n / len(alvo), f"Reconhecendo o texto da página {i + 1} "
                                         f"({n + 1} de {len(alvo)} a tratar)…")
            pagina = doc[i]
            rot_original = pagina.rotation
            linhas = _reconhecer(pagina, str(tess))
            nota = _qualidade([t for t, _ in linhas])
            if nota < 0.12:
                melhor = (nota, rot_original, linhas)
                for giro in (90, 180, 270):
                    if cancelar and cancelar():
                        raise Cancelado()
                    pagina.set_rotation((rot_original + giro) % 360)
                    tentativa = _reconhecer(pagina, str(tess))
                    q = _qualidade([t for t, _ in tentativa])
                    if q > melhor[0] + 0.08:
                        melhor = (q, pagina.rotation, tentativa)
                nota, rot, linhas = melhor
                pagina.set_rotation(rot)
                if rot != rot_original:
                    giradas.append(i + 1)
            for _texto, palavras in linhas:
                for palavra, caixa in palavras:
                    _inserir_linha(pagina, palavra, pymupdf.Rect(caixa), fonte)
            if pagina.rotation:
                # Folha exibida com /Rotate (inclusive a que acabou de ser endireitada): o texto invisível fica
                # na vertical ou invertido no espaço da folha, e o PDF de saída punha as tarjas no lugar errado,
                # deixando os dados visíveis na imagem (verificado em teste). Embutir a rotação no conteúdo
                # deixa o texto horizontal no espaço da folha, com a mesma aparência.
                pagina.remove_rotation()
            if not linhas:
                sem_resultado.append(i + 1)
            else:
                tratadas.append(i + 1)
                if nota < 0.05:
                    duvidosas.append(i + 1)
        if progresso:
            progresso(0.98, "Gravando o PDF com OCR…")
        Path(destino).parent.mkdir(parents=True, exist_ok=True)
        doc.save(destino, garbage=3, deflate=True)
    if progresso:
        progresso(1.0, "OCR concluído")
    return {"destino": destino, "tratadas": tratadas, "sem_resultado": sem_resultado, "giradas": giradas,
            "duvidosas": duvidosas, "total": total, "duracao": time.time() - t0}
