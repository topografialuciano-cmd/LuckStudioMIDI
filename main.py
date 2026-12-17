"""Luck StudioMIDI — sequenciador MIDI de 16 pistas com som SF2, mixer, gravação e exportação WAV."""
import copy
import glob
import os
import sys
import threading
from collections import deque

from PyQt6.QtCore import Qt, QTimer, QSettings
from PyQt6.QtGui import QAction, QKeySequence, QIcon, QActionGroup
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout,
                             QLabel, QPushButton, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QSlider,
                             QScrollArea, QSplitter, QToolBar, QFileDialog, QMessageBox, QProgressDialog,
                             QStatusBar, QCheckBox)

from song import Musica, Nota, N_PISTAS, abrir_midi, salvar_midi
from engine import Motor, exportar_wav
from gm import GM, KITS, NOTAS, NOTAS_PT, nome_instrumento
from widgets import ArranjoView, PianoRoll, Mixer, Medidor, ALT_LINHA, ALT_REGUA, CORES

try:
    import rtmidi
except Exception:      # sem a biblioteca MIDI o programa continua funcionando (só sem teclado)
    rtmidi = None

NOME = "Luck StudioMIDI"
VERSAO = "1.0"


def pasta_programa():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def recurso(nome):
    base = getattr(sys, "_MEIPASS", pasta_programa())
    return os.path.join(base, nome)


ESTILO = """
QWidget { background:#20262d; color:#dfe6ee; font-family:'Segoe UI'; font-size:12px; }
QMainWindow, QDialog { background:#1b2026; }
QToolBar { background:#151a1f; border:0; spacing:4px; padding:3px; }
QPushButton { background:#2d3640; border:1px solid #3c4753; border-radius:4px; padding:4px 8px; }
QPushButton:hover { background:#3a4652; }
QPushButton:checked { background:#ff8f00; color:#111; font-weight:bold; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { background:#12161a; border:1px solid #3c4753; border-radius:3px; padding:2px; }
QMenuBar { background:#151a1f; } QMenuBar::item:selected { background:#2d3640; }
QMenu { background:#20262d; border:1px solid #3c4753; } QMenu::item:selected { background:#1565c0; }
QScrollBar { background:#151a1f; }
QStatusBar { background:#151a1f; }
QLabel#tom { color:#ffb74d; font-weight:bold; font-size:13px; }
QLabel#posicao { color:#80d8ff; font-family:Consolas; font-size:15px; font-weight:bold; background:#0d1114; padding:2px 8px; border-radius:3px; }
"""


class LinhaPista:
    """Os controles de uma pista no painel da esquerda."""

    def __init__(self, janela, i, grid):
        self.j = janela
        self.i = i
        self.bnum = QPushButton(str(i + 1))
        self.bnum.setFixedSize(30, 26)
        self.bnum.setToolTip("Selecionar pista")
        self.nome = QLineEdit()
        self.nome.setFixedHeight(26)
        self.nome.setFixedWidth(120)
        self.instr = QComboBox()
        self.instr.setFixedHeight(26)
        self.instr.setFixedWidth(190)
        self.instr.setMaxVisibleItems(30)
        self.canal = QSpinBox()
        self.canal.setRange(1, 16)
        self.canal.setFixedSize(46, 26)
        self.canal.setToolTip("Canal MIDI (10 = bateria)")
        self.bm = QPushButton("M")
        self.bm.setCheckable(True)
        self.bm.setFixedSize(26, 26)
        self.bm.setToolTip("Mudo")
        self.bs = QPushButton("S")
        self.bs.setCheckable(True)
        self.bs.setFixedSize(26, 26)
        self.bs.setToolTip("Solo")
        self.br = QPushButton("●")
        self.br.setCheckable(True)
        self.br.setFixedSize(26, 26)
        self.br.setToolTip("Armar para gravar nesta pista")
        self.vol = QSlider(Qt.Orientation.Horizontal)
        self.vol.setRange(0, 127)
        self.vol.setFixedWidth(70)
        self.vol.setToolTip("Volume")
        for col, w in enumerate((self.bnum, self.nome, self.instr, self.canal, self.bm, self.bs, self.br, self.vol)):
            grid.addWidget(w, i + 1, col)
        grid.setRowMinimumHeight(i + 1, ALT_LINHA)
        self.bnum.clicked.connect(lambda: self.j.selecionar_pista(self.i))
        self.nome.editingFinished.connect(self._nome)
        self.instr.activated.connect(self._instr)
        self.canal.valueChanged.connect(self._canal)
        self.bm.toggled.connect(self._mudo)
        self.bs.toggled.connect(self._solo)
        self.br.clicked.connect(self._armar)
        self.vol.valueChanged.connect(self._vol)

    @property
    def p(self):
        return self.j.musica.pistas[self.i]

    def preencher_instr(self):
        self.instr.blockSignals(True)
        self.instr.clear()
        if self.p.bateria:
            for prog, nome in KITS.items():
                self.instr.addItem(nome, prog)
        else:
            for prog in range(128):
                self.instr.addItem(nome_instrumento(prog), prog)
        idx = self.instr.findData(self.p.programa)
        if idx < 0:
            self.instr.addItem(nome_instrumento(self.p.programa, self.p.bateria), self.p.programa)
            idx = self.instr.count() - 1
        self.instr.setCurrentIndex(idx)
        self.instr.blockSignals(False)

    def recarregar(self):
        p = self.p
        for w in (self.nome, self.canal, self.bm, self.bs, self.br, self.vol):
            w.blockSignals(True)
        self.nome.setText(p.nome)
        self.canal.setValue(p.canal + 1)
        self.bm.setChecked(p.mudo)
        self.bs.setChecked(p.solo)
        self.br.setChecked(self.j.armada == self.i)
        self.vol.setValue(p.volume)
        for w in (self.nome, self.canal, self.bm, self.bs, self.br, self.vol):
            w.blockSignals(False)
        self.preencher_instr()
        sel = self.i == self.j.pista_atual
        cor = CORES[self.i % 16]
        self.bnum.setStyleSheet(f"background:{cor}; color:#111; font-weight:bold;" + ("border:2px solid white;" if sel else ""))

    def _nome(self):
        self.p.nome = self.nome.text().strip()
        self.j.marcar_alterado()

    def _instr(self, idx):
        self.p.programa = self.instr.itemData(idx)
        self.j.aplicar_canal(self.i, previa=True)
        self.j.marcar_alterado()

    def _canal(self, v):
        era_bat = self.p.bateria
        self.p.canal = v - 1
        if era_bat != self.p.bateria:
            self.p.programa = 0
            self.preencher_instr()
        self.j.aplicar_canal(self.i)
        self.j.marcar_alterado()

    def _mudo(self, on):
        self.p.mudo = on
        self.j.atualizar_mudos()

    def _solo(self, on):
        self.p.solo = on
        self.j.atualizar_mudos()

    def _armar(self, on):
        self.j.armada = self.i if on else None
        for l in self.j.linhas:
            l.br.blockSignals(True)
            l.br.setChecked(self.j.armada == l.i)
            l.br.blockSignals(False)
        if on:
            self.j.selecionar_pista(self.i)

    def _vol(self, v):
        self.p.volume = v
        self.j.aplicar_canal(self.i)


