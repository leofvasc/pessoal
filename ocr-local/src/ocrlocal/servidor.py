"""Servidor local: janela no navegador e API para outros programas (Pseudonimizador).

Escuta só em 127.0.0.1 (nada é acessível de outro computador). Segurança contra páginas de internet abertas
no mesmo navegador:
- toda chamada da API exige a chave do servidor (cabeçalho Authorization: Bearer <chave>) ou o cookie da
  janela acompanhado do cabeçalho X-OCR-Local, que um site de fora não consegue enviar sem autorização
  prévia (CORS), e o servidor não concede essa autorização;
- o cabeçalho Host precisa ser 127.0.0.1 ou localhost na porta do servidor (contra DNS rebinding);
- a chave muda a cada execução e fica em %LOCALAPPDATA%\\OCRLocal\\servidor.json, legível só pelo usuário.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import FORMATO, NOME_PROGRAMA, VERSAO
from .caminhos import arquivo_servidor, pasta_dados, pasta_saida_padrao, pasta_tessdata
from .trabalhos import Fila, Trabalho, numero_processos, registrar_erro

PORTA_PADRAO = 48765
OCIOSO_S = 15 * 60          # encerra sozinho depois de 15 min sem janela aberta, sem trabalho e sem API
LIMITE_ENVIO = 4 * 1024 ** 3


def _config_arquivo() -> Path:
    return pasta_dados() / "config.json"


def carregar_config() -> dict:
    cfg = {"pasta_saida": str(pasta_saida_padrao()), "modelo": "preciso", "processos": None}
    try:
        cfg.update(json.loads(_config_arquivo().read_text(encoding="utf-8")))
    except Exception:
        pass
    return cfg


def salvar_config(cfg: dict) -> None:
    try:
        _config_arquivo().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


class Servidor:
    def __init__(self, porta: int | None = None, modo_servico: bool = False):
        self.chave = secrets.token_urlsafe(32)
        self.cookie = secrets.token_urlsafe(32)
        self.fila = Fila()
        self.config = carregar_config()
        self.modo_servico = modo_servico
        self.ultimo_contato = time.time()
        self._parar = threading.Event()
        httpd = None
        for p in ([porta] if porta is not None else [PORTA_PADRAO, PORTA_PADRAO + 1, PORTA_PADRAO + 2, 0]):
            try:
                httpd = ThreadingHTTPServer(("127.0.0.1", p), Manipulador)
                break
            except OSError:
                continue
        if httpd is None:
            raise RuntimeError("Não foi possível abrir a porta local do OCR Local.")
        httpd.daemon_threads = True
        httpd.app = self
        self.httpd = httpd
        self.porta = httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}"

    def url_janela(self) -> str:
        return f"{self.url}/?chave={self.cookie}"

    def iniciar(self) -> None:
        self._limpar_envios()
        dados = {"programa": NOME_PROGRAMA, "versao": VERSAO, "formato": FORMATO, "porta": self.porta,
                 "url": self.url, "chave": self.chave, "pid": os.getpid()}
        arq = arquivo_servidor()
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(dados), encoding="utf-8")
        os.replace(tmp, arq)
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="http").start()
        threading.Thread(target=self._vigia, daemon=True, name="vigia").start()

    def _limpar_envios(self):
        """Cópias de PDFs arrastados que sobraram de uma execução interrompida (queda de energia)."""
        try:
            pasta = Path(self.config.get("pasta_saida") or pasta_saida_padrao())
            for p in pasta.glob(".envio-*.pdf"):
                if time.time() - p.stat().st_mtime > 3600:
                    p.unlink()
        except Exception:
            pass

    def _vigia(self):
        while not self._parar.wait(10):
            if self.fila.ocupada():
                self.ultimo_contato = time.time()
                continue
            if time.time() - max(self.ultimo_contato, self.fila.ultima_atividade) > OCIOSO_S:
                self.encerrar()

    def aguardar(self) -> None:
        while not self._parar.wait(1):
            pass

    def encerrar(self) -> None:
        for t in self.fila.listar():
            t.cancelar()
        try:
            dados = json.loads(arquivo_servidor().read_text(encoding="utf-8"))
            if dados.get("pid") == os.getpid():
                arquivo_servidor().unlink()
        except Exception:
            pass
        threading.Thread(target=self.httpd.shutdown, daemon=True).start()
        self._parar.set()

    # ------------------------------------------------------------------ ações

    def novo_trabalho(self, origem: str, pasta_destino: str | None, modelo: str | None, nome: str = "",
                      temporario: str | None = None) -> Trabalho:
        modelo = modelo if modelo in ("preciso", "rapido", "expresso") else self.config.get("modelo", "preciso")
        t = Trabalho(origem=origem, pasta_destino=pasta_destino, modelo=modelo, nome_exibicao=nome,
                     temporario=temporario, processos=self.config.get("processos"))
        return self.fila.adicionar(t)


def _abrir_no_sistema(caminho: str) -> None:
    if sys.platform == "win32":
        os.startfile(caminho)  # noqa: S606
    else:
        import subprocess
        subprocess.Popen(["xdg-open", caminho], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Manipulador(BaseHTTPRequestHandler):
    server_version = "OCRLocal"
    sys_version = ""

    def log_message(self, *args):   # sem registro de acesso (os caminhos podem ter nomes de pessoas)
        pass

    # ------------------------------------------------------------------ utilidades

    @property
    def app(self) -> Servidor:
        return self.server.app

    def _host_ok(self) -> bool:
        host = self.headers.get("Host", "")
        validos = {f"127.0.0.1:{self.app.porta}", f"localhost:{self.app.porta}"}
        if host not in validos:
            return False
        origem = self.headers.get("Origin")
        if origem and origem not in {f"http://{h}" for h in validos}:
            return False
        return True

    def _autorizado(self) -> bool:
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer ") and secrets.compare_digest(auth[7:].strip(), self.app.chave):
            return True
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        valor = cookie.get("ocrlocal")
        if valor and secrets.compare_digest(valor.value, self.app.cookie) and self.headers.get("X-OCR-Local") == "1":
            return True
        return False

    def _json(self, dados, status=200):
        corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def _erro(self, status, mensagem):
        self._json({"erro": mensagem}, status)

    def _ler_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _rota(self):
        u = urlparse(self.path)
        return u.path.rstrip("/") or "/", parse_qs(u.query)

    # ------------------------------------------------------------------ GET

    def do_GET(self):
        if not self._host_ok():
            return self._erro(403, "Acesso negado.")
        caminho, qs = self._rota()
        if caminho == "/":
            return self._janela(qs)
        if caminho == "/favicon.ico":
            return self._arquivo(str(Path(__file__).parent / "recursos" / "icone.ico"), "image/x-icon")
        if caminho == "/api/v1/saude":
            return self._json({"programa": NOME_PROGRAMA, "versao": VERSAO, "formato": FORMATO,
                               "pronto": pasta_tessdata() is not None, "ocupado": self.app.fila.ocupada()})
        if not self._autorizado():
            return self._erro(401, "Chave ausente ou inválida.")
        self.app.ultimo_contato = time.time()
        if caminho == "/api/v1/config":
            cfg = dict(self.app.config)
            cfg["processos_efetivos"] = numero_processos(cfg.get("processos"))
            cfg["windows"] = sys.platform == "win32"
            from .integracao import situacao
            cfg["pseudonimizador"] = situacao()
            return self._json(cfg)
        if caminho == "/api/v1/trabalhos":
            return self._json({"trabalhos": [t.publico() for t in self.app.fila.listar()]})
        m = re.fullmatch(r"/api/v1/trabalhos/([0-9a-f]{12})(?:/(manifesto|pdf|relatorio))?", caminho)
        if m:
            t = self.app.fila.obter(m.group(1))
            if not t:
                return self._erro(404, "Trabalho não encontrado.")
            if not m.group(2):
                return self._json(t.publico())
            if t.estado not in ("concluido", "reaproveitado"):
                return self._erro(409, "O trabalho ainda não terminou.")
            arq = {"manifesto": t.manifesto, "pdf": t.destino, "relatorio": t.relatorio}[m.group(2)]
            tipo = {"manifesto": "application/json", "pdf": "application/pdf",
                    "relatorio": "text/html; charset=utf-8"}[m.group(2)]
            return self._arquivo(arq, tipo)
        return self._erro(404, "Endereço desconhecido.")

    def _arquivo(self, caminho, tipo):
        if not caminho or not os.path.exists(caminho):
            return self._erro(404, "Arquivo não encontrado.")
        tam = os.path.getsize(caminho)
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(tam))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(caminho, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _janela(self, qs):
        chave = (qs.get("chave") or [""])[0]
        if chave:
            if not secrets.compare_digest(chave, self.app.cookie):
                return self._erro(403, "Chave inválida.")
            self.send_response(303)
            self.send_header("Set-Cookie", f"ocrlocal={self.app.cookie}; HttpOnly; SameSite=Strict; Path=/")
            self.send_header("Location", "/")
            self.end_headers()
            return
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("ocrlocal")
        if not cookie or not secrets.compare_digest(cookie.value, self.app.cookie):
            corpo = ("<!doctype html><meta charset='utf-8'><title>OCR Local</title><body style='font-family:"
                     "sans-serif;padding:2rem'><h1>OCR Local</h1><p>Abra o programa pelo atalho "
                     "<b>OCR Local</b> no menu Iniciar ou na área de trabalho.</p></body>").encode("utf-8")
            self.send_response(403)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        html = (Path(__file__).parent / "recursos" / "interface.html").read_text(encoding="utf-8")
        html = html.replace("{{VERSAO}}", VERSAO)
        corpo = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; "
                         "style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'self'")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(corpo)

    # ------------------------------------------------------------------ POST / PUT / DELETE

    def do_POST(self):
        if not self._host_ok():
            return self._erro(403, "Acesso negado.")
        if not self._autorizado():
            return self._erro(401, "Chave ausente ou inválida.")
        self.app.ultimo_contato = time.time()
        caminho, qs = self._rota()
        try:
            if caminho == "/api/v1/trabalhos":
                return self._criar(qs)
            if caminho == "/api/v1/sinal":
                return self._json({"ok": True})
            if caminho == "/api/v1/janela":
                # endereço de uso único da janela, pedido por uma segunda execução do atalho
                return self._json({"url": self.app.url_janela()})
            if caminho == "/api/v1/encerrar":
                self._json({"ok": True})
                self.app.encerrar()
                return
            if caminho == "/api/v1/escolher":
                return self._escolher()
            if caminho == "/api/v1/escolher-pasta":
                return self._escolher_pasta()
            m = re.fullmatch(r"/api/v1/trabalhos/([0-9a-f]{12})/(cancelar|abrir)", caminho)
            if m:
                t = self.app.fila.obter(m.group(1))
                if not t:
                    return self._erro(404, "Trabalho não encontrado.")
                if m.group(2) == "cancelar":
                    t.cancelar()
                    return self._json(t.publico())
                alvo = self._ler_json().get("alvo")
                if alvo == "pseudonimizador":
                    if t.estado not in ("concluido", "reaproveitado") or not t.destino or not os.path.exists(t.destino):
                        return self._erro(409, "O PDF com OCR ainda não está pronto.")
                    from .integracao import abrir
                    try:
                        return self._json(abrir(t.destino))
                    except FileNotFoundError as e:
                        return self._erro(404, str(e))
                arq = {"pdf": t.destino, "relatorio": t.relatorio,
                       "pasta": os.path.dirname(t.destino) if t.destino else None}.get(alvo)
                if not arq or not os.path.exists(arq):
                    return self._erro(404, "Arquivo não encontrado.")
                _abrir_no_sistema(arq)
                return self._json({"ok": True})
        except Exception as e:  # noqa: BLE001
            registrar_erro("api", e)
            return self._erro(500, "Erro interno. Os detalhes técnicos foram registrados.")
        return self._erro(404, "Endereço desconhecido.")

    def do_PUT(self):
        if not self._host_ok():
            return self._erro(403, "Acesso negado.")
        if not self._autorizado():
            return self._erro(401, "Chave ausente ou inválida.")
        caminho, _ = self._rota()
        if caminho != "/api/v1/config":
            return self._erro(404, "Endereço desconhecido.")
        novo = self._ler_json()
        cfg = self.app.config
        if novo.get("modelo") in ("preciso", "rapido", "expresso"):
            cfg["modelo"] = novo["modelo"]
        if "processos" in novo:
            p = novo["processos"]
            cfg["processos"] = int(p) if isinstance(p, int) and 1 <= p <= 32 else None
        if novo.get("pasta_saida"):
            cfg["pasta_saida"] = str(novo["pasta_saida"])
        salvar_config(cfg)
        return self._json(cfg)

    def do_DELETE(self):
        if not self._host_ok():
            return self._erro(403, "Acesso negado.")
        if not self._autorizado():
            return self._erro(401, "Chave ausente ou inválida.")
        caminho, _ = self._rota()
        m = re.fullmatch(r"/api/v1/trabalhos/([0-9a-f]{12})", caminho)
        if not m:
            return self._erro(404, "Endereço desconhecido.")
        if self.app.fila.remover(m.group(1)):
            return self._json({"ok": True})
        return self._erro(409, "O trabalho está em andamento; foi pedido o cancelamento.")

    def do_OPTIONS(self):
        # sem CORS: pedidos de outros sites com cabeçalhos próprios são recusados pelo navegador
        self.send_response(403)
        self.end_headers()

    # ------------------------------------------------------------------ criação de trabalhos

    def _criar(self, qs):
        tipo = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if tipo == "application/json":
            d = self._ler_json()
            origem = d.get("caminho")
            if not origem or not os.path.isfile(origem):
                return self._erro(400, "Arquivo não encontrado.")
            if not origem.lower().endswith(".pdf"):
                return self._erro(400, "Envie um arquivo PDF.")
            pasta = d.get("pasta_destino") or None
            t = self.app.novo_trabalho(os.path.abspath(origem), pasta, d.get("modelo"))
            return self._json(t.publico(), 201)
        if tipo == "application/pdf":
            return self._receber_envio(qs)
        return self._erro(415, "Use application/json (com o caminho do arquivo) ou application/pdf.")

    def _receber_envio(self, qs):
        """PDF arrastado para a janela do navegador: o navegador não informa o caminho do arquivo, então o
        conteúdo é recebido e gravado na pasta de saída escolhida (como arquivo oculto, apagado ao final)."""
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > LIMITE_ENVIO:
            return self._erro(413, "Arquivo vazio ou grande demais.")
        nome = Path((qs.get("nome") or ["documento.pdf"])[0]).name
        if not nome.lower().endswith(".pdf"):
            nome += ".pdf"
        pasta = Path(self.app.config.get("pasta_saida") or pasta_saida_padrao())
        pasta.mkdir(parents=True, exist_ok=True)
        tmp = pasta / f".envio-{uuid.uuid4().hex[:10]}.pdf"
        recebidos = 0
        with open(tmp, "wb") as f:
            while recebidos < n:
                bloco = self.rfile.read(min(1 << 20, n - recebidos))
                if not bloco:
                    break
                f.write(bloco)
                recebidos += len(bloco)
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.kernel32.SetFileAttributesW(str(tmp), 0x2)
            except Exception:
                pass
        with open(tmp, "rb") as f:
            inicio = f.read(1024)
        if recebidos != n or b"%PDF" not in inicio:
            tmp.unlink(missing_ok=True)
            return self._erro(400, "O arquivo enviado não é um PDF.")
        modelo = (qs.get("modelo") or [None])[0]
        t = self.app.novo_trabalho(str(tmp), str(pasta), modelo, nome=nome, temporario=str(tmp))
        return self._json(t.publico(), 201)

    def _escolher(self):
        if sys.platform != "win32":
            return self._erro(501, "Disponível só no Windows. Arraste o arquivo para a janela.")
        from .dialogos import escolher_pdfs
        arquivos = escolher_pdfs(self.app.config.get("ultima_pasta", ""))
        criados = []
        for a in arquivos:
            criados.append(self.app.novo_trabalho(a, None, None).publico())
        if arquivos:
            self.app.config["ultima_pasta"] = os.path.dirname(arquivos[0])
            salvar_config(self.app.config)
        return self._json({"trabalhos": criados})

    def _escolher_pasta(self):
        if sys.platform != "win32":
            return self._erro(501, "Disponível só no Windows.")
        from .dialogos import escolher_pasta
        pasta = escolher_pasta(self.app.config.get("pasta_saida", ""))
        if pasta:
            self.app.config["pasta_saida"] = pasta
            salvar_config(self.app.config)
        return self._json(self.app.config)
