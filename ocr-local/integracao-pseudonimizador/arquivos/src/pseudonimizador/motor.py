"""Motor de pseudonimização: extração, detecção, agrupamento, marcadores e substituição."""

from __future__ import annotations

import hashlib
import os
import re
import sys
import time
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from . import detectores as det
from . import forense
from . import nomes
from . import normalizacao
from . import papeis
from .detectores import Achado

Progresso = Callable[[float, str], None]


class Cancelado(Exception):
    pass


# ---------------------------------------------------------------------------
# Normalização que preserva o comprimento (posições continuam válidas)
# ---------------------------------------------------------------------------

def normalizar(texto: str) -> str:
    """Maiúsculas e sem acento, com o mesmo comprimento do original (hífens e espaços especiais unificados)."""
    saida = []
    for c in normalizacao.unificar(texto):
        d = unicodedata.normalize("NFD", c)
        base = "".join(x for x in d if unicodedata.category(x) != "Mn") or c
        u = base.upper()
        saida.append(u[0] if u else c)
    return "".join(saida)


_ALNUM = re.compile(r"[0-9A-Z]+")


# ---------------------------------------------------------------------------
# Documento
# ---------------------------------------------------------------------------

@dataclass
class Documento:
    caminho: str
    nome_arquivo: str
    sha256: str
    paginas: list[str]
    metadados: dict

    @property
    def n_paginas(self) -> int:
        return len(self.paginas)


