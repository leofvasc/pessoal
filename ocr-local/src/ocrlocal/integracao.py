"""Abrir o resultado no Pseudonimizador de PDF, quando ele está instalado neste computador.

O Pseudonimizador é encontrado pela chave que o instalador dele grava (HKCU\\Software\\Pseudonimizador, valor
"Pasta") e é aberto com o caminho do PDF como argumento:

    "<Pasta>\\python\\pythonw.exe" -m pseudonimizador "<PDF>"

Só a partir da versão que aceita esse argumento (VERSAO_QUE_RECEBE_ARQUIVO) o PDF chega carregado. Nas
anteriores, o programa abre vazio e o usuário escolhe o arquivo; a janela do OCR Local avisa isso.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

VERSAO_QUE_RECEBE_ARQUIVO = (1, 3, 1)


def _registro(chave: str, valor: str) -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as k:
            return str(winreg.QueryValueEx(k, valor)[0])
    except Exception:
        return None


def pasta_pseudonimizador() -> Path | None:
    candidatos = []
    if os.environ.get("OCRLOCAL_PSEUDONIMIZADOR"):
        candidatos.append(Path(os.environ["OCRLOCAL_PSEUDONIMIZADOR"]))
    reg = _registro(r"Software\Pseudonimizador", "Pasta")
    if reg:
        candidatos.append(Path(reg))
    if sys.platform == "win32":
        candidatos.append(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Pseudonimizador")
    for c in candidatos:
        if (c / "src" / "pseudonimizador").is_dir():
            return c
    return None


def versao_pseudonimizador() -> tuple[int, ...] | None:
    texto = _registro(r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Pseudonimizador", "DisplayVersion")
    if not texto:
        pasta = pasta_pseudonimizador()
        try:
            init = (pasta / "src" / "pseudonimizador" / "__init__.py").read_text(encoding="utf-8") if pasta else ""
            for linha in init.splitlines():
                if linha.startswith("VERSAO"):
                    texto = linha.split("=", 1)[1].strip().strip("\"'")
        except Exception:
            texto = None
    if not texto:
        return None
    try:
        return tuple(int(p) for p in texto.split("."))
    except ValueError:
        return None


def situacao() -> dict:
    """Para a janela: se o Pseudonimizador está instalado e se recebe o arquivo automaticamente."""
    pasta = pasta_pseudonimizador()
    versao = versao_pseudonimizador() if pasta else None
    return {
        "instalado": pasta is not None,
        "versao": ".".join(map(str, versao)) if versao else None,
        "recebe_arquivo": bool(versao and versao >= VERSAO_QUE_RECEBE_ARQUIVO),
    }


def abrir(pdf: str) -> dict:
    pasta = pasta_pseudonimizador()
    if not pasta:
        raise FileNotFoundError("O Pseudonimizador de PDF não está instalado neste computador.")
    exe = pasta / "python" / ("pythonw.exe" if sys.platform == "win32" else "python")
    if not exe.exists():
        exe = Path(sys.executable)
    opcoes = {}
    if sys.platform == "win32":
        opcoes["creationflags"] = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe), "-m", "pseudonimizador", os.path.abspath(pdf)], cwd=str(pasta),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                     **opcoes)
    return situacao()
