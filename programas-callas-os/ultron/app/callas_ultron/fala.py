"""A voz do Ultron pela internet. O serviço da Microsoft às vezes devolve vazio para um pedido e aceita outro quase igual:
quando o primeiro não chega logo, saem variações mínimas, e vale a que responder antes."""

import asyncio
import collections
import io

from ultron import ultron_voice

# Uma voz para cada escolha, e só ela, com qualquer IA. Nunca outra língua, outro sotaque nem outro programa de voz.
VOICES = {'masculina': ('pt-BR-AntonioNeural', -12, -6), 'feminina': ('pt-BR-FranciscaNeural', -4, -4)}
STEPS = ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))  # diferenças que o ouvido não percebe
WAIT = .4
_kept = collections.OrderedDict()


def variations(kind):
    voice, pitch, rate = VOICES.get(kind) or VOICES['masculina']
    return [(voice, f'{pitch + up:+d}Hz', f'{rate + fast:+d}%') for up, fast in STEPS]


async def _one(text, voice, pitch, rate):
    import edge_tts
    data = b''
    async for chunk in edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).stream():
        if chunk['type'] == 'audio':
            data += chunk['data']
    if not data:
        raise RuntimeError('A voz veio vazia.')
    return data


async def _first(text, kind):
    waiting, error, left = set(), None, variations(kind)
    try:
        while left or waiting:
            if left:
                waiting.add(asyncio.create_task(_one(text, *left.pop(0))))
            done, waiting = await asyncio.wait(waiting, timeout=WAIT if left else 12, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if not task.exception():
                    return task.result()
                error = task.exception()
                if type(error).__name__ in ('ClientConnectorDNSError', 'ClientConnectorError'):
                    raise error  # sem internet, insistir só atrasa
            if not done and not left:
                break
        raise error or TimeoutError('A voz não respondeu.')
    finally:
        for task in waiting:
            task.cancel()


def synth(text, kind='masculina'):
    """(áudio com o efeito do Ultron, taxa). As frases curtas que ele repete ficam guardadas."""
    if (kind, text) in _kept:
        _kept.move_to_end((kind, text))
        return _kept[kind, text]
    import soundfile
    data, rate = soundfile.read(io.BytesIO(asyncio.run(_first(text, kind))), dtype='float32')
    result = ultron_voice.fx(ultron_voice.trim(data, rate), rate), rate
    if len(text) <= 60:
        _kept[kind, text] = result
        if len(_kept) > 64:
            _kept.popitem(last=False)
    return result
