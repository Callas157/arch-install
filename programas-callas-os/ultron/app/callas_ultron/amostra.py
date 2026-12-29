"""A amostra de uma voz: acha no áudio ou no vídeo o melhor trecho de fala e diz se ele está limpo."""

import logging

import numpy as np

log = logging.getLogger('ultron.callas')
RATE, SIZE, LEAST = 24000, 15, 3  # taxa, segundos guardados e o mínimo de fala
STEP = .05
NOISY = 12   # dB entre a fala e o fundo; um áudio de WhatsApp limpo passa de 25
SAME = .28   # semelhança entre dois trechos: a mesma pessoa passa de 0,5; pessoas diferentes ficam perto de 0,1


def load(path, limit=900):
    """O som de um arquivo, até os primeiros minutos: uma live inteira não cabe na memória. Um vídeo pode ter mais de uma
    faixa de som, como a do jogo e a da conversa: vale a que tem mais fala."""
    import av
    with av.open(str(path), metadata_errors='ignore') as file:
        count = len(file.streams.audio)
    if not count:
        raise RuntimeError('Esse arquivo não tem som.')
    tracks = [_track(path, number, limit) for number in range(min(count, 4))]
    return tracks[0] if len(tracks) == 1 else max(tracks, key=lambda sound: speech(sound).sum())


def _track(path, number, limit):
    import av
    pieces, size = [], 0
    with av.open(str(path), metadata_errors='ignore') as file:
        change = av.AudioResampler(format='flt', layout='mono', rate=RATE)
        for frame in file.decode(file.streams.audio[number]):
            frame.pts = None
            for part in change.resample(frame):
                pieces.append(part.to_ndarray().reshape(-1))
                size += len(pieces[-1])
            if size > limit * RATE:
                break
    return np.concatenate(pieces) if pieces else np.zeros(0, np.float32)


def slower(sound):
    """De 24 mil para 16 mil amostras por segundo, que é o que os modelos de fala ouvem."""
    size = len(sound) * 2 // 3
    smooth = np.convolve(sound, np.ones(2) / 2, 'same') if len(sound) else sound
    return np.interp(np.arange(size) * 1.5, np.arange(len(sound)), smooth).astype(np.float32) if size else np.zeros(0, np.float32)


def speech(sound):
    """Em que passos de STEP segundos há alguém falando. Tiro, música e motor não contam."""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    mask = np.zeros(int(len(sound) / RATE / STEP), bool)
    if len(mask):
        for part in get_speech_timestamps(slower(sound), VadOptions(min_silence_duration_ms=200, speech_pad_ms=60)):
            mask[int(part['start'] / 16000 / STEP):int(np.ceil(part['end'] / 16000 / STEP))] = True
    return mask


def levels(sound, count):
    size = int(RATE * STEP)
    return np.sqrt((sound[:count * size].reshape(count, size).astype(np.float64) ** 2).mean(axis=1)) + 1e-6


def clean(level, mask):
    """Quantos dB a fala está acima do que toca nas pausas dela."""
    if mask.sum() < 5:
        return 0.
    back = level[~mask] if (~mask).sum() >= 6 else np.sort(level)[:max(3, len(level) // 12)]  # sem pausas, os instantes mais fracos
    return float(20 * np.log10(np.percentile(level[mask], 70) / np.percentile(back, 60)))


def best(sound):
    """(trecho, aviso). O aviso é uma frase para a pessoa, ou vazio quando a amostra está boa."""
    mask = speech(sound)
    if mask.sum() * STEP < LEAST:
        raise RuntimeError('Esse áudio tem pouca fala. Preciso de pelo menos uns cinco segundos, com uma pessoa só.')
    level, window = levels(sound, len(mask)), int(SIZE / STEP)
    starts = range(0, max(1, len(mask) - window + 1), int(1 / STEP))
    total = np.concatenate([[0], np.cumsum(mask)])

    def worth(start):
        end = min(len(mask), start + window)
        talk = (total[end] - total[start]) / window
        return talk + min(clean(level[start:end], mask[start:end]), 30) / 60 if talk > .15 else talk - 1
    start = max(starts, key=worth)
    end = min(len(mask), start + window)
    piece = sound[int(start * STEP * RATE):int(end * STEP * RATE)]
    gap, single = clean(level[start:end], mask[start:end]), one_voice(piece, mask[start:end])
    log.info('Amostra: %.0f s de fala, %.0f dB acima do fundo, uma voz só: %s', mask[start:end].sum() * STEP, gap, single)
    warning = ('Tem barulho junto com a fala, então a voz pode sair estranha. Se tiver um trecho mais limpo, me mande.' if gap < NOISY else
               'Parece ter mais de uma voz nesse trecho, então ela pode sair misturada. O melhor é um trecho com uma pessoa só.' if single is False else
               'Tinha pouca fala. Com uns quinze segundos ela fica mais parecida.' if mask[start:end].sum() * STEP < 6 else '')
    return piece / max(float(np.abs(piece).max()), .01) * .9, warning


def one_voice(piece, mask):
    """True ou False; None quando não dá para saber."""
    try:
        from ultron import voice_id
        if not voice_id.ensure_model():
            return None
        size = int(RATE * STEP)
        voice = np.concatenate([piece[place * size:(place + 1) * size] for place in np.flatnonzero(mask)])
        parts = [voice_id.embed(slower(voice[start:start + 3 * RATE])) for start in range(0, len(voice) - 2 * RATE, 2 * RATE)]
        if len(parts) < 3:
            return None
        alike = np.array(parts) @ np.array(parts).T
        return bool(alike.min() > SAME)
    except Exception as error:  # noqa: BLE001 -- é só um aviso a mais; a amostra vale sem ele
        log.warning('Conferir a voz: %s', type(error).__name__)
        return None
