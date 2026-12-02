"""Janelas nativas do Windows para escolher arquivos e pastas (só ctypes, sem biblioteca gráfica).

Com elas o programa recebe o caminho verdadeiro do PDF: o resultado é gravado ao lado do original e nenhuma
cópia do documento é feita (o navegador, ao contrário, só entrega o conteúdo do arquivo).
"""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

OFN_ALLOWMULTISELECT = 0x00000200
OFN_EXPLORER = 0x00080000
OFN_FILEMUSTEXIST = 0x00001000
OFN_PATHMUSTEXIST = 0x00000800
OFN_NOCHANGEDIR = 0x00000008
OFN_HIDEREADONLY = 0x00000004


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND), ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR), ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD), ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR), ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR), ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD), ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM), ("lpfnHook", ctypes.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p), ("dwReserved", wintypes.DWORD), ("FlagsEx", wintypes.DWORD),
    ]


def _dono() -> int:
    """Janela em primeiro plano (o navegador): o diálogo abre por cima dela."""
    try:
        return ctypes.windll.user32.GetForegroundWindow()
    except Exception:
        return 0


def escolher_pdfs(pasta_inicial: str = "") -> list[str]:
    tam = 65536
    buf = ctypes.create_unicode_buffer(tam)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = _dono()
    ofn.lpstrFilter = "Arquivos PDF (*.pdf)\0*.pdf\0\0"
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = tam
    ofn.lpstrTitle = "Escolher PDF para o OCR"
    ofn.lpstrInitialDir = pasta_inicial if pasta_inicial and os.path.isdir(pasta_inicial) else None
    ofn.Flags = (OFN_EXPLORER | OFN_ALLOWMULTISELECT | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR
                 | OFN_HIDEREADONLY)
    if not ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)):
        return []
    # resultado: "pasta\0arq1\0arq2\0\0" (vários) ou "caminho completo\0\0" (um)
    partes = []
    atual = []
    for i in range(tam):
        c = buf[i]
        if c == "\0":
            if not atual:
                break
            partes.append("".join(atual))
            atual = []
        else:
            atual.append(c)
    if len(partes) == 1:
        return partes
    return [os.path.join(partes[0], p) for p in partes[1:]]


BIF_RETURNONLYFSDIRS = 0x0001
BIF_NEWDIALOGSTYLE = 0x0040


class BROWSEINFOW(ctypes.Structure):
    _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p), ("pszDisplayName", wintypes.LPWSTR),
                ("lpszTitle", wintypes.LPCWSTR), ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
                ("lParam", wintypes.LPARAM), ("iImage", ctypes.c_int)]


def escolher_pasta(pasta_inicial: str = "") -> str | None:
    ole32 = ctypes.windll.ole32
    ole32.CoInitializeEx(None, 0x2)   # COINIT_APARTMENTTHREADED (exigido pelo diálogo de pastas)
    try:
        nome = ctypes.create_unicode_buffer(260)
        bi = BROWSEINFOW()
        bi.hwndOwner = _dono()
        bi.pszDisplayName = ctypes.cast(nome, wintypes.LPWSTR)
        bi.lpszTitle = "Pasta onde serão gravados os PDFs arrastados para a janela"
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE
        shell32 = ctypes.windll.shell32
        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return None
        caminho = ctypes.create_unicode_buffer(32768)
        shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
        ok = shell32.SHGetPathFromIDListW(pidl, caminho)
        ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
        return caminho.value if ok and caminho.value else None
    finally:
        ole32.CoUninitialize()
