"""Classificação das folhas: quais precisam de OCR e em que região (itens 1, 2, 3 e 7).

Só usa PyMuPDF, sem Tesseract, e roda em milésimos de segundo por folha. O mesmo arquivo pode ser copiado
para o Pseudonimizador, que precisa da detecção leve para avisar "esta folha é imagem e não foi lida".

Situações possíveis de uma folha:
- "texto": tem texto próprio bom; não recebe OCR (inclusive PDFs que já passaram por OCR).
- "digitalizada": a folha é uma imagem. O texto próprio que houver é só carimbo de margem (e-SAJ, PJe),
  número de folha ou rodapé de assinatura. Foi o erro da 1.3.0: essas folhas contavam como "com texto".
- "mista": texto digitado e imagens com texto (capturas de tela, documentos colados). Só as imagens
  recebem OCR; o texto próprio fica como está.
- "ilegivel": o texto próprio existe mas está embaralhado (fonte sem mapa de caracteres). A folha é
  reconhecida pela imagem e o texto embaralhado é descartado na cópia.
- "ocr_ruim": digitalizada com camada de OCR anterior invisível e de má qualidade; a camada é refeita.
- "vazia": sem texto e sem imagem com conteúdo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# Imagem com área menor que isso (fração da folha) é logotipo, brasão ou ícone: não recebe OCR
AREA_MIN_IMAGEM = 0.04
# Margem descartada na contagem do texto próprio sobre a imagem: carimbos, número de folha e rodapé de
# assinatura ficam nela
MARGEM = 0.10
# Abaixo disso (caracteres horizontais no miolo da imagem), a imagem é tratada como "sem texto próprio"
MIN_CARACTERES_MIOLO = 60
# Fração da folha coberta por imagens a partir da qual a folha é "digitalizada" (e não "mista")
COBERTURA_DIGITALIZADA = 0.60

_FREQUENTES = frozenset("""de da do das dos em no na nos nas um uma uns umas para por pelo pela pelos pelas com
sem que se não ao aos à às ou mas como mais foi ser são há seu sua seus suas este esta esse essa isso
qual quando onde nº art lei sob sobre entre até após ante contra ele ela eles elas fls""".split())


def qualidade_texto(linhas: list[str]) -> float:
    """Proporção de palavras gramaticais frequentes do português (texto corrido: 0,2 a 0,4; texto embaralhado
    ou lido na orientação errada: perto de zero). Mesmo critério da 1.3.0 do Pseudonimizador."""
    palavras = [p.strip(".,;:!?()[]\"'«»“”-–—/").lower() for l in linhas for p in l.split()]
    palavras = [p for p in palavras if len(p) >= 2]
    if not palavras:
        return 0.0
    return sum(1 for p in palavras if p in _FREQUENTES) / len(palavras)


_SIMBOLOS = frozenset("[]\\^`{}~¡¢£¤¥¦¨©¬®¯±²³´µ¶¸¹¼½¾¿×÷")


def linha_ilegivel(linha: str) -> bool:
    """Linha com codificação de fonte quebrada ("Xfe]]o VeTY]VT"). Mesmo critério da 1.3.0."""
    if len(linha) < 15:
        return False
    visiveis = [c for c in linha if not c.isspace()]
    if sum(c.isalpha() for c in visiveis) < 0.5 * len(visiveis):
        return False
    if qualidade_texto([linha]) >= 0.02:
        return False
    longas = [w for w in linha.split() if len(w) > 30 and w.isalpha()]
    return sum(c in _SIMBOLOS for c in linha) / len(linha) > 0.04 or bool(longas)


@dataclass
class Folha:
    indice: int                       # 0-based
    situacao: str
    # retângulos (x0, y0, x1, y1) no espaço NÃO GIRADO da página (o de get_text e get_image_info)
    regioes: list[tuple] = field(default_factory=list)
    caracteres_proprios: int = 0
    cobertura_imagem: float = 0.0
    motivo: str = ""

    @property
    def precisa_ocr(self) -> bool:
        return self.situacao in ("digitalizada", "mista", "ilegivel", "ocr_ruim")


def _cobertura(rects, area_pagina) -> float:
    """Área da união dos retângulos (amostragem em grade 40x40), como fração da folha."""
    if not rects:
        return 0.0
    x0 = min(r.x0 for r in rects); y0 = min(r.y0 for r in rects)
    x1 = max(r.x1 for r in rects); y1 = max(r.y1 for r in rects)
    n = 40
    dentro = 0
    for i in range(n):
        x = x0 + (x1 - x0) * (i + 0.5) / n
        for j in range(n):
            y = y0 + (y1 - y0) * (j + 0.5) / n
            if any(r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1 for r in rects):
                dentro += 1
    return (dentro / (n * n)) * (x1 - x0) * (y1 - y0) / area_pagina


def classificar(pagina) -> Folha:
    import pymupdf
    rect = pymupdf.Rect(pagina.rect * pagina.derotation_matrix).normalize()   # espaço não girado
    area = abs(rect) or 1.0
    dic = pagina.get_text("dict", flags=0)
    linhas_h = []   # (bbox, texto) de todas as linhas, em qualquer direção (carimbos de margem ficam na margem)
    total_chars = 0
    for b in dic.get("blocks", []):
        for l in b.get("lines", []):
            t = "".join(s.get("text", "") for s in l.get("spans", []))
            if not t.strip():
                continue
            total_chars += len(t.strip())
            linhas_h.append((pymupdf.Rect(l["bbox"]), t))

    # texto embaralhado: mesma regra da 1.3.0 (mais de 25% do texto em linhas ilegíveis)
    if total_chars:
        ruins = sum(len(t) for _, t in linhas_h if linha_ilegivel(t))
        if ruins > 0.25 * total_chars:
            return Folha(pagina.number, "ilegivel", [tuple(rect)], total_chars, 0.0,
                         "texto próprio embaralhado (fonte sem mapa de caracteres)")

    imagens = []
    try:
        for info in pagina.get_image_info():
            r = pymupdf.Rect(info["bbox"]) & rect
            if not r.is_empty and abs(r) / area >= AREA_MIN_IMAGEM:
                imagens.append(r)
    except Exception:
        imagens = []
    cobertura = _cobertura(imagens, area)

    sem_texto_proprio = []
    for r in imagens:
        mx, my = r.width * MARGEM, r.height * MARGEM
        miolo = pymupdf.Rect(r.x0 + mx, r.y0 + my, r.x1 - mx, r.y1 - my)
        dentro = sum(len(t.strip()) for bb, t in linhas_h if miolo.contains(pymupdf.Point((bb.x0 + bb.x1) / 2,
                                                                                         (bb.y0 + bb.y1) / 2)))
        # imagem pequena (captura de tela colada) admite menos texto próprio por cima
        limite = MIN_CARACTERES_MIOLO * min(1.0, abs(r) / area / 0.25)
        if dentro < max(10, limite):
            sem_texto_proprio.append(r)

    # Folha digitalizada que já recebeu OCR de outro programa: se todo o texto próprio é invisível (modo 3) e
    # de má qualidade, a camada antiga é descartada e a folha é reconhecida de novo. Texto visível nunca é
    # descartado.
    if not sem_texto_proprio and cobertura >= COBERTURA_DIGITALIZADA and total_chars >= 200:
        try:
            tracos = pagina.get_texttrace()
            invisivel = bool(tracos) and all(t.get("type") == 3 for t in tracos)
        except Exception:
            invisivel = False
        if invisivel and qualidade_texto([t for _, t in linhas_h]) < 0.04:
            return Folha(pagina.number, "ocr_ruim", [tuple(r) for r in imagens], total_chars, cobertura,
                         "camada de OCR anterior invisível e de má qualidade")

    if sem_texto_proprio:
        cob_ocr = _cobertura(sem_texto_proprio, area)
        if cob_ocr >= COBERTURA_DIGITALIZADA:
            motivo = ("imagem com carimbo, número de folha ou rodapé como único texto próprio"
                      if total_chars else "imagem sem texto próprio")
            return Folha(pagina.number, "digitalizada", [tuple(r) for r in sem_texto_proprio], total_chars,
                         cobertura, motivo)
        return Folha(pagina.number, "mista", [tuple(r) for r in sem_texto_proprio], total_chars, cobertura,
                     "texto digitado com imagens sem texto próprio")

    if total_chars < 20:
        # folha sem texto e sem imagem grande: pode ser texto desenhado em curvas (vetor); só tem conteúdo se
        # houver desenhos
        try:
            desenhos = len(pagina.get_drawings())
        except Exception:
            desenhos = 0
        if desenhos > 50:
            return Folha(pagina.number, "digitalizada", [tuple(rect)], total_chars, cobertura,
                         "texto desenhado (vetor), sem texto selecionável")
        return Folha(pagina.number, "vazia", [], total_chars, cobertura, "sem texto e sem imagem")
    return Folha(pagina.number, "texto", [], total_chars, cobertura, "texto próprio")


def classificar_documento(caminho: str, progresso=None) -> list[Folha]:
    import pymupdf
    folhas = []
    with pymupdf.open(caminho) as doc:
        total = doc.page_count
        for i in range(total):
            folhas.append(classificar(doc[i]))
            if progresso and (i % 25 == 0 or i == total - 1):
                progresso((i + 1) / total, f"Examinando a folha {i + 1} de {total}")
    return folhas
