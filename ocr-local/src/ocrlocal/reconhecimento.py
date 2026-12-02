"""Reconhecimento de uma folha (roda dentro de um processo auxiliar, nunca na janela nem no servidor).

Usa o Tesseract 5 pela biblioteca tesserocr, que dá acesso à confiança de cada palavra, à detecção de
orientação (OSD) e aos modos de segmentação. O PyMuPDF só desenha a folha em pixels.

Sistema de coordenadas do resultado: espaço NÃO GIRADO da página (o mesmo de `insert_text` e de
`get_text` no PyMuPDF 1.26). Cada palavra leva também o ângulo da linha de base nesse espaço (0, 90, 180 ou
270, no sentido de `insert_text(rotate=...)`), o que permite gravar texto de carimbos verticais e de folhas
de lado na posição certa.
"""

from __future__ import annotations

import math
import re
import time
import unicodedata

from . import numeros
from .classificacao import Folha, qualidade_texto

DPI = 300
DPI_OSD = 150
DPI_NUMERO = 400
DPI_EXPRESSO = 200
MAX_PIXELS = 40_000_000          # acima disso a resolução é reduzida (folhas A2, plantas)
CONF_DESCARTE = 40               # abaixo disso a palavra não é gravada (manuscrito, assinatura, ruído)
CONF_BAIXA = 65                  # entre os dois limites a palavra é gravada e sinalizada
MARGEM_FAIXA = 0.11              # largura das faixas de margem examinadas à procura de texto vertical


