"""Gravação da camada de texto na cópia do PDF (itens 4, 6, 7 e 8).

A imagem original da folha não é tocada. Cada palavra reconhecida é gravada como texto invisível
(render_mode=3) ocupando exatamente a caixa em que foi reconhecida, como na 1.3.0 do Pseudonimizador: a
busca, a seleção e as tarjas do PDF de saída do Pseudonimizador dependem dessas caixas.
"""

from __future__ import annotations

from . import FORMATO, VERSAO

# vetor da linha de base no espaço não girado para cada valor de insert_text(rotate=...)
_DIRECAO = {0: (1, 0), 90: (0, -1), 180: (-1, 0), 270: (0, 1)}

CHAVE_FORMATO = "OCRLocal_Formato"
CHAVE_SHA = "OCRLocal_SHA256Original"
CHAVE_VERSAO = "OCRLocal_Versao"
CHAVE_MANIFESTO = "OCRLocal_Manifesto"


def _texto_pdf(s: str) -> str:
    """Cadeia PDF literal (só ASCII nestes campos)."""
    return "(" + s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def gravar_vinculo(doc, sha_original: str, nome_manifesto: str) -> None:
    """Item 6: grava no dicionário de informações do PDF o SHA-256 do original e a versão do formato."""
    meta = dict(doc.metadata or {})
    prod = meta.get("producer") or ""
    if "OCR Local" not in prod:
        meta["producer"] = (prod + "; " if prod else "") + f"OCR Local {VERSAO}"
    doc.set_metadata({k: v for k, v in meta.items() if k in (
        "author", "producer", "creator", "title", "format", "encryption", "creationDate", "modDate", "subject",
        "keywords", "trapped") and v is not None and k not in ("format", "encryption")})
    tipo, valor = doc.xref_get_key(-1, "Info")
    if tipo != "xref":
        return
    xref = int(valor.split()[0])
    doc.xref_set_key(xref, CHAVE_FORMATO, _texto_pdf(FORMATO))
    doc.xref_set_key(xref, CHAVE_SHA, _texto_pdf(sha_original))
    doc.xref_set_key(xref, CHAVE_VERSAO, _texto_pdf(VERSAO))
    doc.xref_set_key(xref, CHAVE_MANIFESTO, _texto_pdf(nome_manifesto.encode("ascii", "replace").decode()))


def ler_vinculo(doc) -> dict:
    """Lê o vínculo gravado por gravar_vinculo (usado pelos testes e pelo Pseudonimizador)."""
    tipo, valor = doc.xref_get_key(-1, "Info")
    if tipo != "xref":
        return {}
    xref = int(valor.split()[0])
    r = {}
    for chave in (CHAVE_FORMATO, CHAVE_SHA, CHAVE_VERSAO, CHAVE_MANIFESTO):
        t, v = doc.xref_get_key(xref, chave)
        if t == "string":
            r[chave] = v
    return r


def _rasterizar(doc, pagina, dpi: int = 200) -> None:
    """Folha de texto embaralhado: troca o conteúdo pela imagem da própria folha (mesma aparência), para que
    o texto embaralhado não chegue ao Pseudonimizador. Só acontece na cópia."""
    import pymupdf
    rot = pagina.rotation
    pagina.set_rotation(0)
    pix = pagina.get_pixmap(matrix=pymupdf.Matrix(dpi / 72, dpi / 72), alpha=False)
    jpeg = pix.tobytes("jpeg", jpg_quality=88)
    novo = doc.get_new_xref()
    doc.update_object(novo, "<<>>")
    doc.update_stream(novo, b" ")
    pagina.set_contents(novo)
    # recursos novos: as fontes antigas (com o mapa de caracteres quebrado) não podem ser reaproveitadas pelo
    # texto reconhecido, o que aconteceria se tivessem o mesmo nome
    doc.xref_set_key(pagina.xref, "Resources", "<<>>")
    pagina.insert_image(pagina.rect, stream=jpeg)
    pagina.set_rotation(rot)


def _apagar_camada_invisivel(pagina) -> None:
    """Folha com OCR anterior ruim: remove só o texto (que é todo invisível); imagens e desenhos ficam."""
    import pymupdf
    mb = pagina.mediabox
    pagina.add_redact_annot(pagina.rect | pymupdf.Rect(0, 0, mb.width, mb.height), fill=False)
    pagina.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                            text=pymupdf.PDF_REDACT_TEXT_REMOVE)


