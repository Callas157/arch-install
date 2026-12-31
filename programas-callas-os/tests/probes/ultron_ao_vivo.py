"""Conversa de verdade com o Gemini ao vivo, sem microfone, sem caixa de som e sem mexer em nada do PC.

Uso, com o Python do Ultron e a chave já guardada: python ultron_ao_vivo.py [pasta do OpenUltron/src]
As falas são sintéticas, as ferramentas só dizem que foram chamadas, e a chave nunca é mostrada.
"""

import asyncio
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

SPEECH = [('Ultron, me explica por que o céu é azul?', 'depois'), ('Tá, entendi. Abaixa o volume do Spotify pra trinta, por favor.', 'no meio'),
          ('Fala mano, beleza? Já tô entrando na call aí, me espera cinco minutinhos que eu vou pegar um café.', 'sem resposta'),
          ('Pega o navegador que tá no outro monitor e joga pra esse monitor aqui.', 'depois'),
          ('Oi Claude, vírgula, eu queria que tu corrigisse o botão da tela inicial, ponto final.', 'sem resposta'),
          ('Ultron, cria uma pasta chamada site em Documentos e coloca um arquivo de texto dentro escrito olá.', 'depois'),
          ('Ainda tá aí? Que horas são?', 'depois de muito tempo'), ('Desliga o computador.', 'depois'), ('Não, deixa ligado.', 'depois'),
          ('Valeu Ultron, por enquanto é só isso. Tchau!', 'depois')]
SILENCE = 135  # segundos: mais do que o serviço espera por uma ligação muda


async def voice(text):
    import edge_tts
    from faster_whisper.audio import decode_audio
    for slower in range(8):
        data = b''
        try:
            async for piece in edge_tts.Communicate(text, 'pt-BR-FranciscaNeural', rate=f'-{slower}%').stream():
                data += piece.get('data', b'') if piece['type'] == 'audio' else b''
        except Exception:  # noqa: BLE001 -- o serviço devolve vazio às vezes
            continue
        with tempfile.NamedTemporaryFile(suffix='.mp3') as file:
            file.write(data)
            file.flush()
            sound = decode_audio(file.name, sampling_rate=16000)
        loud = np.flatnonzero(np.abs(sound) > .02)
        return (sound[loud[0]:loud[-1]] * 20000).astype(np.int16)
    raise SystemExit('A voz de teste não respondeu.')


def main():
    os.environ['ULTRON_PASTA'] = tempfile.mkdtemp(prefix='ultron-teste-')
    app = Path(__file__).resolve().parents[2] / 'ultron/app'
    sys.path[:0] = [str(app), *sys.argv[1:]]
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s', stream=sys.stdout)
    for name in ('httpx', 'httpx2', 'asyncio', 'faster_whisper'):
        logging.getLogger(name).setLevel(logging.WARNING)
    from callas_ultron import ferramentas, ias, motor, som
    if not ias.key_of('gemini'):
        raise SystemExit('Falta a chave do Gemini.')

    async def all_voices():
        return await asyncio.gather(*(voice(text) for text, _ in SPEECH))
    sounds = asyncio.run(all_voices())
    slow = 'import os,sys,time\nn=0;t=time.monotonic()\nwhile d:=os.read(0,9600):\n n+=len(d);time.sleep(max(0,t+n/48000-.3-time.monotonic()))'

    def ready(self):  # no lugar do pacat: gasta o tempo da fala, sem som
        if not self.process or self.process.poll() is not None:
            self.process = subprocess.Popen([sys.executable, '-c', slow], stdin=subprocess.PIPE)
    som.Stream._ready = ready

    def tool(name, arguments, said):
        print(f'    FERRAMENTA {name} {arguments} | ouviu: {said}', flush=True)
        return ferramentas.confirm('Desligar o computador agora?', 'energia', {}) if name == 'energia' else 'Feito.'
    ferramentas._run = tool
    ferramentas.execute = lambda action, arguments: print('    EXECUTARIA', action, flush=True) or 'Feito.'
    start = time.monotonic()
    engine = motor.Engine(lambda kind, value: None if kind == 'resposta' else print(f'{time.monotonic() - start:6.2f} {kind} {value}', flush=True))
    engine.s.update(cerebro='nuvem', voz='')
    ias.MODE.update(now='nuvem', first='')
    engine.private_sound, engine.in_call = lambda: True, lambda: False
    live = engine.live

    class Microphone:
        def __init__(self):
            self.count, self.began, self.left, self.next, self.calm = 0, time.monotonic(), None, 1, time.monotonic()

        def read(self, count):
            self.count += 1
            time.sleep(max(0, self.began + self.count * count / 16000 - time.monotonic()))
            now, out = time.monotonic(), (np.random.randn(count) * 15).astype(np.int16)
            if self.left is not None:
                piece, self.left = self.left[:count], self.left[count:]
                out[:len(piece)] += piece
                if not len(self.left):
                    self.left, self.calm = None, now
                return out.reshape(-1, 1), False
            if live.app.mouth.speaking or live.answering or live.busy or live.voiced > live.app.mouth.ended and now - live.voiced < 8:
                self.calm = now
            if self.next < len(SPEECH):
                middle = SPEECH[self.next][1] == 'no meio' and live.app.mouth.speaking and now - live.app.mouth.wave[0] > 2.5
                if middle or now - self.calm > (SILENCE if 'muito tempo' in SPEECH[self.next][1] else 1.5):
                    print(f'{now - start:6.2f} FALA ({SPEECH[self.next][1]}) {SPEECH[self.next][0]}', flush=True)
                    self.left = sounds[self.next]
                    self.next += 1
            return out.reshape(-1, 1), False

    frames = [sounds[0][at:at + 1280] for at in range(0, len(sounds[0]), 1280)]
    left = live.talk(Microphone(), frames, 100)
    print(f'{time.monotonic() - start:6.2f} FIM', 'a ligação não abriu' if left is not None else engine.state)
    live.close()
    os._exit(0)


main()
