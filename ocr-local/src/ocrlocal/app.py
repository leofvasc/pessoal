"""Ponto de entrada.

    pythonw -m ocrlocal                 abre a janela no navegador (inicia o servidor se preciso)
    pythonw -m ocrlocal --servico       só o servidor, sem janela (usado pelo Pseudonimizador)
    python  -m ocrlocal processar ARQUIVO.pdf [--pasta PASTA] [--modelo rapido|expresso] [--processos N]
                                        reconhece pela linha de comando, sem servidor
"""

from __future__ import annotations

import argparse
import os
import sys
import time

MUTEX = "Local\\OCRLocal_Executando"
_MUTEX = None


def _sem_console() -> bool:
    return sys.stderr is None or not hasattr(sys.stderr, "write")


def _mutex() -> None:
    """Nome conhecido pelo instalador, para saber se o programa está aberto antes de atualizar."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k.CreateMutexW.restype = wintypes.HANDLE
        global _MUTEX
        _MUTEX = k.CreateMutexW(None, False, MUTEX)
    except Exception:
        pass


def _processar(args) -> int:
    from .trabalhos import Trabalho
    t = Trabalho(origem=os.path.abspath(args.arquivo), pasta_destino=args.pasta, modelo=args.modelo,
                 processos=args.processos)
    import threading
    th = threading.Thread(target=t.executar, daemon=True)
    th.start()
    ultimo = ""
    try:
        while th.is_alive():
            th.join(0.5)
            linha = f"{t.progresso * 100:5.1f}%  {t.etapa}"
            if linha != ultimo:
                print(linha, flush=True)
                ultimo = linha
    except KeyboardInterrupt:
        t.cancelar()
        th.join()
    print(f"Estado: {t.estado}")
    if t.erro:
        print(f"Erro: {t.erro}")
    if t.destino and t.estado in ("concluido", "reaproveitado"):
        print(f"PDF: {t.destino}\nManifesto: {t.manifesto}\nRelatório: {t.relatorio}")
        r = t.resumo
        conferir = sorted(set(r.get("duvidosas", [])) | set(r.get("com_trechos_ilegiveis", []))
                          | set(r.get("com_numeros_a_conferir", [])) | set(r.get("sem_resultado", [])))
        print(f"Folhas com OCR: {r.get('folhas_com_ocr')}. Folhas a conferir: {conferir or 'nenhuma'}")
    return 0 if t.estado in ("concluido", "reaproveitado") else 1


def main(argv: list[str] | None = None) -> int:
    from .caminhos import pasta_dados
    if _sem_console() or os.environ.get("OCRLOCAL_LOG_ARQUIVO"):
        log = open(pasta_dados() / "erros_tecnicos.log", "a", encoding="utf-8", buffering=1)
        sys.stderr = log
        sys.stdout = log

    ap = argparse.ArgumentParser(prog="ocrlocal")
    ap.add_argument("--servico", action="store_true", help="só o servidor, sem abrir a janela")
    ap.add_argument("--porta", type=int, default=None)
    sub = ap.add_subparsers(dest="comando")
    p = sub.add_parser("processar", help="reconhece um PDF pela linha de comando")
    p.add_argument("arquivo")
    p.add_argument("--pasta", default=None, help="pasta de saída (padrão: a do original)")
    p.add_argument("--modelo", choices=("preciso", "rapido", "expresso"), default="preciso")
    p.add_argument("--processos", type=int, default=None)
    args = ap.parse_args(argv)

    if args.comando == "processar":
        return _processar(args)

    import webbrowser
    from .cliente import ClienteOCR, ErroOCR
    try:
        existente = ClienteOCR._existente()
    except ErroOCR:
        existente = None
    if existente:
        # já está em execução: só abre a janela (a chave da janela é pedida ao servidor em execução)
        if not args.servico:
            try:
                dados = existente._pedido("POST", "/api/v1/janela", {})
                webbrowser.open(dados["url"])
            except Exception:
                webbrowser.open(existente.url)
        return 0

    _mutex()
    from .servidor import Servidor
    srv = Servidor(porta=args.porta, modo_servico=args.servico)
    srv.iniciar()
    if not args.servico:
        webbrowser.open(srv.url_janela())
    try:
        srv.aguardar()
    except KeyboardInterrupt:
        srv.encerrar()
    time.sleep(0.3)
    return 0