def _inserir_palavra(pagina, fonte, texto: str, q, d: int) -> None:
    import pymupdf
    x0, y0, x1, y1 = q
    if d in (0, 180):
        altura, largura = y1 - y0, x1 - x0
    else:
        altura, largura = x1 - x0, y1 - y0
    if altura <= 0 or largura <= 0:
        return
    tam = max(1.0, altura * 0.85)
    natural = fonte.text_length(texto, fontsize=tam)
    if natural <= 0:
        return
    escala = largura / natural
    desc = altura * 0.2
    if d == 0:
        origem = pymupdf.Point(x0, y1 - desc)
        mat = pymupdf.Matrix(escala, 0, 0, 1, 0, 0)
    elif d == 180:
        origem = pymupdf.Point(x1, y0 + desc)
        mat = pymupdf.Matrix(escala, 0, 0, 1, 0, 0)
    elif d == 90:
        origem = pymupdf.Point(x1 - desc, y1)
        mat = pymupdf.Matrix(1, 0, 0, escala, 0, 0)
    else:
        origem = pymupdf.Point(x0 + desc, y0)
        mat = pymupdf.Matrix(1, 0, 0, escala, 0, 0)
    pagina.insert_text(origem, texto, fontsize=tam, fontname="helv", render_mode=3, rotate=d,
                       morph=(origem, mat))


def rotacao_para_leitura(pagina, d: int) -> int:
    """Rotação de exibição (/Rotate) que deixa a linha de base `d` da esquerda para a direita na tela."""
    import pymupdf
    original = pagina.rotation
    vx, vy = _DIRECAO[d]
    escolhida = original
    for r in (0, 90, 180, 270):
        pagina.set_rotation(r)
        m = pagina.rotation_matrix
        a = pymupdf.Point(0, 0) * m
        b = pymupdf.Point(vx, vy) * m
        if b.x - a.x > 0.9:
            escolhida = r
            break
    pagina.set_rotation(original)
    return escolhida


def gravar_folha(doc, pagina, res: dict, fonte) -> dict:
    """Aplica o resultado do reconhecimento à folha. Devolve o que foi feito (para o manifesto)."""
    feito = {"rasterizada": False, "camada_anterior_removida": False, "rotacao_exibicao": None}
    situacao = res.get("situacao")
    if situacao == "ilegivel" and res.get("palavras"):
        _rasterizar(doc, pagina)
        feito["rasterizada"] = True
    elif situacao == "ocr_ruim" and res.get("palavras"):
        _apagar_camada_invisivel(pagina)
        feito["camada_anterior_removida"] = True
    for p in res.get("palavras", []):
        _inserir_palavra(pagina, fonte, p["t"], p["q"], p.get("d", 0))
    # item 8: folha de lado ou de cabeça para baixo passa a ser exibida em pé (só quando a folha inteira é a
    # imagem; numa folha mista, a captura de tela girada fica como está, com o texto gravado girado)
    if situacao in ("digitalizada", "ilegivel", "ocr_ruim") and res.get("giro_conteudo"):
        principais = [p for p in res.get("palavras", []) if p.get("r", 0) == 0]
        if principais:
            contagem: dict[int, int] = {}
            for p in principais:
                contagem[p.get("d", 0)] = contagem.get(p.get("d", 0), 0) + len(p["t"])
            d = max(contagem, key=contagem.get)
            nova = rotacao_para_leitura(pagina, d)
            if nova != pagina.rotation:
                feito["rotacao_exibicao"] = {"antes": pagina.rotation, "depois": nova}
                pagina.set_rotation(nova)
    normalizar_rotacao(pagina, feito)
    return feito


def normalizar_rotacao(pagina, feito: dict | None = None) -> None:
    """Folha com /Rotate diferente de zero passa a ter a rotação embutida no conteúdo (/Rotate 0, mesma
    aparência). Motivo: o Pseudonimizador (1.3.0) posiciona as tarjas supondo texto horizontal no espaço da
    folha. Numa folha endireitada por /Rotate, o texto reconhecido fica vertical ou invertido nesse espaço, e
    as tarjas saíam deslocadas, deixando os dados visíveis na imagem (verificado em teste). Com a rotação
    embutida, o texto fica horizontal no espaço da folha."""
    if pagina.rotation:
        antes = pagina.rotation
        m = pagina.rotation_matrix            # espaço não girado antigo -> espaço da folha já em pé
        pagina.remove_rotation()
        if feito is not None:
            feito["rotacao_embutida"] = antes
            feito["matriz"] = tuple(m)


def coordenadas_finais(palavras: list[dict], matriz) -> None:
    """Depois de embutir a rotação, converte caixas e direção das palavras para o espaço da folha final
    (o mesmo que page.get_text("words") devolve na cópia com OCR)."""
    import pymupdf
    m = pymupdf.Matrix(matriz)
    o = pymupdf.Point(0, 0) * m
    inverso = {(1, 0): 0, (0, -1): 90, (-1, 0): 180, (0, 1): 270}
    for p in palavras:
        r = (pymupdf.Rect(p["q"]) * m).normalize()
        p["q"] = [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]
        vx, vy = _DIRECAO[p.get("d", 0)]
        e = pymupdf.Point(vx, vy) * m
        chave = (round(e.x - o.x), round(e.y - o.y))
        p["d"] = inverso.get(chave, p.get("d", 0))
