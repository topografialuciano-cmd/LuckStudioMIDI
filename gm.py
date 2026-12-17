"""Nomes dos instrumentos General MIDI (GM) em português."""

GM = [
    # Pianos
    "Piano Acústico", "Piano Brilhante", "Piano Elétrico Grand", "Piano Honky-tonk",
    "Piano Elétrico 1", "Piano Elétrico 2", "Cravo", "Clavinete",
    # Percussão cromática
    "Celesta", "Glockenspiel", "Caixa de Música", "Vibrafone",
    "Marimba", "Xilofone", "Sinos Tubulares", "Dulcimer",
    # Órgãos
    "Órgão Drawbar", "Órgão Percussivo", "Órgão Rock", "Órgão de Igreja",
    "Órgão de Palheta", "Acordeão", "Gaita", "Acordeão Tango",
    # Violões / guitarras
    "Violão Nylon", "Violão Aço", "Guitarra Jazz", "Guitarra Limpa",
    "Guitarra Abafada", "Guitarra Overdrive", "Guitarra Distorção", "Harmônicos Guitarra",
    # Baixos
    "Baixo Acústico", "Baixo Dedo", "Baixo Palheta", "Baixo Fretless",
    "Baixo Slap 1", "Baixo Slap 2", "Baixo Synth 1", "Baixo Synth 2",
    # Cordas
    "Violino", "Viola", "Violoncelo", "Contrabaixo",
    "Cordas Tremolo", "Cordas Pizzicato", "Harpa", "Tímpanos",
    # Conjuntos
    "Cordas 1", "Cordas 2", "Cordas Synth 1", "Cordas Synth 2",
    "Coral Aahs", "Voz Oohs", "Voz Synth", "Orquestra Hit",
    # Metais
    "Trompete", "Trombone", "Tuba", "Trompete Surdina",
    "Trompa", "Naipe de Metais", "Metais Synth 1", "Metais Synth 2",
    # Palhetas
    "Sax Soprano", "Sax Alto", "Sax Tenor", "Sax Barítono",
    "Oboé", "Corne Inglês", "Fagote", "Clarinete",
    # Flautas
    "Flautim", "Flauta", "Flauta Doce", "Flauta Pan",
    "Garrafa Soprada", "Shakuhachi", "Assobio", "Ocarina",
    # Synth lead
    "Lead Quadrada", "Lead Dente-de-serra", "Lead Calliope", "Lead Chiff",
    "Lead Charang", "Lead Voz", "Lead Quintas", "Lead Baixo+Lead",
    # Synth pad
    "Pad New Age", "Pad Quente", "Pad Polysynth", "Pad Coral",
    "Pad Arco", "Pad Metálico", "Pad Halo", "Pad Sweep",
    # Efeitos synth
    "FX Chuva", "FX Trilha Sonora", "FX Cristal", "FX Atmosfera",
    "FX Brilho", "FX Goblins", "FX Ecos", "FX Sci-fi",
    # Étnicos
    "Sitar", "Banjo", "Shamisen", "Koto",
    "Kalimba", "Gaita de Foles", "Rabeca", "Shanai",
    # Percussivos
    "Sino Tinkle", "Agogô", "Steel Drums", "Bloco de Madeira",
    "Taiko", "Tom Melódico", "Bateria Synth", "Prato Reverso",
    # Efeitos
    "Ruído de Traste", "Respiração", "Mar", "Pássaro",
    "Telefone", "Helicóptero", "Aplausos", "Tiro",
]

KITS = {0: "Bateria Standard", 8: "Bateria Room", 16: "Bateria Power", 24: "Bateria Eletrônica",
        25: "Bateria TR-808", 32: "Bateria Jazz", 40: "Bateria Brush", 48: "Bateria Orquestra",
        56: "Efeitos Sonoros"}

NOTAS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
NOTAS_PT = ["Dó", "Dó#", "Ré", "Mib", "Mi", "Fá", "Fá#", "Sol", "Láb", "Lá", "Sib", "Si"]


def nome_instrumento(programa: int, bateria: bool = False) -> str:
    if bateria:
        return KITS.get(programa, f"Bateria {programa + 1}")
    if 0 <= programa < 128:
        return f"{programa + 1:03d} {GM[programa]}"
    return str(programa)


def nome_nota(n: int) -> str:
    return f"{NOTAS[n % 12]}{n // 12 - 1}"