class Janela(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = QSettings("Luck", "StudioMIDI")
        self.musica = Musica()
        self.motor = Motor()
        self.pista_atual = 0
        self.armada = None
        self.vel_padrao = 100
        self.loop_ligado = False
        self.gravando = False
        self.pilha_desfazer = []
        self.pilha_refazer = []
        self.clip_trecho = None
        self.clip_pista = None
        self.arquivo = ""
        self.alterado = False
        self.cursor = 0
        self.midi_in = None
        self.midi_out = None
        self.nome_entrada = ""
        self.gravadas = deque()
        self.pendentes = {}
        self.mixer = None
        self.export = None

        self.setWindowTitle(NOME)
        self.setStyleSheet(ESTILO)
        ic = recurso("icone.ico")
        if os.path.exists(ic):
            self.setWindowIcon(QIcon(ic))
        self.resize(1400, 860)
        self._menus()
        self._barra()
        self._centro()
        self.setStatusBar(QStatusBar())
        self.lbl_sf = QLabel("SF2: nenhum")
        self.lbl_midi = QLabel("Teclado: nenhum")
        self.statusBar().addPermanentWidget(self.lbl_midi)
        self.statusBar().addPermanentWidget(self.lbl_sf)

        erro = self.motor.iniciar_audio()
        if erro:
            self.statusBar().showMessage(erro, 15000)
        self._sf2_inicial()
        self.atualizar_portas(auto=True)
        self.recarregar_tudo()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(30)

    # ================= montagem da tela =================
    def _acao(self, menu, texto, func, atalho=None, checavel=False):
        a = QAction(texto, self)
        if atalho:
            a.setShortcut(QKeySequence(atalho))
        a.setCheckable(checavel)
        a.triggered.connect(func)
        menu.addAction(a)
        return a

    def _menus(self):
        mb = self.menuBar()
        m = mb.addMenu("&Arquivo")
        self._acao(m, "Novo", self.novo, "Ctrl+N")
        self._acao(m, "Abrir MIDI...", self.abrir, "Ctrl+O")
        self._acao(m, "Salvar MIDI", self.salvar, "Ctrl+S")
        self._acao(m, "Salvar MIDI como...", self.salvar_como, "Ctrl+Shift+S")
        m.addSeparator()
        self._acao(m, "Exportar música em WAV (com SF2)...", self.exportar_wav, "Ctrl+E")
        self._acao(m, "Converter arquivo MIDI em WAV...", self.converter_midi_wav)
        m.addSeparator()
        self._acao(m, "Carregar SoundFont (SF2)...", self.escolher_sf2)
        m.addSeparator()
        self._acao(m, "Sair", self.close)

        e = mb.addMenu("&Editar")
        self._acao(e, "Desfazer", self.desfazer, "Ctrl+Z")
        self._acao(e, "Refazer", self.refazer, "Ctrl+Y")
        e.addSeparator()
        self._acao(e, "Copiar compassos selecionados", self.copiar_trecho, "Ctrl+C")
        self._acao(e, "Colar compassos (no cursor / seleção)", self.colar_trecho, "Ctrl+V")
        self._acao(e, "Apagar notas dos compassos selecionados", self.apagar_trecho, "Ctrl+Del")
        self._acao(e, "Inserir compassos vazios", self.inserir_compassos, "Ctrl+I")
        self._acao(e, "Excluir compassos (puxa o resto)", self.excluir_compassos, "Ctrl+Shift+Del")
        e.addSeparator()
        self._acao(e, "Copiar pista", self.copiar_pista)
        self._acao(e, "Colar pista (substitui a selecionada)", self.colar_pista)
        self._acao(e, "Limpar pista", self.limpar_pista)
        self._acao(e, "Inserir pista nova aqui", self.inserir_pista)
        self._acao(e, "Excluir pista", self.excluir_pista)
        e.addSeparator()
        self._acao(e, "Quantizar pista (pela grade do editor)", self.quantizar)

        mi = mb.addMenu("&MIDI")
        self.menu_entrada = mi.addMenu("Teclado / controlador (entrada)")
        self.menu_saida = mi.addMenu("Saída de som")
        self._acao(mi, "Procurar teclados de novo", lambda: self.atualizar_portas(False))
        mi.addSeparator()
        self._acao(mi, "Pânico (silenciar tudo)", self.motor.panico, "Esc")

        v = mb.addMenu("&Janela")
        self._acao(v, "Mixer", self.abrir_mixer, "F3")
        a = mb.addMenu("A&juda")
        self._acao(a, "Sobre", self.sobre)

    def _barra(self):
        tb = QToolBar("Transporte")
        tb.setMovable(False)
        self.addToolBar(tb)

        def bt(txt, dica, func, checavel=False, largura=38):
            b = QPushButton(txt)
            b.setToolTip(dica)
            b.setCheckable(checavel)
            b.setFixedHeight(32)
            b.setMinimumWidth(largura)
            b.clicked.connect(func)
            tb.addWidget(b)
            return b

        bt("⏮", "Voltar ao início (Home)", self.ao_inicio)
        self.b_play = bt("▶", "Tocar / parar (Espaço)", self.tocar_parar, largura=46)
        bt("⏹", "Parar", self.parar)
        self.b_rec = bt("●", "Gravar na pista armada (R)", self.gravar, largura=40)
        self.b_rec.setStyleSheet("color:#ff5252; font-size:16px;")
        self.b_metro = bt("Metrônomo", "Liga o metrônomo", lambda: None, True, 80)
        self.b_cont = bt("Contagem", "Um compasso de contagem antes de gravar", lambda: None, True, 70)
        self.b_cont.setChecked(True)
        self.b_loop = bt("Loop", "Repetir os compassos selecionados", self._loop, True, 50)
        tb.addSeparator()
        self.lbl_pos = QLabel("001:1:000")
        self.lbl_pos.setObjectName("posicao")
        tb.addWidget(self.lbl_pos)
        self.lbl_tempo = QLabel("00:00")
        self.lbl_tempo.setObjectName("posicao")
        tb.addWidget(self.lbl_tempo)
        tb.addSeparator()
        tb.addWidget(QLabel(" Andamento "))
        self.sp_bpm = QDoubleSpinBox()
        self.sp_bpm.setRange(20, 300)
        self.sp_bpm.setDecimals(1)
        self.sp_bpm.setSuffix(" BPM")
        self.sp_bpm.setFixedWidth(95)
        self.sp_bpm.valueChanged.connect(self._bpm)
        tb.addWidget(self.sp_bpm)
        self.cb_comp = QComboBox()
        for c in ("4/4", "3/4", "2/4", "6/8", "5/4", "7/8", "12/8"):
            self.cb_comp.addItem(c)
        self.cb_comp.setToolTip("Fórmula de compasso")
        self.cb_comp.activated.connect(self._compasso)
        tb.addWidget(self.cb_comp)
        tb.addSeparator()
        self.lbl_tom = QLabel("Tom: —")
        self.lbl_tom.setObjectName("tom")
        tb.addWidget(self.lbl_tom)
        bt("−½", "Descer meio tom", lambda: self.transpor(-1), largura=34)
        bt("+½", "Subir meio tom", lambda: self.transpor(1), largura=34)
        self.cb_transp = QComboBox()
        self.cb_transp.addItems(["Todas as pistas", "Só a pista selecionada"])
        tb.addWidget(self.cb_transp)
        tb.addSeparator()
        bt("Mixer", "Abrir o mixer (F3)", self.abrir_mixer, largura=60)
        self.med_mestre = Medidor()
        self.med_mestre.setFixedHeight(30)
        self.med_mestre.setFixedWidth(10)
        tb.addWidget(self.med_mestre)

        for txt, tecla, f in (("play", "Space", self.tocar_parar), ("rec", "R", self.gravar), ("ini", "Home", self.ao_inicio)):
            a = QAction(txt, self)
            a.setShortcut(QKeySequence(tecla))
            a.triggered.connect(f)
            self.addAction(a)

    def _centro(self):
        split = QSplitter(Qt.Orientation.Vertical)
        # --- parte de cima: pistas + arranjo ---
        cima = QWidget()
        hc = QHBoxLayout(cima)
        hc.setContentsMargins(0, 0, 0, 0)
        hc.setSpacing(0)
        painel = QWidget()
        grid = QGridLayout(painel)
        grid.setContentsMargins(4, 0, 4, 0)
        grid.setHorizontalSpacing(3)
        grid.setVerticalSpacing(0)
        grid.setRowMinimumHeight(0, ALT_REGUA)
        for col, t in enumerate(("#", "Nome", "Instrumento", "Canal", "", "", "Gr", "Volume")):
            l = QLabel(t)
            l.setStyleSheet("color:#8a97a6; font-size:10px;")
            grid.addWidget(l, 0, col)
        self.linhas = [LinhaPista(self, i, grid) for i in range(N_PISTAS)]
        painel.setFixedHeight(ALT_REGUA + ALT_LINHA * N_PISTAS + 2)
        hc.addWidget(painel, 0, Qt.AlignmentFlag.AlignTop)
        self.arranjo = ArranjoView(self)
        self.sc_arranjo = QScrollArea()
        self.sc_arranjo.setWidget(self.arranjo)
        self.sc_arranjo.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sc_arranjo.setFixedHeight(ALT_REGUA + ALT_LINHA * N_PISTAS + 20)
        hc.addWidget(self.sc_arranjo, 1, Qt.AlignmentFlag.AlignTop)
        self.arranjo.posicao.connect(self.mover_cursor)
        self.arranjo.pista_sel.connect(self.selecionar_pista)
        self.arranjo.abrir_pista.connect(self._abrir_no_editor)
        self.arranjo.selecao_mudou.connect(self._sel_mudou)
        split.addWidget(cima)
        # --- parte de baixo: editor de notas ---
        baixo = QWidget()
        vb = QVBoxLayout(baixo)
        vb.setContentsMargins(4, 2, 4, 2)
        hb = QHBoxLayout()
        self.lbl_editor = QLabel("Editor de notas")
        self.lbl_editor.setStyleSheet("font-weight:bold; color:#90caf9;")
        hb.addWidget(self.lbl_editor)
        hb.addStretch()
        hb.addWidget(QLabel("Grade:"))
        self.cb_grade = QComboBox()
        for nome, t in (("1/4", 480), ("1/8", 240), ("1/8 tercina", 160), ("1/16", 120), ("1/16 tercina", 80), ("1/32", 60), ("Livre", 1)):
            self.cb_grade.addItem(nome, t)
        self.cb_grade.setCurrentIndex(3)
        self.cb_grade.currentIndexChanged.connect(lambda _: setattr(self.piano, "grade", self.cb_grade.currentData()))
        hb.addWidget(self.cb_grade)
        hb.addWidget(QLabel("Força nova nota:"))
        self.sp_vel = QSpinBox()
        self.sp_vel.setRange(1, 127)
        self.sp_vel.setValue(100)
        self.sp_vel.valueChanged.connect(lambda v: setattr(self, "vel_padrao", v))
        hb.addWidget(self.sp_vel)
        hb.addWidget(QLabel("Zoom:"))
        zm = QPushButton("−")
        zp = QPushButton("+")
        zm.clicked.connect(lambda: self._zoom(0.7))
        zp.clicked.connect(lambda: self._zoom(1.4))
        hb.addWidget(zm)
        hb.addWidget(zp)
        q = QPushButton("Quantizar")
        q.clicked.connect(self.quantizar)
        hb.addWidget(q)
        dica = QLabel("  clique = nova nota • arraste = mover • ponta = duração • botão direito = apagar • 2 cliques = força")
        dica.setStyleSheet("color:#7a8696; font-size:10px;")
        hb.addWidget(dica)
        vb.addLayout(hb)
        self.sc_piano = QScrollArea()
        self.piano = PianoRoll(self, self.sc_piano)
        self.sc_piano.setWidget(self.piano)
        vb.addWidget(self.sc_piano)
        self.piano.antes_editar.connect(self.salvar_estado)
        self.piano.alterado.connect(self._notas_alteradas)
        self.piano.posicao.connect(self.mover_cursor)
        split.addWidget(baixo)
        split.setSizes([520, 340])
        self.setCentralWidget(split)
        self.sc_arranjo.horizontalScrollBar().valueChanged.connect(self._sincronizar_rolagem)

    def _sincronizar_rolagem(self, v):
        # o editor de notas acompanha a rolagem do arranjo (proporcional ao zoom)
        if self.arranjo.px_por_tick:
            self.sc_piano.horizontalScrollBar().setValue(int(v / self.arranjo.px_por_tick * self.piano.px_por_tick))

    # ================= estado geral =================
    def recarregar_tudo(self):
        for l in self.linhas:
            l.recarregar()
        self.sp_bpm.blockSignals(True)
        self.sp_bpm.setValue(self.musica.bpm)
        self.sp_bpm.blockSignals(False)
        c = f"{self.musica.compasso[0]}/{self.musica.compasso[1]}"
        if self.cb_comp.findText(c) < 0:
            self.cb_comp.addItem(c)
        self.cb_comp.setCurrentText(c)
        self.piano.selecionadas.clear()
        self.arranjo.atualizar_tamanho()
        self.piano.atualizar_tamanho()
        self.atualizar_tom()
        self.atualizar_mudos()
        self.motor.preparar(self.musica)
        if self.mixer:
            self.mixer.recarregar()
        self._titulo()
        self._rotulo_editor()

    def _titulo(self):
        nome = os.path.basename(self.arquivo) if self.arquivo else "Sem título"
        self.setWindowTitle(f"{'* ' if self.alterado else ''}{nome} — {NOME}")

    def _rotulo_editor(self):
        p = self.musica.pistas[self.pista_atual]
        self.lbl_editor.setText(f"Editor de notas — Pista {self.pista_atual + 1}: {p.nome}  ({len(p.notas)} notas)")

    def marcar_alterado(self):
        self.alterado = True
        self._titulo()

    def salvar_estado(self):
        self.pilha_desfazer.append(self.musica.clone())
        if len(self.pilha_desfazer) > 60:
            self.pilha_desfazer.pop(0)
        self.pilha_refazer.clear()
        self.marcar_alterado()

    def desfazer(self):
        if not self.pilha_desfazer:
            return
        self.pilha_refazer.append(self.musica.clone())
        self.musica = self.pilha_desfazer.pop()
        self.recarregar_tudo()
        self.statusBar().showMessage("Desfeito", 2000)

    def refazer(self):
        if not self.pilha_refazer:
            return
        self.pilha_desfazer.append(self.musica.clone())
        self.musica = self.pilha_refazer.pop()
        self.recarregar_tudo()

    def _notas_alteradas(self):
        self.arranjo.atualizar_tamanho()
        self.piano.atualizar_tamanho()
        self.atualizar_tom()
        self._rotulo_editor()
        self._reiniciar_se_tocando()

    def _reiniciar_se_tocando(self):
        if self.motor.tocando and not self.gravando:
            self.motor.tocar(self.musica, int(self.motor.tick_atual()), self.b_metro.isChecked(), 0,
                             False, self._loop_ticks())

    def selecionar_pista(self, i):
        self.pista_atual = i
        for l in self.linhas:
            l.recarregar()
        self.piano.selecionadas.clear()
        self.piano.update()
        self.arranjo.update()
        self._rotulo_editor()

    def _abrir_no_editor(self, i):
        self.selecionar_pista(i)
        self.piano.rolar_para_notas()

    def aplicar_canal(self, i, previa=False):
        p = self.musica.pistas[i]
        self.motor.config(p.canal, p.programa, p.banco, p.volume, p.pan)
        if previa:
            tecla = 38 if p.bateria else 60
            self.motor.ao_vivo("on", -1, p.canal, tecla, 100)
            QTimer.singleShot(350, lambda: self.motor.ao_vivo("off", -1, p.canal, tecla, 0))
        if self.mixer:
            self.mixer.recarregar()
        for l in self.linhas:
            if l.i == i:
                l.vol.blockSignals(True)
                l.vol.setValue(p.volume)
                l.vol.blockSignals(False)

    def atualizar_mudos(self):
        solo = any(p.solo for p in self.musica.pistas)
        for i, p in enumerate(self.musica.pistas):
            self.motor.ag.tocar_pista[i] = (not p.mudo) and (p.solo or not solo)
        for l in self.linhas:
            l.bm.blockSignals(True)
            l.bs.blockSignals(True)
            l.bm.setChecked(l.p.mudo)
            l.bs.setChecked(l.p.solo)
            l.bm.blockSignals(False)
            l.bs.blockSignals(False)
        if self.mixer:
            self.mixer.recarregar()
        self.arranjo.update()
        self.atualizar_tom()

    def atualizar_tom(self):
        t = self.musica.detectar_tom()
        if t is None:
            self.lbl_tom.setText("Tom: —")
        else:
            raiz, maior = t
            self.lbl_tom.setText(f"Tom: {NOTAS_PT[raiz]} {'maior' if maior else 'menor'} ({NOTAS[raiz]}{'' if maior else 'm'})")

    def tocar_nota(self, tecla, ligar, vel=None):
        ch = self.musica.pistas[self.pista_atual].canal
        if ligar:
            self.motor.ao_vivo("on", -1, ch, tecla, vel or self.vel_padrao)
        else:
            self.motor.ao_vivo("off", -1, ch, tecla, 0)

    # ================= transporte =================
    def _loop_ticks(self):
        if self.loop_ligado and self.arranjo.sel:
            tpc = self.musica.ticks_por_compasso()
            return (self.arranjo.sel[0] * tpc, self.arranjo.sel[1] * tpc)
        return None

    def _loop(self):
        self.loop_ligado = self.b_loop.isChecked()
        if self.loop_ligado and not self.arranjo.sel:
            self.statusBar().showMessage("Selecione os compassos no arranjo (arraste) para repetir", 5000)
        self.arranjo.update()
        self._reiniciar_se_tocando()

    def _sel_mudou(self):
        if self.loop_ligado:
            self.arranjo.update()

    def mover_cursor(self, tick):
        self.cursor = int(tick)
        if self.motor.tocando and not self.gravando:
            self.motor.tocar(self.musica, self.cursor, self.b_metro.isChecked(), 0, False, self._loop_ticks())
        self._mostrar_cursor()

    def ao_inicio(self):
        self.mover_cursor(0)
        self.sc_arranjo.horizontalScrollBar().setValue(0)

    def tocar_parar(self):
        if self.motor.tocando:
            self.parar()
            return
        if self.motor.sfid is None and self.motor.ag.midi_out is None:
            self.statusBar().showMessage("Carregue um SoundFont (Arquivo > Carregar SoundFont) para ouvir o som", 8000)
        ini = self.cursor
        lt = self._loop_ticks()
        if lt and not (lt[0] <= ini < lt[1]):
            ini = lt[0]
        self.motor.tocar(self.musica, ini, self.b_metro.isChecked(), 0, False, lt)
        self.b_play.setText("⏸")

    def parar(self):
        if self.gravando:
            self._finalizar_gravacao()
        if self.motor.tocando:
            self.cursor = int(self.motor.tick_atual())
        self.motor.parar()
        self.b_play.setText("▶")
        self.b_rec.setChecked(False)
        self._mostrar_cursor()

    def gravar(self):
        if self.gravando:
            self.parar()
            return
        if self.motor.tocando:
            self.parar()
        if self.midi_in is None:
            QMessageBox.information(self, NOME, "Nenhum teclado conectado.\nLigue o M-VAVE SMK-37 Pro no USB e use MIDI > Procurar teclados de novo.")
            return
        if self.armada is None:
            self.armada = self.pista_atual
            for l in self.linhas:
                l.recarregar()
        self.salvar_estado()
        self.pendentes.clear()
        self.gravando = True
        self.motor.tocar(self.musica, self.cursor, self.b_metro.isChecked(),
                         1 if self.b_cont.isChecked() else 0, True, None)
        self.b_play.setText("⏸")
        self.b_rec.setStyleSheet("color:#fff; background:#c62828; font-size:16px;")
        self.statusBar().showMessage(f"Gravando na pista {self.armada + 1}... (Espaço para parar)")

    def _finalizar_gravacao(self):
        tick = int(self.motor.tick_atual())
        for tecla, (ini, vel) in list(self.pendentes.items()):
            self.gravadas.append(("n", self.armada, Nota(ini, max(10, tick - ini), tecla, vel)))
        self.pendentes.clear()
        self.gravando = False
        self._descarregar_gravadas()
        self.b_rec.setStyleSheet("color:#ff5252; font-size:16px;")
        self.statusBar().showMessage("Gravação terminada", 4000)

    def _descarregar_gravadas(self):
        mudou = False
        while self.gravadas:
            tipo, i, dado = self.gravadas.popleft()
            p = self.musica.pistas[i]
            if tipo == "n":
                p.notas.append(dado)
            else:
                p.eventos.append(dado)
            mudou = True
        if mudou:
            for p in self.musica.pistas:
                p.ordenar()
            self.arranjo.atualizar_tamanho()
            self.piano.atualizar_tamanho()
            self._rotulo_editor()

    def _mostrar_cursor(self):
        t = self.cursor if not self.motor.tocando else max(0, self.motor.tick_atual())
        m = self.musica
        tpc = m.ticks_por_compasso()
        batida = int(m.ppq * 4 / m.compasso[1])
        comp = int(t // tpc) + 1
        bt = int((t % tpc) // batida) + 1
        resto = int(t % batida)
        self.lbl_pos.setText(f"{comp:03d}:{bt}:{resto:03d}")
        seg = m.tick_para_seg(t)
        self.lbl_tempo.setText(f"{int(seg // 60):02d}:{int(seg % 60):02d}")
        self.arranjo.cursor_tick = t
        self.piano.cursor_tick = t
        self.arranjo.update()
        self.piano.update()

    def _tick(self):
        if self.motor.tocando:
            self._mostrar_cursor()
            # rolagem automática
            x = self.arranjo.x(self.motor.tick_atual())
            sb = self.sc_arranjo.horizontalScrollBar()
            larg = self.sc_arranjo.viewport().width()
            if x > sb.value() + larg - 40 or x < sb.value():
                sb.setValue(int(x - 60))
            if self.motor.em_contagem():
                self.statusBar().showMessage("Contagem...", 500)
        if self.motor.terminou:
            self.motor.terminou = False
            self.cursor = 0
            self.b_play.setText("▶")
            self._mostrar_cursor()
        if self.gravadas:
            self._descarregar_gravadas()
        niv = self.motor.ag.niveis
        for i in range(16):
            niv[i] *= 0.88
        self.med_mestre.set(self.motor.nivel_mestre)
        self.motor.nivel_mestre *= 0.9
        if self.mixer and self.mixer.isVisible():
            self.mixer.medir(niv, self.motor.nivel_mestre)
        if self.export:
            self._acompanhar_export()

    def _bpm(self, v):
        self.musica.set_bpm(v)
        self.marcar_alterado()
        self._reiniciar_se_tocando()

    def _compasso(self):
        num, den = self.cb_comp.currentText().split("/")
        self.salvar_estado()
        self.musica.compasso = (int(num), int(den))
        self.arranjo.atualizar_tamanho()
        self.piano.atualizar_tamanho()

    def transpor(self, semitons):
        self.salvar_estado()
        alvo = None if self.cb_transp.currentIndex() == 0 else [self.pista_atual]
        self.musica.transpor(semitons, alvo)
        self.arranjo.update()
        self.piano.update()
        self.atualizar_tom()
        self._reiniciar_se_tocando()
        self.statusBar().showMessage(f"Transposto {'+' if semitons > 0 else ''}{semitons} semitom", 3000)

    def _zoom(self, f):
        self.piano.px_por_tick = max(0.02, min(1.5, self.piano.px_por_tick * f))
        self.arranjo.px_por_tick = max(0.005, min(0.3, self.arranjo.px_por_tick * f))
        self.arranjo.atualizar_tamanho()
        self.piano.atualizar_tamanho()

    # ================= edição =================
    def _sel_ticks(self):
        s = self.arranjo.sel
        if not s:
            QMessageBox.information(self, NOME, "Selecione os compassos no arranjo: clique e arraste sobre as pistas.")
            return None
        tpc = self.musica.ticks_por_compasso()
        return s[0] * tpc, s[1] * tpc, list(range(s[2], s[3] + 1))

    def copiar_trecho(self):
        s = self._sel_ticks()
        if s:
            self.clip_trecho = self.musica.copiar(*s)
            self.statusBar().showMessage(f"Copiados {self.arranjo.sel[1] - self.arranjo.sel[0]} compasso(s) de {len(s[2])} pista(s)", 4000)

    def colar_trecho(self):
        if not self.clip_trecho:
            self.statusBar().showMessage("Nada copiado ainda", 3000)
            return
        tpc = self.musica.ticks_por_compasso()
        if self.arranjo.sel:
            destino = self.arranjo.sel[0] * tpc
            pista = self.arranjo.sel[2]
        else:
            destino = self.cursor // tpc * tpc
            pista = self.pista_atual
        self.salvar_estado()
        self.musica.colar(self.clip_trecho, destino, pista)
        self._notas_alteradas()
        self.statusBar().showMessage(f"Colado no compasso {destino // tpc + 1}", 4000)

    def apagar_trecho(self):
        s = self._sel_ticks()
        if s:
            self.salvar_estado()
            self.musica.apagar(*s)
            self._notas_alteradas()

    def inserir_compassos(self):
        s = self.arranjo.sel
        tpc = self.musica.ticks_por_compasso()
        if s:
            ini, qtd = s[0], s[1] - s[0]
        else:
            ini, qtd = self.cursor // tpc, 1
        self.salvar_estado()
        self.musica.inserir_compassos(ini * tpc, qtd * tpc)
        self._notas_alteradas()
        self.statusBar().showMessage(f"{qtd} compasso(s) inserido(s) no compasso {ini + 1}", 4000)

    def excluir_compassos(self):
        s = self._sel_ticks()
        if s:
            self.salvar_estado()
            self.musica.excluir_compassos(s[0], s[1])
            self.arranjo.sel = None
            self._notas_alteradas()

    def copiar_pista(self):
        self.clip_pista = copy.deepcopy(self.musica.pistas[self.pista_atual])
        self.statusBar().showMessage(f"Pista {self.pista_atual + 1} copiada", 3000)

    def colar_pista(self):
        if not self.clip_pista:
            self.statusBar().showMessage("Copie uma pista primeiro", 3000)
            return
        self.salvar_estado()
        destino = self.musica.pistas[self.pista_atual]
        origem = copy.deepcopy(self.clip_pista)
        destino.notas = origem.notas
        destino.eventos = origem.eventos
        destino.nome = origem.nome + " (cópia)"
        if destino.bateria == origem.bateria:
            destino.programa, destino.banco = origem.programa, origem.banco
        self.recarregar_tudo()

    def limpar_pista(self):
        if QMessageBox.question(self, NOME, f"Apagar todas as notas da pista {self.pista_atual + 1}?") != QMessageBox.StandardButton.Yes:
            return
        self.salvar_estado()
        p = self.musica.pistas[self.pista_atual]
        p.notas, p.eventos = [], []
        self._notas_alteradas()

    def inserir_pista(self):
        if not self.musica.pistas[-1].vazia():
            if QMessageBox.question(self, NOME, "A pista 16 tem notas e vai sair da lista. Continuar?") != QMessageBox.StandardButton.Yes:
                return
        self.salvar_estado()
        self.musica.inserir_pista(self.pista_atual)
        self.recarregar_tudo()

    def excluir_pista(self):
        if QMessageBox.question(self, NOME, f"Excluir a pista {self.pista_atual + 1}? As de baixo sobem.") != QMessageBox.StandardButton.Yes:
            return
        self.salvar_estado()
        self.musica.excluir_pista(self.pista_atual)
        self.recarregar_tudo()

    def quantizar(self):
        g = self.cb_grade.currentData()
        if g <= 1:
            return
        self.salvar_estado()
        self.musica.quantizar(self.pista_atual, g)
        self._notas_alteradas()
        self.statusBar().showMessage(f"Pista {self.pista_atual + 1} quantizada em {self.cb_grade.currentText()}", 3000)

    # ================= arquivos =================
    def _pode_descartar(self):
        if not self.alterado:
            return True
        r = QMessageBox.question(self, NOME, "A música foi alterada. Salvar antes?",
                                 QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No | QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Cancel:
            return False
        if r == QMessageBox.StandardButton.Yes:
            return self.salvar()
        return True

    def novo(self):
        if not self._pode_descartar():
            return
        self.parar()
        self.musica = Musica()
        self.arquivo = ""
        self.alterado = False
        self.cursor = 0
        self.pilha_desfazer.clear()
        self.recarregar_tudo()

    def _pasta(self):
        return self.cfg.value("pasta", os.path.expanduser("~"))

    def abrir(self, caminho=None):
        if not self._pode_descartar():
            return
        if not caminho:
            caminho, _ = QFileDialog.getOpenFileName(self, "Abrir MIDI", self._pasta(), "MIDI (*.mid *.midi *.kar);;Todos (*.*)")
        if not caminho:
            return
        try:
            m = abrir_midi(caminho)
        except Exception as e:
            QMessageBox.warning(self, NOME, f"Não consegui abrir o arquivo:\n{e}")
            return
        self.parar()
        self.cfg.setValue("pasta", os.path.dirname(caminho))
        self.musica = m
        self.arquivo = caminho
        self.alterado = False
        self.cursor = 0
        self.pilha_desfazer.clear()
        self.arranjo.sel = None
        primeira = next((i for i, p in enumerate(m.pistas) if p.notas), 0)
        self.pista_atual = primeira
        self.recarregar_tudo()
        self.piano.rolar_para_notas()
        self.statusBar().showMessage(f"Aberto: {os.path.basename(caminho)}", 5000)

    def salvar(self):
        if not self.arquivo or not self.arquivo.lower().endswith((".mid", ".midi")):
            return self.salvar_como()
        try:
            salvar_midi(self.musica, self.arquivo)
        except Exception as e:
            QMessageBox.warning(self, NOME, f"Erro ao salvar:\n{e}")
            return False
        self.alterado = False
        self._titulo()
        self.statusBar().showMessage("Salvo", 3000)
        return True

    def salvar_como(self):
        sug = os.path.splitext(self.arquivo)[0] + ".mid" if self.arquivo else os.path.join(self._pasta(), "musica.mid")
        caminho, _ = QFileDialog.getSaveFileName(self, "Salvar MIDI", sug, "MIDI (*.mid)")
        if not caminho:
            return False
        if not caminho.lower().endswith((".mid", ".midi")):
            caminho += ".mid"
        self.arquivo = caminho
        self.cfg.setValue("pasta", os.path.dirname(caminho))
        return self.salvar()

    # ----- SoundFont -----
    def _sf2_inicial(self):
        candidatos = [self.cfg.value("sf2", "")]
        for pasta in (pasta_programa(), getattr(sys, "_MEIPASS", ""), os.path.join(pasta_programa(), "soundfonts")):
            if pasta:
                candidatos += sorted(glob.glob(os.path.join(pasta, "*.sf2")), key=lambda c: "generaluser" not in c.lower())
        for c in candidatos:
            if c and os.path.exists(c):
                self.carregar_sf2(c)
                return

    def escolher_sf2(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "Escolher SoundFont", self._pasta(), "SoundFont (*.sf2 *.sf3);;Todos (*.*)")
        if caminho:
            self.carregar_sf2(caminho)

    def carregar_sf2(self, caminho):
        try:
            self.motor.carregar_sf2(caminho)
        except Exception as e:
            QMessageBox.warning(self, NOME, f"Não consegui carregar o SF2:\n{e}")
            return
        self.cfg.setValue("sf2", caminho)
        self.motor.preparar(self.musica)
        self.lbl_sf.setText(f"SF2: {os.path.basename(caminho)}")
        self.statusBar().showMessage(f"SoundFont carregado: {os.path.basename(caminho)}", 4000)

    # ----- WAV -----
    def exportar_wav(self):
        self._exportar(self.musica, os.path.splitext(self.arquivo)[0] + ".wav" if self.arquivo else "musica.wav")

    def converter_midi_wav(self):
        caminho, _ = QFileDialog.getOpenFileName(self, "MIDI para converter em WAV", self._pasta(), "MIDI (*.mid *.midi *.kar)")
        if not caminho:
            return
        try:
            m = abrir_midi(caminho)
        except Exception as e:
            QMessageBox.warning(self, NOME, f"Não consegui abrir:\n{e}")
            return
        self._exportar(m, os.path.splitext(caminho)[0] + ".wav", respeitar_mudos=False)

    def _exportar(self, musica, sugestao, respeitar_mudos=True):
        if not self.motor.sf_caminho:
            QMessageBox.information(self, NOME, "Carregue um SoundFont (SF2) primeiro: Arquivo > Carregar SoundFont.")
            return
        if musica.fim() == 0:
            QMessageBox.information(self, NOME, "A música está vazia.")
            return
        destino, _ = QFileDialog.getSaveFileName(self, "Salvar WAV", sugestao, "Áudio WAV (*.wav)")
        if not destino:
            return
        if not destino.lower().endswith(".wav"):
            destino += ".wav"
        tocar = list(self.motor.ag.tocar_pista) if respeitar_mudos else None
        estado = {"prog": 0.0, "fim": False, "erro": None, "cancelar": False, "destino": destino}

        def trabalho():
            try:
                exportar_wav(musica, self.motor.sf_caminho, destino, tocar, self.motor.mestre,
                             progresso=lambda f: estado.__setitem__("prog", f),
                             cancelar=lambda: estado["cancelar"])
            except Exception as e:
                estado["erro"] = str(e)
            estado["fim"] = True

        self.dlg = QProgressDialog("Gerando WAV com o SoundFont...", "Cancelar", 0, 100, self)
        self.dlg.setWindowTitle(NOME)
        self.dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self.dlg.canceled.connect(lambda: estado.__setitem__("cancelar", True))
        self.dlg.show()
        self.export = estado
        threading.Thread(target=trabalho, daemon=True).start()

    def _acompanhar_export(self):
        e = self.export
        self.dlg.setValue(int(e["prog"] * 100))
        if e["fim"]:
            self.export = None
            self.dlg.close()
            if e["erro"]:
                QMessageBox.warning(self, NOME, f"Erro ao gerar WAV:\n{e['erro']}")
            elif e["cancelar"]:
                self.statusBar().showMessage("Exportação cancelada", 4000)
            else:
                QMessageBox.information(self, NOME, f"WAV salvo em:\n{e['destino']}")

    # ================= MIDI (teclado controlador) =================
    def atualizar_portas(self, auto=False):
        self.menu_entrada.clear()
        self.menu_saida.clear()
        if rtmidi is None:
            self.menu_entrada.addAction("(biblioteca MIDI indisponível)").setEnabled(False)
            return
        try:
            entradas = rtmidi.MidiIn().get_ports()
            saidas = rtmidi.MidiOut().get_ports()
        except Exception as e:
            self.statusBar().showMessage(f"Erro ao listar MIDI: {e}", 6000)
            return
        g1 = QActionGroup(self)
        a = self.menu_entrada.addAction("Nenhum")
        a.setCheckable(True)
        a.setChecked(self.midi_in is None)
        a.triggered.connect(lambda: self.conectar_entrada(None))
        g1.addAction(a)
        for nome in entradas:
            a = self.menu_entrada.addAction(nome)
            a.setCheckable(True)
            a.setChecked(nome == self.nome_entrada)
            a.triggered.connect(lambda _, n=nome: self.conectar_entrada(n))
            g1.addAction(a)
        g2 = QActionGroup(self)
        a = self.menu_saida.addAction("Sintetizador SF2 interno")
        a.setCheckable(True)
        a.setChecked(self.motor.ag.midi_out is None)
        a.triggered.connect(lambda: self.conectar_saida(None))
        g2.addAction(a)
        for nome in saidas:
            a = self.menu_saida.addAction(f"Externo: {nome}")
            a.setCheckable(True)
            a.triggered.connect(lambda _, n=nome: self.conectar_saida(n))
            g2.addAction(a)
        if auto and self.midi_in is None and entradas:
            preferido = self.cfg.value("midi_in", "")
            escolha = next((n for n in entradas if preferido and n == preferido), None)
            if not escolha:
                escolha = next((n for n in entradas if any(k in n.upper() for k in ("SMK", "M-VAVE", "MVAVE"))), None)
            if not escolha:
                escolha = entradas[0]
            self.conectar_entrada(escolha)
        if not auto:
            self.statusBar().showMessage(f"{len(entradas)} teclado(s)/controlador(es) encontrado(s)", 4000)

    def conectar_entrada(self, nome):
        if self.midi_in is not None:
            try:
                self.midi_in.close_port()
            except Exception:
                pass
            self.midi_in = None
        self.nome_entrada = ""
        self.lbl_midi.setText("Teclado: nenhum")
        if not nome:
            return
        try:
            mi = rtmidi.MidiIn()
            portas = mi.get_ports()
            mi.open_port(portas.index(nome))
            mi.ignore_types(sysex=True, timing=True, active_sense=True)
            mi.set_callback(self._midi_cb)
            self.midi_in = mi
            self.nome_entrada = nome
            self.cfg.setValue("midi_in", nome)
            self.lbl_midi.setText(f"Teclado: {nome}")
            self.statusBar().showMessage(f"Teclado conectado: {nome}", 4000)
        except Exception as e:
            QMessageBox.warning(self, NOME, f"Não consegui abrir {nome}:\n{e}\n\nFeche outros programas que estejam usando o teclado.")
        self.atualizar_portas_menu_marcar()

    def atualizar_portas_menu_marcar(self):
        for a in self.menu_entrada.actions():
            a.setChecked(a.text() == self.nome_entrada or (a.text() == "Nenhum" and not self.nome_entrada))

    def conectar_saida(self, nome):
        if self.midi_out is not None:
            try:
                self.midi_out.close_port()
            except Exception:
                pass
        self.midi_out = None
        self.motor.ag.midi_out = None
        if nome:
            try:
                mo = rtmidi.MidiOut()
                mo.open_port(mo.get_ports().index(nome))
                self.midi_out = mo
                self.motor.ag.midi_out = mo
                self.motor.mestre = 0.0
                self.statusBar().showMessage(f"Som saindo por {nome} (SF2 interno silenciado no mestre)", 6000)
            except Exception as e:
                QMessageBox.warning(self, NOME, f"Não consegui abrir {nome}:\n{e}")
        else:
            self.motor.mestre = 0.8
        self.motor.preparar(self.musica)
        if self.mixer:
            self.mixer.vol_mestre.setValue(int(self.motor.mestre * 100))

    def _midi_cb(self, evento, dado=None):
        """Chega do teclado (outra thread): toca na hora e grava se estiver gravando."""
        msg, _ = evento
        if not msg:
            return
        st = msg[0] & 0xF0
        idx = self.armada if self.armada is not None else self.pista_atual
        ch = self.musica.pistas[idx].canal
        gravando = self.gravando and not self.motor.em_contagem()
        tick = int(self.motor.tick_atual()) if gravando else 0
        if st == 0x90 and len(msg) > 2 and msg[2] > 0:
            self.motor.ao_vivo("on", -1, ch, msg[1], msg[2])
            if gravando:
                self.pendentes[msg[1]] = (tick, msg[2])
        elif st == 0x80 or (st == 0x90 and len(msg) > 2):
            self.motor.ao_vivo("off", -1, ch, msg[1], 0)
            if gravando and msg[1] in self.pendentes:
                ini, vel = self.pendentes.pop(msg[1])
                self.gravadas.append(("n", idx, Nota(ini, max(10, tick - ini), msg[1], vel)))
        elif st == 0xB0 and len(msg) > 2:
            self.motor.ao_vivo("cc", -1, ch, msg[1], msg[2])
            if gravando:
                self.gravadas.append(("e", idx, (tick, "cc", msg[1], msg[2])))
        elif st == 0xE0 and len(msg) > 2:
            v = ((msg[2] << 7) | msg[1]) - 8192
            self.motor.ao_vivo("pb", -1, ch, v, 0)
            if gravando:
                self.gravadas.append(("e", idx, (tick, "pb", v, 0)))
        elif st == 0xC0 and len(msg) > 1 and not self.motor.ag.bateria_canal[ch]:
            # troca de instrumento pelo teclado muda o instrumento da pista
            p = self.musica.pistas[idx]
            p.programa = msg[1]
            self.motor.config(p.canal, p.programa, p.banco, p.volume, p.pan)

    # ================= outros =================
    def abrir_mixer(self):
        if not self.mixer:
            self.mixer = Mixer(self)
        self.mixer.recarregar()
        self.mixer.show()
        self.mixer.raise_()

    def sobre(self):
        QMessageBox.about(self, NOME,
                          f"<h2>{NOME} {VERSAO}</h2>"
                          "<p>Sequenciador MIDI de 16 pistas com som SoundFont (SF2).</p>"
                          "<ul><li>Grava por pista com teclado controlador (M-VAVE SMK-37 Pro e outros)</li>"
                          "<li>Editor de notas, copiar/colar/inserir/apagar compassos e pistas</li>"
                          "<li>Andamento, tom, transposição em semitons</li>"
                          "<li>Mixer com volume, pan, mudo e solo</li>"
                          "<li>Salva MIDI e exporta / converte em WAV com o SF2</li></ul>")

    def closeEvent(self, ev):
        if not self._pode_descartar():
            ev.ignore()
            return
        self.motor.parar()
        self.motor.fechar()
        if self.midi_in is not None:
            try:
                self.midi_in.close_port()
            except Exception:
                pass
        ev.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(NOME)
    j = Janela()
    j.show()
    if len(sys.argv) > 1 and os.path.exists(sys.argv[1]):
        j.abrir(sys.argv[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
