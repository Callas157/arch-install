"""A voz do Ultron pela internet. O serviço da Microsoft às vezes devolve vazio para um pedido e aceita outro quase igual:
quando o primeiro não chega logo, saem variações mínimas, e vale a que responder antes."""

import asyncio
import collections
import io

from ultron import ultron_voice

VARIATIONS = [(None, f'-{pitch}Hz', f'-{rate}%') for pitch, rate in (
    (12, 6), (11, 6), (12, 5), (13, 7), (10, 4), (12, 7), (11, 5), (13, 5), (12, 4), (10, 6))]
VARIATIONS += [('pt-PT-DuarteNeural', '-12Hz', '-6%'), ('pt-PT-DuarteNeural', '-11Hz', '-6%')]  # melhor o sotaque de Portugal do que silêncio
WAIT = .4
_kept = collections.OrderedDict()


async def _one(text, voice, pitch, rate):
    import edge_tts
    data = b''
    async for chunk in edge_tts.Communicate(text, voice or ultron_voice.VOICE, rate=rate, pitch=pitch).stream():
        if chunk['type'] == 'audio':
            data += chunk['data']
    if not data:
        raise RuntimeError('A voz veio vazia.')
    return data


async def _first(text):
    waiting, error, left = set(), None, list(VARIATIONS)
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


def synth(text):
    """(áudio com o efeito do Ultron, taxa). As frases curtas que ele repete ficam guardadas."""
    if text in _kept:
        _kept.move_to_end(text)
        return _kept[text]
    import soundfile
    data, rate = soundfile.read(io.BytesIO(asyncio.run(_first(text))), dtype='float32')
    result = ultron_voice.fx(ultron_voice.trim(data, rate), rate), rate
    if len(text) <= 60:
        _kept[text] = result
        if len(_kept) > 64:
            _kept.popitem(last=False)
    return result