def sha256_arquivo(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


LIMITE_PAGINAS = 10000
PAGINAS_AVISO = 5000


def contar_paginas(caminho: str) -> int:
    import pymupdf
    with pymupdf.open(caminho) as d:
        return d.page_count


def extrair(caminho: str, progresso: Progresso | None = None, cancelar: Callable[[], bool] | None = None) -> Documento:
    import pymupdf
    paginas: list[str] = []
    with pymupdf.open(caminho) as d:
        if d.needs_pass:
            raise ValueError("O PDF está protegido por senha. Remova a proteção antes de usar o programa.")
        total = d.page_count
        if total > LIMITE_PAGINAS:
            raise ValueError(f"O PDF tem {total} páginas. O limite do programa é {LIMITE_PAGINAS}. "
                             "Divida o arquivo em partes (veja a Ajuda, seção 'PDFs muito grandes').")
        meta = dict(d.metadata or {})
        # PDF vindo do OCR Local: o cofre identifica o documento pelo hash do ORIGINAL (sem OCR), para que
        # reprocessar o original, com ou sem OCR, mantenha os mesmos marcadores
        from .ocr_local import vinculo
        sha_original = vinculo(d)
        for i, pg in enumerate(d):
            if cancelar and cancelar():
                raise Cancelado()
            t = pg.get_text("text").replace("\x00", "")
            t, situacao = _tratar_ilegivel(pg, t)
            pares = _pares_formulario(pg)
            if pares:
                meta.setdefault("_formulario", {})[i + 1] = pares
            if situacao:
                meta.setdefault("_ilegiveis" if situacao == "ilegivel" else "_ocr_auto", []).append(i + 1)
            paginas.append(t)
            if progresso and (i % 20 == 0 or i == total - 1):
                progresso((i + 1) / total, f"Lendo página {i + 1} de {total}")
    sha_arquivo = sha256_arquivo(caminho)
    if sha_original and sha_original != sha_arquivo:
        meta["_vinculo_ocr"] = {"sha256_original": sha_original, "sha256_arquivo": sha_arquivo}
    return Documento(caminho, os.path.basename(caminho), sha_original or sha_arquivo, paginas, meta)


# símbolos que não aparecem em texto jurídico comum (§, º, ª, °, « » ficam de fora)
_SIMBOLOS = re.compile(r"[\[\]\\^`{}~¡¢£¤¥¦¨©¬®¯±²³´µ¶¸¹¼½¾¿×÷]")


def linha_ilegivel(linha: str) -> bool:
    """Linha com codificação de fonte quebrada (texto "cifrado" como "Xfe]]o VeTY]VT" ou "EFGHIJKILIJ...")."""
    if len(linha) < 15:
        return False
    visiveis = [c for c in linha if not c.isspace()]
    if sum(c.isalpha() for c in visiveis) < 0.5 * len(visiveis):
        return False  # linhas de sublinhado, tabelas de números, códigos de barras
    from .ocr import _qualidade
    if _qualidade([linha]) >= 0.02:
        return False
    # palavra cifrada típica: mais de 30 letras seguidas, sem pontuação, dígitos ou "@" (e-mails e endereços de
    # internet longos não contam)
    longas = [w for w in linha.split() if len(w) > 30 and w.isalpha()]
    return len(_SIMBOLOS.findall(linha)) / len(linha) > 0.04 or bool(longas)


def _tratar_ilegivel(pagina, texto: str) -> tuple[str, str]:
    """Páginas com trechos ilegíveis: se boa parte da página estiver cifrada e o OCR estiver disponível, o texto
    da página é obtido por OCR da imagem (situação "ocr"); senão os trechos ilegíveis são trocados por um aviso
    (situação "ilegivel"), para não enviarem à IA um texto que ainda pode ser decifrado."""
    linhas = texto.split("\n")
    ruins = [l for l in linhas if linha_ilegivel(l)]
    if not ruins:
        return texto, ""
    if sum(map(len, ruins)) > 0.25 * max(1, len(texto)):
        try:
            from .ocr import IDIOMA, DPI, pasta_tessdata
            tess = pasta_tessdata()
            if tess:
                tp = pagina.get_textpage_ocr(flags=0, language=IDIOMA, dpi=DPI, full=True, tessdata=str(tess))
                return pagina.get_text("text", textpage=tp), "ocr"
        except Exception:  # noqa: BLE001
            pass
    return "\n".join("[TRECHO ILEGÍVEL]" if linha_ilegivel(l) else l for l in linhas), "ilegivel"


# Rótulos de formulário (ficha cadastral, proposta, contrato) e a categoria do valor que acompanham
_ROTULOS_FORM = {
    "ENDERECO": "ENDERECO", "ENDERECO RESIDENCIAL": "ENDERECO", "ENDERECO COMERCIAL": "ENDERECO", "LOGRADOURO": "ENDERECO",
    "BAIRRO": "ENDERECO", "BAIRRO/DISTRITO": "ENDERECO", "COMPLEMENTO": "ENDERECO",
    "NATURALIDADE": "QUALIFICACAO", "PROFISSAO": "QUALIFICACAO", "OCUPACAO": "QUALIFICACAO", "CARGO": "QUALIFICACAO",
    "RENDA": "QUALIFICACAO", "RENDA MENSAL": "QUALIFICACAO", "SALARIO": "QUALIFICACAO", "PATRIMONIO": "QUALIFICACAO",
    "ESTADO CIVIL": "QUALIFICACAO", "SEXO": "QUALIFICACAO", "TEMPO DE SERVICO": "QUALIFICACAO",
    "TEMPO SERVICO": "QUALIFICACAO", "TEMPO RESIDENCIA": "QUALIFICACAO", "TEMPO DE RESIDENCIA": "QUALIFICACAO",
    "EMPREGADOR": "QUALIFICACAO", "EMPRESA ONDE TRABALHA": "QUALIFICACAO", "LOCAL DE TRABALHO": "QUALIFICACAO",
    "NOME": "PESSOA", "NOME COMPLETO": "PESSOA", "FILIACAO (PAI)": "PESSOA", "FILIACAO (MAE)": "PESSOA",
    "NOME DA MAE": "PESSOA", "NOME DO PAI": "PESSOA", "CONJUGE": "PESSOA", "NOME DO CONJUGE": "PESSOA",
    "CHASSI": "CHASSI", "PLACA": "PLACA", "RENAVAM": "RENAVAM", "VEICULO": "VEICULO", "MARCA/MODELO": "VEICULO",
    "IDENTIDADE": "RG", "RG": "RG", "CPF": "CPF", "CPF/CNPJ": "CPF", "E-MAIL": "EMAIL", "EMAIL": "EMAIL", "CEP": "CEP",
    "TELEFONE": "TELEFONE", "TELEFONE CELULAR": "TELEFONE", "TELEFONE RESIDENCIAL": "TELEFONE", "CELULAR": "TELEFONE",
    "DATA NASCIMENTO": "DATA_NASCIMENTO", "DATA DE NASCIMENTO": "DATA_NASCIMENTO", "AGENCIA": "CONTA_BANCARIA",
    "CONTA": "CONTA_BANCARIA", "CONTA CORRENTE": "CONTA_BANCARIA",
    "RENDA MENSAL / FATURAMENTO": "QUALIFICACAO", "OUTROS RENDIMENTOS": "QUALIFICACAO",
    "RENDIMENTOS DO CONJUGE": "QUALIFICACAO", "TEMPO SERVICO (ANO / MES)": "QUALIFICACAO", "TIPO PROFISSIONAL": "QUALIFICACAO",
    "ANO FABRICACAO ANO MODELO": "VEICULO", "COR": "VEICULO", "NUMERO DO CHASSI": "CHASSI",
}

_CABECALHO_FORM = frozenset("DADOS REFERENCIAS CLIENTE CONJUGE TELEFONES ENDERECO NOME FILIACAO ASSINATURA ATENCAO "
                            "PROFISSIONAIS PESSOAIS COMERCIAL RESIDENCIAL".split())


def _valor_valido(cat: str, valor: str) -> bool:
    """Confere se o valor pego pela posição tem a forma esperada para a categoria do rótulo."""
    v = valor.strip()
    d = re.sub(r"\D", "", v)
    if v.endswith(":") or len(v.strip("*.-/ ")) < 2:
        return False
    if any(t in _CABECALHO_FORM for t in nomes.chave(v).split()):
        return False
    if len(v.split()) == 1 and nomes.chave(v) in forense.VOCABULARIO:
        return False  # palavra comum de formulário ("Contrato"), não um dado
    regras = {"CPF": len(d) in (11, 14), "CEP": len(d) == 8, "EMAIL": "@" in v, "TELEFONE": 8 <= len(d) <= 13,
              "DATA_NASCIMENTO": bool(re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", v)), "RG": len(d) >= 5,
              "PLACA": len(re.sub(r"[^0-9A-Za-z]", "", v)) == 7, "CHASSI": len(re.sub(r"[^0-9A-Za-z]", "", v)) == 17,
              "RENAVAM": len(d) >= 9, "CONTA_BANCARIA": len(d) >= 3, "PESSOA": nomes.nome_plausivel(v),
              "ENDERECO": any(c.isalpha() for c in v), "VEICULO": len(v) >= 3,
              "QUALIFICACAO": len(v) >= 3 and v.upper() not in ("Nº", "N/A", "NAO", "SIM")}
    return regras.get(cat, True)


def _pares_formulario(pagina) -> list[tuple[str, str]]:
    """Em fichas e propostas, o texto extraído traz os rótulos num bloco e os valores em outro, e a associação se
    perde. Aqui ela é refeita pela posição na página: o valor é a linha logo abaixo do rótulo (mesma coluna) ou o
    texto à direita do rótulo terminado em dois-pontos. Só vale para páginas com pelo menos cinco rótulos."""
    linhas = []
    for b in pagina.get_text("dict").get("blocks", []):
        for l in b.get("lines", []):
            t = " ".join("".join(s["text"] for s in l.get("spans", [])).split())
            if t and abs(l.get("dir", (1, 0))[0]) > 0.5:
                linhas.append((l["bbox"], t))
    rotulos = [(bb, t, _ROTULOS_FORM[nomes.chave(t.rstrip(":"))]) for bb, t in linhas
               if nomes.chave(t.rstrip(":")) in _ROTULOS_FORM]
    if len(rotulos) < 5:
        return []
    pares = []
    for bb, t, cat in rotulos:
        melhor = None
        for bv, tv in linhas:
            if tv == t or nomes.chave(tv.rstrip(":")) in _ROTULOS_FORM or len(tv.strip("*. ")) < 2:
                continue
            abaixo = 2 <= bv[1] - bb[3] <= 14 and abs(bv[0] - bb[0]) <= 18
            direita = t.endswith(":") and abs(bv[1] - bb[1]) <= 3 and 0 <= bv[0] - bb[2] <= 120
            if abaixo or direita:
                dist = abs(bv[1] - bb[3]) + abs(bv[0] - bb[0]) / 10
                if melhor is None or dist < melhor[0]:
                    melhor = (dist, tv)
        if melhor and _valor_valido(cat, melhor[1]):
            pares.append((cat, melhor[1]))
    return pares


def paginas_sem_texto(doc: Documento) -> list[int]:
    """Folhas que são imagem sem texto reconhecido, inclusive as que só têm o carimbo do e-SAJ, o número da
    folha ou o rodapé de assinatura como texto (até a 1.3.0, essas contavam como "com texto")."""
    try:
        from .classificacao_folhas import classificar_documento
        from .ocr_local import folhas_em_branco
        brancas = folhas_em_branco(doc.caminho)
        return [f.indice + 1 for f in classificar_documento(doc.caminho)
                if f.situacao in ("digitalizada", "mista", "ocr_ruim") and f.indice + 1 not in brancas]
    except Exception:  # noqa: BLE001
        return [i + 1 for i, p in enumerate(doc.paginas) if len(p.strip()) < 20]


# ---------------------------------------------------------------------------
# Modelo de linguagem (spaCy)
# ---------------------------------------------------------------------------

_NLP = None


def raiz_programa() -> Path:
    return Path(__file__).resolve().parents[2]


def caminho_modelo() -> Path | None:
    candidatos = []
    if os.environ.get("PSEUDO_MODELO"):
        candidatos.append(Path(os.environ["PSEUDO_MODELO"]))
    candidatos.append(raiz_programa() / "modelo")
    candidatos.append(Path(sys.prefix) / "modelo")
    for base in candidatos:
        if base.is_dir():
            if (base / "config.cfg").exists():
                return base
            for sub in sorted(base.glob("**/config.cfg")):
                return sub.parent
    try:
        import pt_core_news_md  # noqa: F401
        return Path(pt_core_news_md.__file__).parent
    except Exception:
        return None


def carregar_modelo():
    global _NLP
    if _NLP is None:
        import warnings
        import spacy
        warnings.filterwarnings("ignore", message=r".*\[W095\].*")
        caminho = caminho_modelo()
        if caminho is None:
            raise RuntimeError("Modelo de linguagem não encontrado. Reinstale o programa.")
        _NLP = spacy.load(str(caminho), exclude=["parser", "lemmatizer", "attribute_ruler", "morphologizer", "senter"])
        _NLP.max_length = 3_000_000
    return _NLP


def detectar_nomes_modelo(paginas: list[str], progresso: Progresso | None, cancelar, ini: float, fim: float) -> list[list[Achado]]:
    nlp = carregar_modelo()
    convertidas = (nomes.para_grafia_de_nome(p) for p in paginas)
    resultado: list[list[Achado]] = []
    total = len(paginas)
    for i, d in enumerate(nlp.pipe(convertidas, batch_size=16)):
        if cancelar and cancelar():
            raise Cancelado()
        original = paginas[i]
        achados = []
        for e in d.ents:
            if e.label_ != "PER":
                continue
            bruto = original[e.start_char:e.end_char]
            aparado = nomes.aparar_nome(bruto.replace("\n", " "))
            if not aparado or not nomes.nome_plausivel(aparado):
                continue
            padrao = r"\s+".join(re.escape(w) for w in aparado.split())
            m = re.compile(padrao).search(original, e.start_char, e.end_char + 1)
            if not m:
                continue
            conf = 0.75 if len(aparado.split()) >= 2 else 0.5
            achados.append(Achado(m.start(), m.end(), "PESSOA", m.group(0), conf, "modelo", i + 1))
        resultado.append(achados)
        if progresso and (i % 10 == 0 or i == total - 1):
            progresso(ini + (fim - ini) * (i + 1) / total, f"Reconhecendo nomes: página {i + 1} de {total}")
    return resultado


# ---------------------------------------------------------------------------
# Entidades (grupos de ocorrências de um mesmo dado)
# ---------------------------------------------------------------------------

@dataclass
class Entidade:
    id: int
    categoria: str
    valor: str                    # texto usado na reinserção
    formas: list[str]             # todas as grafias que serão substituídas
    papel: str = "PESSOA"         # só para categoria PESSOA
    selecionado: bool = True
    origem: str = ""
    confianca: float = 0.0
    obs: str = ""
    ocorrencias: int = 0
    primeira: tuple[int, int] = (10**9, 0)
    contextos: list[str] = field(default_factory=list)
    marcador: str = ""
    papel_manual: bool = False
    novo: bool = False
    variacao: str = ""            # "CORRETO" / "INFORMADO": distingue dados quase iguais (ex.: dígito a mais)
    par: int = 0                  # identifica o par correto/informado (mesmo número nos dois marcadores)

    def rotulo(self) -> str:
        base = (self.papel or "PESSOA") if self.categoria == "PESSOA" else self.categoria
        return f"{base}_{self.variacao}" if self.variacao else base

    def para_dict(self) -> dict:
        d = asdict(self)
        d["primeira"] = list(self.primeira)
        return d

    @staticmethod
    def de_dict(d: dict) -> "Entidade":
        d = dict(d)
        d["primeira"] = tuple(d.get("primeira", (10**9, 0)))
        campos = Entidade.__dataclass_fields__
        return Entidade(**{k: v for k, v in d.items() if k in campos})


_CATS_NUMERICAS = {"CPF", "CNPJ", "PIS", "CNS", "TITULO_ELEITOR", "CNH", "RENAVAM", "PROCESSO", "CEP", "CARTAO",
                   "CONTRATO", "PROTOCOLO", "CHASSI", "CODIGO_BARRAS", "NUMERO", "CONTA_BANCARIA", "RG", "MATRICULA",
                   "PROCEDIMENTO"}
# Categorias localizadas com separadores flexíveis ("123.456.789-09", "12345678909", "123 456 789 09",
# "123.456.789-⏎09" são a mesma ocorrência)
CATS_FLEXIVEIS = _CATS_NUMERICAS | {"TELEFONE", "PLACA", "OAB"}

_MES = {m: i for i, m in enumerate(("janeiro fevereiro março abril maio junho julho agosto setembro outubro "
                                    "novembro dezembro").split(), 1)}
_MES["marco"] = 3


def data_iso(texto: str) -> str | None:
    t = normalizacao.unificar(texto).lower().replace("º", "")
    m = re.fullmatch(r"\s*(\d{1,2})\s+de\s+([a-zç]+)\s+de\s+(\d{4})\s*", t)
    if m and m.group(2) in _MES:
        return f"{m.group(3)}-{_MES[m.group(2)]:02d}-{int(m.group(1)):02d}"
    m = re.fullmatch(r"\s*(\d{1,2})[/.](\d{1,2})[/.](\d{4})\s*", t)
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return None


_MERCOSUL = "ABCDEFGHIJ"


def placa_canonica(texto: str) -> str:
    """Forma Mercosul em maiúsculas. Converte a placa antiga (ABC1234 → ABC1C34) e corrige a confusão de leitura
    do quinto caractere entre I, l e 1."""
    a = re.sub(r"[^0-9A-Za-z]", "", texto).upper()
    if len(a) != 7:
        return a
    quinto = a[4]
    if quinto == "L" and texto.replace("-", "").replace(" ", "")[4:5] == "l":
        quinto = "I"
    if quinto.isdigit():
        quinto = _MERCOSUL[int(quinto)]
    return a[:4] + quinto + a[5:]


def nucleo_empresa(texto: str) -> list[str]:
    """Palavras que distinguem a empresa ("BANCO EXEMPLO S.A." → ["EXEMPLO"])."""
    from .detectores import GENERICOS_EMPRESA
    return [p for p in re.split(r"[\s,./\-–()]+", nomes.chave(texto)) if p and p not in GENERICOS_EMPRESA]


def chave_agrupamento(cat: str, texto: str) -> str:
    if cat == "DATA":
        return cat + ":" + (data_iso(texto) or nomes.chave(texto))
    if cat == "PLACA":
        return cat + ":" + placa_canonica(texto)
    if cat == "VEICULO":
        return cat + ":" + (_chave_veiculo(texto) or nomes.chave(texto))
    if cat == "HORA":
        return cat + ":" + re.sub(r"[^0-9:]", "", texto.replace("h", ":")).strip(":")
    if cat == "EMPRESA":
        n = nucleo_empresa(texto)
        return cat + ":" + (n[0] if n else nomes.chave(texto))
    if cat in _CATS_NUMERICAS:
        return cat + ":" + re.sub(r"[^0-9A-Za-z]", "", texto).upper()
    if cat == "TELEFONE":
        d = re.sub(r"\D", "", texto)
        return cat + ":" + d[-8:]
    if cat == "EMAIL":
        return cat + ":" + texto.lower()
    return cat + ":" + nomes.chave(texto)


def variantes(cat: str, texto: str) -> list[str]:
    """Grafias equivalentes do mesmo dado (com e sem pontuação)."""
    v = {texto}
    d = re.sub(r"\D", "", texto)
    if cat == "CPF" and len(d) == 11:
        v |= {d, f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"}
    elif cat == "CNPJ":
        a = re.sub(r"[^0-9A-Za-z]", "", texto).upper()
        if len(a) == 14:
            v |= {a, f"{a[:2]}.{a[2:5]}.{a[5:8]}/{a[8:12]}-{a[12:]}"}
    elif cat == "PROCESSO" and len(d) == 20:
        v |= {d, f"{d[:7]}-{d[7:9]}.{d[9:13]}.{d[13]}.{d[14:16]}.{d[16:]}"}
    elif cat == "CEP" and len(d) == 8:
        v |= {d, f"{d[:5]}-{d[5:]}", f"{d[:2]}.{d[2:5]}-{d[5:]}"}
    elif cat == "PIS" and len(d) == 11:
        v |= {d, f"{d[:3]}.{d[3:8]}.{d[8:10]}-{d[10]}"}
    elif cat == "TELEFONE" and len(d) >= 8:
        loc = d[-9:] if len(d) >= 11 or (len(d) == 9) else d[-8:]
        v |= {f"{loc[:-4]}-{loc[-4:]}", loc}
    elif cat == "CONTA_BANCARIA":
        m = re.search(r"(?i)conta\D{0,12}(\d[\d.]{3,14}(?:-[\dXx])?)", texto)
        if m:
            v.add(m.group(1))
            base = m.group(1).split("-")[0]
            if len(re.sub(r"\D", "", base)) >= 5:
                v.add(base)
    elif cat == "DATA":
        iso = data_iso(texto)
        if iso:
            a, m, dd = iso.split("-")
            nome_mes = [k for k, n in _MES.items() if n == int(m) and k != "marco"][0]
            v |= {f"{dd}/{m}/{a}", f"{int(dd)}/{int(m)}/{a}", f"{dd}.{m}.{a}", f"{dd} de {nome_mes} de {a}",
                  f"{int(dd)} de {nome_mes} de {a}", f"{int(dd)}º de {nome_mes} de {a}"}
    elif cat == "PLACA":
        c = placa_canonica(texto)
        if len(c) == 7:
            antiga = c[:4] + (str(_MERCOSUL.index(c[4])) if c[4] in _MERCOSUL else c[4]) + c[5:]
            v |= {c, antiga, f"{antiga[:3]}-{antiga[3:]}", c[:4] + "l" + c[5:] if c[4] == "I" else c}
    elif cat == "EMPRESA":
        sem_sufixo = re.sub(r"[\s,\-–]*(?:S\.\s?A\.?|S/A|S\.A|\bSA|LTDA\.?|Ltda\.?|EIRELI|Eireli|EPP|S/S)\s*$", "", texto).strip()
        if len(sem_sufixo) >= 3:
            v.add(sem_sufixo)
        nuc = nucleo_empresa(texto)
        palavras = sem_sufixo.split()
        if nuc and palavras and nomes.chave(palavras[0]) == nuc[0] and len(palavras) >= 2:
            v.add(" ".join(palavras[:2]))  # "BV Financeira"
        for n in nuc:
            if len(n) >= 4:
                v.add(n.title())  # "Exemplo", "Alfa"
    return sorted(v, key=len, reverse=True)


# ---------------------------------------------------------------------------
# Localizador de ocorrências (rápido para documentos longos)
# ---------------------------------------------------------------------------

OBS_FORENSE = "expressão jurídica, não parece nome"


def expressoes_forenses(entidades: Iterable[Entidade]) -> list[str]:
    """Grafias das expressões jurídicas que o usuário manteve desmarcadas. Funcionam como termos protegidos:
    um nome que apareça dentro delas (por exemplo, "Augusto" em "Augusto Tribunal") não é trocado."""
    return [f for e in entidades if e.obs == OBS_FORENSE and not e.selecionado for f in e.formas]


_SEP_FLEX = r"[\s.\-/]*"


def _padrao_flexivel(e: "Entidade") -> re.Pattern | None:
    chaves = set()
    for f in e.formas:
        k = re.sub(r"[^0-9A-Z]", "", normalizar(f))
        if e.categoria == "TELEFONE":
            d = re.sub(r"\D", "", k)
            if len(d) >= 8:
                loc = d[-9:] if len(d) in (9, 11, 13) else d[-8:]
                ddd = d[-len(loc) - 2:-len(loc)] if len(d) >= len(loc) + 2 else ""
                p = _SEP_FLEX.join(map(re.escape, loc))
                if ddd:
                    p = r"(?:\(?\s*" + ddd + r"\s*\)?[\s.\-]*)?" + p
                chaves.add(p)
            continue
        if len(k) >= 6 and sum(c.isdigit() for c in k) >= 4:
            chaves.add(_SEP_FLEX.join(map(re.escape, k)))
        d = re.sub(r"\D", "", k)
        if e.categoria in ("RG", "CONTRATO", "CONTA_BANCARIA") and len(d) >= 6 and d != k:
            chaves.add(_SEP_FLEX.join(map(re.escape, d)))
    if not chaves:
        return None
    alt = "|".join(sorted(chaves, key=len, reverse=True))
    return re.compile(r"(?<![0-9A-Z])(?:" + alt + r")(?![0-9A-Z])")


class Localizador:
    """Encontra todas as ocorrências das formas das entidades, sem diferenciar
    maiúsculas/minúsculas nem acentos, respeitando limites de palavra."""

    def __init__(self, entidades: Iterable[Entidade], protegidos: Iterable[str] = (), livres: Iterable[int] = ()):
        self.livres = set(livres)  # entidades que não são bloqueadas pelos termos protegidos
        # formas de uma só palavra destas categorias só valem com inicial maiúscula ("Vida" na razão social de uma
        # seguradora não troca "vida" em "dissabor da vida cotidiana"; "CENTRO" de bairro não troca "centro")
        self.maiuscula = {e.id for e in entidades if e.categoria in ("EMPRESA", "ENDERECO", "QUALIFICACAO", "FAVORECIDO",
                                                                    "VEICULO")}
        self.flex: list[tuple[re.Pattern, int]] = []
        for e in entidades:
            if e.categoria in CATS_FLEXIVEIS:
                rx = _padrao_flexivel(e)
                if rx is not None:
                    self.flex.append((rx, e.id))
        self.indice: dict[str, list[tuple[re.Pattern, int, int, int]]] = {}
        for e in entidades:
            for forma in e.formas:
                k = normalizar(forma).strip()
                if not k:
                    continue
                m = re.search(r"[0-9A-Z]+", k)
                if not m:
                    continue
                prefixo = m.start()
                tokens = k.split()
                padrao = r"\s+".join(re.escape(t) for t in tokens)
                if k[-1].isalnum():
                    padrao += r"(?![0-9A-Z])"
                rx = re.compile(padrao)
                self.indice.setdefault(m.group(0), []).append((rx, prefixo, e.id, len(k)))
        for lista in self.indice.values():
            lista.sort(key=lambda x: -x[3])
        prot = [normalizar(p).strip() for p in protegidos if p and p.strip()]
        prot = sorted(set(prot), key=len, reverse=True)
        padroes = [r"(?<![0-9A-Z])" + r"\s+".join(map(re.escape, p.split())) + r"(?![0-9A-Z])" for p in prot]
        padroes.append(forense.regex_tratamento())  # "Augusto Tribunal", "Nobre Juízo" (ver forense.py)
        self.rx_protegido = re.compile("|".join(padroes))

    def ocorrencias(self, texto: str) -> list[tuple[int, int, int]]:
        if not self.indice:
            return []
        norm = normalizar(texto)
        bloqueados = []
        if self.rx_protegido:
            bloqueados = [m.span() for m in self.rx_protegido.finditer(norm)]
        saida = []
        minimo = 0
        bi = 0
        for m in _ALNUM.finditer(norm):
            if m.start() < minimo:
                continue
            cands = self.indice.get(m.group(0))
            if not cands:
                continue
            for rx, prefixo, eid, _ in cands:
                ini = m.start() - prefixo
                if ini < 0 or ini < minimo:
                    continue
                if prefixo and ini > 0 and norm[ini - 1].isalnum():
                    continue
                mm = rx.match(norm, ini)
                if not mm:
                    continue
                fim = mm.end()
                if eid in self.maiuscula and " " not in norm[ini:fim].strip() and not texto[ini].isupper():
                    continue
                while bi < len(bloqueados) and bloqueados[bi][1] <= ini:
                    bi += 1
                if (eid not in self.livres and bi < len(bloqueados) and bloqueados[bi][0] <= ini
                        and fim <= bloqueados[bi][1]):
                    continue
                saida.append((ini, fim, eid))
                minimo = fim
                break
        if not self.flex:
            return saida
        # números com separadores variáveis (pontos, hífens, espaços e quebras de linha em qualquer posição)
        cands = list(saida)
        for rx, eid in self.flex:
            for m in rx.finditer(norm):
                a, b = m.span()
                if eid not in self.livres and any(i <= a and b <= f for i, f in bloqueados):
                    continue
                cands.append((a, b, eid))
        cands.sort(key=lambda x: (x[0], -(x[1] - x[0])))
        final, fim_ult = [], -1
        for a, b, eid in cands:
            if a >= fim_ult:
                final.append((a, b, eid))
                fim_ult = b
        return final


# ---------------------------------------------------------------------------
# Análise completa
# ---------------------------------------------------------------------------

@dataclass
class Analise:
    documento: Documento
    entidades: list[Entidade]
    indicios_infantojuvenis: int
    paginas_sem_texto: list[int]
    duracao: float
    usou_modelo: bool
    paginas_ilegiveis: list[int] = field(default_factory=list)
    paginas_ocr_auto: list[int] = field(default_factory=list)


def _trecho(texto: str, ini: int, fim: int, pagina: int) -> str:
    a = max(0, ini - 70)
    b = min(len(texto), fim + 70)
    antes = texto[a:ini].replace("\n", " ")
    depois = texto[fim:b].replace("\n", " ")
    return f"[pág. {pagina}] …{antes}⟪{texto[ini:fim]}⟫{depois}…"


def analisar(doc: Documento, usar_modelo: bool = True, protegidos: Iterable[str] = (),
             progresso: Progresso | None = None, cancelar=None,
             anterior: list[Entidade] | None = None, opcoes: dict | None = None) -> Analise:
    """opcoes: {"reforcada": bool (quase-identificadores), "valores": bool (valores e condições contratuais),
    "associacoes": {instituição: [termos que a denunciam]}}."""
    opcoes = opcoes or {}
    t0 = time.time()
    protegidos = list(protegidos) + sorted(nomes.NUNCA_PESSOA)
    chaves_protegidas = {nomes.chave(p) for p in protegidos}
    n = doc.n_paginas

    # 1. Padrões e regras de nomes
    por_pagina: list[list[Achado]] = []
    for i, texto in enumerate(doc.paginas):
        if cancelar and cancelar():
            raise Cancelado()
        norm, mapa = normalizacao.para_deteccao(texto)
        pad = det.detectar_padroes(norm, i + 1, opcoes)
        for a in pad:  # devolve cada achado à posição e à grafia do texto original
            a.inicio, a.fim = normalizacao.para_original(mapa, a.inicio, a.fim)
            a.texto = texto[a.inicio:a.fim]
        a = pad + nomes.detectar_por_prenome(texto, i + 1)
        for cat, valor in doc.metadados.get("_formulario", {}).get(i + 1, []):
            if cat == "PESSOA" and not nomes.nome_plausivel(valor):
                continue
            for mm in re.finditer(re.escape(valor), texto):
                a.append(Achado(mm.start(), mm.end(), cat, valor, 0.85, "formulário", i + 1))
        por_pagina.append(a)
        if progresso and (i % 25 == 0 or i == n - 1):
            progresso(0.05 + 0.15 * (i + 1) / n, f"Procurando padrões: página {i + 1} de {n}")

    # 2. Modelo de linguagem
    if usar_modelo:
        if progresso:
            progresso(0.2, "Carregando o modelo de linguagem…")
        res = detectar_nomes_modelo(doc.paginas, progresso, cancelar, 0.22, 0.8)
        for i, lst in enumerate(res):
            por_pagina[i].extend(lst)

    # 3. Agrupamento
    grupos: dict[str, Entidade] = {}
    for i, lst in enumerate(por_pagina):
        for a in det.resolver_sobreposicoes(lst):
            if nomes.chave(a.texto) in chaves_protegidas:
                continue
            k = chave_agrupamento(a.categoria, a.texto)
            g = grupos.get(k)
            if g is None:
                g = Entidade(id=len(grupos) + 1, categoria=a.categoria, valor=" ".join(a.texto.split()), formas=[],
                             origem=a.origem, confianca=a.confianca, obs=a.obs,
                             selecionado=a.categoria not in det.DESMARCADAS_POR_PADRAO)
                grupos[k] = g
            forma = " ".join(a.texto.split())
            if forma not in g.formas:
                g.formas.append(forma)
            if a.confianca > g.confianca:
                g.confianca, g.origem = a.confianca, a.origem
            if a.origem != g.origem and a.origem not in g.origem:
                g.origem = g.origem + " + " + a.origem if g.origem else a.origem

    entidades = list(grupos.values())
    entidades = _fundir_pessoas(entidades)
    for e in entidades:
        originais = list(e.formas)
        todas = set()
        for f in originais:
            todas.update(variantes(e.categoria, f))
        e.formas = sorted(todas, key=len, reverse=True)
        if e.categoria == "PESSOA":
            e.valor = max(originais, key=lambda f: (len(f.split()), sum(c.islower() for c in f), len(f)))
        else:
            e.valor = max(originais, key=len)
        if e.categoria == "PESSOA" and _forense(e):
            # "Nobre Magistrada", "Agravo de Instrumento", "inciso II": fica na lista, desmarcado, para conferência
            e.selecionado = False
            e.obs = OBS_FORENSE

    _ajustar_empresas(entidades)
    _associar_termos(entidades, opcoes.get("associacoes") or {})
    entidades = _unificar_veiculos(entidades)
    entidades = _marcar_quase_iguais(entidades)

    # 4. Reaproveita decisões de uma pseudonimização anterior do mesmo documento
    if anterior:
        entidades = _mesclar_anterior(entidades, anterior)

    _estender_nomes(doc, entidades, protegidos)

    # 5. Ocorrências, contextos e papéis
    if progresso:
        progresso(0.82, "Contando ocorrências e identificando papéis…")
    _contar_e_inferir(doc, entidades, protegidos, progresso, cancelar)
    entidades = [e for e in entidades if e.ocorrencias > 0 or e.novo is False and anterior]
    entidades.sort(key=lambda e: (e.primeira, e.id))
    atribuir_marcadores(entidades)

    indicios = sum(det.indicios_infantojuvenis(p) for p in doc.paginas)
    if progresso:
        progresso(1.0, "Análise concluída")
    return Analise(doc, entidades, indicios, paginas_sem_texto(doc), time.time() - t0, usar_modelo,
                   list(doc.metadados.get("_ilegiveis", [])), list(doc.metadados.get("_ocr_auto", [])))


_LATIM = forense._lista(forense._LATIM)  # "boni" (fumus boni iuris) também é sobrenome ("Moura Lima")
_NAO_SOBRENOME = frozenset("RIO SAO SANTA SANTO PORTO BELO CAMPO NOVA NOVO MONTE CRUZEIRO ESTADO CIDADE".split())


def _estender_nomes(doc: Documento, entidades: list[Entidade], protegidos) -> None:
    """Conferência de nomes parciais: se logo depois de um nome encontrado vem outra palavra com cara de sobrenome
    ("… Souza da Costa", "… Moura Lima") ou logo antes vem um prenome ("Ana R. Souza…"), a grafia completa passa a
    ser uma das formas do nome, para que a palavra não fique exposta ao lado do marcador."""
    pessoas = [e for e in entidades if e.categoria == "PESSOA" and e.selecionado and e.obs != OBS_FORENSE]
    if not pessoas:
        return
    meses = set(_MES)
    loc = Localizador(pessoas, list(protegidos))
    por_id = {e.id: e for e in pessoas}
    for texto in doc.paginas:
        for ini, fim, eid in loc.ocorrencias(texto):
            e = por_id[eid]
            m = re.match(r"[ \t]+((?:d[aeo]s?[ \t]+)?)([A-ZÀ-Ý][a-zà-ÿ]{2,}|[A-ZÀ-Ý]{3,})(?![\wÀ-ÿ])", texto[fim:fim + 50])
            if m:
                k = nomes.chave(m.group(2))
                if not (k in nomes.PARADAS or (k in forense.VOCABULARIO and k not in _LATIM) or k in nomes.LOGRADOURO
                        or k in nomes.PRENOMES
                        or k.lower() in meses or k in _NAO_SOBRENOME or k in nomes.CONECTORES):
                    forma = " ".join(texto[ini:fim + m.end()].split())
                    if forma not in e.formas:
                        e.formas.append(forma)
            m = re.search(r"(?<![\wÀ-ÿ])([A-ZÀ-Ý][a-zà-ÿ]{2,})[ \t]+$", texto[max(0, ini - 30):ini])
            if m and nomes.chave(m.group(1)) in nomes.PRENOMES:
                forma = " ".join((m.group(1) + texto[ini - len(texto[max(0, ini - 30):ini]) + m.end(1):fim]).split())
                if forma not in e.formas:
                    e.formas.append(forma)
    for e in pessoas:
        e.formas.sort(key=len, reverse=True)


def _associar_termos(entidades: list[Entidade], associacoes: dict) -> None:
    """Termos que denunciam uma instituição já substituída ("Cidade de Deus", "Fone Fácil", "BIA" de um banco) passam
    a ser formas da própria instituição e recebem o mesmo marcador. A lista é editável nas opções."""
    for e in entidades:
        if e.categoria != "EMPRESA":
            continue
        nucleo = set(nucleo_empresa(" ".join(e.formas)))
        for chave_inst, termos in associacoes.items():
            if nomes.chave(chave_inst) in nucleo:
                for t in termos:
                    t = t.strip()
                    if t and t not in e.formas:
                        e.formas.append(t)


def _chave_veiculo(texto: str) -> str | None:
    m = re.search(rf"(?i)\b({det.MODELOS})\b", texto)
    return nomes.chave(m.group(1)) if m else None


_PARTES_VEICULO = [re.compile(p) for p in (r"\b\d{1,2}V\s+\dP\b", r"\b\d\.\d\s+\d{1,2}V\b",
                                              r"\b(?:GASOLINA/ALCOOL|ALCOOL/GASOLINA|GASOLINA/ETANOL|ETANOL/GASOLINA)\b",
                                              rf"(?i)(?<![A-Za-zÀ-ÿ])(?:{det.MARCAS})(?![A-Za-zÀ-ÿ])")]


def _unificar_veiculos(entidades: list[Entidade]) -> list[Entidade]:
    """O mesmo veículo citado de formas diferentes ("FIAT STRADA", "Strada Freedom CD", "8V 3P") recebe um único
    marcador. Atributos soltos (marca, motorização, combustível, ano, cor) vão para o veículo quando há só um modelo
    no documento."""
    veics = [e for e in entidades if e.categoria == "VEICULO"]
    if not veics:
        return entidades
    por_modelo: dict[str, Entidade] = {}
    soltos = []
    for e in veics:
        k = _chave_veiculo(" ".join(e.formas))
        if k is None:
            soltos.append(e)
        elif k in por_modelo:
            alvo = por_modelo[k]
            alvo.formas += [f for f in e.formas if f not in alvo.formas]
            e.id = -e.id
        else:
            por_modelo[k] = e
    if len(por_modelo) == 1:
        alvo = next(iter(por_modelo.values()))
        for e in soltos:
            alvo.formas += [f for f in e.formas if f not in alvo.formas]
            e.id = -e.id
    elif not por_modelo and soltos:
        alvo = soltos[0]
        for e in soltos[1:]:
            alvo.formas += [f for f in e.formas if f not in alvo.formas]
            e.id = -e.id
    for e in veics:
        if e.id > 0:
            # partes do veículo que aparecem soltas em tabelas ("8V 3P", "GASOLINA/ALCOOL", a marca) viram formas dele
            for f in list(e.formas):
                for rx in _PARTES_VEICULO:
                    for m in rx.finditer(f):
                        if m.group(0) not in e.formas:
                            e.formas.append(m.group(0))
            e.valor = max(e.formas, key=len)
    return [e for e in entidades if e.id > 0]


def _ajustar_empresas(entidades: list[Entidade]) -> None:
    """Nomes curtos de empresa ("Exemplo") só são usados se não forem também parte de nome de pessoa."""
    de_pessoas = {t for e in entidades if e.categoria == "PESSOA" for f in e.formas for t in nomes.chave(f).split()}
    for e in entidades:
        if e.categoria != "EMPRESA":
            continue
        e.formas = [f for f in e.formas if len(f.split()) > 1 or
                    (nomes.chave(f) not in de_pessoas and nomes.chave(f) not in nomes.PRENOMES)]
        e.valor = max(e.formas, key=len) if e.formas else e.valor


_CATS_COMPARAVEIS = {"CONTRATO", "PROTOCOLO", "NUMERO", "PROCESSO", "CPF", "CNPJ", "CONTA_BANCARIA", "RG",
                     "PROCEDIMENTO", "CHASSI", "RENAVAM", "CNH", "PIS", "TELEFONE"}


def _um_digito(a: str, b: str) -> bool:
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    if len(a) > len(b):
        a, b = b, a
    return any(b[:i] + b[i + 1:] == a for i in range(len(b)))


def _marcar_quase_iguais(entidades: list[Entidade]) -> list[Entidade]:
    """Números que diferem por um único dígito (a mais, a menos ou trocado): podem ser o mesmo dado escrito com
    erro ou dados distintos cuja diferença importa para o caso (ex.: contrato correto x contrato informado)."""
    nums = [(e, re.sub(r"\D", "", e.valor)) for e in entidades if e.categoria in _CATS_COMPARAVEIS]
    nums = [(e, d) for e, d in nums if len(d) >= 6]
    # mesmo número com zeros à esquerda a mais ("012.345.678/0001-95" e "12.345.678/0001-95"): junta
    absorvidas = set()
    for i, (a, da) in enumerate(nums):
        for b, db in nums[i + 1:]:
            if a.id in absorvidas or b.id in absorvidas or da == db or da.lstrip("0") != db.lstrip("0"):
                continue
            alvo, outra = (a, b) if det.PRIORIDADE.get(a.categoria, 0) >= det.PRIORIDADE.get(b.categoria, 0) else (b, a)
            for f in outra.formas:
                if f not in alvo.formas:
                    alvo.formas.append(f)
            absorvidas.add(outra.id)
    entidades = [e for e in entidades if e.id not in absorvidas]
    nums = [(e, d) for e, d in nums if e.id not in absorvidas]
    for i, (a, da) in enumerate(nums):
        for b, db in nums[i + 1:]:
            if _um_digito(da, db):
                for x, y in ((a, b), (b, a)):
                    msg = f"difere por um dígito de {y.valor}"
                    if msg not in x.obs:
                        x.obs = (x.obs + "; " if x.obs else "") + msg
    return entidades


def _forense(e: Entidade) -> bool:
    """A entidade é expressão forense quando o valor e todas as grafias de duas ou mais palavras são
    expressões forenses (grafias de uma palavra só são fragmentos absorvidos e não decidem)."""
    if not forense.expressao_forense(e.valor):
        return False
    return all(forense.expressao_forense(f) for f in e.formas if len(f.split()) >= 2)


def _tokens_nome(e: Entidade) -> list[str]:
    return [t for t in nomes.chave(e.valor).replace(".", " ").split() if t not in nomes.CONECTORES]


def _fundir_pessoas(entidades: list[Entidade]) -> list[Entidade]:
    pessoas = [e for e in entidades if e.categoria == "PESSOA"]
    outras = [e for e in entidades if e.categoria != "PESSOA"]
    pessoas.sort(key=lambda e: -len(_tokens_nome(e)))
    absorvida: dict[int, int] = {}
    # expressões forenses não absorvem nomes isolados ("Augusto" não vira parte de "Augusto Tribunal")
    multi = [e for e in pessoas if len(_tokens_nome(e)) >= 2 and not forense.expressao_forense(e.valor)]

    def destino(e):
        while e.id in absorvida:
            e = next(x for x in pessoas if x.id == absorvida[e.id])
        return e

    # nomes parciais com dois ou mais termos: mesmo primeiro e último termo, contidos em ordem
    for curto in multi:
        tc = _tokens_nome(curto)
        cands = []
        for longo in multi:
            if longo is curto or longo.id in absorvida:
                continue
            tl = _tokens_nome(longo)
            if len(tl) <= len(tc):
                continue
            if (tc[0] == tl[0] and tc[-1] == tl[-1] and _subsequencia(tc, tl)) or tl[:len(tc)] == tc:
                cands.append(longo)
        if len(cands) == 1:
            absorvida[curto.id] = cands[0].id
    # termo único: prenome ou sobrenome de exatamente um nome completo
    for e in pessoas:
        t = _tokens_nome(e)
        if len(t) != 1:
            continue
        primeiro = {destino(x).id for x in multi if _tokens_nome(x)[0] == t[0]}
        ultimo = {destino(x).id for x in multi if _tokens_nome(x)[-1] == t[0]}
        if len(primeiro) == 1:
            absorvida[e.id] = primeiro.pop()
        elif not primeiro and len(ultimo) == 1:
            absorvida[e.id] = ultimo.pop()
        else:
            e.selecionado = t[0] in nomes.PRENOMES
            e.obs = "nome isolado; conferir"
    finais = []
    por_id = {e.id: e for e in pessoas}
    for e in pessoas:
        if e.id in absorvida:
            alvo = destino(e)
            for f in e.formas:
                if f not in alvo.formas:
                    alvo.formas.append(f)
            if e.origem not in alvo.origem:
                alvo.origem += " + " + e.origem
        else:
            finais.append(e)
    _ = por_id
    return finais + outras


def _subsequencia(curta, longa) -> bool:
    it = iter(longa)
    return all(t in it for t in curta)


def _mesclar_anterior(novas: list[Entidade], anteriores: list[Entidade]) -> list[Entidade]:
    """Mantém marcadores e decisões já gravadas no cofre; acrescenta o que for novo."""
    resultado = [Entidade.de_dict(e.para_dict()) for e in anteriores]
    chaves = {}
    for e in resultado:
        e.novo = False
        for f in e.formas:
            chaves[chave_agrupamento(e.categoria, f)] = e
    prox = max((e.id for e in resultado), default=0) + 1
    for e in novas:
        if any(chave_agrupamento(e.categoria, f) in chaves for f in e.formas):
            continue
        e.id = prox
        prox += 1
        e.novo = True
        e.marcador = ""
        resultado.append(e)
    return resultado


def _contar_e_inferir(doc: Documento, entidades: list[Entidade], protegidos, progresso, cancelar) -> None:
    por_id = {e.id: e for e in entidades}
    forenses = [e for e in entidades if e.categoria == "PESSOA" and (e.obs == OBS_FORENSE or _forense(e))]
    extras = [f for e in forenses for f in e.formas]
    loc = Localizador(entidades, list(protegidos) + extras, livres={e.id for e in forenses})
    pontos: dict[int, dict[str, float]] = {}
    for e in entidades:
        e.ocorrencias = 0
        e.contextos = []
        if not e.marcador:
            e.primeira = (10**9, 0)
    n = doc.n_paginas
    for i, texto in enumerate(doc.paginas):
        if cancelar and cancelar():
            raise Cancelado()
        ocs = loc.ocorrencias(texto)
        if not ocs:
            continue
        norm = normalizar(texto)
        for ini, fim, eid in ocs:
            e = por_id[eid]
            e.ocorrencias += 1
            if (i + 1, ini) < e.primeira:
                e.primeira = (i + 1, ini)
            if len(e.contextos) < 5:
                e.contextos.append(_trecho(texto, ini, fim, i + 1))
            if e.categoria == "PESSOA" and not e.papel_manual:
                papeis.pontuar(norm, ini, fim, pontos.setdefault(eid, {}))
        if progresso and (i % 50 == 0 or i == n - 1):
            progresso(0.82 + 0.17 * (i + 1) / n, f"Contando ocorrências: página {i + 1} de {n}")
    for e in entidades:
        if e.categoria == "PESSOA" and not e.papel_manual and not e.marcador:
            e.papel = papeis.escolher(pontos.get(e.id, {}))


def atribuir_marcadores(entidades: list[Entidade]) -> None:
    """Numera os marcadores por rótulo, na ordem da primeira ocorrência.
    Marcadores já existentes (vindos do cofre) são preservados."""
    usados: dict[str, set[int]] = {}
    for e in entidades:
        if e.marcador:
            m = re.match(r"\[(.+)_(\d+)\]$", e.marcador)
            if m:
                usados.setdefault(m.group(1), set()).add(int(m.group(2)))
    pendentes = [e for e in entidades if not e.marcador]
    pendentes.sort(key=lambda e: (e.primeira, e.id))
    # pares correto/informado recebem o mesmo número: [CONTRATO_CORRETO_01] e [CONTRATO_INFORMADO_01]
    pares: dict[int, list[Entidade]] = {}
    for e in pendentes:
        if e.par and e.variacao:
            pares.setdefault(e.par, []).append(e)
    for membros in pares.values():
        rots = [m.rotulo() for m in membros]
        n = 1
        while any(n in usados.setdefault(r, set()) for r in rots):
            n += 1
        for m, r in zip(membros, rots):
            usados[r].add(n)
            m.marcador = f"[{r}_{n:02d}]"
    pendentes = [e for e in pendentes if not e.marcador]
    # datas numeradas em ordem cronológica ([DATA_01] é a mais antiga), o que preserva a sequência dos atos
    datas = sorted((e for e in pendentes if e.categoria == "DATA" and not e.variacao),
                   key=lambda e: (data_iso(e.valor) or "9999", e.primeira))
    pendentes = datas + [e for e in pendentes if not (e.categoria == "DATA" and not e.variacao)]
    contagem: dict[str, int] = {}
    for e in pendentes:
        contagem[e.rotulo()] = contagem.get(e.rotulo(), 0) + 1
    for e in pendentes:
        rot = e.rotulo()
        n = 1
        while n in usados.setdefault(rot, set()):
            n += 1
        usados[rot].add(n)
        largura = 3 if max(usados[rot]) > 99 or contagem.get(rot, 0) > 99 else 2
        e.marcador = f"[{rot}_{n:0{largura}d}]"


def renumerar(entidades: list[Entidade]) -> None:
    """Refaz a numeração das entidades sem marcador fixo (após mudança de papel)."""
    atribuir_marcadores(entidades)


# ---------------------------------------------------------------------------
# Substituição
# ---------------------------------------------------------------------------

def aplicar(paginas: list[str], entidades: list[Entidade], protegidos: Iterable[str] = (),
            progresso: Progresso | None = None, cancelar=None) -> tuple[list[str], dict[int, int]]:
    selecionadas = [e for e in entidades if e.selecionado]
    por_id = {e.id: e for e in selecionadas}
    loc = Localizador(selecionadas, list(protegidos) + sorted(nomes.NUNCA_PESSOA) + expressoes_forenses(entidades))
    saida = []
    contagem: dict[int, int] = {}
    n = len(paginas)
    for i, texto in enumerate(paginas):
        if cancelar and cancelar():
            raise Cancelado()
        partes = []
        pos = 0
        for ini, fim, eid in loc.ocorrencias(texto):
            partes.append(texto[pos:ini])
            partes.append(por_id[eid].marcador)
            contagem[eid] = contagem.get(eid, 0) + 1
            pos = fim
        partes.append(texto[pos:])
        saida.append("".join(partes))
        if progresso and (i % 50 == 0 or i == n - 1):
            progresso((i + 1) / n, f"Substituindo dados: página {i + 1} de {n}")
    return saida, contagem


_RE_MARCADOR_MALFORMADO = re.compile(r"\[[A-ZÀ-Ý][A-ZÀ-Ý_]*\s+[A-ZÀ-Ý_\s]*\d{1,3}\]|\[[A-ZÀ-Ý_]+_\s+\d{1,3}\]|\[[A-ZÀ-Ý_]+_\d\s+\d\]")
_RE_TEOR = re.compile(r"(?i)teor\s+do\s+ato|certifico|intime-se|cite-se|publique-se|decis[ãa]o|senten[çc]a|despacho|ac[óo]rd[ãa]o")


def risco_residual(paginas_saida: list[str]) -> list[dict]:
    """Quase-identificadores que continuam no texto, por página, e alerta para a combinação que permite achar o
    processo na busca do Diário da Justiça: data + órgão julgador + trecho de teor de ato."""
    saida = []
    for i, texto in enumerate(paginas_saida):
        sem = re.sub(r"\[[^\[\]\n]{2,40}_\d{2,3}\]", " ", texto)
        datas = [m.group(1) for m in det._RE_DATA_QQ.finditer(sem) if det._data_valida(m.group(1))]
        orgaos = [m.group(0) for m in det._RE_ORGAO.finditer(sem)]
        valores = det._RE_VALOR.findall(sem)
        teor = bool(_RE_TEOR.search(sem))
        if datas or orgaos or valores:
            saida.append({"pagina": i + 1, "datas": sorted(set(datas))[:8], "orgaos": sorted(set(orgaos))[:3],
                          "valores": len(valores), "teor": teor, "combinacao": bool(datas and orgaos and teor)})
    return saida


def residuos(paginas_saida: list[str], entidades: list[Entidade], protegidos: Iterable[str] = ()) -> list[str]:
    """Confere se alguma forma selecionada ainda aparece no texto gerado e se surgiram
    identificadores validados que não estavam na lista."""
    alertas = []
    selecionadas = [e for e in entidades if e.selecionado]
    loc = Localizador(selecionadas, list(protegidos) + sorted(nomes.NUNCA_PESSOA) + expressoes_forenses(entidades))
    por_id = {e.id: e for e in selecionadas}
    for i, texto in enumerate(paginas_saida):
        for m in _RE_MARCADOR_MALFORMADO.finditer(texto):
            alertas.append(f"Página {i + 1}: marcador malformado {m.group(0)!r} (a reinserção tenta recompô-lo).")
        sem_marcadores = re.sub(r"\[[^\[\]\n]{2,40}_\d{2,3}\]", lambda m: " " * len(m.group(0)), texto)
        for ini, fim, eid in loc.ocorrencias(sem_marcadores):
            alertas.append(f"Página {i + 1}: ainda aparece um trecho de {por_id[eid].marcador} "
                           f"({det.CATEGORIAS.get(por_id[eid].categoria, '')}).")
        for a in det.detectar_padroes(sem_marcadores, i + 1):
            if a.origem == "validado" and a.categoria in ("CPF", "PIS", "CNS", "PROCESSO", "CARTAO"):
                alertas.append(f"Página {i + 1}: possível {det.CATEGORIAS[a.categoria]} não substituído "
                               f"(confira manualmente).")
    return alertas[:500]
