"""Janela principal."""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget, QMainWindow,
                               QPlainTextEdit, QProgressBar, QRadioButton, QScrollArea, QSpinBox, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from .. import NOME_PROGRAMA, VERSAO, motor, ocr, ocr_local, relatorios, servicos
from ..reinsercao import codigo_no_docx
from . import ajuda, voz
from .comum import (Contexto, DialogoAcesso, DialogoCodigo, DialogoRequisitos, Trabalho, abrir_arquivo,
                    atalhos_globais, aviso, botao, botao_acessibilidade, confirmar, pedir_senha, rotulo,
                    spin_com_botoes, texto_visivel)
from .estilo import minimalista
from .revisao import Revisao

TEXTO_PDF = ("A saída em PDF mantém a aparência do original, mas a troca dentro do PDF depende de como o arquivo original "
             "foi produzido: em alguns casos o marcador fica com letra muito pequena, um trecho vizinho pode ser coberto "
             "ou uma ocorrência pode escapar, e algumas ferramentas de IA leem o texto fora da ordem visual. O programa "
             "confere o resultado e aponta no relatório o que precisa de verificação manual. Para enviar o texto a "
             "uma IA, o DOCX é a opção mais segura.")


def _arquivos_locais(evento) -> list[str]:
    md = evento.mimeData()
    if not md.hasUrls():
        return []
    return [u.toLocalFile() for u in md.urls() if u.isLocalFile()]


class ZonaArquivo(QFrame):
    """Área tracejada que recebe o PDF arrastado (o arraste também funciona sobre o resto da janela)."""

    def __init__(self, texto: str, botao_escolher, pai=None):
        super().__init__(pai)
        self.setObjectName("zonaArquivo")
        self.setProperty("arrastando", False)
        self.setAccessibleName("Área para soltar o arquivo PDF")
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 22, 24, 22)
        v.setSpacing(10)
        t = rotulo(texto, "subtitulo")
        t.setAlignment(Qt.AlignCenter)
        v.addWidget(t)
        h = QHBoxLayout()
        h.addStretch()
        h.addWidget(botao_escolher)
        h.addStretch()
        v.addLayout(h)

    def destacar(self, ligado: bool):
        if self.property("arrastando") != ligado:
            self.setProperty("arrastando", ligado)
            self.style().unpolish(self)
            self.style().polish(self)


def _rolagem(widget: QWidget) -> QScrollArea:
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setWidget(widget)
    return s


