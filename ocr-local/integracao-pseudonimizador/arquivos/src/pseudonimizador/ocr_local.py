"""Integração com o OCR Local (programa separado, instalado à parte).

O que este módulo faz:
- `disponivel()`: diz se o OCR Local está instalado ou em execução neste computador;
- `aplicar_ocr()`: envia o PDF ao OCR Local pela API local e devolve um resumo no mesmo formato de
  `ocr.aplicar_ocr` (a janela trata os dois do mesmo jeito);
- `vinculo()`: lê o SHA-256 do PDF original gravado pelo OCR Local, para o cofre reconhecer o documento;
- `validar()`: confere o PDF escolhido antes da análise (item 19 do caderno de requisitos) e devolve avisos.

Se o OCR Local não estiver instalado, o Pseudonimizador continua usando o próprio OCR (ocr.py).
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .motor import Cancelado

FORMATOS_ACEITOS = ("ocr-local/1",)
CHAVE_FORMATO = "OCRLocal_Formato"
CHAVE_SHA = "OCRLocal_SHA256Original"


def disponivel() -> bool:
    try:
        from .ocr_local_cliente import instalado
        return instalado()
    except Exception:
        return False


def aplicar_ocr(origem: str, destino: str, progresso=None, cancelar=None) -> dict:
    """Mesmo contrato de ocr.aplicar_ocr. O OCR Local grava ao lado do `destino` também o manifesto
    (.ocr.json) e o relatório por folha (.relatorio.html)."""
    from .ocr_local_cliente import Cancelado as CanceladoOCR
    from .ocr_local_cliente import ClienteOCR, ErroOCR
    t0 = time.time()
    if progresso:
        progresso(0.0, "Conectando ao OCR Local…")
    try:
        c = ClienteOCR.conectar()
        destino_p = Path(destino)
        t = c.enviar(origem, pasta_destino=str(destino_p.parent))
        final = c.aguardar(t["id"], progresso=progresso, cancelar=cancelar)
        manifesto = c.manifesto(t["id"])
    except CanceladoOCR:
        raise Cancelado() from None
    except ErroOCR as e:
        raise RuntimeError(f"OCR Local: {e}") from None
    gerado = final["destino"]
    # o OCR Local escolhe o nome <original>_OCR.pdf na pasta pedida; se o usuário escolheu outro nome, renomeia
    if Path(gerado) != destino_p and not destino_p.exists():
        try:
            Path(gerado).replace(destino_p)
            for suf in (".ocr.json", ".relatorio.html"):
                antigo = Path(str(Path(gerado).with_suffix("")) + suf)
                if antigo.exists():
                    antigo.replace(Path(str(destino_p.with_suffix("")) + suf))
            gerado = str(destino_p)
        except OSError:
            pass
    r = manifesto.get("resumo", {})
    folhas = manifesto.get("folhas", [])
    return {
        "destino": gerado,
        "tratadas": [f["folha"] for f in folhas if f.get("ocr") == "feito"],
        "sem_resultado": r.get("sem_resultado", []) + r.get("falhas", []),
        "giradas": r.get("giradas", []),
        "duvidosas": r.get("duvidosas", []),
        "ilegiveis": r.get("com_trechos_ilegiveis", []),
        "numeros": r.get("com_numeros_a_conferir", []),
        "nota_media": r.get("nota_media"),
        "relatorio": final.get("relatorio"),
        "total": manifesto.get("original", {}).get("folhas", 0),
        "duracao": time.time() - t0,
        "motor": "OCR Local",
    }


def _info(doc) -> dict:
    tipo, valor = doc.xref_get_key(-1, "Info")
    if tipo != "xref":
        return {}
    xref = int(valor.split()[0])
    r = {}
    for chave in (CHAVE_FORMATO, CHAVE_SHA):
        t, v = doc.xref_get_key(xref, chave)
        if t == "string":
            r[chave] = v
    return r


def vinculo(doc) -> str | None:
    """SHA-256 do PDF original, se o arquivo veio do OCR Local (item 6). O cofre usa esse hash para que
    reprocessar o original, com ou sem OCR, mantenha os mesmos marcadores."""
    info = _info(doc)
    sha = info.get(CHAVE_SHA, "")
    if info.get(CHAVE_FORMATO) in FORMATOS_ACEITOS and re.fullmatch(r"[0-9a-f]{64}", sha):
        return sha
    return None


def validar(caminho: str, amostra: int = 80) -> list[str]:
    """Item 19: confere o PDF antes da análise. Devolve avisos para o usuário (lista vazia se nada a dizer).
    Com `amostra`, examina só essa quantidade de folhas, distribuídas ao longo do arquivo (resposta rápida)."""
    import pymupdf
    from .classificacao_folhas import classificar
    avisos = []
    with pymupdf.open(caminho) as doc:
        info = _info(doc)
        formato = info.get(CHAVE_FORMATO)
        if formato and formato not in FORMATOS_ACEITOS:
            avisos.append(f"⚠ O PDF foi gerado por uma versão do OCR Local com formato {formato}, que esta versão "
                          "do Pseudonimizador não conhece. Atualize o Pseudonimizador antes de continuar.")
        sem_texto, fora_ordem = [], []
        total = doc.page_count
        indices = range(total)
        if amostra and total > amostra:
            indices = sorted({int(i * total / amostra) for i in range(amostra)})
        for i in indices:
            pagina = doc[i]
            f = classificar(pagina)
            if f.precisa_ocr:
                sem_texto.append(pagina.number + 1)
            elif f.situacao == "texto" and _ordem_suspeita(pagina):
                fora_ordem.append(pagina.number + 1)
    if formato:
        brancas = folhas_em_branco(caminho)
        sem_texto = [n for n in sem_texto if n not in brancas]
    if sem_texto and not formato:
        pass   # o aviso de folhas sem texto já é dado pela janela (ocr.paginas_sem_texto)
    elif sem_texto:
        avisos.append(f"⚠ {len(sem_texto)} folha(s) do PDF com OCR continuam sem texto reconhecido (por exemplo: "
                      f"{_lista(sem_texto)}). O conteúdo delas não será analisado nem trocado. Confira o relatório do OCR.")
    if fora_ordem:
        avisos.append(f"⚠ O texto de {len(fora_ordem)} folha(s) parece estar fora de ordem (por exemplo: "
                      f"{_lista(fora_ordem)}). Nomes divididos entre linhas podem não ser encontrados; confira "
                      "essas folhas na revisão.")
    if formato:
        man = _manifesto(caminho)
        if man is None:
            avisos.append("ℹ O PDF veio do OCR Local, mas o arquivo .ocr.json com o relatório por folha não está "
                          "na mesma pasta. A análise continua, sem a lista de folhas a conferir.")
        else:
            r = man.get("resumo", {})
            conferir = sorted(set(r.get("duvidosas", [])) | set(r.get("com_trechos_ilegiveis", []))
                              | set(r.get("com_numeros_a_conferir", [])) | set(r.get("sem_resultado", []))
                              | set(r.get("falhas", [])))
            if conferir:
                avisos.append(f"⚠ O OCR Local indicou {len(conferir)} folha(s) a conferir: {_lista(conferir)}. Um nome "
                              "ou número mal lido não é trocado. Compare essas folhas com a imagem na revisão.")
    return avisos


def folhas_em_branco(caminho: str) -> set[int]:
    """Folhas que o OCR Local examinou e achou em branco (não são "folha sem texto" a avisar)."""
    man = _manifesto(caminho)
    if not man:
        return set()
    return {f["folha"] for f in man.get("folhas", []) if f.get("em_branco") or f.get("situacao") == "vazia"}


def _manifesto(caminho: str) -> dict | None:
    p = Path(str(Path(caminho).with_suffix("")) + ".ocr.json")
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _ordem_suspeita(pagina) -> bool:
    """Texto fora de ordem: muitas voltas para cima entre linhas consecutivas de uma mesma coluna."""
    linhas = []
    for b in pagina.get_text("dict", flags=0).get("blocks", []):
        for l in b.get("lines", []):
            if abs(l.get("dir", (1, 0))[0]) > 0.9 and any(s.get("text", "").strip() for s in l.get("spans", [])):
                linhas.append(l["bbox"])
    if len(linhas) < 12:
        return False
    voltas = 0
    for a, b in zip(linhas, linhas[1:]):
        altura = max(1.0, a[3] - a[1])
        mesma_coluna = not (b[0] > a[2] or b[2] < a[0])
        if mesma_coluna and b[1] < a[1] - 2 * altura:
            voltas += 1
    return voltas / (len(linhas) - 1) > 0.25


def _lista(nums: list[int], n: int = 12) -> str:
    texto = ", ".join(map(str, nums[:n]))
    return texto + ("…" if len(nums) > n else "")
