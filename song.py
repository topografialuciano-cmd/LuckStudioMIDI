"""Modelo da música: 16 pistas, notas, controles, andamento, arquivos MIDI, tom e edição."""
import copy
import mido

PPQ = 480            # resolução: ticks por semínima
N_PISTAS = 16


class Nota:
    __slots__ = ("inicio", "dur", "tecla", "vel")

    def __init__(self, inicio, dur, tecla, vel=100):
        self.inicio = int(inicio)
        self.dur = max(1, int(dur))
        self.tecla = int(tecla)
        self.vel = int(vel)

    @property
    def fim(self):
        return self.inicio + self.dur

    def copia(self):
        return Nota(self.inicio, self.dur, self.tecla, self.vel)


class Pista:
    def __init__(self, canal):
        self.nome = ""
        self.canal = canal          # 0..15 (9 = bateria)
        self.programa = 0
        self.banco = 0
        self.volume = 100
        self.pan = 64
        self.mudo = False
        self.solo = False
        self.notas = []             # lista de Nota
        self.eventos = []           # (tick, tipo, a, b): tipo 'cc', 'pb' (pitch bend), 'pc' (troca de programa)

    @property
    def bateria(self):
        return self.canal == 9

    def vazia(self):
        return not self.notas and not self.eventos

    def ordenar(self):
        self.notas.sort(key=lambda n: (n.inicio, n.tecla))
        self.eventos.sort(key=lambda e: e[0])

    def fim(self):
        f = max((n.fim for n in self.notas), default=0)
        return max(f, max((e[0] for e in self.eventos), default=0))