class Reconhecedor:
    """Mantém as instâncias do Tesseract carregadas (carregar o modelo leva cerca de 0,3 s)."""

    def __init__(self, tessdata: str, idioma: str = "por", expresso: bool = False):
        """`expresso`: modo mais rápido. Lê uma vez, a 200 dpi, sem procurar a orientação da folha, sem reler
        margens e sem reler números em resolução maior. Folhas de lado ou invertidas saem com leitura ruim e
        aparecem no relatório como duvidosas."""
        from tesserocr import OEM, PSM, PyTessBaseAPI
        self.tessdata = tessdata
        self.idioma = idioma
        self.expresso = expresso
        self.dpi = DPI
        self.api = PyTessBaseAPI(path=tessdata, lang=idioma, psm=PSM.AUTO, oem=OEM.LSTM_ONLY)
        self.api_bloco = PyTessBaseAPI(path=tessdata, lang=idioma, psm=PSM.SINGLE_BLOCK, oem=OEM.LSTM_ONLY)
        self.api_linha = PyTessBaseAPI(path=tessdata, lang=idioma, psm=PSM.SINGLE_LINE, oem=OEM.LSTM_ONLY)
        self.api_linha.SetVariable("tessedit_char_whitelist", "0123456789.-/,")
        try:
            self.api_osd = None if expresso else PyTessBaseAPI(path=tessdata, lang="osd", psm=PSM.OSD_ONLY)
        except Exception:
            self.api_osd = None

    def fechar(self):
        for a in (self.api, self.api_bloco, self.api_linha, self.api_osd):
            try:
                a and a.End()
            except Exception:
                pass

    # ------------------------------------------------------------------ desenho e leitura

    def _desenhar(self, pagina, clip, angulo: int, dpi: int):
        import pymupdf
        clip = pymupdf.Rect(clip)
        z = dpi / 72
        if clip.width * z * clip.height * z > MAX_PIXELS:
            z = math.sqrt(MAX_PIXELS / max(1.0, clip.width * clip.height))
        m = pymupdf.Matrix(z, z).prerotate(angulo)
        pix = pagina.get_pixmap(matrix=m, clip=clip, alpha=False, colorspace=pymupdf.csRGB)
        # pixel -> espaço visível -> espaço não girado
        inv = ~m
        para_pagina = pymupdf.Matrix(1, 0, 0, 1, pix.x, pix.y) * inv * pagina.derotation_matrix
        return pix, para_pagina, round(z * 72)

    def _ler(self, api, pix, dpi: int) -> list[dict]:
        from tesserocr import RIL, iterate_level
        api.SetImageBytes(bytes(pix.samples), pix.width, pix.height, pix.n, pix.stride)
        api.SetSourceResolution(dpi)
        api.Recognize()
        it = api.GetIterator()
        palavras = []
        if it is None:
            return palavras
        bloco = linha = -1
        for w in iterate_level(it, RIL.WORD):
            if w.IsAtBeginningOf(RIL.BLOCK):
                bloco += 1
            if w.IsAtBeginningOf(RIL.TEXTLINE):
                linha += 1
            texto = w.GetUTF8Text(RIL.WORD)
            caixa = w.BoundingBox(RIL.WORD)
            if not texto or not texto.strip() or caixa is None:
                continue
            palavras.append({"t": unicodedata.normalize("NFC", texto.strip()), "c": round(w.Confidence(RIL.WORD)),
                             "px": caixa, "b": max(bloco, 0), "l": max(linha, 0)})
        # Palavra lida de lado: o Tesseract às vezes lê sozinho um bloco vertical (carimbo, folha de lado), mas
        # não informa a direção de forma confiável. Esse texto não conta na escolha da orientação e não é
        # gravado nesta passagem; o de margem é relido pela passagem de faixas, com a faixa já girada.
        for p in palavras:
            x0, y0, x1, y1 = p["px"]
            w, h = max(1, x1 - x0), max(1, y1 - y0)
            p["vert"] = (len(p["t"]) >= 3 and h > 1.3 * w) or (len(p["t"]) == 2 and h > 2.2 * w)
        verticais_linha = {}
        for p in palavras:
            if len(p["t"]) >= 2:
                verticais_linha.setdefault(p["l"], []).append(p["vert"])
        for p in palavras:
            if len(p["t"]) < 2:
                v = verticais_linha.get(p["l"])
                p["vert"] = bool(v) and sum(v) > len(v) / 2
        return palavras

    @staticmethod
    def _pontuacao(palavras: list[dict]) -> float:
        """Caracteres lidos com confiança, ponderados pela proporção de palavras frequentes do português.
        Só a confiança não basta: texto de cabeça para baixo às vezes sai com confiança alta e sem sentido."""
        # texto lido de lado não conta: a orientação boa é a que deixa o texto em pé
        boas = [p for p in palavras if len(p["t"]) >= 2 and not p.get("vert")]
        base = sum(len(p["t"]) * max(0, p["c"] - 30) for p in boas)
        q = qualidade_texto([" ".join(p["t"] for p in boas)])
        return base * (0.25 + 2.5 * min(q, 0.3))

    def _osd(self, pagina, clip) -> tuple[int | None, float]:
        """(ângulo de desenho sugerido pela OSD, confiança), ou (None, 0) se a OSD não tiver segurança."""
        if self.api_osd is None:
            return None, 0.0
        import pymupdf
        r = pymupdf.Rect(clip)
        if min(r.width, r.height) < 144:     # menos de 2 polegadas: pouca coisa para decidir
            return None, 0.0
        try:
            pix, _, dpi = self._desenhar(pagina, clip, 0, DPI_OSD)
            self.api_osd.SetImageBytes(bytes(pix.samples), pix.width, pix.height, pix.n, pix.stride)
            self.api_osd.SetSourceResolution(dpi)
            res = self.api_osd.DetectOrientationScript()
        except Exception:
            return None, 0.0
        if not res or res.get("orient_conf", 0) < 1.0:
            return None, 0.0
        # orient_deg é o giro do texto na imagem; desenhar com prerotate(360 - orient_deg) o endireita
        return (360 - int(res["orient_deg"])) % 360, float(res["orient_conf"])

    def _regiao(self, pagina, clip, permitir_giro: bool, nativas=(), psm_bloco: bool = False
                ) -> tuple[int, list[dict], int]:
        """Reconhece uma região (`clip` no espaço visível) na melhor orientação. Devolve (ângulo, palavras em
        coordenadas não giradas, dpi). As palavras sobre texto próprio não contam na escolha da orientação.

        Desempenho (1.0.1): a orientação sugerida pela detecção do Tesseract (OSD, menos de meio segundo) é lida
        uma vez só; se a leitura for aceitável, termina aí. Só quando a leitura não é aceitável as outras
        orientações são comparadas, e em resolução baixa (150 dpi); a leitura final em resolução cheia é feita
        uma única vez, na orientação vencedora. Na 1.0.0, cópias reais com confiança abaixo de 75 eram lidas
        até cinco vezes em resolução cheia."""
        api = self.api_bloco if psm_bloco else self.api
        sugerido, conf_osd = (self._osd(pagina, clip) if permitir_giro else (None, 0.0))
        primeiro = sugerido if sugerido is not None else 0

        def ler(angulo, dpi):
            pix, mat, dpi_r = self._desenhar(pagina, clip, angulo, dpi)
            palavras = self._ler(api, pix, dpi_r)
            for p in palavras:
                p["q"], p["d"] = _transformar(p["px"], mat)
            proprias = [p for p in palavras if not (nativas and _sobrepoe(p["q"], nativas))]
            confs = [p["c"] for p in proprias if len(p["t"]) >= 2 and not p.get("vert")]
            media = sum(confs) / len(confs) if confs else 0
            portugues = qualidade_texto([" ".join(p["t"] for p in proprias if not p.get("vert"))]) >= 0.05
            return {"palavras": palavras, "dpi": dpi_r, "pont": self._pontuacao(proprias), "n": len(confs),
                    "media": media, "pt": portugues}

        r = ler(primeiro, self.dpi)
        aceitavel = r["n"] >= 3 and (r["media"] >= 60 or (r["pt"] and r["media"] >= 45))
        quase_vazia = r["n"] < 3 and primeiro == 0
        # girar exige prova: OSD confiante e texto em português na leitura girada
        giro_confirmado = primeiro == 0 or (conf_osd >= 2.0 and r["pt"])
        if not permitir_giro or quase_vazia or (aceitavel and giro_confirmado):
            return self._fechar(primeiro, r)

        # leitura duvidosa: compara as quatro orientações em resolução baixa
        pontos = {a: ler(a, DPI_OSD)["pont"] for a in (0, 90, 180, 270)}
        melhor = max(pontos, key=pontos.get)
        # texto sem português (tabelas de códigos) não pode girar uma folha que está em pé
        if melhor != 0 and pontos[melhor] < 1.5 * pontos[0] + 20:
            melhor = 0
        if melhor == primeiro:
            return self._fechar(primeiro, r)
        return self._fechar(melhor, ler(melhor, self.dpi))

    @staticmethod
    def _fechar(angulo: int, r: dict) -> tuple[int, list[dict], int]:
        palavras = [p for p in r["palavras"] if not p.get("vert")]
        for p in palavras:
            p.pop("px", None)
            p.pop("vert", None)
            p["a"] = angulo
        return angulo, palavras, r["dpi"]

    # ------------------------------------------------------------------ folha

    def folha(self, pagina, folha: Folha, dpi: int | None = None) -> dict:
        import pymupdf
        t0 = time.time()
        self.dpi = min(dpi or DPI, DPI_EXPRESSO) if self.expresso else (dpi or DPI)
        inteira = folha.situacao in ("digitalizada", "ilegivel", "ocr_ruim")
        nativas = []
        if folha.situacao in ("digitalizada", "mista"):
            nativas = [pymupdf.Rect(w[:4]) for w in pagina.get_text("words")]
        palavras: list[dict] = []
        angulo_folha = 0
        dpi_usado = self.dpi
        com_tinta = 0
        for n, regiao in enumerate(folha.regioes):
            clip = pymupdf.Rect(regiao) * pagina.rotation_matrix   # não girado -> visível
            clip = clip.normalize() & pagina.rect
            if clip.is_empty or not _tem_tinta(pagina, clip, limite=0.0004):
                continue
            com_tinta += 1
            angulo, ps, dpi_usado = self._regiao(pagina, clip, permitir_giro=not self.expresso,
                                                    nativas=nativas)
            if inteira and n == 0:
                angulo_folha = angulo
            for p in ps:
                p["r"] = n
            palavras += ps
            if inteira and not self.expresso:
                palavras += self._faixas_margem(pagina, clip, angulo, ps)

        # texto próprio tem prioridade (carimbo do e-SAJ, rodapé do PJe, número de folha): item 7
        if nativas:
            palavras = [p for p in palavras if not _sobrepoe(p["q"], nativas)]

        # Confiança baixa sozinha não basta para descartar: em cópia ruidosa o Tesseract dá confiança baixa a
        # palavras certas (inclusive números). Descarta só o que, além de baixa confiança, tem forma de rabisco
        # (manuscrito, assinatura, ruído); palavra ou número plausível é mantido e contado como de baixa confiança.
        descartadas = [p for p in palavras if p["c"] < CONF_DESCARTE and not _plausivel(p["t"])]
        palavras = [p for p in palavras if p["c"] >= CONF_DESCARTE or _plausivel(p["t"])]
        # só conta como trecho ilegível o que tem tamanho de palavra; pontinhos de sujeira não geram alerta
        descartadas = [p for p in descartadas if len(p["t"]) >= 3]
        if len(descartadas) < 2:
            descartadas = []
        linhas = _ordenar(palavras)
        alertas_num = self._numeros(pagina, linhas)
        palavras = [p for l in linhas for p in l]

        confs = [p["c"] for p in palavras if len(p["t"]) >= 2]
        media = sum(confs) / len(confs) if confs else 0.0
        texto_linhas = [" ".join(p["t"] for p in l) for l in linhas]
        q = qualidade_texto(texto_linhas)
        baixas = sum(1 for p in palavras if p["c"] < CONF_BAIXA)

        return {
            "pagina": folha.indice + 1,
            "situacao": folha.situacao,
            "motivo": folha.motivo,
            "em_branco": com_tinta == 0,
            "giro_conteudo": angulo_folha,
            "palavras": palavras,
            "ilegiveis": _juntar_caixas([p["q"] for p in descartadas]),
            "numeros": alertas_num,
            "confianca_media": round(media, 1),
            "qualidade_texto": round(q, 3),
            "palavras_baixa_confianca": baixas,
            "dpi": dpi_usado,
            "segundos": round(time.time() - t0, 2),
        }

    def _faixas_margem(self, pagina, clip, angulo: int, ja_lidas: list[dict]) -> list[dict]:
        """Item 11: carimbos e textos verticais de margem dentro da imagem. Examina as duas margens laterais do
        conteúdo em pé (onde ficam os carimbos verticais); onde há tinta de texto e o OCR principal não leu nada
        com segurança, lê a faixa nos dois sentidos ao longo dela. Bordas escuras de digitalização (sombra do
        scanner) não disparam releitura."""
        import pymupdf
        r = pymupdf.Rect(clip)
        fx, fy = r.width * MARGEM_FAIXA, r.height * MARGEM_FAIXA
        faixas = {
            "esq": (pymupdf.Rect(r.x0, r.y0, r.x0 + fx, r.y1), (90, 270)),
            "dir": (pymupdf.Rect(r.x1 - fx, r.y0, r.x1, r.y1), (90, 270)),
            "sup": (pymupdf.Rect(r.x0, r.y0, r.x1, r.y0 + fy), (0, 180)),
            "inf": (pymupdf.Rect(r.x0, r.y1 - fy, r.x1, r.y1), (0, 180)),
        }
        laterais = ("esq", "dir") if angulo in (0, 180) else ("sup", "inf")
        novas = []
        for _nome, (faixa, angulos) in faixas.items():
            if _nome not in laterais:
                continue
            faixa_np = faixa * pagina.derotation_matrix
            seguras = [p for p in ja_lidas if p["c"] >= 60 and pymupdf.Rect(p["q"]).intersects(faixa_np)]
            if len(seguras) >= 3 or not _tem_tinta(pagina, faixa) or _tem_tinta(pagina, faixa, limite=0.20):
                continue
            melhor = None
            for a in angulos:
                if a == angulo:
                    continue
                pix, mat, dpi = self._desenhar(pagina, faixa, a, self.dpi)
                ps = self._ler(self.api_bloco, pix, dpi)
                pont = self._pontuacao(ps)
                if melhor is None or pont > melhor[0]:
                    melhor = (pont, ps, mat, a)
            if not melhor or melhor[0] < 200:
                continue
            for p in melhor[1]:
                if p["c"] < 55 or p.get("vert"):
                    continue
                p.pop("vert", None)
                p["q"], p["d"] = _transformar(p.pop("px"), melhor[2])
                p["a"] = melhor[3]
                p["r"] = -1
                if not any(_iou(p["q"], o["q"]) > 0.3 for o in ja_lidas + novas):
                    novas.append(p)
        return novas

    def _numeros(self, pagina, linhas: list[list[dict]]) -> list[dict]:
        """Item 9: corrige confusões em contexto numérico, junta grupos separados e valida CPF, CNPJ e processo.
        Altera as palavras no lugar. Devolve os números que continuam sem fechar o dígito verificador."""
        alertas = []
        for linha in linhas:
            for p in linha:
                novo = numeros.corrigir_palavra(p["t"])
                if novo != p["t"]:
                    p.setdefault("orig", p["t"])
                    p["t"] = novo
            # junção de pedaços vizinhos ("123.456." + "789-09")
            i = 0
            while i < len(linha) - 1:
                a, b = linha[i], linha[i + 1]
                if a.get("d", 0) == b.get("d", 0) and _vizinhas(a, b) and numeros.pode_juntar(a["t"], b["t"]):
                    a.setdefault("orig", a["t"])
                    a["orig"] = a["orig"] + " " + b.get("orig", b["t"])
                    a["t"] = a["t"] + b["t"]
                    a["q"] = _uniao(a["q"], b["q"])
                    a["c"] = min(a["c"], b["c"])
                    del linha[i + 1]
                    continue
                i += 1
            for p in linha:
                ch = numeros.chassi(p["t"])
                if ch:
                    if ch[0] != p["t"]:
                        p.setdefault("orig", p["t"])
                        p["t"] = ch[0]
                    if ch[1]:
                        p["f"] = "chassi_suspeito"
                        alertas.append({"tipo": "CHASSI", "texto": p["t"], "caixa": [round(v, 1) for v in p["q"]]})
                    continue
                c = numeros.classificar_numero(p["t"])
                if c and c[1]:
                    padrao = numeros.padronizar(p["t"])
                    if padrao != p["t"]:
                        p.setdefault("orig", p["t"])
                        p["t"] = padrao
                    continue
                if not c:
                    continue
                corrigido = numeros.corrigir_por_validacao(p["t"]) or (
                    None if self.expresso else self._reler_numero(pagina, p))
                if corrigido:
                    p.setdefault("orig", p["t"])
                    p["t"] = numeros.padronizar(corrigido)
                    continue
                p["f"] = "numero_invalido"
                alertas.append({"tipo": c[0], "texto": p["t"], "caixa": [round(v, 1) for v in p["q"]]})
        return alertas

    def _reler_numero(self, pagina, p: dict) -> str | None:
        """Relê a caixa da palavra em resolução maior, só com dígitos e pontuação; aceita se fechar o dígito."""
        import pymupdf
        try:
            caixa = pymupdf.Rect(p["q"]) * pagina.rotation_matrix   # não girado -> visível
            folga = caixa.height * 0.25
            caixa = pymupdf.Rect(caixa.x0 - folga, caixa.y0 - folga, caixa.x1 + folga, caixa.y1 + folga) & pagina.rect
            angulo = p.get("a", 0)
            pix, _, dpi = self._desenhar(pagina, caixa, angulo, DPI_NUMERO)
            self.api_linha.SetImageBytes(bytes(pix.samples), pix.width, pix.height, pix.n, pix.stride)
            self.api_linha.SetSourceResolution(dpi)
            texto = (self.api_linha.GetUTF8Text() or "").strip().replace(" ", "")
        except Exception:
            return None
        c = numeros.classificar_numero(texto)
        return texto if c and c[1] else None


