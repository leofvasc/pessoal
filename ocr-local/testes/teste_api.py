"""Teste do servidor local e da API (rode com `python testes/teste_api.py`; exige OCRLOCAL_TESSDATA).

Sobe o servidor em modo de serviço numa pasta de dados temporária e confere: recusa sem chave, com Host ou
Origin de fora; envio por caminho; envio do conteúdo (como faz a janela do navegador); manifesto;
cancelamento seguido de retomada; encerramento.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FALHAS = []


def confere(cond, msg):
    print(("  ok    " if cond else "  FALHA ") + msg)
    if not cond:
        FALHAS.append(msg)


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        env = dict(os.environ, OCRLOCAL_DADOS=str(d / "dados"), OCRLOCAL_SAIDA=str(d / "arrastados"),
                   PYTHONPATH=str(RAIZ / "src"))
        os.environ.update({k: env[k] for k in ("OCRLOCAL_DADOS", "OCRLOCAL_SAIDA")})
        sys.path.insert(0, str(RAIZ / "src"))
        casos = d / "casos.pdf"
        subprocess.check_call([sys.executable, str(RAIZ / "testes" / "gerar_casos.py"), str(casos)],
                              stdout=subprocess.DEVNULL)
        grande = d / "grande.pdf"
        import pymupdf
        src = pymupdf.open(casos)
        g = pymupdf.open()
        for _ in range(4):
            g.insert_pdf(src, from_page=0, to_page=4)
        g.save(grande)

        srv = subprocess.Popen([sys.executable, "-m", "ocrlocal", "--servico", "--porta", "0"], env=env)
        try:
            from ocrlocal.cliente import Cancelado, ClienteOCR
            for _ in range(40):
                if (d / "dados" / "servidor.json").exists():
                    break
                time.sleep(0.25)
            dados = json.loads((d / "dados" / "servidor.json").read_text())
            u = dados["url"]
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def status(req):
                try:
                    return op.open(req, timeout=5).status
                except urllib.error.HTTPError as e:
                    return e.code

            print("Segurança")
            confere(status(urllib.request.Request(u + "/api/v1/trabalhos")) == 401, "sem chave: 401")
            auth = {"Authorization": "Bearer " + dados["chave"]}
            confere(status(urllib.request.Request(u + "/api/v1/trabalhos", headers={**auth, "Host": "evil.com"})) == 403,
                    "Host de fora: 403")
            confere(status(urllib.request.Request(u + "/api/v1/trabalhos",
                                                  headers={**auth, "Origin": "https://evil.com"})) == 403,
                    "Origin de fora: 403")
            confere(status(urllib.request.Request(u + "/")) == 403, "janela sem cookie: 403")
            confere(status(urllib.request.Request(u + "/api/v1/saude")) == 200, "saúde sem chave: 200")

            print("Trabalhos")
            c = ClienteOCR.conectar(iniciar=False)
            t = c.enviar(str(casos), pasta_destino=str(d / "saida"))
            f = c.aguardar(t["id"])
            confere(f["estado"] == "concluido" and Path(f["destino"]).exists(), "envio por caminho")
            m = c.manifesto(t["id"])
            confere(m["formato"] == "ocr-local/1" and len(m["folhas"]) == 10, "manifesto pela API")
            conteudo = casos.read_bytes()
            t2 = c._pedido("POST", "/api/v1/trabalhos?nome=Autos%20de%20teste.pdf", conteudo, tipo="application/pdf")
            f2 = c.aguardar(t2["id"])
            confere(f2["estado"] == "concluido" and f2["destino"].endswith("Autos de teste_OCR.pdf"),
                    "envio do conteúdo (janela do navegador)")
            sobras = list((d / "arrastados").glob(".envio-*"))
            confere(not sobras, "cópia temporária do envio apagada")

            print("Cancelamento e retomada")
            t3 = c.enviar(str(grande), pasta_destino=str(d / "s3"))
            while c.estado(t3["id"])["folhas_feitas"] < 5:
                time.sleep(0.2)
            c.cancelar(t3["id"])
            try:
                c.aguardar(t3["id"])
            except Cancelado:
                pass
            confere(c.estado(t3["id"])["estado"] == "cancelado", "cancelado")
            confere((d / "s3" / "grande_OCR.parcial.jsonl").exists(), "progresso guardado na pasta de destino")
            t4 = c.enviar(str(grande), pasta_destino=str(d / "s3"))
            f4 = c.aguardar(t4["id"])
            confere(f4["estado"] == "concluido" and f4["retomadas"] >= 5, f"retomado ({f4['retomadas']} folhas aproveitadas)")
            confere(not (d / "s3" / "grande_OCR.parcial.jsonl").exists(), "arquivo de retomada apagado ao final")

            print("Cancelar e reenviar com outro modelo (regrava o arquivo de retomada)")
            t5 = c.enviar(str(grande), pasta_destino=str(d / "s5"), modelo="preciso")
            while c.estado(t5["id"])["folhas_feitas"] < 3:
                time.sleep(0.2)
            c.cancelar(t5["id"])
            try:
                c.aguardar(t5["id"])
            except Cancelado:
                pass
            t6 = c.enviar(str(grande), pasta_destino=str(d / "s5"), modelo="rapido")
            f6 = c.aguardar(t6["id"])
            confere(f6["estado"] == "concluido" and f6["retomadas"] == 0,
                    "concluído com o outro modelo, sem aproveitar folhas do modelo anterior")

            print("Encerramento")
            c._pedido("POST", "/api/v1/encerrar", {})
            srv.wait(10)
            confere(srv.returncode is not None, "servidor encerrado")
            confere(not (d / "dados" / "servidor.json").exists(), "servidor.json removido")
            log = d / "dados" / "erros_tecnicos.log"
            confere(not log.exists() or "casos" not in log.read_text(), "registro técnico sem nome de arquivo")
        finally:
            if srv.poll() is None:
                srv.kill()
    print("\nRESULTADO:", "tudo certo" if not FALHAS else f"{len(FALHAS)} falha(s)")
    return 1 if FALHAS else 0


if __name__ == "__main__":
    sys.exit(main())
