"""Pastas usadas pelo programa."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def raiz_programa() -> Path:
    """Pasta de instalação (contém python, src, tessdata)."""
    return Path(__file__).resolve().parents[2]


def pasta_dados() -> Path:
    """Dados de trabalho (cópias temporárias, estado dos trabalhos, registro técnico). Nunca guarda texto
    reconhecido depois que o trabalho termina."""
    if os.environ.get("OCRLOCAL_DADOS"):
        base = Path(os.environ["OCRLOCAL_DADOS"])
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "OCRLocal"
    else:
        base = Path.home() / ".local" / "share" / "OCRLocal"
    base.mkdir(parents=True, exist_ok=True)
    return base


def arquivo_servidor() -> Path:
    """Endereço, porta e chave do servidor em execução. Lido pelos programas clientes (Pseudonimizador)."""
    return pasta_dados() / "servidor.json"


def pasta_saida_padrao() -> Path:
    """Pasta onde ficam os PDFs enviados pela janela do navegador (Documentos\\OCR Local)."""
    if os.environ.get("OCRLOCAL_SAIDA"):
        return Path(os.environ["OCRLOCAL_SAIDA"])
    docs = None
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            # CSIDL_PERSONAL = 5 (Documentos, inclusive quando redirecionada para o OneDrive)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:
                docs = Path(buf.value)
        except Exception:
            docs = None
    if docs is None:
        docs = Path.home() / "Documents"
        if not docs.exists() and (Path.home() / "Documentos").exists():
            docs = Path.home() / "Documentos"
    return docs / "OCR Local"


MODELOS = {
    # nome -> arquivo de idioma. "preciso" é o tessdata_best (LSTM com pesos em ponto flutuante); "rapido" é o
    # tessdata_fast (rede menor, cerca de 3 vezes mais rápido, erra mais em cópias ruins).
    "preciso": "por",
    "rapido": "por_fast",
    # "expresso": modelo rápido, uma leitura a 200 dpi, sem procurar a orientação nem reler margens e números
    "expresso": "por_fast",
}


def pasta_tessdata() -> Path | None:
    candidatos = []
    if os.environ.get("OCRLOCAL_TESSDATA"):
        candidatos.append(Path(os.environ["OCRLOCAL_TESSDATA"]))
    candidatos += [raiz_programa() / "tessdata", Path(sys.prefix) / "tessdata"]
    for c in candidatos:
        if (c / "por.traineddata").is_file():
            return c
    return None