# --------------------------------------------------------------------------- geometria


def _transformar(px_box, mat) -> tuple[list[float], int]:
    """Caixa em pixels -> (caixa no espaço não girado, ângulo da linha de base para insert_text)."""
    import pymupdf
    x0, y0, x1, y1 = px_box
    pts = [pymupdf.Point(x, y) * mat for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    caixa = pymupdf.Rect(min(p.x for p in pts), min(p.y for p in pts), max(p.x for p in pts), max(p.y for p in pts))
    # direção da linha de base (eixo x do desenho) no espaço não girado
    o = pymupdf.Point(0, 0) * mat
    e = pymupdf.Point(1, 0) * mat
    dx, dy = e.x - o.x, e.y - o.y
    ang = round(math.degrees(math.atan2(dy, dx))) % 360
    # insert_text(rotate=R): R=0 -> (1,0); R=90 -> (0,-1); R=180 -> (-1,0); R=270 -> (0,1)
    tabela = {0: 0, 270: 90, 180: 180, 90: 270}
    d = tabela.get(int(round(ang / 90.0)) * 90 % 360, 0)
    return [round(caixa.x0, 2), round(caixa.y0, 2), round(caixa.x1, 2), round(caixa.y1, 2)], d


def _angulo_visivel(d: int, rotacao: int) -> int:
    return (d + rotacao) % 360


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    if not inter:
        return 0.0
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _sobrepoe(q, nativas) -> bool:
    """Palavra do OCR que coincide com texto próprio da folha (centro dentro da caixa ou 40% de área)."""
    cx, cy = (q[0] + q[2]) / 2, (q[1] + q[3]) / 2
    area = max(1e-6, (q[2] - q[0]) * (q[3] - q[1]))
    for n in nativas:
        if n.x0 - 2 <= cx <= n.x1 + 2 and n.y0 - 2 <= cy <= n.y1 + 2:
            return True
        ix = max(0.0, min(q[2], n.x1) - max(q[0], n.x0))
        iy = max(0.0, min(q[3], n.y1) - max(q[1], n.y0))
        if ix * iy / area > 0.4:
            return True
    return False


_VOGAIS = set("aeiouáéíóúâêôãõàAEIOUÁÉÍÓÚÂÊÔÃÕÀ")


def _plausivel(t: str) -> bool:
    """Forma de palavra do português ou de número de documento (não garante que a leitura esteja certa)."""
    nucleo = t.strip(".,;:!?()[]\"'«»“”-–—")
    if not nucleo:
        return False
    if re.fullmatch(r"[\d.,/\-–()]+", nucleo):
        return sum(c.isdigit() for c in nucleo) >= 2
    if re.fullmatch(r"[A-Za-zÀ-ÿ]+(?:-[A-Za-zÀ-ÿ]+)*", nucleo):
        return len(nucleo) == 1 and nucleo.lower() in "aeoé" or (len(nucleo) >= 2 and any(c in _VOGAIS for c in nucleo))
    # mistura de letras e dígitos (placa, chassi, código): aceita se tiver poucos símbolos
    return sum(c.isalnum() for c in nucleo) >= 0.85 * len(nucleo) and len(nucleo) >= 3


def _uniao(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _vizinhas(a, b) -> bool:
    """Palavras na mesma linha com espaço pequeno entre elas (espaço indevido do OCR)."""
    qa, qb = a["q"], b["q"]
    if a.get("d", 0) in (0, 180):
        altura = max(qa[3] - qa[1], qb[3] - qb[1])
        vao = max(qb[0] - qa[2], qa[0] - qb[2])
    else:
        altura = max(qa[2] - qa[0], qb[2] - qb[0])
        vao = max(qb[1] - qa[3], qa[1] - qb[3])
    return vao < 0.9 * altura


def _juntar_caixas(caixas: list) -> list:
    """Agrupa caixas de palavras descartadas em trechos (para o relatório), sem o texto."""
    grupos: list[list[float]] = []
    for q in sorted(caixas, key=lambda c: (c[1], c[0])):
        for g in grupos:
            if q[0] <= g[2] + 20 and q[2] >= g[0] - 20 and q[1] <= g[3] + 8 and q[3] >= g[1] - 8:
                g[:] = _uniao(g, q)
                break
        else:
            grupos.append(list(q))
    return [[round(v, 1) for v in g] for g in grupos]


def _tem_tinta(pagina, faixa, limite: float = 0.008) -> bool:
    import pymupdf
    try:
        pix = pagina.get_pixmap(matrix=pymupdf.Matrix(50 / 72, 50 / 72), clip=faixa, colorspace=pymupdf.csGRAY,
                                alpha=False)
    except Exception:
        return False
    amostras = pix.samples
    if not amostras:
        return False
    escuros = sum(1 for b in amostras if b < 160)
    return escuros / len(amostras) > limite


def _ordenar(palavras: list[dict]) -> list[list[dict]]:
    """Item 10: ordem de leitura. Agrupa as palavras em linhas visuais. Duas colunas de texto corrido lado a
    lado (blocos altos e paralelos do Tesseract) são lidas coluna por coluna; formulários, tabelas e telas
    de sistema são lidos linha por linha, da esquerda para a direita, para que rótulo e valor fiquem juntos."""
    if not palavras:
        return []
    grupos: dict[tuple, list[dict]] = {}
    for p in palavras:
        grupos.setdefault((p.get("r", 0), p["d"], p["b"], p["l"]), []).append(p)
    linhas = list(grupos.values())

    def eixo(l):
        # coordenadas ao longo e através da linha, no sentido de leitura
        d = l[0]["d"]
        q = _uniao_lista([p["q"] for p in l])
        if d == 0:
            return q[1], q[3], q[0]
        if d == 180:
            return -q[3], -q[1], -q[2]
        if d == 90:       # texto subindo: leitura de baixo para cima; linhas seguintes à direita
            return q[0], q[2], -q[3]
        return -q[2], -q[0], q[1]  # 270: texto descendo

    for l in linhas:
        l.sort(key=lambda p: eixo([p])[2])

    # colunas de texto corrido: dois ou mais blocos com 6+ linhas lado a lado
    blocos: dict[tuple, list] = {}
    for l in linhas:
        blocos.setdefault((l[0].get("r", 0), l[0]["d"], l[0]["b"]), []).append(l)
    altos = [b for b in blocos.values() if len(b) >= 6]
    colunas = False
    for i in range(len(altos)):
        for j in range(i + 1, len(altos)):
            qa = _uniao_lista([p["q"] for l in altos[i] for p in l])
            qb = _uniao_lista([p["q"] for l in altos[j] for p in l])
            sobre_v = min(qa[3], qb[3]) - max(qa[1], qb[1])
            lado = qa[2] <= qb[0] + 5 or qb[2] <= qa[0] + 5
            if lado and sobre_v > 0.7 * min(qa[3] - qa[1], qb[3] - qb[1]):
                colunas = True
    if colunas:
        return linhas   # ordem do Tesseract: bloco a bloco

    # linhas visuais: junta linhas do Tesseract que estão na mesma altura (rótulo e valor em blocos distintos)
    por_dir: dict[int, list] = {}
    for l in linhas:
        por_dir.setdefault(l[0]["d"], []).append(l)
    resultado = []
    for d in sorted(por_dir, key=lambda x: (x != 0, x)):
        ls = sorted(por_dir[d], key=lambda l: eixo(l)[0])
        faixas: list[list] = []
        for l in ls:
            a0, a1, _ = eixo(l)
            meio = (a0 + a1) / 2
            for f in faixas:
                f0, f1 = f[0], f[1]
                if f0 <= meio <= f1:
                    f[2].append(l)
                    f[0], f[1] = min(f0, a0), max(f1, a1)
                    break
            else:
                faixas.append([a0, a1, [l]])
        for f in faixas:
            juntas = sorted((p for l in f[2] for p in l), key=lambda p: eixo([p])[2])
            resultado.append(juntas)
    return resultado


def _uniao_lista(qs):
    return [min(q[0] for q in qs), min(q[1] for q in qs), max(q[2] for q in qs), max(q[3] for q in qs)]
