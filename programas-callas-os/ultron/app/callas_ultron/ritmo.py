"""O ritmo da voz copiada. O imitador repete a calma da amostra: aqui a fala é acelerada sem mudar o tom."""

import numpy as np

PACE = 15          # letras por segundo de uma conversa solta, perto da voz normal dele
MOST = 1.35        # mais que isto, sozinho, já soa corrido
LIMITS = .7, 1.8


def factor(text, seconds, wish=1.0):
    """Quanto acelerar: o que falta para o ritmo de conversa, mais o gosto da pessoa."""
    natural = len(text) / seconds if seconds > .3 else PACE
    own = min(max(PACE / max(natural, 1), 1.0), MOST) if len(text) > 25 else 1.0  # numa palavra solta a conta engana
    return min(max(own * wish, LIMITS[0]), LIMITS[1])


def stretch(sound, rate, speed):
    """O mesmo som, `speed` vezes mais rápido, com o filtro atempo do FFmpeg que vem no PyAV."""
    if abs(speed - 1) < .03 or not len(sound):
        return sound
    import av
    import av.filter
    graph = av.filter.Graph()
    source = graph.add_abuffer(sample_rate=rate, format='flt', layout='mono')
    tempo, sink = graph.add('atempo', f'{speed:.3f}'), graph.add('abuffersink')
    source.link_to(tempo)
    tempo.link_to(sink)
    graph.configure()
    frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(sound, np.float32).reshape(1, -1), format='flt', layout='mono')
    frame.sample_rate = rate
    source.push(frame)
    source.push(None)
    pieces = []
    while True:
        try:
            pieces.append(sink.pull().to_ndarray().reshape(-1))
        except (av.error.EOFError, av.error.BlockingIOError):
            break
    return np.concatenate(pieces).astype(np.float32) if pieces else sound


def pieces(text, size=250):
    """O texto em partes que o imitador aguenta, cortado no fim das frases."""
    parts, current = [], ''
    for sentence in (s.strip() for s in __import__('re').split(r'(?<=[.!?…])\s+', ' '.join(str(text).split())) if s.strip()):
        while len(sentence) > size:
            cut = sentence.rfind(' ', 0, size)
            cut = cut if cut > 0 else size
            parts, sentence = [*parts, *([current] if current else []), sentence[:cut]], sentence[cut:].strip()
            current = ''
        if current and len(current) + len(sentence) + 1 > size:
            parts.append(current)
            current = sentence
        else:
            current = f'{current} {sentence}'.strip()
    return [*parts, current] if current else parts
