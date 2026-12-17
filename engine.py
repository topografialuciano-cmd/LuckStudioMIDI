"""Motor de som: sintetizador SF2 (TinySoundFont), reprodução com tempo exato, metrônomo e gravação em WAV."""
import bisect
import threading
import wave
from collections import deque

import numpy as np
import tinysoundfont

from song import Musica

SR = 44100
BLOCO = 256


class Agendador:
    """Toca uma lista de eventos (em amostras) num sintetizador. Usado ao vivo e na exportação WAV."""

    def __init__(self, synth, sfid):
        self.synth = synth
        self.sfid = sfid
        self.agenda = []            # lista ordenada: (amostra, ordem, tipo, pista, canal, a, b)
        self.tempos = []            # só as amostras (para bisect)
        self.idx = 0
        self.pos = 0                # posição atual em amostras (pode ser negativa na contagem)
        self.tocar_pista = [True] * 16
        self.niveis = [0.0] * 16
        self.sustain = [False] * 16
        self.presas = [set() for _ in range(16)]   # notas seguradas pelo pedal
        self.bateria_canal = [c == 9 for c in range(16)]
        self.midi_out = None

    # ----- configuração dos canais -----
    def aplicar_pistas(self, musica: Musica):
        if self.sfid is None:
            return
        for p in reversed(musica.pistas):      # se duas pistas usam o mesmo canal, vale a de cima
            self.config_canal(p.canal, p.programa, p.banco, p.volume, p.pan)

    def config_canal(self, ch, programa, banco, volume, pan):
        if self.sfid is None:
            return
        bat = ch == 9
        self.bateria_canal[ch] = bat
        try:
            self.synth.program_select(ch, self.sfid, 0 if bat else banco, programa, is_drums=bat)
        except Exception:
            try:
                self.synth.program_select(ch, self.sfid, 0, 0 if not bat else 0, is_drums=bat)
            except Exception:
                pass
        try:
            self.synth.control_change(ch, 7, volume)
            self.synth.control_change(ch, 10, pan)
        except Exception:
            pass
        if self.midi_out:
            try:
                self.midi_out.send_message([0xB0 | ch, 0, 0 if bat else banco])
                self.midi_out.send_message([0xC0 | ch, programa])
                self.midi_out.send_message([0xB0 | ch, 7, volume])
                self.midi_out.send_message([0xB0 | ch, 10, pan])
            except Exception:
                pass

    # ----- montar a lista de eventos -----
    def montar(self, musica: Musica, tick_inicio=0, metronomo=False, contagem=0, ate_tick=None):
        ag = []
        s = lambda t: int(round(musica.tick_para_seg(t) * SR))
        for i, p in enumerate(musica.pistas):
            ch = p.canal
            for n in p.notas:
                if n.fim <= tick_inicio and n.inicio < tick_inicio:
                    continue
                if n.inicio < tick_inicio:
                    continue
                ag.append((s(n.inicio), 2, "on", i, ch, n.tecla, n.vel))
                ag.append((s(n.fim), 1, "off", i, ch, n.tecla, 0))
            for e in p.eventos:
                if e[0] < tick_inicio:
                    continue
                ag.append((s(e[0]), 0, e[1], i, ch, e[2], e[3]))
        ini = s(tick_inicio)
        if metronomo:
            tpc = musica.ticks_por_compasso()
            batida = int(musica.ppq * 4 / musica.compasso[1])
            num = musica.compasso[0]
            fim_tick = ate_tick if ate_tick else max(musica.fim(), tick_inicio) + tpc * 400
            # contagem antes do início
            n_cont = contagem * num
            for k in range(n_cont):
                amostra = ini - int((n_cont - k) * 60.0 / musica.bpm * 4 / musica.compasso[1] * SR)
                ag.append((amostra, 3, "click", -1, 9, 76 if k % num == 0 else 77, 120 if k % num == 0 else 90))
            b0 = -(-tick_inicio // batida) * batida
            t = b0
            while t < fim_tick:
                forte = (t % tpc) == 0
                ag.append((s(t), 3, "click", -1, 9, 76 if forte else 77, 120 if forte else 90))
                t += batida
        ag.sort(key=lambda x: (x[0], x[1]))
        self.agenda = ag
        self.tempos = [x[0] for x in ag]
        self.pos = ini - (int(contagem * musica.compasso[0] * 60.0 / musica.bpm * 4 / musica.compasso[1] * SR) if contagem else 0)
        self.idx = bisect.bisect_left(self.tempos, self.pos)

    def pular_para(self, amostra):
        self.todas_off()
        self.pos = amostra
        self.idx = bisect.bisect_left(self.tempos, amostra)

    # ----- envio de eventos -----
    def disparar(self, tipo, pista, ch, a, b):
        sy = self.synth
        try:
            if tipo == "on":
                if pista >= 0 and not self.tocar_pista[pista]:
                    return
                sy.noteon(ch, a, b)
                self.presas[ch].discard(a)
                if 0 <= pista < 16:
                    self.niveis[pista] = max(self.niveis[pista], b / 127.0)
                self._out([0x90 | ch, a, b])
            elif tipo == "off":
                if self.sustain[ch] and not self.bateria_canal[ch]:
                    self.presas[ch].add(a)
                else:
                    sy.noteoff(ch, a)
                    self._out([0x80 | ch, a, 0])
            elif tipo == "click":
                sy.noteon(9, a, b)
                sy.noteoff(9, a)
            elif tipo == "cc":
                if a == 64:
                    ligado = b >= 64
                    self.sustain[ch] = ligado
                    if not ligado:
                        for k in self.presas[ch]:
                            sy.noteoff(ch, k)
                        self.presas[ch].clear()
                else:
                    sy.control_change(ch, a, b)
                self._out([0xB0 | ch, a, b])
            elif tipo == "pb":
                v = max(0, min(16383, a + 8192))
                sy.pitchbend(ch, v)
                self._out([0xE0 | ch, v & 0x7F, v >> 7])
            elif tipo == "pc":
                sy.program_change(ch, a, is_drums=(ch == 9))
                self._out([0xC0 | ch, a])
        except Exception:
            pass

    def _out(self, msg):
        if self.midi_out is not None:
            try:
                self.midi_out.send_message(msg)
            except Exception:
                pass

    def todas_off(self):
        for ch in range(16):
            self.sustain[ch] = False
            self.presas[ch].clear()
            try:
                self.synth.notes_off(ch)
            except Exception:
                pass
            self._out([0xB0 | ch, 123, 0])
            self._out([0xB0 | ch, 64, 0])

    # ----- renderização -----
    def render(self, frames, buf_mv, tocando=True):
        """Gera `frames` amostras disparando os eventos no ponto exato."""
        feito = 0
        while feito < frames:
            restante = frames - feito
            if tocando and self.idx < len(self.agenda):
                prox = self.agenda[self.idx][0]
                seg = max(0, min(restante, prox - self.pos))
            else:
                seg = restante
            if seg > 0:
                if self.sfid is not None:
                    self.synth.generate_simple(seg, buffer=buf_mv[feito * 8:(feito + seg) * 8])
                else:
                    buf_mv[feito * 8:(feito + seg) * 8] = bytes(seg * 8)
                feito += seg
                self.pos += seg
            while tocando and self.idx < len(self.agenda) and self.agenda[self.idx][0] <= self.pos:
                _, _, tipo, pista, ch, a, b = self.agenda[self.idx]
                self.idx += 1
                self.disparar(tipo, pista, ch, a, b)


class Motor:
    """Som ao vivo: abre a placa de som e toca o SF2."""

    def __init__(self):
        self.synth = tinysoundfont.Synth(samplerate=SR, gain=0)
        self.sfid = None
        self.sf_caminho = ""
        self.ag = Agendador(self.synth, None)
        self.trava = threading.RLock()
        self.fila = deque()
        self.tocando = False
        self.fim_amostra = 0
        self.gravando = False
        self.loop = None            # (amostra_ini, amostra_fim)
        self.mestre = 0.8
        self.nivel_mestre = 0.0
        self.terminou = False
        self.erro_audio = ""
        self.stream = None
        self._buf = bytearray(4096 * 8)
        self._mv = memoryview(self._buf)
        self.musica = None

    # ----- placa de som -----
    def iniciar_audio(self):
        try:
            import sounddevice as sd
            self.stream = sd.OutputStream(samplerate=SR, channels=2, dtype="float32",
                                          blocksize=BLOCO, latency="low", callback=self._callback)
            self.stream.start()
            self.erro_audio = ""
        except Exception as e:
            self.stream = None
            self.erro_audio = f"Não abriu a placa de som: {e}"
        return self.erro_audio

    def fechar(self):
        try:
            if self.stream:
                self.stream.stop()
                self.stream.close()
        except Exception:
            pass

    def carregar_sf2(self, caminho):
        with self.trava:
            if self.sfid is not None:
                try:
                    self.synth.sfunload(self.sfid)
                except Exception:
                    pass
            self.sfid = self.synth.sfload(caminho)
            self.ag.sfid = self.sfid
            self.sf_caminho = caminho
            if self.musica is not None:
                self.ag.aplicar_pistas(self.musica)

    def nomes_presets(self):
        """Lista (banco, programa, nome) do SF2 carregado."""
        res = []
        if self.sfid is None:
            return res
        for banco in list(range(0, 128)):
            for prog in range(128):
                try:
                    n = self.synth.sfpreset_name(self.sfid, banco, prog)
                except Exception:
                    n = None
                if n:
                    res.append((banco, prog, n))
        return res

    def _callback(self, outdata, frames, tinfo, status):
        try:
            with self.trava:
                while self.fila:
                    ev = self.fila.popleft()
                    if ev[0] == "cfg":
                        self.ag.config_canal(*ev[1:])
                    elif ev[0] == "panico":
                        self.ag.todas_off()
                    else:
                        self.ag.disparar(*ev)
                if self.tocando and self.loop and self.ag.pos >= self.loop[1]:
                    self.ag.pular_para(self.loop[0])
                self.ag.render(frames, self._mv, self.tocando)
                if self.tocando and not self.gravando and not self.loop and self.ag.pos > self.fim_amostra:
                    self.tocando = False
                    self.terminou = True
                    self.ag.todas_off()
            a = np.frombuffer(self._buf, dtype=np.float32, count=frames * 2).reshape(frames, 2) * self.mestre
            np.clip(a, -1.0, 1.0, out=a)
            outdata[:] = a
            pico = float(np.abs(a).max()) if frames else 0.0
            self.nivel_mestre = max(pico, self.nivel_mestre * 0.9)
        except Exception:
            outdata.fill(0)

    # ----- comandos -----
    def preparar(self, musica):
        self.musica = musica
        with self.trava:
            self.ag.aplicar_pistas(musica)

    def tocar(self, musica, tick_inicio, metronomo=False, contagem=0, gravando=False, loop_ticks=None):
        with self.trava:
            self.musica = musica
            self.ag.todas_off()
            self.ag.aplicar_pistas(musica)
            self.ag.montar(musica, tick_inicio, metronomo, contagem)
            self.fim_amostra = int(musica.duracao_seg() * SR) + SR
            self.loop = None
            if loop_ticks and loop_ticks[1] > loop_ticks[0]:
                self.loop = (int(musica.tick_para_seg(loop_ticks[0]) * SR), int(musica.tick_para_seg(loop_ticks[1]) * SR))
            self.gravando = gravando
            self.terminou = False
            self.tocando = True

    def parar(self):
        with self.trava:
            self.tocando = False
            self.gravando = False
            self.ag.todas_off()

    def tick_atual(self):
        if self.musica is None:
            return 0
        return self.musica.seg_para_tick(max(0, self.ag.pos) / SR)

    def em_contagem(self):
        return self.tocando and self.ag.pos < 0

    def ao_vivo(self, tipo, pista, ch, a, b):
        """Evento imediato (teclado controlador, clique no piano)."""
        self.fila.append((tipo, pista, ch, a, b))

    def config(self, ch, programa, banco, volume, pan):
        self.fila.append(("cfg", ch, programa, banco, volume, pan))

    def panico(self):
        self.fila.append(("panico",))


def exportar_wav(musica: Musica, sf2, caminho, tocar_pista=None, mestre=0.8, progresso=None, cancelar=None):
    """Renderiza a música inteira com o SF2 num arquivo WAV 44,1 kHz 16 bits estéreo."""
    synth = tinysoundfont.Synth(samplerate=SR, gain=0)
    sfid = synth.sfload(sf2)
    ag = Agendador(synth, sfid)
    if tocar_pista:
        ag.tocar_pista = list(tocar_pista)
    ag.aplicar_pistas(musica)
    ag.montar(musica, 0)
    total = int(musica.duracao_seg() * SR) + 2 * SR      # 2 s de cauda
    bloco = 4096
    buf = bytearray(bloco * 8)
    mv = memoryview(buf)
    with wave.open(caminho, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        feito = 0
        while feito < total:
            n = min(bloco, total - feito)
            ag.render(n, mv, True)
            a = np.frombuffer(buf, dtype=np.float32, count=n * 2) * mestre
            w.writeframes((np.clip(a, -1, 1) * 32767).astype("<i2").tobytes())
            feito += n
            if progresso and feito % (bloco * 20) < bloco:
                progresso(feito / total)
            if cancelar and cancelar():
                break
    if progresso:
        progresso(1.0)
