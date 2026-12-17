"""Telas desenhadas: arranjo das 16 pistas, piano roll e mixer."""
from PyQt6.QtCore import Qt, QRectF, pyqtSignal, QPointF
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QBrush
from PyQt6.QtWidgets import (QWidget, QDialog, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QDial,
                             QPushButton, QProgressBar, QComboBox, QInputDialog, QScrollArea, QFrame)

from song import Nota, N_PISTAS
from gm import GM, KITS, nome_instrumento, nome_nota

ALT_LINHA = 30
ALT_REGUA = 24

CORES = ["#e53935", "#fb8c00", "#fdd835", "#7cb342", "#00acc1", "#1e88e5", "#5e35b1", "#d81b60",
         "#8d6e63", "#757575", "#43a047", "#00897b", "#3949ab", "#8e24aa", "#f4511e", "#6d4c41"]

FUNDO = QColor("#1e2329")
FUNDO2 = QColor("#252b33")
GRADE = QColor("#38414c")
GRADE_FORTE = QColor("#5a6675")
TEXTO = QColor("#d8dee6")


class ArranjoView(QWidget):
    """Visão geral: 16 pistas lado a lado no tempo. Selecione compassos arrastando."""
    posicao = pyqtSignal(int)          # clicou na régua -> tick
    pista_sel = pyqtSignal(int)
    selecao_mudou = pyqtSignal()
    abrir_pista = pyqtSignal(int)

    def __init__(self, janela):
        super().__init__()
        self.j = janela
        self.px_por_tick = 0.04
        self.cursor_tick = 0
        self.sel = None              # (comp_ini, comp_fim_exclusivo, pista_ini, pista_fim)
        self._arrasto = None
        self.setMouseTracking(False)
        self.setFixedHeight(ALT_REGUA + ALT_LINHA * N_PISTAS + 2)

    @property
    def m(self):
        return self.j.musica

    def atualizar_tamanho(self):
        tpc = self.m.ticks_por_compasso()
        largura = int((self.m.compassos() + 16) * tpc * self.px_por_tick)
        self.setFixedWidth(max(largura, 800))
        self.update()

    def x(self, tick):
        return tick * self.px_por_tick

    def tick_em(self, x):
        return max(0, int(x / self.px_por_tick))

    def paintEvent(self, ev):
        p = QPainter(self)
        m = self.m
        tpc = m.ticks_por_compasso()
        batida = int(m.ppq * 4 / m.compasso[1])
        r = ev.rect()
        p.fillRect(r, FUNDO)
        # linhas das pistas
        for i in range(N_PISTAS):
            y = ALT_REGUA + i * ALT_LINHA
            cor = FUNDO2 if i % 2 else FUNDO
            if i == self.j.pista_atual:
                cor = QColor("#2f3a48")
            p.fillRect(r.left(), y, r.width(), ALT_LINHA, cor)
        # grade
        t0 = int(self.tick_em(r.left()) // batida * batida)
        t = t0
        while self.x(t) <= r.right():
            forte = t % tpc == 0
            if forte or self.px_por_tick * batida > 6:
                p.setPen(QPen(GRADE_FORTE if forte else GRADE, 1))
                p.drawLine(int(self.x(t)), ALT_REGUA, int(self.x(t)), self.height())
            t += batida
        # seleção
        if self.sel:
            c0, c1, p0, p1 = self.sel
            x0, x1 = self.x(c0 * tpc), self.x(c1 * tpc)
            p.fillRect(QRectF(x0, ALT_REGUA + p0 * ALT_LINHA, x1 - x0, (p1 - p0 + 1) * ALT_LINHA),
                       QColor(255, 255, 255, 40))
            p.setPen(QPen(QColor("#90caf9"), 1))
            p.drawRect(QRectF(x0, ALT_REGUA + p0 * ALT_LINHA, x1 - x0, (p1 - p0 + 1) * ALT_LINHA))
        # notas
        for i, pista in enumerate(m.pistas):
            if not pista.notas:
                continue
            y = ALT_REGUA + i * ALT_LINHA
            lo = min(n.tecla for n in pista.notas)
            hi = max(n.tecla for n in pista.notas)
            faixa = max(12, hi - lo + 1)
            cor = QColor(CORES[i % 16])
            if pista.mudo:
                cor = QColor("#555")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cor)
            esq, dir_ = self.tick_em(r.left()) - 4000, self.tick_em(r.right())
            for n in pista.notas:
                if n.fim < esq or n.inicio > dir_:
                    continue
                yy = y + 3 + (ALT_LINHA - 8) * (1 - (n.tecla - lo + 0.5) / faixa)
                p.drawRect(QRectF(self.x(n.inicio), yy - 1.5, max(2.0, n.dur * self.px_por_tick), 3))
        # régua
        p.fillRect(r.left(), 0, r.width(), ALT_REGUA, QColor("#14181d"))
        if self.j.loop_ligado and self.sel:
            c0, c1 = self.sel[0], self.sel[1]
            p.fillRect(QRectF(self.x(c0 * tpc), 0, self.x((c1 - c0) * tpc), ALT_REGUA), QColor("#2e7d32"))
        p.setPen(TEXTO)
        p.setFont(QFont("Segoe UI", 8))
        c = max(0, self.tick_em(r.left()) // tpc)
        while self.x(c * tpc) <= r.right():
            xx = int(self.x(c * tpc))
            p.drawLine(xx, ALT_REGUA - 8, xx, ALT_REGUA)
            p.drawText(xx + 3, 15, str(c + 1))
            c += 1
        # cursor de reprodução
        xc = int(self.x(self.cursor_tick))
        p.setPen(QPen(QColor("#ff5252"), 2))
        p.drawLine(xc, 0, xc, self.height())
        p.end()

    def _comp_pista(self, pos):
        tpc = self.m.ticks_por_compasso()
        comp = int(self.tick_em(pos.x()) // tpc)
        pista = int((pos.y() - ALT_REGUA) // ALT_LINHA)
        return comp, max(0, min(N_PISTAS - 1, pista))

    def mousePressEvent(self, ev):
        pos = ev.position()
        if pos.y() < ALT_REGUA:
            self.posicao.emit(self.tick_em(pos.x()))
            return
        comp, pista = self._comp_pista(pos)
        self._arrasto = (comp, pista)
        self.sel = (comp, comp + 1, pista, pista)
        self.pista_sel.emit(pista)
        self.selecao_mudou.emit()
        self.update()

    def mouseMoveEvent(self, ev):
        if ev.buttons() & Qt.MouseButton.LeftButton and self._arrasto:
            pos = ev.position()
            if pos.y() < ALT_REGUA:
                self.posicao.emit(self.tick_em(pos.x()))
                return
            comp, pista = self._comp_pista(pos)
            c0, p0 = self._arrasto
            self.sel = (min(c0, comp), max(c0, comp) + 1, min(p0, pista), max(p0, pista))
            self.selecao_mudou.emit()
            self.update()

    def mouseReleaseEvent(self, ev):
        self._arrasto = None

    def mouseDoubleClickEvent(self, ev):
        if ev.position().y() >= ALT_REGUA:
            self.abrir_pista.emit(self._comp_pista(ev.position())[1])


class PianoRoll(QWidget):
    """Editor de notas da pista selecionada."""
    antes_editar = pyqtSignal()
    alterado = pyqtSignal()
    posicao = pyqtSignal(int)

    TECLADO = 56
    ALT_NOTA = 11

    def __init__(self, janela, area: QScrollArea):
        super().__init__()
        self.j = janela
        self.area = area
        self.px_por_tick = 0.15
        self.grade = 120             # 1/16
        self.cursor_tick = 0
        self.selecionadas = set()
        self._modo = None
        self._nota = None
        self._off = (0, 0)
        self._tecla_tocando = None
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setFixedHeight(128 * self.ALT_NOTA + ALT_REGUA)
        area.horizontalScrollBar().valueChanged.connect(lambda _: self.update())

    @property
    def pista(self):
        return self.j.musica.pistas[self.j.pista_atual]

    def atualizar_tamanho(self):
        m = self.j.musica
        largura = int((m.compassos() + 8) * m.ticks_por_compasso() * self.px_por_tick) + self.TECLADO
        self.setFixedWidth(max(largura, 900))
        self.update()

    def x(self, tick):
        return self.TECLADO + tick * self.px_por_tick

    def tick_em(self, x):
        return max(0, (x - self.TECLADO) / self.px_por_tick)

    def y(self, tecla):
        return ALT_REGUA + (127 - tecla) * self.ALT_NOTA

    def tecla_em(self, y):
        return max(0, min(127, 127 - int((y - ALT_REGUA) // self.ALT_NOTA)))

    def snap(self, tick):
        return int(round(tick / self.grade) * self.grade) if self.grade > 1 else int(tick)

    def snap_baixo(self, tick):
        return int(tick // self.grade * self.grade) if self.grade > 1 else int(tick)

    def nota_em(self, pos):
        t = self.tick_em(pos.x())
        k = self.tecla_em(pos.y())
        for n in reversed(self.pista.notas):
            if n.tecla == k and n.inicio <= t <= n.fim:
                return n
        return None

    def paintEvent(self, ev):
        p = QPainter(self)
        m = self.j.musica
        r = ev.rect()
        tpc = m.ticks_por_compasso()
        batida = int(m.ppq * 4 / m.compasso[1])
        bat = self.pista.bateria
        # fundo por tecla
        for k in range(128):
            yy = self.y(k)
            if yy + self.ALT_NOTA < r.top() or yy > r.bottom():
                continue
            preta = (k % 12) in (1, 3, 6, 8, 10)
            p.fillRect(r.left(), int(yy), r.width(), self.ALT_NOTA, QColor("#1a1f25") if preta else FUNDO2)
            if k % 12 == 0:
                p.setPen(QPen(GRADE_FORTE, 1))
                p.drawLine(r.left(), int(yy + self.ALT_NOTA), r.right(), int(yy + self.ALT_NOTA))
        # grade vertical
        passo = self.grade if self.grade * self.px_por_tick >= 6 else batida
        t = int(self.tick_em(max(r.left(), self.TECLADO)) // passo * passo)
        while self.x(t) <= r.right():
            if t % tpc == 0:
                p.setPen(QPen(QColor("#7d8a99"), 1))
            elif t % batida == 0:
                p.setPen(QPen(GRADE_FORTE, 1))
            else:
                p.setPen(QPen(GRADE, 1))
            p.drawLine(int(self.x(t)), ALT_REGUA, int(self.x(t)), self.height())
            t += passo
        # notas
        cor = QColor(CORES[self.j.pista_atual % 16])
        for n in self.pista.notas:
            x0, x1 = self.x(n.inicio), self.x(n.fim)
            if x1 < r.left() or x0 > r.right():
                continue
            c = QColor("#ffffff") if n in self.selecionadas else cor.lighter(100 + (127 - n.vel) // 3)
            p.setPen(QPen(QColor("#111"), 1))
            p.setBrush(c)
            p.drawRect(QRectF(x0, self.y(n.tecla) + 1, max(3.0, x1 - x0), self.ALT_NOTA - 2))
        # régua
        p.fillRect(r.left(), 0, r.width(), ALT_REGUA, QColor("#14181d"))
        p.setPen(TEXTO)
        p.setFont(QFont("Segoe UI", 8))
        c = int(self.tick_em(max(r.left(), self.TECLADO)) // tpc)
        while self.x(c * tpc) <= r.right():
            xx = int(self.x(c * tpc))
            p.drawLine(xx, ALT_REGUA - 8, xx, ALT_REGUA)
            p.drawText(xx + 3, 15, str(c + 1))
            c += 1
        # cursor
        p.setPen(QPen(QColor("#ff5252"), 2))
        xc = int(self.x(self.cursor_tick))
        p.drawLine(xc, 0, xc, self.height())
        # teclado fixo à esquerda (acompanha a rolagem)
        sx = self.area.horizontalScrollBar().value()
        p.fillRect(sx, 0, self.TECLADO, self.height(), QColor("#101215"))
        p.setFont(QFont("Segoe UI", 7))
        for k in range(128):
            yy = int(self.y(k))
            preta = (k % 12) in (1, 3, 6, 8, 10)
            p.fillRect(sx, yy, self.TECLADO - 2, self.ALT_NOTA - 1,
                       QColor("#222") if preta else QColor("#eeeeee"))
            if k == self._tecla_tocando:
                p.fillRect(sx, yy, self.TECLADO - 2, self.ALT_NOTA - 1, QColor("#ff9800"))
            if k % 12 == 0 or bat:
                p.setPen(QColor("#333") if not preta else QColor("#ccc"))
                p.drawText(sx + 3, yy + self.ALT_NOTA - 2, nome_nota(k))
        p.end()

    # ----- mouse -----
    def mousePressEvent(self, ev):
        pos = ev.position()
        sx = self.area.horizontalScrollBar().value()
        if pos.y() < ALT_REGUA:
            self.posicao.emit(int(self.tick_em(pos.x())))
            return
        if pos.x() < sx + self.TECLADO:
            k = self.tecla_em(pos.y())
            self._tecla_tocando = k
            self.j.tocar_nota(k, True)
            self.update()
            return
        n = self.nota_em(pos)
        if ev.button() == Qt.MouseButton.RightButton:
            if n:
                self.antes_editar.emit()
                self.pista.notas.remove(n)
                self.selecionadas.discard(n)
                self.alterado.emit()
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        if n:
            if ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
                if n in self.selecionadas:
                    self.selecionadas.discard(n)
                else:
                    self.selecionadas.add(n)
                self.update()
                return
            if n not in self.selecionadas:
                self.selecionadas = {n}
            self.antes_editar.emit()
            self._nota = n
            if self.x(n.fim) - pos.x() < 7 and n.dur * self.px_por_tick > 10:
                self._modo = "dur"
            else:
                self._modo = "mover"
                self._off = (self.tick_em(pos.x()) - n.inicio, n.tecla)
                self._orig = {id(s): (s.inicio, s.tecla) for s in self.selecionadas}
                self._ini_mouse = (self.tick_em(pos.x()), self.tecla_em(pos.y()))
            self.j.tocar_nota(n.tecla, True, n.vel)
            self._tecla_tocando = n.tecla
        else:
            self.antes_editar.emit()
            k = self.tecla_em(pos.y())
            ini = self.snap_baixo(self.tick_em(pos.x()))
            n = Nota(ini, max(self.grade, 30), k, self.j.vel_padrao)
            self.pista.notas.append(n)
            self.selecionadas = {n}
            self._nota = n
            self._modo = "dur"
            self.j.tocar_nota(k, True, n.vel)
            self._tecla_tocando = k
        self.update()

    def mouseMoveEvent(self, ev):
        if not self._nota or not (ev.buttons() & Qt.MouseButton.LeftButton):
            return
        pos = ev.position()
        n = self._nota
        if self._modo == "dur":
            fim = self.snap(self.tick_em(pos.x()))
            n.dur = max(self.grade if self.grade > 1 else 10, fim - n.inicio)
        elif self._modo == "mover":
            dt = self.tick_em(pos.x()) - self._ini_mouse[0]
            dk = self.tecla_em(pos.y()) - self._ini_mouse[1]
            ini_ref, _ = self._orig[id(n)]
            novo_ini = self.snap(ini_ref + dt)
            dt_snap = novo_ini - ini_ref
            for s in self.selecionadas:
                i0, k0 = self._orig.get(id(s), (s.inicio, s.tecla))
                s.inicio = max(0, i0 + dt_snap)
                s.tecla = max(0, min(127, k0 + dk))
            if n.tecla != self._tecla_tocando:
                self.j.tocar_nota(self._tecla_tocando, False)
                self.j.tocar_nota(n.tecla, True, n.vel)
                self._tecla_tocando = n.tecla
        self.update()

    def mouseReleaseEvent(self, ev):
        if self._tecla_tocando is not None:
            self.j.tocar_nota(self._tecla_tocando, False)
            self._tecla_tocando = None
        if self._nota:
            self.pista.ordenar()
            self.alterado.emit()
        self._nota = None
        self._modo = None
        self.update()

    def mouseDoubleClickEvent(self, ev):
        n = self.nota_em(ev.position())
        if not n:
            return
        v, ok = QInputDialog.getInt(self, "Velocidade (força)", f"Nota {nome_nota(n.tecla)}:", n.vel, 1, 127)
        if ok:
            self.antes_editar.emit()
            for s in (self.selecionadas or {n}):
                s.vel = v
            n.vel = v
            self.alterado.emit()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and self.selecionadas:
            self.antes_editar.emit()
            self.pista.notas = [n for n in self.pista.notas if n not in self.selecionadas]
            self.selecionadas.clear()
            self.alterado.emit()
        elif ev.key() == Qt.Key.Key_A and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.selecionadas = set(self.pista.notas)
            self.update()
        else:
            super().keyPressEvent(ev)

    def rolar_para_notas(self):
        notas = self.pista.notas
        k = int(sum(n.tecla for n in notas) / len(notas)) if notas else 60
        self.area.verticalScrollBar().setValue(int(self.y(k) - self.area.viewport().height() / 2))


class Medidor(QWidget):
    def __init__(self, vertical=True):
        super().__init__()
        self.valor = 0.0
        self.setFixedWidth(8)

    def set(self, v):
        if abs(v - self.valor) > 0.01:
            self.valor = v
            self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#111"))
        h = int(self.height() * min(1.0, self.valor))
        cor = QColor("#43a047") if self.valor < 0.75 else (QColor("#fdd835") if self.valor < 0.95 else QColor("#e53935"))
        p.fillRect(0, self.height() - h, self.width(), h, cor)
        p.end()


class Mixer(QDialog):
    """Mesa de som: volume, pan, mudo, solo e instrumento de cada pista."""

    def __init__(self, janela):
        super().__init__(janela)
        self.j = janela
        self.setWindowTitle("Mixer — Luck StudioMIDI")
        self.setStyleSheet(janela.styleSheet())
        lay = QHBoxLayout(self)
        lay.setSpacing(4)
        self.tiras = []
        for i in range(N_PISTAS):
            f = QFrame()
            f.setFrameShape(QFrame.Shape.StyledPanel)
            v = QVBoxLayout(f)
            v.setContentsMargins(3, 3, 3, 3)
            titulo = QLabel(str(i + 1))
            titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            titulo.setStyleSheet(f"background:{CORES[i]}; color:black; font-weight:bold; border-radius:3px;")
            nome = QLabel("")
            nome.setAlignment(Qt.AlignmentFlag.AlignCenter)
            nome.setFixedWidth(64)
            nome.setWordWrap(True)
            nome.setStyleSheet("font-size:9px;")
            pan = QDial()
            pan.setRange(0, 127)
            pan.setFixedSize(40, 40)
            pan.setNotchesVisible(True)
            pan.setToolTip("Pan (esquerda / direita)")
            h = QHBoxLayout()
            vol = QSlider(Qt.Orientation.Vertical)
            vol.setRange(0, 127)
            vol.setMinimumHeight(160)
            med = Medidor()
            h.addWidget(vol)
            h.addWidget(med)
            valor = QLabel("100")
            valor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            bm = QPushButton("M")
            bm.setCheckable(True)
            bm.setToolTip("Mudo")
            bs = QPushButton("S")
            bs.setCheckable(True)
            bs.setToolTip("Solo")
            hb = QHBoxLayout()
            hb.addWidget(bm)
            hb.addWidget(bs)
            for w in (titulo, nome):
                v.addWidget(w)
            v.addWidget(pan, alignment=Qt.AlignmentFlag.AlignCenter)
            v.addLayout(h)
            v.addWidget(valor)
            v.addLayout(hb)
            lay.addWidget(f)
            vol.valueChanged.connect(lambda val, i=i: self._vol(i, val))
            pan.valueChanged.connect(lambda val, i=i: self._pan(i, val))
            bm.toggled.connect(lambda on, i=i: self._mudo(i, on))
            bs.toggled.connect(lambda on, i=i: self._solo(i, on))
            self.tiras.append((nome, pan, vol, med, valor, bm, bs))
        # mestre
        f = QFrame()
        f.setFrameShape(QFrame.Shape.StyledPanel)
        v = QVBoxLayout(f)
        t = QLabel("MESTRE")
        t.setStyleSheet("background:#ff8f00; color:black; font-weight:bold; border-radius:3px;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(t)
        h = QHBoxLayout()
        self.vol_mestre = QSlider(Qt.Orientation.Vertical)
        self.vol_mestre.setRange(0, 150)
        self.vol_mestre.setValue(int(self.j.motor.mestre * 100))
        self.vol_mestre.valueChanged.connect(lambda val: setattr(self.j.motor, "mestre", val / 100.0))
        self.med_mestre = Medidor()
        h.addWidget(self.vol_mestre)
        h.addWidget(self.med_mestre)
        v.addLayout(h)
        lay.addWidget(f)
        self.recarregar()

    def recarregar(self):
        for i, (nome, pan, vol, med, valor, bm, bs) in enumerate(self.tiras):
            p = self.j.musica.pistas[i]
            for w in (pan, vol, bm, bs):
                w.blockSignals(True)
            nome.setText(f"{p.nome}\n{nome_instrumento(p.programa, p.bateria)[4:] if not p.bateria else nome_instrumento(p.programa, True)}")
            pan.setValue(p.pan)
            vol.setValue(p.volume)
            valor.setText(str(p.volume))
            bm.setChecked(p.mudo)
            bs.setChecked(p.solo)
            for w in (pan, vol, bm, bs):
                w.blockSignals(False)

    def _vol(self, i, v):
        p = self.j.musica.pistas[i]
        p.volume = v
        self.tiras[i][4].setText(str(v))
        self.j.aplicar_canal(i)

    def _pan(self, i, v):
        self.j.musica.pistas[i].pan = v
        self.j.aplicar_canal(i)

    def _mudo(self, i, on):
        self.j.musica.pistas[i].mudo = on
        self.j.atualizar_mudos()

    def _solo(self, i, on):
        self.j.musica.pistas[i].solo = on
        self.j.atualizar_mudos()

    def medir(self, niveis, mestre):
        for i, t in enumerate(self.tiras):
            t[3].set(niveis[i])
        self.med_mestre.set(mestre)
