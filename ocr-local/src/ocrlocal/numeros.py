"""Correção e validação de números reconhecidos (item 9 do caderno de requisitos).

Números são o que mais importa na pseudonimização: um CPF lido com um dígito trocado deixa de casar com as
outras ocorrências e escapa da troca. Aqui ficam três coisas:

1. correção de confusões típicas do OCR só onde o contexto é claramente numérico ("l" por "1", "O" por "0");
2. junção de grupos de dígitos que o OCR separou com um espaço ("123.456. 789-09");
3. validação por dígito verificador de CPF, CNPJ e número único de processo (CNJ), com sinalização do que
   não fecha, para conferência humana.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- validadores


def cpf_valido(digitos: str) -> bool:
    d = re.sub(r"\D", "", digitos)
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        dv = (soma * 10) % 11 % 10
        if dv != int(d[n]):
            return False
    return True


def cnpj_valido(digitos: str) -> bool:
    d = re.sub(r"\D", "", digitos)
    if len(d) != 14 or d == d[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, n in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(d[i]) * pesos[i] for i in range(n))
        dv = 0 if soma % 11 < 2 else 11 - soma % 11
        if dv != int(d[n]):
            return False
    return True


def cnj_valido(digitos: str) -> bool:
    """Número único de processo (Resolução CNJ nº 65/2008): NNNNNNN-DD.AAAA.J.TR.OOOO, módulo 97."""
    d = re.sub(r"\D", "", digitos)
    if len(d) != 20:
        return False
    n, dv, resto = d[:7], d[7:9], d[9:]
    return int(n + resto + dv) % 97 == 1


# Formas como aparecem nos autos (com ou sem pontuação; o OCR às vezes troca o ponto por vírgula)
PADROES = {
    "CNJ": re.compile(r"(?<![\d])\d{7}[-–.]?\d{2}[.,]?\d{4}[.,]?\d[.,]?\d{2}[.,]?\d{4}(?![\d])"),
    "CNPJ": re.compile(r"(?<![\d])\d{2}[.,]?\d{3}[.,]?\d{3}[/]?\d{4}[-–]?\d{2}(?![\d])"),
    "CPF": re.compile(r"(?<![\d])\d{3}[.,]?\d{3}[.,]?\d{3}[-–]?\d{2}(?![\d])"),
}
VALIDADOR = {"CPF": cpf_valido, "CNPJ": cnpj_valido, "CNJ": cnj_valido}

# Formas que ainda não fecham com as pontuações, usadas para decidir se vale juntar palavras separadas
_PARCIAL = re.compile(r"^[\d.,/\-–]+$")


def classificar_numero(texto: str) -> tuple[str, bool] | None:
    """Se `texto` tem a forma de CPF, CNPJ ou processo, devolve (tipo, válido)."""
    for tipo in ("CNJ", "CNPJ", "CPF"):
        m = PADROES[tipo].search(texto)
        if m and len(re.sub(r"\D", "", texto)) == len(re.sub(r"\D", "", m.group(0))):
            return tipo, VALIDADOR[tipo](m.group(0))
    return None


# --------------------------------------------------------------------------- correção de confusões

_CONFUSOES = str.maketrans({"O": "0", "o": "0", "Q": "0", "D": "0", "l": "1", "I": "1", "|": "1", "í": "1",
                            "i": "1", "!": "1", "S": "5", "B": "8", "Z": "2"})
# Confusões de risco baixo: só aplicadas quando a palavra é quase toda de dígitos.
_SEGURAS = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1"})

_PLACA_ANTIGA = re.compile(r"^[A-Z]{3}-?[0-9lIOo]{4}$")
_PLACA_MERCOSUL = re.compile(r"^[A-Z]{3}[0-9lIOo][A-Z][0-9lIOo]{2}$")


def corrigir_palavra(texto: str) -> str:
    """Corrige confusões letra/dígito em palavras de contexto numérico. Devolve o texto (igual se nada mudou)."""
    nucleo = texto.strip(".,;:()[]")
    if len(nucleo) < 3:
        return texto
    # placas: três letras e quatro posições numéricas (antiga) ou letra na quinta posição (Mercosul)
    if _PLACA_ANTIGA.match(nucleo) or _PLACA_MERCOSUL.match(nucleo):
        sufixo = nucleo[3:]
        if _PLACA_MERCOSUL.match(nucleo) and not _PLACA_ANTIGA.match(nucleo):
            novo = nucleo[:3] + sufixo[0].translate(_SEGURAS) + sufixo[1] + sufixo[2:].translate(_SEGURAS)
        else:
            novo = nucleo[:3] + sufixo.translate(_SEGURAS)
        return texto.replace(nucleo, novo)
    alnum = [c for c in nucleo if c.isalnum()]
    if not alnum:
        return texto
    digitos = sum(c.isdigit() for c in alnum)
    # palavra quase toda numérica, com separadores típicos de documento
    if digitos >= 0.7 * len(alnum) and digitos >= 3 and re.fullmatch(r"[\w.,/\-–]+", nucleo):
        novo = nucleo.translate(_SEGURAS)
        return texto.replace(nucleo, novo)
    return texto


def formatar(tipo: str, digitos: str) -> str:
    """Forma padrão (a que o Pseudonimizador procura): 000.000.000-00, 00.000.000/0000-00,
    0000000-00.0000.0.00.0000."""
    d = re.sub(r"\D", "", digitos)
    if tipo == "CPF":
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    if tipo == "CNPJ":
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    return f"{d[:7]}-{d[7:9]}.{d[9:13]}.{d[13]}.{d[14:16]}.{d[16:]}"


def padronizar(texto: str) -> str:
    """Número válido (dígito verificador confere) lido com pontuação trocada ("529,982,247-25"): reescreve na
    forma padrão, mantendo a pontuação de fora (vírgula final, parênteses). Os dígitos não mudam."""
    for tipo in ("CNJ", "CNPJ", "CPF"):
        m = PADROES[tipo].search(texto)
        if m and VALIDADOR[tipo](m.group(0)):
            if len(re.sub(r"\D", "", texto)) != len(re.sub(r"\D", "", m.group(0))):
                return texto
            antes, depois = texto[:m.start()], texto[m.end():]
            # só reescreve quando o original tinha alguma pontuação (número corrido sem pontos fica como está)
            if re.fullmatch(r"\d+", m.group(0)):
                return texto
            return antes + formatar(tipo, m.group(0)) + depois
    return texto


def corrigir_por_validacao(texto: str) -> str | None:
    """Tenta as confusões amplas quando a forma é de CPF/CNPJ/processo mas o dígito verificador não fecha.
    Só devolve a correção se ela fechar o dígito verificador; senão None."""
    candidato = texto.translate(_CONFUSOES)
    if candidato == texto:
        return None
    c = classificar_numero(candidato)
    if c and c[1]:
        return candidato
    return None


def pode_juntar(a: str, b: str) -> bool:
    """Dois pedaços vizinhos que, juntos, formam CPF, CNPJ ou processo (e separados não formam)."""
    if not (_PARCIAL.match(a) and _PARCIAL.match(b)):
        return False
    if classificar_numero(a) or classificar_numero(b):
        return False
    return classificar_numero(a + b) is not None


# --------------------------------------------------------------------------- chassi (VIN)

_CHASSI = re.compile(r"^[A-Z0-9]{16,18}$")


def chassi(texto: str) -> tuple[str, bool] | None:
    """Chassi tem 17 caracteres e nunca contém I, O ou Q (ISO 3779). Devolve (texto corrigido, suspeito) quando
    a palavra tem forma de chassi; None caso contrário."""
    nucleo = texto.strip(".,;:()[]")
    if not _CHASSI.match(nucleo):
        return None
    digitos = sum(c.isdigit() for c in nucleo)
    letras = sum(c.isalpha() for c in nucleo)
    if digitos < 5 or letras < 3:
        return None
    if len(nucleo) == 17:
        novo = nucleo.translate(str.maketrans({"I": "1", "O": "0", "Q": "0"}))
        return texto.replace(nucleo, novo), False
    # 16 ou 18 caracteres: o OCR perdeu ou inventou um caractere; não há como corrigir com segurança
    return texto, True
