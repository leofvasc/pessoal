"""Cliente da API do OCR Local. Só biblioteca padrão: pode ser copiado para outro programa (o
Pseudonimizador usa uma cópia deste arquivo).

Uso típico:
    c = ClienteOCR.conectar()                   # localiza o servidor; se preciso, inicia o OCR Local
    t = c.enviar(r"C:\\autos\\processo.pdf")     # o resultado vai para C:\\autos\\processo_OCR.pdf
    final = c.aguardar(t["id"], progresso=lambda f, msg: print(f, msg))
    manifesto = c.manifesto(t["id"])
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

FORMATOS_ACEITOS = ("ocr-local/1",)


class ErroOCR(Exception):
    pass


class Cancelado(Exception):
    pass


def _pasta_dados() -> Path:
    if os.environ.get("OCRLOCAL_DADOS"):
        return Path(os.environ["OCRLOCAL_DADOS"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "OCRLocal"
    return Path.home() / ".local" / "share" / "OCRLocal"


def pasta_instalacao() -> Path | None:
    """Pasta onde o OCR Local está instalado (registro do Windows, variável de ambiente ou local padrão)."""
    candidatos = []
    if os.environ.get("OCRLOCAL_PROGRAMA"):
        candidatos.append(Path(os.environ["OCRLOCAL_PROGRAMA"]))
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\OCRLocal") as k:
                candidatos.append(Path(winreg.QueryValueEx(k, "Pasta")[0]))
        except Exception:
            pass
        candidatos.append(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "OCR Local")
    for c in candidatos:
        if (c / "src" / "ocrlocal").is_dir():
            return c
    return None


def instalado() -> bool:
    return pasta_instalacao() is not None or _ler_servidor() is not None


def _ler_servidor() -> dict | None:
    try:
        return json.loads((_pasta_dados() / "servidor.json").read_text(encoding="utf-8"))
    except Exception:
        return None


class ClienteOCR:
    def __init__(self, url: str, chave: str):
        self.url = url.rstrip("/")
        self.chave = chave

    # ------------------------------------------------------------------ conexão

    @classmethod
    def conectar(cls, iniciar: bool = True, espera: float = 40.0) -> "ClienteOCR":
        """Conecta ao servidor em execução; se não houver, inicia o OCR Local em modo de serviço (sem abrir
        janela) e espera ficar pronto."""
        c = cls._existente()
        if c:
            return c
        if not iniciar:
            raise ErroOCR("O OCR Local não está em execução.")
        pasta = pasta_instalacao()
        if not pasta:
            raise ErroOCR("O OCR Local não está instalado neste computador.")
        exe = pasta / "python" / ("pythonw.exe" if sys.platform == "win32" else "python")
        if not exe.exists():
            exe = Path(sys.executable)
        opcoes = {}
        if sys.platform == "win32":
            opcoes["creationflags"] = 0x08000000 | 0x00000200   # sem console, novo grupo de processos
        subprocess.Popen([str(exe), "-m", "ocrlocal", "--servico"], cwd=str(pasta), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, **opcoes)
        limite = time.time() + espera
        while time.time() < limite:
            time.sleep(0.5)
            c = cls._existente()
            if c:
                return c
        raise ErroOCR("O OCR Local não respondeu. Abra o programa pelo atalho e tente de novo.")

    @classmethod
    def _existente(cls) -> "ClienteOCR | None":
        dados = _ler_servidor()
        if not dados:
            return None
        c = cls(dados["url"], dados["chave"])
        try:
            s = c.saude()
        except Exception:
            return None
        if s.get("formato") not in FORMATOS_ACEITOS:
            raise ErroOCR(f"Versão do OCR Local incompatível (formato {s.get('formato')}). Atualize os programas.")
        return c

    # ------------------------------------------------------------------ chamadas

    def _pedido(self, metodo: str, caminho: str, dados=None, tipo="application/json", bruto=False, tempo=30):
        corpo = None
        if dados is not None:
            corpo = dados if isinstance(dados, bytes) else json.dumps(dados).encode("utf-8")
        req = urllib.request.Request(self.url + caminho, data=corpo, method=metodo)
        req.add_header("Authorization", f"Bearer {self.chave}")
        if corpo is not None:
            req.add_header("Content-Type", tipo)
        # o servidor é local: nunca passar por proxy
        abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with abridor.open(req, timeout=tempo) as r:
                conteudo = r.read()
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("erro")
            except Exception:
                msg = None
            raise ErroOCR(msg or f"Erro {e.code} do OCR Local.") from None
        except urllib.error.URLError as e:
            raise ErroOCR("Não foi possível falar com o OCR Local.") from e
        return conteudo if bruto else json.loads(conteudo.decode("utf-8"))

    def saude(self) -> dict:
        return self._pedido("GET", "/api/v1/saude", tempo=3)

    def enviar(self, caminho: str, pasta_destino: str | None = None, modelo: str | None = None) -> dict:
        d = {"caminho": os.path.abspath(caminho)}
        if pasta_destino:
            d["pasta_destino"] = pasta_destino
        if modelo:
            d["modelo"] = modelo
        return self._pedido("POST", "/api/v1/trabalhos", d)

    def estado(self, id_: str) -> dict:
        return self._pedido("GET", f"/api/v1/trabalhos/{id_}")

    def cancelar(self, id_: str) -> dict:
        return self._pedido("POST", f"/api/v1/trabalhos/{id_}/cancelar", {})

    def manifesto(self, id_: str) -> dict:
        return self._pedido("GET", f"/api/v1/trabalhos/{id_}/manifesto", tempo=120)

    def aguardar(self, id_: str, progresso=None, cancelar=None, intervalo: float = 0.7) -> dict:
        """Acompanha o trabalho até o fim. `progresso(fração, mensagem)`; `cancelar()` -> bool."""
        while True:
            t = self.estado(id_)
            if progresso:
                msg = t.get("etapa", "")
                if t.get("restante_s"):
                    m = max(1, round(t["restante_s"] / 60))
                    msg += f" (cerca de {m} min restante{'s' if m > 1 else ''})"
                progresso(float(t.get("progresso", 0.0)), msg)
            if t["estado"] in ("concluido", "reaproveitado"):
                return t
            if t["estado"] == "erro":
                raise ErroOCR(t.get("erro") or "O OCR Local não conseguiu concluir.")
            if t["estado"] == "cancelado":
                raise Cancelado()
            if cancelar and cancelar():
                self.cancelar(id_)
                raise Cancelado()
            time.sleep(intervalo)
