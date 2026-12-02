"""Teste de regressão do OCR Local (sem pytest; rode com `python testes/teste_ocr.py`).

Variáveis de ambiente:
  OCRLOCAL_TESSDATA  pasta com por.traineddata e osd.traineddata (obrigatória fora da instalação)
  PSEUDO_SRC         pasta "src" do Pseudonimizador 1.3.0 (opcional): ativa o teste de compatibilidade,
                     que gera o PDF pseudonimizado a partir da cópia com OCR e confere que nenhum dado real
                     sobra no texto do resultado.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

import pymupdf  # noqa: E402

from ocrlocal import montagem, numeros  # noqa: E402
from ocrlocal.classificacao import classificar_documento  # noqa: E402
from ocrlocal.trabalhos import Trabalho  # noqa: E402

FALHAS: list[str] = []


def confere(cond, msg):
    print(("  ok    " if cond else "  FALHA ") + msg)
    if not cond:
        FALHAS.append(msg)


def teste_numeros():
    print("Validadores e correções numéricas")
    confere(numeros.cpf_valido("529.982.247-25") and not numeros.cpf_valido("529.982.247-24"), "CPF")
    confere(numeros.cnpj_valido("11.222.333/0001-81") and not numeros.cnpj_valido("11.222.333/0001-80"), "CNPJ")
    confere(numeros.cnj_valido("0701234-95.2025.8.01.0001") and not numeros.cnj_valido("0701234-56.2025.8.01.0001"),
            "processo (CNJ)")
    confere(numeros.corrigir_palavra("NEH3l53") == "NEH3153", "placa com l no lugar de 1")
    confere(numeros.corrigir_palavra("2O25,") == "2025,", "O no lugar de 0 em número")
    confere(numeros.corrigir_palavra("Olá") == "Olá", "palavra comum intacta")
    confere(numeros.pode_juntar("529.982.", "247-25"), "junção de CPF partido")
    confere(numeros.corrigir_por_validacao("529.982.247-2S") == "529.982.247-25", "S no lugar de 5 fecha o DV")
    confere(numeros.chassi("9BWZZZ377VTO04251") == ("9BWZZZ377VT004251", False), "chassi com O corrigido")
    confere(numeros.padronizar("529,982,247-25,") == "529.982.247-25,", "CPF válido com vírgulas padronizado")
    confere(numeros.padronizar("529.982.247-24") == "529.982.247-24", "CPF inválido não é reescrito")
    confere(numeros.chassi("9BWZZZ377VTO004251")[1], "chassi com 18 caracteres sinalizado")


def teste_completo(pasta: Path):
    print("Classificação, reconhecimento e gravação")
    casos = pasta / "casos.pdf"
    subprocess.check_call([sys.executable, str(RAIZ / "testes" / "gerar_casos.py"), str(casos)],
                          stdout=subprocess.DEVNULL)
    esperado = {1: "digitalizada", 2: "digitalizada", 3: "digitalizada", 4: "mista", 5: "digitalizada",
                6: "digitalizada", 7: "texto", 8: "digitalizada", 9: "ocr_ruim", 10: "ilegivel"}
    folhas = classificar_documento(str(casos))
    for f in folhas:
        confere(f.situacao == esperado[f.indice + 1], f"folha {f.indice + 1} classificada como {f.situacao}")

    sha_antes = _sha(casos)
    saida = pasta / "saida"
    t = Trabalho(origem=str(casos), pasta_destino=str(saida), processos=3)
    t0 = time.time()
    t.executar()
    confere(t.estado == "concluido", f"trabalho concluído ({t.estado} {t.erro or ''}) em {time.time() - t0:.1f} s")
    confere(_sha(casos) == sha_antes, "PDF original não foi alterado")
    doc = pymupdf.open(t.destino)
    man = json.loads(Path(t.manifesto).read_text(encoding="utf-8"))
    vinc = montagem.ler_vinculo(doc)
    confere(vinc.get(montagem.CHAVE_SHA) == sha_antes, "SHA-256 do original gravado no PDF (item 6)")
    confere(man["original"]["sha256"] == sha_antes and man["formato"] == "ocr-local/1", "manifesto com vínculo e formato")
    confere(all(p.rotation == 0 for p in doc), "todas as folhas com /Rotate 0 (rotação embutida)")

    corpo = "Autor: João da Silva Pereira, CPF 529.982.247-25"
    for n in (1, 2, 3, 8):
        texto = doc[n - 1].get_text()
        confere(corpo in texto, f"folha {n}: texto reconhecido em ordem")
    t1 = doc[0].get_text()
    confere(t1.count("Este documento é cópia do original") == 1, "carimbo vertical não duplicado (item 7)")
    confere("NEH3153" in doc[0].get_text(), "placa lida corretamente")
    t4 = doc[3].get_text()
    confere("Conforme se verifica" in t4 and "111.444.777-35" in t4, "folha mista: texto próprio + captura de tela")
    confere(t4.count("Conforme se verifica") == 1, "folha mista: texto próprio não duplicado")
    t5 = doc[4].get_text()
    confere(t5.index("Nome:") < t5.index("Francisca") < t5.index("CPF:") < t5.index("111.444.777-35"),
            "formulário lido por linha (rótulo e valor juntos)")
    confere(doc[5].get_text().strip() == "fls. 17", "folha em branco sem texto inventado")
    confere(doc[6].get_text() == pymupdf.open(casos)[6].get_text(), "folha com texto próprio intacta")
    t9 = doc[8].get_text()
    confere("Xq3" not in t9 and corpo in t9, "camada de OCR ruim substituída")
    t10 = doc[9].get_text()
    confere("VeTY" not in t10 or "]" not in t10, "texto embaralhado substituído pela leitura da imagem")
    info = {f["folha"]: f for f in man["folhas"]}
    confere(info[2].get("rotacao_corrigida") and info[3].get("rotacao_corrigida"), "folhas giradas registradas")
    confere(info[9].get("camada_anterior_removida"), "manifesto registra camada anterior removida")
    confere(info[10].get("rasterizada"), "manifesto registra folha rasterizada")
    confere(6 in man["resumo"]["folhas_vazias"] and 6 not in man["resumo"]["sem_resultado"],
            "folha em branco não é alerta")
    # caixas do manifesto = palavras extraídas da cópia
    ok = tot = 0
    for f in man["folhas"]:
        if not f.get("palavras"):
            continue
        ws = doc[f["folha"] - 1].get_text("words")
        for x0, y0, x1, y1, txt, conf, d in f["palavras"]:
            tot += 1
            ok += any(abs(w[0] - x0) < 3 and abs(w[1] - y0) < 4 and w[4] == txt for w in ws)
    confere(tot and ok / tot > 0.97, f"caixas do manifesto conferem com o PDF ({ok}/{tot})")
    rel = Path(t.relatorio).read_text(encoding="utf-8")
    confere("529.982.247-25" not in rel and "Francisca" not in rel, "relatório sem conteúdo do documento")

    t2 = Trabalho(origem=str(casos), pasta_destino=str(saida))
    t2.executar()
    confere(t2.estado == "reaproveitado", "cache por hash: segunda execução reaproveita o resultado")
    return t.destino


def teste_limite_de_tempo(pasta: Path):
    print("Folha que passa do limite de tempo não trava o trabalho")
    from ocrlocal import trabalhos
    antes = trabalhos.LIMITE_SEGUNDOS_FOLHA
    trabalhos.LIMITE_SEGUNDOS_FOLHA = 0.05
    try:
        t = Trabalho(origem=str(pasta / "casos.pdf"), pasta_destino=str(pasta / "lento"), processos=2)
        t0 = time.time()
        t.executar()
        confere(t.estado == "concluido" and t.resumo["falhas"], f"falhas registradas, sem travar "
                f"({time.time() - t0:.1f} s; folhas com falha: {t.resumo.get('falhas')})")
    finally:
        trabalhos.LIMITE_SEGUNDOS_FOLHA = antes


def teste_pseudonimizador(pdf_ocr: str, pasta: Path):
    src = os.environ.get("PSEUDO_SRC")
    if not src:
        print("Compatibilidade com o Pseudonimizador: pulado (defina PSEUDO_SRC)")
        return
    print("Compatibilidade com o Pseudonimizador (extração, análise e PDF com tarjas)")
    sys.path.insert(0, src)
    from pseudonimizador import motor, saida
    doc = motor.extrair(pdf_ocr)
    confere(not doc.metadados.get("_ocr_auto") and not doc.metadados.get("_ilegiveis"),
            "nenhuma folha cai no OCR automático do Pseudonimizador")
    try:
        from pseudonimizador import ocr_local   # existe a partir da 1.3.1 (patch de integração)
    except ImportError:
        ocr_local = None
    if ocr_local:
        original = pasta / "casos.pdf"
        confere(doc.sha256 == _sha(original), "1.3.1: o cofre identifica a cópia pelo hash do original (item 6)")
        confere(motor.paginas_sem_texto(doc) == [], "1.3.1: nenhuma folha sem texto depois do OCR")
        sem_texto_original = motor.paginas_sem_texto(motor.extrair(str(original)))
        confere({1, 2, 6} <= set(sem_texto_original), "1.3.1: folhas com carimbo detectadas como digitalizadas "
                f"({sem_texto_original})")
    an = motor.analisar(doc, usar_modelo=False, protegidos=["Poder Judiciário", "Rio Branco"])
    motor.atribuir_marcadores(an.entidades)
    destino = str(pasta / "pseudo.pdf")
    saida.gerar_pdf(pdf_ocr, destino, an.entidades, "DOC01", ["Poder Judiciário", "Rio Branco"], None, None, set())
    segredos = ["529.982.247-25", "111.444.777-35", "99912-3456", "NEH3153", "11.222.333/0001-81",
                "4455667788", "69900-123", "3224-5566", "Francisca", "Aparecida"]
    o = pymupdf.open(destino)
    sobras = {i + 1: [s for s in segredos if s in p.get_text()] for i, p in enumerate(o)}
    sobras = {k: v for k, v in sobras.items() if v}
    confere(not sobras, f"nenhum dado real no texto do PDF pseudonimizado {sobras or ''}")
    # O que importa é o que se VÊ: lê a imagem de cada folha do PDF pseudonimizado nas quatro orientações.
    # (Foi assim que apareceu o defeito da 1.3.0 em folha endireitada: texto limpo, imagem com os dados.)
    legiveis = visiveis_na_imagem(destino, segredos)
    confere(not legiveis, f"nenhum dado real legível na IMAGEM do PDF pseudonimizado {legiveis or ''}")


def visiveis_na_imagem(caminho: str, segredos: list[str]) -> dict:
    from tesserocr import PSM, PyTessBaseAPI
    from ocrlocal.caminhos import pasta_tessdata
    api = PyTessBaseAPI(path=str(pasta_tessdata()), lang="por", psm=PSM.AUTO)
    achados = {}
    try:
        for i, p in enumerate(pymupdf.open(caminho)):
            for giro in (0, 90, 180, 270):
                pix = p.get_pixmap(matrix=pymupdf.Matrix(200 / 72, 200 / 72).prerotate(giro), alpha=False)
                api.SetImageBytes(bytes(pix.samples), pix.width, pix.height, pix.n, pix.stride)
                api.SetSourceResolution(200)
                texto = (api.GetUTF8Text() or "").replace("\n", " ")
                for s_ in segredos:
                    if s_ in texto:
                        achados.setdefault(i + 1, set()).add(s_)
    finally:
        api.End()
    return {k: sorted(v) for k, v in achados.items()}


def _sha(p):
    import hashlib
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


if __name__ == "__main__":
    if not os.environ.get("OCRLOCAL_TESSDATA") and not (RAIZ / "tessdata" / "por.traineddata").exists():
        sys.exit("Defina OCRLOCAL_TESSDATA com a pasta que contém por.traineddata e osd.traineddata.")
    with tempfile.TemporaryDirectory() as d:
        os.environ.setdefault("OCRLOCAL_DADOS", str(Path(d) / "dados"))
        pasta = Path(d)
        teste_numeros()
        pdf = teste_completo(pasta)
        teste_limite_de_tempo(pasta)
        teste_pseudonimizador(pdf, pasta)
    print()
    print("RESULTADO:", "tudo certo" if not FALHAS else f"{len(FALHAS)} falha(s)")
    sys.exit(1 if FALHAS else 0)
