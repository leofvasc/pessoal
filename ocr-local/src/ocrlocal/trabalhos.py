"""Trabalhos de OCR: fila, processos auxiliares, retomada, cache e arquivos de saída (itens 14 a 18).

Regras de privacidade (item 17):
- o PDF original nunca é aberto para gravação;
- nada com conteúdo do documento é gravado fora da pasta de destino escolhida pelo usuário. O arquivo de
  retomada (".parcial.jsonl"), a cópia em gravação e o manifesto ficam ao lado do PDF de saída;
- o registro técnico (erros_tecnicos.log) guarda só o tipo do erro e o número do trabalho, sem nomes de
  arquivo nem texto.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing as mp
import os
import shutil
import sys
import threading
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import FORMATO, NOME_PROGRAMA, VERSAO
from .caminhos import MODELOS, pasta_dados, pasta_tessdata
from .classificacao import Folha, classificar_documento

LIMITE_SEGUNDOS_FOLHA = 240      # uma folha que passa disso é interrompida e tentada de novo em 200 dpi
MEMORIA_POR_PROCESSO_MB = 700    # pico medido: 540 MB por processo (modelo preciso, folha A4 a 300 dpi)
NOTA_DUVIDOSA = 70


# --------------------------------------------------------------------------- registro técnico

def registrar_erro(contexto: str, exc: BaseException | None = None) -> None:
    """Registra só o tipo do erro e as linhas do programa (nunca a mensagem, que pode conter nome de arquivo
    ou texto do documento)."""
    try:
        linhas = []
        if exc is not None:
            for quadro in traceback.extract_tb(exc.__traceback__):
                linhas.append(f"  {Path(quadro.filename).name}:{quadro.lineno} em {quadro.name}")
        with open(pasta_dados() / "erros_tecnicos.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {contexto} "
                    f"{type(exc).__name__ if exc else ''}\n" + "\n".join(linhas) + "\n")
    except Exception:
        pass


# --------------------------------------------------------------------------- recursos do computador

def memoria_livre_mb() -> int | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return int(st.ullAvailPhys // (1024 * 1024))
        with open("/proc/meminfo") as f:
            for linha in f:
                if linha.startswith("MemAvailable:"):
                    return int(linha.split()[1]) // 1024
    except Exception:
        return None
    return None


def numero_processos(pedido: int | None = None) -> int:
    """Item 18: usa os núcleos disponíveis sem passar da memória livre (8 GB de RAM: em geral 3 ou 4)."""
    nucleos = os.cpu_count() or 2
    n = pedido or max(1, min(4, nucleos - 1))
    livre = memoria_livre_mb()
    if livre is not None:
        n = min(n, max(1, (livre - 1000) // MEMORIA_POR_PROCESSO_MB))
    return max(1, int(n))


# --------------------------------------------------------------------------- processo auxiliar

def _laco_auxiliar(conexao, caminho: str, tessdata: str, idioma: str, expresso: bool = False) -> None:
    """Corre dentro de cada processo auxiliar: abre o PDF uma vez e reconhece as folhas que receber."""
    os.environ["OMP_THREAD_LIMIT"] = "1"
    try:
        import pymupdf
        from .reconhecimento import Reconhecedor
        rec = Reconhecedor(tessdata, idioma, expresso)
        doc = pymupdf.open(caminho)
    except BaseException as e:  # noqa: BLE001
        registrar_erro("auxiliar:inicio", e)
        try:
            conexao.send({"erro_inicio": type(e).__name__})
        except Exception:
            pass
        return
    conexao.send({"pronto": True})
    while True:
        try:
            msg = conexao.recv()
        except EOFError:
            break
        if msg is None:
            break
        folha_d, dpi = msg
        folha = Folha(**folha_d)
        try:
            res = rec.folha(doc[folha.indice], folha, dpi)
        except Exception as e:  # noqa: BLE001
            registrar_erro("auxiliar:folha", e)
            res = {"pagina": folha.indice + 1, "situacao": folha.situacao, "falha": type(e).__name__,
                   "palavras": []}
        conexao.send(res)
    rec.fechar()


class _Vaga:
    def __init__(self, ctx, caminho, tessdata, idioma, expresso=False):
        self.pai, filho = ctx.Pipe()
        self.proc = ctx.Process(target=_laco_auxiliar, args=(filho, caminho, tessdata, idioma, expresso),
                                daemon=True)
        self.proc.start()
        filho.close()
        self.tarefa = None      # (Folha, dpi, tentativa)
        self.inicio = 0.0
        self.pronto = False

    def encerrar(self, forcar=False):
        try:
            if not forcar and self.proc.is_alive():
                self.pai.send(None)
                self.proc.join(3)
        except Exception:
            pass
        if self.proc.is_alive():
            self.proc.kill()
            self.proc.join(3)
        try:
            self.pai.close()
        except Exception:
            pass


class Grupo:
    """Processos auxiliares com limite de tempo por folha. Uma folha que trava ou derruba o processo não
    trava o trabalho: o processo é substituído e a folha é tentada de novo, em resolução menor."""

    def __init__(self, caminho: str, tessdata: str, idioma: str, n: int, expresso: bool = False):
        self.ctx = mp.get_context("spawn")
        self.args = (caminho, tessdata, idioma, expresso)
        self.vagas = [_Vaga(self.ctx, *self.args) for _ in range(n)]

    def executar(self, folhas: list[Folha], ao_resultado, cancelado) -> None:
        from multiprocessing.connection import wait
        pendentes = [(f, None, 1) for f in folhas]
        ativos = 0
        falhas_inicio = 0
        while pendentes or ativos:
            if cancelado():
                return
            for v in self.vagas:
                if v.pronto and v.tarefa is None and pendentes:
                    f, dpi, tent = pendentes.pop(0)
                    try:
                        v.pai.send((asdict(f), dpi))
                    except Exception:
                        pendentes.insert(0, (f, dpi, tent))
                        self._substituir(v)
                        continue
                    v.tarefa = (f, dpi, tent)
                    v.inicio = time.time()
                    ativos += 1
            prontas = wait([v.pai for v in self.vagas], timeout=0.5)
            for v in self.vagas:
                if v.pai in prontas:
                    try:
                        msg = v.pai.recv()
                    except (EOFError, OSError):
                        msg = None
                    if msg is None:
                        # processo morreu (memória, falha da biblioteca): substitui e repete a folha
                        if v.tarefa:
                            ativos -= 1
                            pendentes.insert(0, self._repetir(v.tarefa, ao_resultado))
                        elif not v.pronto:
                            falhas_inicio += 1
                            if falhas_inicio > 3 * len(self.vagas):
                                raise ErroUsuario("Os processos de reconhecimento não conseguiram iniciar. "
                                                  "Reinstale o programa.")
                        self._substituir(v)
                        continue
                    if "pronto" in msg:
                        v.pronto = True
                        continue
                    if "erro_inicio" in msg:
                        falhas_inicio += 1
                        if falhas_inicio > 3 * len(self.vagas):
                            raise ErroUsuario("Os processos de reconhecimento não conseguiram iniciar. "
                                              "Reinstale o programa.")
                        self._substituir(v)
                        continue
                    v.tarefa = None
                    ativos -= 1
                    ao_resultado(msg)
                elif v.tarefa and time.time() - v.inicio > LIMITE_SEGUNDOS_FOLHA:
                    ativos -= 1
                    pendentes.insert(0, self._repetir(v.tarefa, ao_resultado))
                    self._substituir(v)
                elif not v.proc.is_alive():
                    if v.tarefa:
                        ativos -= 1
                        pendentes.insert(0, self._repetir(v.tarefa, ao_resultado))
                    else:
                        falhas_inicio += 1
                        if falhas_inicio > 3 * len(self.vagas):
                            raise ErroUsuario("Os processos de reconhecimento não conseguiram iniciar. "
                                              "Reinstale o programa.")
                    self._substituir(v)
            pendentes = [p for p in pendentes if p is not None]

    @staticmethod
    def _repetir(tarefa, ao_resultado):
        f, dpi, tent = tarefa
        if tent >= 2:
            ao_resultado({"pagina": f.indice + 1, "situacao": f.situacao, "falha": "tempo_esgotado",
                          "palavras": []})
            return None
        return (f, 200, tent + 1)

    def _substituir(self, v: _Vaga) -> None:
        i = self.vagas.index(v)
        v.encerrar(forcar=True)
        self.vagas[i] = _Vaga(self.ctx, *self.args)

    def encerrar(self, forcar=False):
        for v in self.vagas:
            v.encerrar(forcar)


# --------------------------------------------------------------------------- arquivos

def sha256_arquivo(caminho: str | Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def nomes_saida(destino_pdf: Path) -> dict:
    base = destino_pdf.with_suffix("")
    return {"pdf": destino_pdf, "manifesto": Path(str(base) + ".ocr.json"),
            "relatorio": Path(str(base) + ".relatorio.html"), "parcial": Path(str(base) + ".parcial.jsonl"),
            "gravando": Path(str(base) + ".gravando.tmp")}


def _apagar(caminho: Path) -> None:
    """Apaga antes de regravar. No Windows, abrir um arquivo OCULTO para sobrescrever é recusado
    (PermissionError), mesmo sem nenhum programa usando o arquivo."""
    try:
        caminho.unlink()
    except FileNotFoundError:
        pass


def _ocultar(caminho: Path) -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(caminho), 0x2)
        except Exception:
            pass


def ler_manifesto(caminho: Path) -> dict | None:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return None


def escolher_destino(origem: Path, pasta: Path | None, sha: str, modelo: str) -> tuple[Path, bool]:
    """Nome do PDF de saída (<nome>_OCR.pdf). Devolve (destino, reaproveitar). Reaproveita (cache por hash)
    quando já existe saída completa do mesmo original, com o mesmo modelo."""
    pasta = pasta or origem.parent
    base = origem.stem
    n = 1
    while True:
        nome = f"{base}_OCR.pdf" if n == 1 else f"{base}_OCR_{n}.pdf"
        destino = pasta / nome
        arqs = nomes_saida(destino)
        if not destino.exists() and not arqs["parcial"].exists():
            return destino, False
        man = ler_manifesto(arqs["manifesto"])
        if man and man.get("original", {}).get("sha256") == sha:
            if man.get("programa", {}).get("modelo") == modelo and man.get("completo") and destino.exists():
                if man.get("resultado", {}).get("sha256") == sha256_arquivo(destino):
                    return destino, True
            # mesmo original, mas saída incompleta, alterada ou com outro modelo: refaz no mesmo nome
            return destino, False
        if arqs["parcial"].exists() and not destino.exists():
            try:
                cab = json.loads(arqs["parcial"].read_text(encoding="utf-8").split("\n", 1)[0])
                if cab.get("sha256") == sha:
                    return destino, False
            except Exception:
                pass
        n += 1


# --------------------------------------------------------------------------- trabalho

ESTADOS_FINAIS = ("concluido", "reaproveitado", "cancelado", "erro")


@dataclass
class Trabalho:
    origem: str
    pasta_destino: str | None = None
    modelo: str = "preciso"
    nome_exibicao: str = ""
    temporario: str | None = None           # cópia enviada pelo navegador (apagada ao final)
    processos: int | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    estado: str = "na_fila"
    etapa: str = "Aguardando"
    progresso: float = 0.0
    folhas_total: int = 0
    folhas_ocr: int = 0
    folhas_feitas: int = 0
    retomadas: int = 0
    restante_s: float | None = None
    criado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    destino: str | None = None
    manifesto: str | None = None
    relatorio: str | None = None
    resumo: dict = field(default_factory=dict)
    erro: str | None = None
    duracao_s: float = 0.0
    _cancelar: threading.Event = field(default_factory=threading.Event, repr=False)

    def publico(self) -> dict:
        from dataclasses import fields
        d = {f.name: getattr(self, f.name) for f in fields(self)
             if not f.name.startswith("_") and f.name not in ("temporario",)}
        d = json.loads(json.dumps(d, ensure_ascii=False))
        d["nome"] = self.nome_exibicao or Path(self.origem).name
        return d

    def cancelar(self):
        self._cancelar.set()

    # ------------------------------------------------------------------ execução

    def executar(self) -> None:
        t0 = time.time()
        try:
            self._executar()
        except _Cancelado:
            self.estado = "cancelado"
            self.etapa = ("Cancelado. O que já foi reconhecido ficou guardado: envie o mesmo PDF de novo para "
                          "continuar de onde parou.")
        except Exception as e:  # noqa: BLE001
            registrar_erro(f"trabalho {self.id}", e)
            self.estado = "erro"
            self.erro = _mensagem_erro(e)
            self.etapa = "Não foi possível concluir"
        finally:
            self.duracao_s = round(time.time() - t0, 1)
            self.restante_s = None
            if self.temporario:
                try:
                    os.remove(self.temporario)
                except Exception:
                    pass

    def _verificar(self):
        if self._cancelar.is_set():
            raise _Cancelado()

    def _executar(self) -> None:
        import pymupdf
        tess = pasta_tessdata()
        if tess is None:
            raise ErroUsuario("Os arquivos de idioma do OCR (pasta tessdata) não foram encontrados. "
                              "Reinstale o programa.")
        idioma = MODELOS.get(self.modelo, "por")
        if not (tess / f"{idioma}.traineddata").exists():
            idioma = "por"
        origem = Path(self.origem)
        self.estado = "examinando"
        self.etapa = "Conferindo o arquivo…"
        with pymupdf.open(origem) as d:
            if d.needs_pass:
                raise ErroUsuario("O PDF está protegido por senha. Remova a proteção antes de usar o programa.")
            self.folhas_total = d.page_count
        sha = sha256_arquivo(origem)
        pasta = Path(self.pasta_destino) if self.pasta_destino else None
        if pasta:
            pasta.mkdir(parents=True, exist_ok=True)
        base_origem = origem
        if self.nome_exibicao:
            base_origem = origem.with_name(Path(self.nome_exibicao).name)
        destino, reaproveitar = escolher_destino(base_origem, pasta or origem.parent, sha, self.modelo)
        arqs = nomes_saida(destino)
        self.destino = str(destino)
        if reaproveitar:
            man = ler_manifesto(arqs["manifesto"]) or {}
            self.manifesto = str(arqs["manifesto"])
            self.relatorio = str(arqs["relatorio"]) if arqs["relatorio"].exists() else None
            self.resumo = man.get("resumo", {})
            self.folhas_ocr = self.resumo.get("folhas_com_ocr", 0)
            self.folhas_feitas = self.folhas_ocr
            self.progresso = 1.0
            self.estado = "reaproveitado"
            self.etapa = "Este PDF já tinha sido reconhecido com as mesmas opções. O resultado anterior foi mantido."
            return

        self.etapa = "Examinando as folhas…"
        folhas = classificar_documento(str(origem), lambda f, m: setattr(self, "progresso", 0.03 * f))
        alvo = [f for f in folhas if f.precisa_ocr]
        self.folhas_ocr = len(alvo)

        # retomada (item 16): resultados já gravados no arquivo parcial, do mesmo original e modelo
        resultados: dict[int, dict] = {}
        cabecalho = {"formato": FORMATO, "sha256": sha, "modelo": self.modelo, "versao": VERSAO}
        if arqs["parcial"].exists():
            try:
                linhas = arqs["parcial"].read_text(encoding="utf-8").splitlines()
                cab = json.loads(linhas[0])
                if all(cab.get(k) == cabecalho[k] for k in ("formato", "sha256", "modelo")):
                    for l in linhas[1:]:
                        try:
                            r = json.loads(l)
                            if not r.get("falha"):
                                resultados[r["pagina"] - 1] = r
                        except Exception:
                            break          # última linha incompleta (programa fechado no meio da gravação)
            except Exception:
                resultados = {}
        self.retomadas = len([f for f in alvo if f.indice in resultados])
        if not resultados:
            _apagar(arqs["parcial"])
            arqs["parcial"].write_text(json.dumps(cabecalho) + "\n", encoding="utf-8")
            _ocultar(arqs["parcial"])
        else:
            # regrava sem eventual linha incompleta
            _apagar(arqs["parcial"])
            with open(arqs["parcial"], "w", encoding="utf-8") as f:
                f.write(json.dumps(cabecalho) + "\n")
                for r in resultados.values():
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            _ocultar(arqs["parcial"])

        faltam = [f for f in alvo if f.indice not in resultados]
        self.folhas_feitas = len(alvo) - len(faltam)
        if faltam:
            self._reconhecer(str(origem), str(tess), idioma, faltam, resultados, arqs["parcial"])
        self._verificar()
        self._gravar(origem, sha, folhas, resultados, arqs)

    def _reconhecer(self, origem, tess, idioma, faltam, resultados, parcial: Path) -> None:
        n = min(numero_processos(self.processos), len(faltam))
        self.estado = "reconhecendo"
        self.etapa = f"Reconhecendo o texto ({n} processo{'s' if n > 1 else ''} em paralelo)…"
        inicio = time.time()
        feitas_agora = [0]
        trava = threading.Lock()
        arquivo = open(parcial, "a", encoding="utf-8")

        def ao_resultado(r):
            with trava:
                arquivo.write(json.dumps(r, ensure_ascii=False) + "\n")
                arquivo.flush()
                if not r.get("falha"):
                    resultados[r["pagina"] - 1] = r
                else:
                    resultados[r["pagina"] - 1] = r
                feitas_agora[0] += 1
                self.folhas_feitas += 1
                total = max(1, self.folhas_ocr)
                self.progresso = 0.03 + 0.87 * self.folhas_feitas / total
                ritmo = (time.time() - inicio) / feitas_agora[0]
                self.restante_s = round(ritmo * (len(faltam) - feitas_agora[0]))
                self.etapa = f"Reconhecendo o texto: folha {self.folhas_feitas} de {total}"

        grupo = Grupo(origem, tess, idioma, n, expresso=self.modelo == "expresso")
        try:
            grupo.executar(faltam, ao_resultado, self._cancelar.is_set)
        finally:
            grupo.encerrar(forcar=self._cancelar.is_set())
            arquivo.close()
        self._verificar()

    def _gravar(self, origem: Path, sha: str, folhas: list[Folha], resultados: dict, arqs: dict) -> None:
        import pymupdf
        from . import montagem
        self.estado = "gravando"
        self.etapa = "Gravando a cópia com o texto reconhecido…"
        self.restante_s = None
        tmp = arqs["gravando"]
        _apagar(tmp)
        shutil.copyfile(origem, tmp)
        _ocultar(tmp)
        fonte = pymupdf.Font("helv")
        info_folhas = []
        try:
            doc = pymupdf.open(tmp)
            total = doc.page_count
            for i in range(total):
                if i % 10 == 0:
                    self._verificar()
                    self.progresso = 0.90 + 0.07 * i / max(1, total)
                    self.etapa = f"Gravando a cópia: folha {i + 1} de {total}"
                pagina = doc[i]
                f = folhas[i]
                r = resultados.get(i)
                feito = {}
                if r and not r.get("falha"):
                    feito = montagem.gravar_folha(doc, pagina, r, fonte)
                    if "matriz" in feito:
                        montagem.coordenadas_finais(r["palavras"], feito["matriz"])
                else:
                    montagem.normalizar_rotacao(pagina, feito)
                info_folhas.append(_info_folha(f, r, feito))
            montagem.gravar_vinculo(doc, sha, arqs["manifesto"].name)
            self.etapa = "Salvando o arquivo…"
            final = Path(str(tmp) + ".pdf")
            doc.save(final, garbage=1, deflate=True, deflate_images=False, deflate_fonts=False)
            doc.close()
            os.replace(final, arqs["pdf"])
        finally:
            for p in (tmp, Path(str(tmp) + ".pdf")):
                try:
                    p.unlink()
                except Exception:
                    pass
        self.progresso = 0.98
        resumo = _resumo(info_folhas)
        manifesto = {
            "formato": FORMATO,
            "completo": True,
            "programa": {"nome": NOME_PROGRAMA, "versao": VERSAO, "modelo": self.modelo,
                         "tesseract": _versao_tesseract()},
            "criado_em": datetime.now().isoformat(timespec="seconds"),
            "original": {"arquivo": Path(self.nome_exibicao or origem.name).name, "sha256": sha,
                         "folhas": len(folhas)},
            "resultado": {"arquivo": arqs["pdf"].name, "sha256": sha256_arquivo(arqs["pdf"])},
            "coordenadas": ("pontos PDF no espaço da folha do arquivo resultado, origem no canto superior "
                            "esquerdo (as mesmas de page.get_text('words') no PyMuPDF); todas as folhas do "
                            "resultado têm rotação 0"),
            "palavra": ["x0", "y0", "x1", "y1", "texto", "confianca_0_100", "direcao_da_linha_graus"],
            "resumo": resumo,
            "folhas": info_folhas,
        }
        _apagar(arqs["manifesto"])
        _apagar(arqs["relatorio"])
        arqs["manifesto"].write_text(json.dumps(manifesto, ensure_ascii=False, separators=(",", ":")),
                                     encoding="utf-8")
        from .relatorio import gerar_relatorio
        arqs["relatorio"].write_text(gerar_relatorio(manifesto), encoding="utf-8")
        try:
            arqs["parcial"].unlink()
        except Exception:
            pass
        self.manifesto = str(arqs["manifesto"])
        self.relatorio = str(arqs["relatorio"])
        self.resumo = resumo
        self.progresso = 1.0
        self.estado = "concluido"
        self.etapa = "Concluído"


class _Cancelado(Exception):
    pass


class ErroUsuario(Exception):
    """Erro com mensagem escrita para o usuário."""


def _mensagem_erro(e: Exception) -> str:
    if isinstance(e, ErroUsuario) and str(e):
        return str(e)
    if isinstance(e, PermissionError):
        return ("O Windows não permitiu gravar na pasta de destino. Se o PDF de saída estiver aberto num leitor de "
                "PDF, feche-o; se a pasta for protegida (rede, OneDrive pausado, pasta do sistema), escolha outra.")
    if isinstance(e, FileNotFoundError):
        return "O arquivo não foi encontrado. Ele pode ter sido movido ou apagado."
    if isinstance(e, MemoryError):
        return "Faltou memória. Feche outros programas e tente de novo."
    return f"Erro inesperado ({type(e).__name__}). Os detalhes técnicos foram registrados, sem conteúdo do documento."


def _versao_tesseract() -> str:
    try:
        import tesserocr
        return tesserocr.tesseract_version().split()[1]
    except Exception:
        return ""


def _info_folha(f: Folha, r: dict | None, feito: dict) -> dict:
    info = {"folha": f.indice + 1, "situacao": f.situacao, "motivo": f.motivo}
    if feito.get("rotacao_embutida") is not None and not r:
        info["rotacao_embutida"] = feito["rotacao_embutida"]
    if not f.precisa_ocr:
        return info
    if not r or r.get("falha"):
        info.update({"ocr": "falha", "alertas": ["falha"], "nota": 0,
                     "falha": (r or {}).get("falha", "sem_resultado")})
        return info
    palavras = r.get("palavras", [])
    total = len(palavras)
    baixas = r.get("palavras_baixa_confianca", 0)
    media = r.get("confianca_media", 0.0)
    nota = round(media * (1 - 0.5 * (baixas / total))) if total else 0
    alertas = []
    if r.get("em_branco"):
        info.update({"ocr": "feito", "nota": None, "em_branco": True, "alertas": [], "palavras": []})
        return info
    if not total:
        alertas.append("sem_resultado")
    elif nota < NOTA_DUVIDOSA:
        alertas.append("baixa_confianca")
    if r.get("ilegiveis"):
        alertas.append("trechos_ilegiveis")
    if r.get("numeros"):
        alertas.append("numeros_a_conferir")
    rot = feito.get("rotacao_exibicao")
    if rot:
        alertas.append("girada")
    info.update({
        "ocr": "feito",
        "nota": nota,
        "confianca_media": media,
        "qualidade_texto": r.get("qualidade_texto"),
        "palavras_gravadas": total,
        "palavras_baixa_confianca": baixas,
        "dpi": r.get("dpi"),
        "segundos": r.get("segundos"),
        "rotacao_corrigida": rot,
        "rotacao_embutida": feito.get("rotacao_embutida"),
        "rasterizada": feito.get("rasterizada", False),
        "camada_anterior_removida": feito.get("camada_anterior_removida", False),
        "trechos_ilegiveis": r.get("ilegiveis", []),
        "numeros_a_conferir": r.get("numeros", []),
        "alertas": alertas,
        "palavras": [[*p["q"], p["t"], p["c"], p.get("d", 0)] for p in palavras],
    })
    return info


def _resumo(info: list[dict]) -> dict:
    def com(alerta):
        return [i["folha"] for i in info if alerta in i.get("alertas", [])]
    ocr = [i for i in info if i.get("ocr") == "feito"]
    return {
        "folhas": len(info),
        "folhas_com_ocr": len(ocr),
        "folhas_com_texto_proprio": sum(1 for i in info if i["situacao"] == "texto"),
        "folhas_vazias": [i["folha"] for i in info if i["situacao"] == "vazia" or i.get("em_branco")],
        "por_situacao": {s: sum(1 for i in info if i["situacao"] == s) for s in
                         ("texto", "digitalizada", "mista", "ilegivel", "ocr_ruim", "vazia")},
        "duvidosas": com("baixa_confianca"),
        "giradas": com("girada"),
        "sem_resultado": com("sem_resultado"),
        "com_trechos_ilegiveis": com("trechos_ilegiveis"),
        "com_numeros_a_conferir": com("numeros_a_conferir"),
        "falhas": com("falha"),
        "nota_media": (round(sum(i["nota"] for i in notas) / len(notas), 1)
                       if (notas := [i for i in ocr if i.get("nota") is not None]) else None),
    }


# --------------------------------------------------------------------------- fila

class Fila:
    """Executa um trabalho por vez (cada um já usa vários processos)."""

    def __init__(self):
        self.trabalhos: dict[str, Trabalho] = {}
        self._ordem: list[str] = []
        self._cond = threading.Condition()
        self._thread = threading.Thread(target=self._laco, daemon=True, name="fila-ocr")
        self._thread.start()
        self.ultima_atividade = time.time()

    def adicionar(self, t: Trabalho) -> Trabalho:
        with self._cond:
            self.trabalhos[t.id] = t
            self._ordem.append(t.id)
            self.ultima_atividade = time.time()
            self._cond.notify()
        return t

    def obter(self, id_: str) -> Trabalho | None:
        return self.trabalhos.get(id_)

    def listar(self) -> list[Trabalho]:
        return [self.trabalhos[i] for i in self._ordem if i in self.trabalhos]

    def remover(self, id_: str) -> bool:
        t = self.trabalhos.get(id_)
        if not t:
            return False
        if t.estado not in ESTADOS_FINAIS:
            t.cancelar()
            return False
        with self._cond:
            self.trabalhos.pop(id_, None)
            if id_ in self._ordem:
                self._ordem.remove(id_)
        return True

    def ocupada(self) -> bool:
        return any(t.estado not in ESTADOS_FINAIS for t in self.trabalhos.values())

    def _laco(self):
        while True:
            with self._cond:
                proximo = None
                while proximo is None:
                    for i in self._ordem:
                        t = self.trabalhos.get(i)
                        if t and t.estado == "na_fila":
                            proximo = t
                            break
                    if proximo is None:
                        self._cond.wait(1.0)
            if proximo._cancelar.is_set():
                proximo.estado = "cancelado"
                proximo.etapa = "Cancelado antes de começar"
                continue
            proximo.executar()
            self.ultima_atividade = time.time()