class Musica:
    def __init__(self):
        self.ppq = PPQ
        self.andamentos = [(0, 120.0)]   # mapa de andamento: (tick, BPM)
        self.compasso = (4, 4)           # fórmula de compasso
        self.pistas = [Pista(i) for i in range(N_PISTAS)]
        self.nome_arquivo = ""
        for i, p in enumerate(self.pistas):
            p.nome = "Bateria" if i == 9 else f"Pista {i + 1}"

    # ---------- tempo ----------
    @property
    def bpm(self):
        return self.andamentos[0][1]

    def set_bpm(self, bpm):
        """Muda o andamento principal; outras mudanças de andamento acompanham na mesma proporção."""
        fator = bpm / self.andamentos[0][1]
        self.andamentos = [(t, round(b * fator, 3)) for t, b in self.andamentos]

    def ticks_por_compasso(self):
        num, den = self.compasso
        return int(self.ppq * 4 * num / den)

    def tick_para_seg(self, tick):
        seg = 0.0
        t0, bpm = 0, self.andamentos[0][1]
        for t, b in self.andamentos[1:]:
            if t >= tick:
                break
            seg += (t - t0) * 60.0 / (bpm * self.ppq)
            t0, bpm = t, b
        return seg + (tick - t0) * 60.0 / (bpm * self.ppq)

    def seg_para_tick(self, seg):
        acum = 0.0
        t0, bpm = 0, self.andamentos[0][1]
        for t, b in self.andamentos[1:]:
            dur = (t - t0) * 60.0 / (bpm * self.ppq)
            if acum + dur > seg:
                break
            acum += dur
            t0, bpm = t, b
        return t0 + (seg - acum) * bpm * self.ppq / 60.0

    def fim(self):
        return max((p.fim() for p in self.pistas), default=0)

    def duracao_seg(self):
        return self.tick_para_seg(self.fim())

    def compassos(self):
        tpc = self.ticks_por_compasso()
        return max(1, -(-self.fim() // tpc))

    # ---------- tom ----------
    def detectar_tom(self):
        """Detecta a tonalidade (Krumhansl-Schmuckler). Devolve (nota 0-11, maior: bool) ou None."""
        hist = [0.0] * 12
        for p in self.pistas:
            if p.bateria or p.mudo:
                continue
            for n in p.notas:
                hist[n.tecla % 12] += n.dur
        if sum(hist) == 0:
            return None
        maior = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
        menor = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

        def corr(a, b):
            ma, mb = sum(a) / 12, sum(b) / 12
            num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
            da = sum((x - ma) ** 2 for x in a) ** 0.5
            db = sum((y - mb) ** 2 for y in b) ** 0.5
            return num / (da * db) if da and db else 0

        melhor = None
        for raiz in range(12):
            rot = hist[raiz:] + hist[:raiz]
            for perfil, eh_maior in ((maior, True), (menor, False)):
                c = corr(rot, perfil)
                if melhor is None or c > melhor[0]:
                    melhor = (c, raiz, eh_maior)
        return melhor[1], melhor[2]

    def transpor(self, semitons, pistas=None):
        """Sobe/desce semitons. Bateria nunca é transposta."""
        alvo = pistas if pistas is not None else range(N_PISTAS)
        for i in alvo:
            p = self.pistas[i]
            if p.bateria:
                continue
            for n in p.notas:
                n.tecla = min(127, max(0, n.tecla + semitons))

    # ---------- edição de trechos (compassos) ----------
    def copiar(self, t0, t1, pistas):
        """Copia notas/eventos de [t0,t1) das pistas indicadas. Tempos relativos a t0."""
        clip = []
        for i in pistas:
            p = self.pistas[i]
            notas = [Nota(n.inicio - t0, min(n.dur, t1 - n.inicio), n.tecla, n.vel)
                     for n in p.notas if t0 <= n.inicio < t1]
            evs = [(e[0] - t0,) + tuple(e[1:]) for e in p.eventos if t0 <= e[0] < t1]
            clip.append((notas, evs))
        return {"dur": t1 - t0, "pistas": clip}

    def apagar(self, t0, t1, pistas):
        for i in pistas:
            p = self.pistas[i]
            p.notas = [n for n in p.notas if not (t0 <= n.inicio < t1)]
            p.eventos = [e for e in p.eventos if not (t0 <= e[0] < t1)]

    def colar(self, clip, destino_tick, primeira_pista, substituir=True):
        for k, (notas, evs) in enumerate(clip["pistas"]):
            i = primeira_pista + k
            if i >= N_PISTAS:
                break
            if substituir:
                self.apagar(destino_tick, destino_tick + clip["dur"], [i])
            p = self.pistas[i]
            p.notas += [Nota(n.inicio + destino_tick, n.dur, n.tecla, n.vel) for n in notas]
            p.eventos += [(e[0] + destino_tick,) + tuple(e[1:]) for e in evs]
            p.ordenar()

    def inserir_compassos(self, tick, qtd_ticks):
        """Abre espaço vazio em todas as pistas a partir de tick."""
        for p in self.pistas:
            for n in p.notas:
                if n.inicio >= tick:
                    n.inicio += qtd_ticks
            p.eventos = [((e[0] + qtd_ticks) if e[0] >= tick else e[0],) + tuple(e[1:]) for e in p.eventos]
        self.andamentos = [((t + qtd_ticks) if t > tick else t, b) for t, b in self.andamentos]

    def excluir_compassos(self, t0, t1):
        """Remove o trecho [t0,t1) de todas as pistas e puxa o resto para trás."""
        d = t1 - t0
        self.apagar(t0, t1, range(N_PISTAS))
        for p in self.pistas:
            for n in p.notas:
                if n.inicio >= t1:
                    n.inicio -= d
            p.eventos = [((e[0] - d) if e[0] >= t1 else e[0],) + tuple(e[1:]) for e in p.eventos]
        novos = []
        for t, b in self.andamentos:
            if t == 0 or t >= t1:
                novos.append((t - d if t >= t1 else t, b))
        self.andamentos = novos or [(0, 120.0)]

    def quantizar(self, pista, grade):
        for n in self.pistas[pista].notas:
            n.inicio = int(round(n.inicio / grade) * grade)
        self.pistas[pista].ordenar()

    # ---------- pistas ----------
    def canal_livre(self):
        usados = {p.canal for p in self.pistas if not p.vazia()}
        for c in list(range(9)) + list(range(10, 16)):
            if c not in usados:
                return c
        return 0

    def inserir_pista(self, idx):
        """Insere pista vazia em idx. A última pista é descartada (precisa estar vazia)."""
        nova = Pista(self.canal_livre())
        nova.nome = "Nova pista"
        self.pistas.insert(idx, nova)
        self.pistas.pop()

    def excluir_pista(self, idx):
        self.pistas.pop(idx)
        nova = Pista(self.canal_livre())
        nova.nome = "Pista vazia"
        self.pistas.append(nova)

    def clone(self):
        return copy.deepcopy(self)


# ---------------- Arquivos MIDI ----------------

def abrir_midi(caminho):
    mf = mido.MidiFile(caminho, clip=True)
    m = Musica()
    m.nome_arquivo = caminho
    escala = PPQ / mf.ticks_per_beat
    andamentos = []
    nomes_por_canal = {}
    programa_def = {}
    usados = set()
    abertas = {}  # (canal, tecla) -> [(inicio, vel), ...]

    for trilha in mf.tracks:
        t = 0
        nome_trilha = ""
        canais_trilha = set()
        for msg in trilha:
            t += msg.time
            tick = int(round(t * escala))
            if msg.type == "set_tempo":
                andamentos.append((tick, round(mido.tempo2bpm(msg.tempo), 3)))
            elif msg.type == "time_signature" and tick == 0:
                m.compasso = (msg.numerator, msg.denominator)
            elif msg.type == "track_name":
                nome_trilha = msg.name.strip()
            elif msg.type == "note_on" and msg.velocity > 0:
                abertas.setdefault((msg.channel, msg.note), []).append((tick, msg.velocity))
                canais_trilha.add(msg.channel)
                usados.add(msg.channel)
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                pilha = abertas.get((msg.channel, msg.note))
                if pilha:
                    ini, vel = pilha.pop(0)
                    m.pistas[msg.channel].notas.append(Nota(ini, max(1, tick - ini), msg.note, vel))
            elif msg.type == "program_change":
                p = m.pistas[msg.channel]
                if msg.channel not in programa_def:
                    programa_def[msg.channel] = msg.program
                    p.programa = msg.program
                else:
                    p.eventos.append((tick, "pc", msg.program, 0))
            elif msg.type == "control_change":
                p = m.pistas[msg.channel]
                if msg.control == 0 and msg.channel not in programa_def:
                    p.banco = msg.value
                elif msg.control == 7 and tick == 0:
                    p.volume = msg.value
                elif msg.control == 10 and tick == 0:
                    p.pan = msg.value
                else:
                    p.eventos.append((tick, "cc", msg.control, msg.value))
                canais_trilha.add(msg.channel)
            elif msg.type == "pitchwheel":
                m.pistas[msg.channel].eventos.append((tick, "pb", msg.pitch, 0))
        if nome_trilha:
            for c in canais_trilha:
                nomes_por_canal.setdefault(c, nome_trilha)

    if andamentos:
        andamentos.sort()
        if andamentos[0][0] != 0:
            andamentos.insert(0, (0, andamentos[0][1]))
        limpo = []
        for t, b in andamentos:
            if limpo and limpo[-1][0] == t:
                limpo[-1] = (t, b)
            else:
                limpo.append((t, b))
        m.andamentos = limpo
    for c, p in enumerate(m.pistas):
        if c in nomes_por_canal:
            p.nome = nomes_por_canal[c]
        elif c in usados:
            p.nome = "Bateria" if c == 9 else f"Canal {c + 1}"
        p.ordenar()
    return m


def salvar_midi(m: Musica, caminho):
    mf = mido.MidiFile(type=1, ticks_per_beat=m.ppq)
    cond = mido.MidiTrack()
    cond.append(mido.MetaMessage("track_name", name="Luck StudioMIDI", time=0))
    cond.append(mido.MetaMessage("time_signature", numerator=m.compasso[0], denominator=m.compasso[1], time=0))
    ult = 0
    for t, b in m.andamentos:
        cond.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(b), time=t - ult))
        ult = t
    cond.append(mido.MetaMessage("end_of_track", time=0))
    mf.tracks.append(cond)

    for p in m.pistas:
        if p.vazia():
            continue
        ch = p.canal
        evs = []  # (tick, ordem, msg)
        for n in p.notas:
            evs.append((n.inicio, 2, mido.Message("note_on", channel=ch, note=n.tecla, velocity=max(1, min(127, n.vel)))))
            evs.append((n.fim, 1, mido.Message("note_off", channel=ch, note=n.tecla, velocity=0)))
        for e in p.eventos:
            if e[1] == "cc":
                evs.append((e[0], 0, mido.Message("control_change", channel=ch, control=e[2], value=e[3])))
            elif e[1] == "pb":
                evs.append((e[0], 0, mido.Message("pitchwheel", channel=ch, pitch=e[2])))
            elif e[1] == "pc":
                evs.append((e[0], 0, mido.Message("program_change", channel=ch, program=e[2])))
        evs.sort(key=lambda x: (x[0], x[1]))
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=p.nome or f"Pista {ch + 1}", time=0))
        if p.banco and not p.bateria:
            tr.append(mido.Message("control_change", channel=ch, control=0, value=p.banco, time=0))
        tr.append(mido.Message("program_change", channel=ch, program=p.programa, time=0))
        tr.append(mido.Message("control_change", channel=ch, control=7, value=p.volume, time=0))
        tr.append(mido.Message("control_change", channel=ch, control=10, value=p.pan, time=0))
        ult = 0
        for tick, _, msg in evs:
            tr.append(msg.copy(time=tick - ult))
            ult = tick
        tr.append(mido.MetaMessage("end_of_track", time=0))
        mf.tracks.append(tr)
    mf.save(caminho)