class JanelaPrincipal(QMainWindow):
    def __init__(self, ctx: Contexto):
        super().__init__()
        self.ctx = ctx
        self.trabalho: Trabalho | None = None
        self.analise: motor.Analise | None = None
        self.caminho_pdf = ""
        self.setWindowTitle(f"{NOME_PROGRAMA} {VERSAO}")
        self.resize(1280, 860)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._barra_topo())
        self.abas = QTabWidget()
        self.abas.setAccessibleName("Abas do programa")
        self.abas.addTab(self._aba_pseudonimizar(), "&1 · Pseudonimizar PDF")
        self.abas.addTab(_rolagem(self._aba_reinserir()), "&2 · Reinserir dados")
        self.abas.addTab(self._aba_cofre(), "&3 · Cofre")
        self.abas.addTab(self._aba_auditoria(), "&4 · Auditoria")
        self.ajuda = QTextBrowser()
        self.ajuda.setOpenExternalLinks(False)
        self.ajuda.setHtml(ajuda.AJUDA)
        self.ajuda.setAccessibleName("Ajuda")
        pag_ajuda = QWidget()
        pa = QVBoxLayout(pag_ajuda)
        pa.setContentsMargins(0, 8, 0, 0)
        ha = QHBoxLayout()
        b_req = botao("Verificar este computador…", "Confere se o computador atende aos requisitos do programa")
        b_req.clicked.connect(lambda: DialogoRequisitos(self.ctx, self, manual=True).exec())
        ha.addWidget(b_req)
        ha.addStretch()
        pa.addLayout(ha)
        pa.addWidget(self.ajuda, 1)
        self.pag_ajuda = pag_ajuda
        self.abas.addTab(pag_ajuda, "&5 · Ajuda")
        self.abas.currentChanged.connect(self._aba_mudou)
        cont = QWidget()
        cl = QVBoxLayout(cont)
        cl.setContentsMargins(12, 8, 12, 12)
        cl.addWidget(self.abas)
        lay.addWidget(cont, 1)
        self.setCentralWidget(central)

        atalhos_globais(ctx, self, self._texto_para_leitura)
        QShortcut(QKeySequence("F1"), self, activated=lambda: self.abas.setCurrentIndex(4))
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.bloquear)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self._escolher_pdf)
        for i in range(5):
            QShortcut(QKeySequence(f"Alt+{i + 1}"), self, activated=lambda i=i: self.abas.setCurrentIndex(i))
        self.setAcceptDrops(True)
        self.ctx.ao_mudar_estilo(self._rotulos_topo)
        self._rotulos_topo()
        self.statusBar().showMessage("Cofre aberto. Tudo é processado neste computador.")

    # ------------------------------------------------------------ arrastar
    def _tipo_arraste(self, ev) -> str | None:
        arqs = _arquivos_locais(ev)
        if len(arqs) != 1:
            return None
        ext = os.path.splitext(arqs[0])[1].lower()
        return {".pdf": "pdf", ".docx": "docx"}.get(ext)

    def dragEnterEvent(self, ev):
        tipo = self._tipo_arraste(ev)
        if tipo and not (self.trabalho and self.trabalho.isRunning()):
            ev.acceptProposedAction()
            if tipo == "pdf":
                self.zona_pdf.destacar(True)
            self.statusBar().showMessage("Solte o arquivo para usá-lo." if tipo == "pdf" else
                                         "Solte o DOCX para reinserir os dados.")
        else:
            ev.ignore()

    def dragMoveEvent(self, ev):
        if self._tipo_arraste(ev):
            ev.acceptProposedAction()

    def dragLeaveEvent(self, ev):
        self.zona_pdf.destacar(False)
        self.statusBar().clearMessage()

    def dropEvent(self, ev):
        self.zona_pdf.destacar(False)
        self.statusBar().clearMessage()
        tipo = self._tipo_arraste(ev)
        if not tipo:
            arqs = _arquivos_locais(ev)
            if len(arqs) > 1:
                aviso(self, "Arrastar arquivo", "Arraste um arquivo de cada vez.")
            return
        ev.acceptProposedAction()
        caminho = _arquivos_locais(ev)[0]
        if tipo == "pdf":
            if self.pilha.currentIndex() == 1 and self.analise and self.ctx.cfg.get("confirmar_acoes", True):
                if not confirmar(self, "Trocar de PDF", "A revisão em andamento será descartada. Usar o novo PDF?"):
                    return
            self.abas.setCurrentIndex(0)
            self.analise = None
            self.pilha.setCurrentIndex(0)
            self._carregar_pdf(caminho)
        else:
            self.abas.setCurrentIndex(1)
            self._carregar_docx(caminho)

    # ------------------------------------------------------------------ topo
    def _barra_topo(self) -> QFrame:
        f = QFrame()
        f.setObjectName("barraTopo")
        h = QHBoxLayout(f)
        h.setContentsMargins(16, 10, 16, 10)
        tit = QVBoxLayout()
        tit.setSpacing(2)
        tit.addWidget(rotulo(NOME_PROGRAMA, "marca", quebra=False))
        tit.addWidget(rotulo("Pseudonimização local de PDFs, com cofre para devolver os dados ao documento final. "
                             "Sem internet.", "subtitulo"))
        h.addLayout(tit, 1)
        ler = botao("Ler tela", "Lê em voz alta o conteúdo da tela atual (F2)")
        ler.clicked.connect(lambda: self.ctx.falar(self._texto_para_leitura()))
        parar = botao("Parar voz", "Interrompe a leitura em voz alta (Esc)")
        parar.clicked.connect(voz.parar)
        aj = botao("Ajuda", "Abre a ajuda (F1)")
        aj.clicked.connect(lambda: self.abas.setCurrentIndex(4))
        bl = botao("Bloquear", "Fecha o cofre e pede a senha de novo (Ctrl+L)")
        bl.clicked.connect(self.bloquear)
        self._botoes_topo = [(ler, "🔊 Ler tela (F2)", "Ler tela"), (parar, "⏹ Parar voz (Esc)", "Parar voz"),
                             (aj, "? Ajuda (F1)", "Ajuda"), (bl, "🔒 Bloquear (Ctrl+L)", "Bloquear")]
        for b, _, _ in self._botoes_topo:
            h.addWidget(b)
        h.addWidget(botao_acessibilidade(self.ctx, self))
        return f

    def _rotulos_topo(self):
        """No visual minimalista, botões do topo discretos e sem ícones; no visual acessível, com ícones e
        atalhos à vista, como na versão 1.0."""
        mini = minimalista(self.ctx.cfg)
        for b, completo, curto in self._botoes_topo:
            b.setText(curto if mini else completo)
            b.setObjectName("plano" if mini else "")
            b.style().unpolish(b)
            b.style().polish(b)

    def _texto_para_leitura(self) -> str:
        w = self.abas.currentWidget()
        if w is self.pag_ajuda:
            return self.ajuda.toPlainText()
        return texto_visivel(w)

    def bloquear(self):
        if self.trabalho and self.trabalho.isRunning():
            aviso(self, "Bloquear", "Aguarde o fim da operação em andamento.")
            return
        self.ctx.cofre.fechar()
        self._limpar_documento()
        self.hide()
        d = DialogoAcesso(self.ctx)
        if d.exec() == QDialog.Accepted:
            self.show()
            self._carregar_cofre()
            self._carregar_auditoria()
        else:
            self.close()

    def closeEvent(self, ev):
        if self.trabalho and self.trabalho.isRunning():
            if not confirmar(self, "Sair", "Há uma operação em andamento. Deseja cancelar e sair?"):
                ev.ignore()
                return
            self.trabalho.cancelar()
            self.trabalho.wait(5000)
        voz.parar()
        self.ctx.cofre.fechar()
        ev.accept()

    def _aba_mudou(self, i):
        if i == 2:
            self._carregar_cofre()
        elif i == 3:
            self._carregar_auditoria()
        elif i == 1:
            self._carregar_lista_reinsercao()

    # ------------------------------------------------------- aba pseudonimizar
    def _aba_pseudonimizar(self) -> QWidget:
        self.pilha = QStackedWidget()
        self.pilha.addWidget(_rolagem(self._pagina_inicio()))
        self.pilha.addWidget(_rolagem(self._pagina_revisao()))
        self.pilha.addWidget(_rolagem(self._pagina_concluido()))
        return self.pilha

    def _pagina_inicio(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setSpacing(12)
        l.addWidget(rotulo("Passo 1 de 3 — escolha o PDF e as opções", "titulo"))
        self.b_pdf = botao("Escolher PDF…", "Escolhe o arquivo PDF a pseudonimizar (Ctrl+O). Também é possível "
                           "arrastar o arquivo para a janela.", principal=True)
        self.b_pdf.clicked.connect(self._escolher_pdf)
        self.zona_pdf = ZonaArquivo("Arraste o PDF para cá ou", self.b_pdf)
        l.addWidget(self.zona_pdf)
        self.info_pdf = rotulo("Nenhum PDF escolhido.", "caixa")
        l.addWidget(self.info_pdf)

        linha_ocr = QHBoxLayout()
        self.b_ocr = botao("Aplicar OCR…", "Reconhece o texto das páginas digitalizadas (imagem) e cria uma cópia "
                           "do PDF com texto selecionável, que passa a ser o PDF escolhido. Funciona sem internet.")
        self.b_ocr.setEnabled(False)
        self.b_ocr.clicked.connect(self._aplicar_ocr)
        linha_ocr.addWidget(self.b_ocr)
        self.info_ocr = rotulo("Use o OCR antes da análise quando o PDF for digitalizado (páginas que são imagem). "
                               "As páginas que já têm texto não são alteradas.", "subtitulo")
        linha_ocr.addWidget(self.info_ocr, 1)
        l.addLayout(linha_ocr)

        g = QGroupBox("Formato do arquivo pseudonimizado")
        gl = QVBoxLayout(g)
        self.r_docx = QRadioButton("DOCX (Word) — recomendado para enviar a ferramentas de IA")
        self.r_pdf = QRadioButton("PDF com o layout original")
        self.grupo_fmt = QButtonGroup(self)
        self.grupo_fmt.addButton(self.r_docx)
        self.grupo_fmt.addButton(self.r_pdf)
        (self.r_pdf if self.ctx.cfg.get("formato") == "pdf" else self.r_docx).setChecked(True)
        gl.addWidget(self.r_docx)
        div = QHBoxLayout()
        div.addSpacing(36)
        div.addWidget(rotulo("Dividir o DOCX a cada", quebra=False))
        self.paginas_parte = QSpinBox()
        self.paginas_parte.setRange(0, 10000)
        self.paginas_parte.setSingleStep(100)
        self.paginas_parte.setValue(int(self.ctx.cfg.get("paginas_por_arquivo", 0)))
        self.paginas_parte.setSpecialValueText("não dividir")
        self.paginas_parte.setAccessibleName("Dividir o DOCX a cada quantas páginas do original. Zero significa não dividir")
        div.addWidget(spin_com_botoes(self.paginas_parte))
        div.addWidget(rotulo("páginas do original", quebra=False))
        div.addStretch()
        gl.addLayout(div)
        gl.addWidget(self.r_pdf)
        self.aviso_pdf = rotulo("⚠ " + TEXTO_PDF, "caixaAviso")
        gl.addWidget(self.aviso_pdf)
        self.r_pdf.toggled.connect(lambda v: self.aviso_pdf.setVisible(v))
        self.aviso_pdf.setVisible(self.r_pdf.isChecked())
        l.addWidget(g)

        g2 = QGroupBox("Opções da análise")
        g2l = QVBoxLayout(g2)
        self.c_modelo = QCheckBox("Reconhecer nomes com o modelo de linguagem local (recomendado)")
        self.c_modelo.setChecked(bool(self.ctx.cfg.get("usar_modelo", True)))
        self.c_reusar = QCheckBox("Se este PDF já foi pseudonimizado, reaproveitar os mesmos marcadores do cofre")
        self.c_reusar.setChecked(True)
        g2l.addWidget(self.c_modelo)
        g2l.addWidget(self.c_reusar)
        linha_nivel = QHBoxLayout()
        linha_nivel.addWidget(rotulo("Nível de proteção:", quebra=False))
        self.nivel = QComboBox()
        self.nivel.setAccessibleName("Nível de proteção")
        self.nivel.addItem("Reforçado — para enviar a serviço externo (IA em nuvem)", "reforcada")
        self.nivel.addItem("Padrão — só identificadores diretos (uso interno)", "padrao")
        self.nivel.setCurrentIndex(0 if self.ctx.cfg.get("nivel_protecao", "reforcada") == "reforcada" else 1)
        self.nivel.setToolTip("O nível reforçado também substitui todas as datas e horas, o órgão julgador, a "
                              "qualificação das partes e os atributos do veículo, que, combinados, permitem achar o "
                              "processo em consultas públicas.")
        linha_nivel.addWidget(self.nivel, 1)
        g2l.addLayout(linha_nivel)
        self.c_valores = QCheckBox("Substituir também valores e condições contratuais (R$, número de parcelas, dia de "
                                   "vencimento)")
        self.c_valores.setChecked(bool(self.ctx.cfg.get("proteger_valores", False)))
        g2l.addWidget(self.c_valores)
        b_prot = botao("Termos que nunca devem ser trocados…",
                       "Lista de nomes de instituições e expressões que o programa deve ignorar")
        b_prot.clicked.connect(self._editar_protegidos)
        b_assoc = botao("Termos associados a instituições…",
                        "Termos que denunciam uma instituição já substituída (ex.: \"Cidade de Deus\" para um banco)")
        b_assoc.clicked.connect(self._editar_associacoes)
        h = QHBoxLayout()
        h.addWidget(b_prot)
        h.addWidget(b_assoc)
        h.addStretch()
        g2l.addLayout(h)
        l.addWidget(g2)

        self.b_analisar = botao("Analisar documento", "Procura os dados pessoais do PDF escolhido", principal=True)
        self.b_analisar.setEnabled(False)
        self.b_analisar.clicked.connect(self._analisar)
        l.addWidget(self.b_analisar)
        self.prog1, self.status1, self.b_cancelar1, caixa = self._area_progresso()
        l.addWidget(caixa)
        l.addStretch()
        return w

    def _area_progresso(self):
        caixa = QWidget()
        cl = QVBoxLayout(caixa)
        cl.setContentsMargins(0, 0, 0, 0)
        p = QProgressBar()
        p.setRange(0, 1000)
        p.setAccessibleName("Progresso")
        st = rotulo("")
        st.setAccessibleName("Situação da operação")
        c = botao("Cancelar operação")
        c.clicked.connect(lambda: self.trabalho and self.trabalho.cancelar())
        h = QHBoxLayout()
        h.addWidget(p, 1)
        h.addWidget(c)
        cl.addLayout(h)
        cl.addWidget(st)
        caixa.setVisible(False)
        return p, st, c, caixa

    def _escolher_pdf(self):
        if self.trabalho and self.trabalho.isRunning():
            return
        self.abas.setCurrentIndex(0)
        self.pilha.setCurrentIndex(0)
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolher PDF", self.ctx.cfg.get("ultima_pasta_pdf", ""),
                                                 "Arquivos PDF (*.pdf)")
        if caminho:
            self._carregar_pdf(caminho)

    def _carregar_pdf(self, caminho: str, nota: str = ""):
        if self.trabalho and self.trabalho.isRunning():
            return
        self.ctx.cfg["ultima_pasta_pdf"] = os.path.dirname(caminho)
        self.ctx.salvar()
        try:
            n = motor.contar_paginas(caminho)
            vazias, verificadas, _ = ocr.paginas_sem_texto(caminho, amostra=80)
        except Exception as e:
            aviso(self, "PDF", f"Não foi possível abrir o PDF: {e}", erro=True)
            return
        self.caminho_pdf = caminho
        self.b_ocr.setEnabled(True)
        txt = f"Arquivo: {os.path.basename(caminho)}\nPáginas: {n}"
        if nota:
            txt += "\n" + nota
        if vazias:
            parte = "todas as" if len(vazias) == verificadas else f"{len(vazias)} de"
            amostra = "" if verificadas == n else " (amostra)"
            txt += (f"\n⚠ {parte.capitalize()} {verificadas} páginas verificadas{amostra} não têm texto selecionável "
                    "(parecem digitalizadas). Clique em Aplicar OCR antes de analisar; sem isso, o conteúdo delas "
                    "não será analisado nem substituído.")
            self.b_ocr.setObjectName("principal")
        else:
            self.b_ocr.setObjectName("")
        self.b_ocr.style().unpolish(self.b_ocr)
        self.b_ocr.style().polish(self.b_ocr)
        # item 19: conferência do PDF (formato do OCR Local, texto fora de ordem, folhas a conferir)
        try:
            for a in ocr_local.validar(caminho):
                txt += "\n" + a
        except Exception:  # noqa: BLE001
            pass
        estimativa = max(1, round(n * 0.04 / 60))
        if n > motor.LIMITE_PAGINAS:
            aviso(self, "PDF muito grande",
                  f"O PDF tem {n} páginas e o limite é {motor.LIMITE_PAGINAS}. Divida o arquivo em partes "
                  "(veja a Ajuda, seção 6, que ensina a fazer isso com Ctrl+P no Microsoft Edge).", erro=True)
            self.b_analisar.setEnabled(False)
            self.info_pdf.setText(txt + "\n✖ Acima do limite de páginas.")
            return
        if n > motor.PAGINAS_AVISO:
            txt += f"\n⚠ Documento longo: a análise pode levar cerca de {estimativa} minuto(s) ou mais."
        elif n > 300:
            txt += f"\nTempo estimado de análise: cerca de {estimativa} minuto(s)."
        self.info_pdf.setText(txt)
        self.info_pdf.setAccessibleName(txt)
        self.b_analisar.setEnabled(True)
        (self.b_ocr if vazias else self.b_analisar).setFocus()

    def _aplicar_ocr(self):
        if not self.caminho_pdf or (self.trabalho and self.trabalho.isRunning()):
            return
        if ocr_local.disponivel():
            return self._aplicar_ocr_local()
        if not ocr.disponivel():
            aviso(self, "OCR", "Os arquivos do OCR não foram encontrados na pasta do programa. Reinstale o programa.",
                  erro=True)
            return
        try:
            vazias, _, total = ocr.paginas_sem_texto(self.caminho_pdf)
        except Exception as e:
            aviso(self, "OCR", f"Não foi possível abrir o PDF: {e}", erro=True)
            return
        if not vazias:
            aviso(self, "OCR", "Todas as páginas deste PDF já têm texto selecionável. O OCR não é necessário.")
            return
        minutos = max(1, round(len(vazias) * 2.5 / 60))
        if not confirmar(self, "Aplicar OCR",
                         f"{len(vazias)} de {total} página(s) não têm texto selecionável. O reconhecimento deve levar "
                         f"cerca de {minutos} minuto(s). As demais páginas ficam como estão.\n\nO PDF original não é "
                         "alterado: será criada uma cópia com o texto reconhecido, que passará a ser o PDF escolhido. "
                         "Continuar?"):
            return
        base, _ = os.path.splitext(self.caminho_pdf)
        destino, _ = QFileDialog.getSaveFileName(self, "Salvar a cópia do PDF com OCR", base + "_OCR.pdf",
                                                 "Arquivos PDF (*.pdf)")
        if not destino:
            return
        if not destino.lower().endswith(".pdf"):
            destino += ".pdf"
        self._iniciar(ocr.aplicar_ocr, (self.caminho_pdf, destino), {}, self.prog1, self.status1, self._ocr_pronto,
                      [self.b_analisar, self.b_pdf, self.b_ocr])

    def _aplicar_ocr_local(self):
        """OCR pelo programa OCR Local (instalado à parte): mais rápido (vários núcleos), retoma de onde parou,
        endireita folhas e entrega relatório por folha. O PDF original não é alterado."""
        if not confirmar(self, "Aplicar OCR",
                         "O OCR será feito pelo programa OCR Local, neste computador e sem internet. Ele examina "
                         "todas as folhas, inclusive as que só têm o carimbo ou o número da folha como texto, e "
                         "cria uma cópia com o texto reconhecido, que passará a ser o PDF escolhido.\n\nContinuar?"):
            return
        base, _ = os.path.splitext(self.caminho_pdf)
        destino, _ = QFileDialog.getSaveFileName(self, "Salvar a cópia do PDF com OCR", base + "_OCR.pdf",
                                                 "Arquivos PDF (*.pdf)")
        if not destino:
            return
        if not destino.lower().endswith(".pdf"):
            destino += ".pdf"
        self._iniciar(ocr_local.aplicar_ocr, (self.caminho_pdf, destino), {}, self.prog1, self.status1,
                      self._ocr_pronto, [self.b_analisar, self.b_pdf, self.b_ocr])

    def _ocr_pronto(self, r):
        if not r.get("destino"):
            aviso(self, "OCR", "Nenhuma página precisou de OCR.")
            return
        tempo = (f"{r['duracao'] / 60:.1f} min".replace(".", ",") if r["duracao"] >= 60
                 else f"{r['duracao']:.0f} s")
        partes = [f"✔ OCR aplicado em {len(r['tratadas'])} página(s), em {tempo}."]
        if r["giradas"]:
            partes.append(f"Páginas que estavam de lado ou invertidas e foram endireitadas: "
                          f"{', '.join(map(str, r['giradas'][:15]))}.")
        if r["sem_resultado"]:
            partes.append(f"⚠ Sem texto reconhecível (em branco ou só imagem): "
                          f"{', '.join(map(str, r['sem_resultado'][:15]))}.")
        if r["duvidosas"]:
            partes.append(f"⚠ Reconhecimento de baixa qualidade, confira: {', '.join(map(str, r['duvidosas'][:15]))}.")
        if r.get("ilegiveis"):
            partes.append(f"⚠ Trechos não lidos (manuscrito, assinatura, carimbo ou cópia ruim): "
                          f"{', '.join(map(str, r['ilegiveis'][:15]))}.")
        if r.get("numeros"):
            partes.append(f"⚠ Números que não fecham o dígito verificador (CPF, CNPJ, processo) ou chassi suspeito: "
                          f"{', '.join(map(str, r['numeros'][:15]))}.")
        if r.get("relatorio"):
            partes.append(f"Relatório por folha: {os.path.basename(r['relatorio'])}.")
        partes.append("O OCR pode errar letras e números; a revisão da lista é ainda mais importante.")
        self.ctx.cofre.auditar("OCR", {"arquivo_original": os.path.basename(self.caminho_pdf),
                                       "arquivo_ocr": os.path.basename(r["destino"]),
                                       "paginas_tratadas": len(r["tratadas"]), "duracao_s": round(r["duracao"]),
                                       "motor": r.get("motor", "interno")})
        self._carregar_pdf(r["destino"], " ".join(partes))
        self.statusBar().showMessage("✔ OCR concluído. O PDF com texto reconhecido foi escolhido.", 8000)

    def _editar_protegidos(self):
        d = QDialog(self)
        d.setWindowTitle("Termos que nunca devem ser trocados")
        l = QVBoxLayout(d)
        l.addWidget(rotulo("Um termo por linha. O programa não substitui esses termos, nem partes deles "
                           "(por exemplo, \"Maria\" dentro de \"Lei Maria da Penha\")."))
        ed = QPlainTextEdit("\n".join(self.ctx.cfg.get("protegidos", [])))
        ed.setAccessibleName("Termos protegidos, um por linha")
        l.addWidget(ed)
        ok = botao("Salvar", principal=True)
        ok.clicked.connect(d.accept)
        l.addWidget(ok)
        d.resize(640, 420)
        if d.exec() == QDialog.Accepted:
            self.ctx.cfg["protegidos"] = [x.strip() for x in ed.toPlainText().splitlines() if x.strip()]
            self.ctx.salvar()

    def _editar_associacoes(self):
        d = QDialog(self)
        d.setWindowTitle("Termos associados a instituições")
        l = QVBoxLayout(d)
        l.addWidget(rotulo("Uma instituição por linha, no formato  PALAVRA DO NOME: termo; termo; termo. Quando a "
                           "instituição for encontrada no documento, esses termos recebem o mesmo marcador dela. "
                           "Exemplo: BANCOX: Central BancoX; App BX; Rua Sede, 100"))
        atual = self.ctx.cfg.get("associacoes", {})
        ed = QPlainTextEdit("\n".join(f"{k}: {'; '.join(v)}" for k, v in atual.items()))
        ed.setAccessibleName("Termos associados, uma instituição por linha")
        l.addWidget(ed)
        ok = botao("Salvar", principal=True)
        ok.clicked.connect(d.accept)
        l.addWidget(ok)
        d.resize(720, 420)
        if d.exec() == QDialog.Accepted:
            novo = {}
            for linha in ed.toPlainText().splitlines():
                if ":" in linha:
                    k, v = linha.split(":", 1)
                    termos = [t.strip() for t in v.split(";") if t.strip()]
                    if k.strip() and termos:
                        novo[k.strip().upper()] = termos
            self.ctx.cfg["associacoes"] = novo
            self.ctx.salvar()

    def _analisar(self):
        if not self.caminho_pdf:
            return
        self.ctx.cfg["usar_modelo"] = self.c_modelo.isChecked()
        self.ctx.cfg["formato"] = "pdf" if self.r_pdf.isChecked() else "docx"
        self.ctx.cfg["paginas_por_arquivo"] = self.paginas_parte.value()
        self.ctx.cfg["nivel_protecao"] = self.nivel.currentData()
        self.ctx.cfg["proteger_valores"] = self.c_valores.isChecked()
        self.ctx.salvar()
        opcoes = {"reforcada": self.nivel.currentData() == "reforcada", "valores": self.c_valores.isChecked(),
                  "associacoes": self.ctx.cfg.get("associacoes", {})}
        self._iniciar(servicos.analisar_pdf, (self.caminho_pdf, self.ctx.cofre, self.c_modelo.isChecked(),
                                              self.ctx.cfg.get("protegidos", [])),
                      {"reutilizar": self.c_reusar.isChecked(), "opcoes": opcoes}, self.prog1, self.status1,
                      self._analise_pronta,
                      [self.b_analisar, self.b_pdf])

    def _iniciar(self, funcao, args, kwargs, barra, status, ao_concluir, bloquear):
        caixa = barra.parentWidget()
        caixa.setVisible(True)
        barra.setValue(0)
        status.setText("Iniciando…")
        for b in bloquear:
            b.setEnabled(False)
        self.trabalho = Trabalho(funcao, *args, **kwargs)
        self.trabalho.progresso.connect(lambda f, m: (barra.setValue(int(f * 1000)), status.setText(m),
                                                      barra.setAccessibleDescription(m)))

        def fim_ok(r):
            for b in bloquear:
                b.setEnabled(True)
            caixa.setVisible(False)
            ao_concluir(r)

        def fim_erro(msg):
            for b in bloquear:
                b.setEnabled(True)
            caixa.setVisible(False)
            aviso(self, "Não foi possível concluir", msg, erro=not msg.startswith("Operação cancelada"))
        self.trabalho.concluido.connect(fim_ok)
        self.trabalho.falhou.connect(fim_erro)
        self.trabalho.start()

    def _analise_pronta(self, resultado):
        analise, anterior = resultado
        self.analise = analise
        fixos = {e.id for e in analise.entidades if not e.novo} if anterior else set()
        self.revisao.carregar(analise, fixos)
        avisos = []
        if anterior:
            avisos.append(f"🔒 Este PDF já foi pseudonimizado em {anterior.get('criado_em', '')[:10]}. "
                          "Os marcadores do cofre foram mantidos; dados novos aparecem com ★.")
        if analise.indicios_infantojuvenis:
            avisos.append("⚠ O documento menciona criança, adolescente ou temas da infância e juventude. Dados de "
                          "crianças e adolescentes exigem cuidado redobrado (LGPD, art. 14, e ECA). Avalie se o "
                          "documento deve mesmo ser enviado a uma IA.")
        if analise.paginas_sem_texto:
            avisos.append(f"⚠ {len(analise.paginas_sem_texto)} página(s) sem texto selecionável (por exemplo: "
                          f"{', '.join(map(str, analise.paginas_sem_texto[:10]))}). O conteúdo delas não foi analisado.")
        if analise.paginas_ocr_auto:
            avisos.append(f"⚠ {len(analise.paginas_ocr_auto)} página(s) tinham o texto com codificação de fonte quebrada "
                          f"(por exemplo: {', '.join(map(str, analise.paginas_ocr_auto[:10]))}) e foram lidas por OCR. "
                          "Confira esses trechos com atenção.")
        if analise.paginas_ilegiveis:
            avisos.append(f"⚠ {len(analise.paginas_ilegiveis)} página(s) têm trechos ilegíveis (texto cifrado pela fonte) "
                          f"que não foram analisados e saem como [TRECHO ILEGÍVEL] no DOCX (por exemplo: "
                          f"{', '.join(map(str, analise.paginas_ilegiveis[:10]))}). Na saída em PDF eles continuam no "
                          "arquivo: prefira o DOCX ou aplique o OCR.")
        if not analise.usou_modelo:
            avisos.append("⚠ O reconhecimento de nomes pelo modelo de linguagem estava desligado. Revise os nomes "
                          "com atenção redobrada.")
        self.avisos_revisao.setText("\n".join(avisos))
        self.avisos_revisao.setVisible(bool(avisos))
        self.pilha.setCurrentIndex(1)
        self.revisao.tabela.setFocus()
        self.statusBar().showMessage(f"Análise concluída em {analise.duracao:.0f} s.")

    def _pagina_revisao(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(rotulo("Passo 2 de 3 — revise os dados encontrados", "titulo"))
        self.avisos_revisao = rotulo("", "caixaAviso")
        self.avisos_revisao.setVisible(False)
        l.addWidget(self.avisos_revisao)
        self.revisao = Revisao(self.ctx)
        l.addWidget(self.revisao, 1)
        self.prog2, self.status2, self.b_cancelar2, caixa = self._area_progresso()
        l.addWidget(caixa)
        h = QHBoxLayout()
        voltar = botao("← Voltar", "Volta para a escolha do PDF sem gerar arquivo")
        voltar.clicked.connect(self._voltar_inicio)
        self.b_gerar = botao("Gerar documento pseudonimizado →", "Escolhe a pasta e gera os arquivos", principal=True)
        self.b_gerar.clicked.connect(self._gerar)
        h.addWidget(voltar)
        h.addStretch()
        h.addWidget(self.b_gerar)
        l.addLayout(h)
        self.voltar_btn = voltar
        return w

    def _voltar_inicio(self):
        if self.analise and self.ctx.cfg.get("confirmar_acoes", True):
            if not confirmar(self, "Voltar", "As alterações feitas na revisão serão descartadas. Voltar?"):
                return
        self._limpar_documento()

    def _limpar_documento(self):
        self.analise = None
        self.pilha.setCurrentIndex(0)

    def _gerar(self):
        if not self.analise:
            return
        sel = [e for e in self.analise.entidades if e.selecionado]
        if not sel:
            aviso(self, "Gerar", "Nenhum dado está marcado para substituição.")
            return
        inicial = self.ctx.cfg.get("ultima_pasta_saida") or os.path.join(os.path.dirname(self.caminho_pdf), "Pseudonimizados")
        pasta = QFileDialog.getExistingDirectory(self, "Pasta onde salvar os arquivos pseudonimizados", inicial)
        if not pasta:
            return
        if os.path.normcase(os.path.abspath(pasta)) == os.path.normcase(os.path.dirname(os.path.abspath(self.caminho_pdf))):
            if self.ctx.cfg.get("confirmar_acoes", True) and not confirmar(
                    self, "Pasta de destino", "A pasta escolhida é a mesma do PDF original. Recomenda-se uma pasta "
                    "separada, para não enviar o original por engano. Usar esta pasta mesmo assim?"):
                return
        self.ctx.cfg["ultima_pasta_saida"] = pasta
        self.ctx.salvar()
        formato = "pdf" if self.r_pdf.isChecked() else "docx"
        self._iniciar(servicos.gerar, (self.analise, self.ctx.cofre, pasta, formato, self.paginas_parte.value(),
                                       self.ctx.cfg.get("protegidos", [])), {}, self.prog2, self.status2,
                      self._gerado, [self.b_gerar, self.voltar_btn])

    def _pagina_concluido(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(rotulo("Passo 3 de 3 — arquivos gerados", "titulo"))
        self.res_texto = rotulo("", "caixa")
        l.addWidget(self.res_texto)
        self.lista_saidas = QListWidget()
        self.lista_saidas.setAccessibleName("Arquivos gerados")
        self.lista_saidas.itemActivated.connect(lambda it: abrir_arquivo(it.data(Qt.UserRole)))
        self.lista_saidas.setMaximumHeight(170)
        l.addWidget(self.lista_saidas)
        h = QHBoxLayout()
        b1 = botao("Abrir arquivo selecionado")
        b1.clicked.connect(lambda: self.lista_saidas.currentItem() and abrir_arquivo(self.lista_saidas.currentItem().data(Qt.UserRole)))
        b2 = botao("Abrir pasta")
        b2.clicked.connect(lambda: self._ultima and abrir_arquivo(os.path.dirname(self._ultima["saidas"][0])))
        b3 = botao("Abrir relatório")
        b3.clicked.connect(lambda: self._ultima and abrir_arquivo(self._ultima["relatorio"]))
        for b in (b1, b2, b3):
            h.addWidget(b)
        h.addStretch()
        l.addLayout(h)
        l.addWidget(rotulo("Instruções para colar na ferramenta de IA, junto com o arquivo:", "titulo"))
        l.addWidget(rotulo("Cole este texto no início da conversa. Ele pede à IA que preserve os marcadores, "
                           "condição para que o programa devolva os dados reais depois. O mesmo texto foi salvo "
                           "em arquivo .txt na pasta de destino."))
        self.instrucoes = QPlainTextEdit()
        self.instrucoes.setReadOnly(True)
        self.instrucoes.setAccessibleName("Instruções para a IA")
        self.instrucoes.setMinimumHeight(220)
        l.addWidget(self.instrucoes)
        h2 = QHBoxLayout()
        copiar = botao("Copiar instruções", principal=True)
        copiar.clicked.connect(self._copiar_instrucoes)
        outro = botao("Pseudonimizar outro PDF")
        outro.clicked.connect(self._limpar_documento)
        h2.addWidget(copiar)
        h2.addStretch()
        h2.addWidget(outro)
        l.addLayout(h2)
        self._ultima = None
        return w

    def _copiar_instrucoes(self):
        QGuiApplication.clipboard().setText(self.instrucoes.toPlainText())
        self.statusBar().showMessage("✔ Instruções copiadas para a área de transferência.", 6000)

    def _gerado(self, r):
        self._ultima = r
        txt = (f"✔ Concluído. Código do documento: {r['codigo']}. {r['total']} substituições feitas. "
               "A correspondência foi gravada no cofre.")
        if r["residuos"]:
            txt += f"\n⚠ A conferência automática apontou {len(r['residuos'])} ponto(s) a verificar. Veja o relatório."
        if r["avisos"]:
            txt += f"\n⚠ {len(r['avisos'])} aviso(s) sobre a saída em PDF. Veja o relatório."
        comb = [x["pagina"] for x in r.get("risco", []) if x["combinacao"]]
        if comb:
            txt += (f"\n⚠ Risco residual: {len(comb)} página(s) reúnem data, órgão julgador e teor de ato (por exemplo: "
                    f"{', '.join(map(str, comb[:8]))}), o que permite achar o processo em consulta pública. Veja o "
                    "relatório; para envio externo, use o nível reforçado.")
        txt += "\nAntes de enviar o arquivo à IA, abra-o e leia-o: a revisão humana é a última barreira."
        self.res_texto.setText(txt)
        self.res_texto.setAccessibleName(txt)
        self.lista_saidas.clear()
        from PySide6.QtWidgets import QListWidgetItem
        for s in r["saidas"] + [r["arquivo_instrucoes"], r["relatorio"]]:
            it = QListWidgetItem(os.path.basename(s))
            it.setData(Qt.UserRole, s)
            self.lista_saidas.addItem(it)
        self.instrucoes.setPlainText(r["instrucoes"])
        self.pilha.setCurrentIndex(2)
        self.analise = None

    # --------------------------------------------------------- aba reinserir
    def _aba_reinserir(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(rotulo("Devolver os dados reais a um documento produzido pela IA", "titulo"))
        l.addWidget(rotulo("Escolha o arquivo DOCX com a resposta da IA. O programa procura o código do documento "
                           "(PSN-XXXX-XXXX) no texto e troca cada marcador pelo dado real guardado no cofre. "
                           "O arquivo escolhido não é alterado: é criada uma cópia terminada em \"_com_dados\". Você também pode "
                           "arrastar o DOCX para esta janela."))
        h = QHBoxLayout()
        self.b_docx = botao("Escolher DOCX…", "Escolhe o DOCX com a resposta da IA. Também é possível arrastar o "
                            "arquivo para a janela.", principal=True)
        self.b_docx.clicked.connect(self._escolher_docx)
        h.addWidget(self.b_docx)
        h.addStretch()
        l.addLayout(h)
        self.info_docx = rotulo("Nenhum arquivo escolhido.", "caixa")
        l.addWidget(self.info_docx)
        l.addWidget(rotulo("Documento de origem (cofre):"))
        self.combo_docs = QComboBox()
        self.combo_docs.setAccessibleName("Documento de origem cujo cofre será usado")
        l.addWidget(self.combo_docs)
        g = QGroupBox("Grafia dos nomes de pessoas no documento final")
        gl = QVBoxLayout(g)
        self.r_orig = QRadioButton("Como estavam no original")
        self.r_prop = QRadioButton("Nome próprio (ex.: João da Silva)")
        self.r_mai = QRadioButton("MAIÚSCULAS (ex.: JOÃO DA SILVA)")
        self.r_orig.setChecked(True)
        for r in (self.r_orig, self.r_prop, self.r_mai):
            gl.addWidget(r)
        l.addWidget(g)
        self.c_nus = QCheckBox("Reconhecer também marcadores sem colchetes (ex.: RÉU_01)")
        self.c_nus.setChecked(True)
        l.addWidget(self.c_nus)
        self.b_reinserir = botao("Reinserir dados", principal=True)
        self.b_reinserir.setEnabled(False)
        self.b_reinserir.clicked.connect(self._reinserir)
        l.addWidget(self.b_reinserir)
        self.res_reins = rotulo("", "caixa")
        self.res_reins.setVisible(False)
        l.addWidget(self.res_reins)
        h2 = QHBoxLayout()
        self.b_abrir_final = botao("Abrir documento com os dados")
        self.b_abrir_rel = botao("Abrir relatório de reinserção")
        self.b_abrir_final.setVisible(False)
        self.b_abrir_rel.setVisible(False)
        h2.addWidget(self.b_abrir_final)
        h2.addWidget(self.b_abrir_rel)
        h2.addStretch()
        l.addLayout(h2)
        l.addStretch()
        self.caminho_docx = ""
        return w

    def _carregar_lista_reinsercao(self, codigo_preferido: str | None = None):
        if not self.ctx.cofre.aberto:
            return
        atual = codigo_preferido or self.combo_docs.currentData()
        self.combo_docs.clear()
        for d in self.ctx.cofre.listar_documentos():
            self.combo_docs.addItem(f"{d['codigo']} — {d.get('nome_arquivo', '')} — {d.get('atualizado_em', '')[:16].replace('T', ' ')}",
                                    d["codigo"])
        if atual:
            i = self.combo_docs.findData(atual)
            if i >= 0:
                self.combo_docs.setCurrentIndex(i)

    def _escolher_docx(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolher DOCX com a resposta da IA",
                                                 self.ctx.cfg.get("ultima_pasta_docx", ""), "Documentos do Word (*.docx)")
        if caminho:
            self._carregar_docx(caminho)

    def _carregar_docx(self, caminho: str):
        self.ctx.cfg["ultima_pasta_docx"] = os.path.dirname(caminho)
        self.ctx.salvar()
        self.caminho_docx = caminho
        try:
            cod = codigo_no_docx(caminho)
        except Exception as e:
            aviso(self, "DOCX", f"Não foi possível ler o arquivo: {e}", erro=True)
            return
        self._carregar_lista_reinsercao(cod)
        txt = f"Arquivo: {os.path.basename(caminho)}\n"
        if cod and self.combo_docs.findData(cod) >= 0:
            txt += f"✔ Código encontrado no texto: {cod}. O cofre correspondente foi selecionado."
        elif cod:
            txt += f"⚠ Código {cod} encontrado, mas não há cofre com esse código neste computador."
        else:
            txt += "⚠ O código do documento não foi encontrado no texto. Escolha o documento de origem na lista abaixo."
        self.info_docx.setText(txt)
        self.info_docx.setAccessibleName(txt)
        self.b_reinserir.setEnabled(self.combo_docs.count() > 0)
        self.res_reins.setVisible(False)
        self.b_abrir_final.setVisible(False)
        self.b_abrir_rel.setVisible(False)

    def _reinserir(self):
        cod = self.combo_docs.currentData()
        if not cod or not self.caminho_docx:
            return
        modo = "proprio" if self.r_prop.isChecked() else "maiusculas" if self.r_mai.isChecked() else "original"
        try:
            r = servicos.reinserir_docx(self.ctx.cofre, self.caminho_docx, cod, modo, self.c_nus.isChecked())
        except Exception as e:
            aviso(self, "Reinserir", f"Não foi possível reinserir os dados: {e}", erro=True)
            return
        res = r["resultado"]
        linhas = [f"✔ {res.total} substituição(ões) feitas. Arquivo gerado: {os.path.basename(r['saida'])}"]
        if res.codigo_encontrado and res.codigo_encontrado != cod:
            linhas.append(f"⚠ O arquivo traz o código {res.codigo_encontrado}, diferente do cofre escolhido ({cod}).")
        if res.alterados:
            linhas.append(f"⚠ {len(res.alterados)} marcador(es) estavam escritos de forma diferente e foram reconhecidos.")
        if res.sem_colchetes:
            linhas.append(f"⚠ {sum(res.sem_colchetes.values())} marcador(es) sem colchetes foram reconhecidos.")
        if res.desconhecidos:
            linhas.append("✖ Marcadores desconhecidos, NÃO substituídos: " + ", ".join(sorted(res.desconhecidos)))
        if res.ausentes:
            linhas.append(f"ℹ {len(res.ausentes)} marcador(es) do cofre não aparecem no documento (normal quando a resposta "
                          f"não cita todos os dados): {', '.join(sorted(res.ausentes)[:12])}"
                          + ("…" if len(res.ausentes) > 12 else ""))
        if res.total == 0:
            linhas.append("✖ Nenhum marcador foi encontrado. Confira se escolheu o arquivo e o cofre corretos.")
        linhas.append("Leia o documento final antes de usá-lo.")
        txt = "\n".join(linhas)
        self.res_reins.setText(txt)
        self.res_reins.setAccessibleName(txt)
        self.res_reins.setVisible(True)
        for b, alvo in ((self.b_abrir_final, r["saida"]), (self.b_abrir_rel, r["relatorio"])):
            try:
                b.clicked.disconnect()
            except (RuntimeError, TypeError):
                pass
            b.clicked.connect(lambda _=False, a=alvo: abrir_arquivo(a))
            b.setVisible(True)

    # ------------------------------------------------------------ aba cofre
    def _aba_cofre(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(rotulo("Documentos guardados no cofre", "titulo"))
        l.addWidget(rotulo("O cofre fica criptografado neste computador. Faça cópias de segurança periódicas: sem elas, "
                           "a perda do computador impede a reinserção dos dados."))
        self.tab_cofre = QTableWidget(0, 5)
        self.tab_cofre.setHorizontalHeaderLabels(["Código", "Arquivo original", "Páginas", "Marcadores", "Atualizado em"])
        self.tab_cofre.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab_cofre.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tab_cofre.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab_cofre.verticalHeader().setVisible(False)
        self.tab_cofre.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.tab_cofre.setAccessibleName("Documentos do cofre")
        l.addWidget(self.tab_cofre, 1)
        h = QHBoxLayout()
        b_ver = botao("Ver correspondências…", "Mostra os dados reais de cada marcador (pede a senha)")
        b_ver.clicked.connect(self._ver_correspondencias)
        b_exp = botao("Exportar tabela (DOCX)…", "Gera arquivo com os dados reais (pede a senha)")
        b_exp.clicked.connect(self._exportar_tabela)
        b_exc = botao("Excluir cofre do documento…")
        b_exc.clicked.connect(self._excluir_doc)
        for b in (b_ver, b_exp, b_exc):
            h.addWidget(b)
        h.addStretch()
        l.addLayout(h)
        h2 = QHBoxLayout()
        b_bkp = botao("Fazer cópia de segurança…")
        b_bkp.clicked.connect(self._backup)
        b_rest = botao("Restaurar cópia…")
        b_rest.clicked.connect(self._restaurar)
        b_senha = botao("Trocar senha mestra…")
        b_senha.clicked.connect(self._trocar_senha)
        b_cod = botao("Gerar novo código de recuperação…")
        b_cod.clicked.connect(self._novo_codigo)
        for b in (b_bkp, b_rest, b_senha, b_cod):
            h2.addWidget(b)
        h2.addStretch()
        l.addLayout(h2)
        return w

    def _carregar_cofre(self):
        if not self.ctx.cofre.aberto:
            return
        docs = self.ctx.cofre.listar_documentos()
        self._docs = docs
        self.tab_cofre.setRowCount(len(docs))
        for r, d in enumerate(docs):
            vals = [d["codigo"], d.get("nome_arquivo", ""), str(d.get("paginas", "")),
                    str(sum(1 for e in d["entidades"] if e.get("selecionado"))),
                    d.get("atualizado_em", "").replace("T", " ")]
            for c, v in enumerate(vals):
                self.tab_cofre.setItem(r, c, QTableWidgetItem(v))
        self.tab_cofre.resizeColumnsToContents()

    def _doc_selecionado(self):
        r = self.tab_cofre.currentRow()
        if r < 0 or r >= len(getattr(self, "_docs", [])):
            aviso(self, "Cofre", "Selecione um documento na lista.")
            return None
        return self._docs[r]

    def _ver_correspondencias(self):
        d = self._doc_selecionado()
        if not d or not pedir_senha(self.ctx, self, "Para ver os dados reais, confirme a senha mestra."):
            return
        self.ctx.cofre.auditar("Consulta às correspondências", {"codigo": d["codigo"]})
        dl = QDialog(self)
        dl.setWindowTitle(f"Correspondências de {d['codigo']}")
        lay = QVBoxLayout(dl)
        lay.addWidget(rotulo("⚠ Esta tela mostra dados pessoais reais.", "aviso"))
        t = QTableWidget(0, 4)
        t.setHorizontalHeaderLabels(["Marcador", "Categoria", "Valor para reinserção", "Grafias"])
        t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        from ..detectores import CATEGORIAS
        ents = [e for e in d["entidades"] if e.get("selecionado")]
        t.setRowCount(len(ents))
        for r, e in enumerate(ents):
            for c, v in enumerate([e["marcador"], CATEGORIAS.get(e["categoria"], e["categoria"]), e["valor"],
                                   "; ".join(e["formas"])]):
                t.setItem(r, c, QTableWidgetItem(v))
        t.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(t)
        f = botao("Fechar", principal=True)
        f.clicked.connect(dl.accept)
        lay.addWidget(f)
        dl.resize(1000, 600)
        dl.exec()

    def _exportar_tabela(self):
        d = self._doc_selecionado()
        if not d or not pedir_senha(self.ctx, self, "A tabela conterá dados reais. Confirme a senha mestra."):
            return
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar tabela de correspondência",
                                                 f"{d['codigo']}_tabela_de_correspondencia.docx", "Word (*.docx)")
        if caminho:
            relatorios.tabela_correspondencia(caminho, d)
            self.ctx.cofre.auditar("Exportação da tabela de correspondência", {"codigo": d["codigo"],
                                                                                "arquivo": os.path.basename(caminho)})
            aviso(self, "Exportar", "✔ Tabela salva. Guarde o arquivo em local protegido.")

    def _excluir_doc(self):
        d = self._doc_selecionado()
        if not d:
            return
        if not confirmar(self, "Excluir cofre", f"Excluir o cofre de {d['codigo']}? Depois disso não será possível "
                         "reinserir os dados em documentos produzidos a partir dele. A exclusão não tem volta."):
            return
        if not pedir_senha(self.ctx, self, "Confirme a senha mestra para excluir."):
            return
        self.ctx.cofre.excluir_documento(d["sha256"])
        self.ctx.cofre.auditar("Exclusão de cofre de documento", {"codigo": d["codigo"]})
        self._carregar_cofre()

    def _backup(self):
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar cópia de segurança do cofre",
                                                 f"cofre_pseudonimizador_{datetime.now():%Y%m%d}.zip", "Arquivo ZIP (*.zip)")
        if caminho:
            self.ctx.cofre.exportar(caminho)
            aviso(self, "Cópia de segurança", "✔ Cópia salva. Ela continua criptografada e abre com a mesma senha "
                  "mestra (ou com o código de recuperação).")

    def _restaurar(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolher cópia de segurança", "", "Arquivo ZIP (*.zip)")
        if not caminho:
            return
        if not confirmar(self, "Restaurar", "O cofre atual será substituído pela cópia (uma reserva do atual será "
                         "guardada). Depois será pedida a senha mestra da cópia. Continuar?"):
            return
        try:
            self.ctx.cofre.importar(caminho)
        except Exception as e:
            aviso(self, "Restaurar", f"Não foi possível restaurar: {e}", erro=True)
            return
        self.bloquear()

    def _trocar_senha(self):
        from PySide6.QtWidgets import QFormLayout, QLineEdit
        d = QDialog(self)
        d.setWindowTitle("Trocar senha mestra")
        lay = QVBoxLayout(d)
        form = QFormLayout()
        a, n1, n2 = QLineEdit(), QLineEdit(), QLineEdit()
        for x, nome in ((a, "Senha atual"), (n1, "Nova senha"), (n2, "Repita a nova senha")):
            x.setEchoMode(QLineEdit.Password)
            x.setAccessibleName(nome)
            form.addRow(rotulo(nome + ":"), x)
        lay.addLayout(form)
        msg = rotulo("", "erro")
        lay.addWidget(msg)
        ok = botao("Trocar senha", principal=True)
        lay.addWidget(ok)

        def trocar():
            if len(n1.text()) < 10 or n1.text() != n2.text():
                msg.setText("✖ A nova senha precisa ter 10 caracteres ou mais e ser repetida igual.")
                return
            try:
                self.ctx.cofre.trocar_senha(a.text(), n1.text())
            except Exception:
                msg.setText("✖ Senha atual incorreta.")
                return
            d.accept()
        ok.clicked.connect(trocar)
        if d.exec() == QDialog.Accepted:
            aviso(self, "Senha", "✔ Senha mestra trocada.")

    def _novo_codigo(self):
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        s, ok = QInputDialog.getText(self, "Novo código de recuperação",
                                     "O código antigo deixará de funcionar. Digite a senha mestra:", QLineEdit.Password)
        if not ok:
            return
        try:
            cod = self.ctx.cofre.novo_codigo(s)
        except Exception:
            aviso(self, "Código", "✖ Senha incorreta.", erro=True)
            return
        DialogoCodigo(self.ctx, cod, self).exec()

    # --------------------------------------------------------- aba auditoria
    def _aba_auditoria(self) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.addWidget(rotulo("Registro de auditoria", "titulo"))
        l.addWidget(rotulo("Cada operação fica registrada de forma criptografada e encadeada: alterar ou apagar uma "
                           "entrada é detectado na verificação de integridade."))
        self.integridade = rotulo("", "caixa")
        l.addWidget(self.integridade)
        self.tab_aud = QTableWidget(0, 4)
        self.tab_aud.setHorizontalHeaderLabels(["Data e hora", "Usuário", "Operação", "Detalhes"])
        self.tab_aud.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab_aud.verticalHeader().setVisible(False)
        self.tab_aud.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.tab_aud.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tab_aud.setAccessibleName("Entradas do registro de auditoria")
        l.addWidget(self.tab_aud, 1)
        h = QHBoxLayout()
        b1 = botao("Atualizar")
        b1.clicked.connect(self._carregar_auditoria)
        b2 = botao("Exportar (DOCX)…")
        b2.clicked.connect(lambda: self._exportar_auditoria("docx"))
        b3 = botao("Exportar (CSV)…")
        b3.clicked.connect(lambda: self._exportar_auditoria("csv"))
        for b in (b1, b2, b3):
            h.addWidget(b)
        h.addStretch()
        l.addLayout(h)
        return w

    def _carregar_auditoria(self):
        if not self.ctx.cofre.aberto:
            return
        entradas, problemas = self.ctx.cofre.ler_auditoria()
        self._aud = (entradas, problemas)
        self.tab_aud.setRowCount(len(entradas))
        for r, e in enumerate(reversed(entradas)):
            det = "; ".join(f"{k}: {v}" for k, v in e["detalhes"].items())
            for c, v in enumerate([e["data_hora"].replace("T", " "), e["usuario"], e["operacao"], det]):
                it = QTableWidgetItem(v)
                if c == 3:
                    it.setToolTip(det)
                self.tab_aud.setItem(r, c, it)
        self.tab_aud.resizeColumnsToContents()
        if problemas:
            self.integridade.setText("✖ Problemas de integridade: " + " ".join(problemas[:5]))
        else:
            self.integridade.setText(f"✔ Integridade verificada: {len(entradas)} entradas, nenhuma alteração detectada.")

    def _exportar_auditoria(self, tipo):
        if not hasattr(self, "_aud"):
            self._carregar_auditoria()
        caminho, _ = QFileDialog.getSaveFileName(self, "Exportar registro de auditoria",
                                                 f"auditoria_pseudonimizador_{datetime.now():%Y%m%d}.{tipo}",
                                                 "Word (*.docx)" if tipo == "docx" else "CSV (*.csv)")
        if caminho:
            relatorios.exportar_auditoria(caminho, *self._aud)
            aviso(self, "Exportar", "✔ Registro exportado.")
