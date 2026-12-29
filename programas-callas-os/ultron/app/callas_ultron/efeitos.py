"""Vozes engraçadas para o microfone, inventadas e feitas só com contas: sem modelo, sem placa de vídeo e com pouco atraso."""

import json
import sys
from pathlib import Path

import numpy as np

RATE, BLOCK = 48000, 960  # 20 ms


class Pitch:
    """Muda a altura lendo o som mais devagar ou mais rápido, e emenda onde as ondas se parecem."""

    SIZE, FADE, SEEK, STEP = 9600, 480, 960, 4

    def __init__(self, ratio):
        self.ratio, self.past = ratio, np.zeros(self.SIZE, np.float32)
        self.delay = 1600.

    def __call__(self, block, ratio=None):
        ratio, size = ratio or self.ratio, len(block)
        self.past = np.concatenate([self.past[size:], block])
        start = self.SIZE - size - self.delay
        end = self.delay + size * (1 - ratio)
        fresh = self._read(start, ratio, size)
        if end < 60 or end > 2900:  # chegou na ponta: pula para um trecho igual
            low = 1500
            old = self.past[self._places(start, self.FADE)]
            base = self.SIZE - size - low - self.SEEK
            near = np.lib.stride_tricks.sliding_window_view(self.past[base:base + self.SEEK + self.FADE:self.STEP], self.FADE // self.STEP)
            few = old[::self.STEP]
            score = near @ few / (np.sqrt((near ** 2).sum(1)) + 1e-6)
            start = base + int(np.argmax(score)) * self.STEP + (start % 1)
            other = self._read(start, ratio, size)
            rise = np.minimum(np.arange(size) / self.FADE, 1).astype(np.float32)
            fresh = fresh * (1 - rise) + other * rise
            self.delay = self.SIZE - size - start
        self.delay += size * (1 - ratio)
        return fresh

    @staticmethod
    def _places(start, size):
        return np.arange(int(start), int(start) + size)

    def _read(self, start, ratio, size):
        place = np.clip(start + np.arange(size) * ratio, 0, self.SIZE - 2)
        whole = place.astype(int)
        part = (place - whole).astype(np.float32)
        return self.past[whole] * (1 - part) + self.past[whole + 1] * part


class Filter:
    """Deixa passar só as frequências de low a high."""

    def __init__(self, low, high, size=511):
        n = np.arange(size) - size // 2
        wave = lambda cut: 2 * cut / RATE * np.sinc(2 * cut / RATE * n)  # noqa: E731
        self.kernel = ((wave(high) - wave(low)) * np.hamming(size)).astype(np.float32)
        self.past = np.zeros(size - 1, np.float32)

    def __call__(self, block):
        data = np.concatenate([self.past, block])
        self.past = data[-len(self.past):]
        return np.convolve(data, self.kernel, 'valid')


class Echo:
    def __init__(self, seconds, back):
        self.past, self.back = np.zeros(int(RATE * seconds), np.float32), back

    def __call__(self, block):
        parts, size = [], min(len(block), len(self.past))  # um eco mais curto que o bloco se repete dentro dele
        for start in range(0, len(block), size):
            piece = block[start:start + size]
            parts.append(piece + self.past[:len(piece)] * self.back)
            self.past = np.concatenate([self.past[len(piece):], parts[-1]])
        return np.concatenate(parts)


class Tone:
    """Uma onda contínua entre os blocos, para tremer a voz ou deixá-la metálica."""

    def __init__(self, speed):
        self.speed, self.at = speed, 0

    def __call__(self, size):
        out = np.sin(2 * np.pi * self.speed * (self.at + np.arange(size)) / RATE).astype(np.float32)
        self.at = (self.at + size) % (RATE * 10)
        return out


def level(block, gain):
    return np.tanh(block * gain)


def robot():
    tone, echo, clear = Tone(70), Echo(.011, .55), Filter(120, 6000)
    return lambda x: level(clear(echo(x * (.35 + .65 * tone(len(x))))), 2)


def monster():
    pitch, deep, echo = Pitch(.62), Pitch(.5), Echo(.07, .3)
    return lambda x: level(echo(pitch(x) + .5 * deep(x)), 1.8)


def giant():
    pitch, echo = Pitch(.72), Echo(.12, .25)
    return lambda x: echo(pitch(x))


def squirrel():
    pitch = Pitch(1.75)
    return lambda x: pitch(x)


def child():
    pitch = Pitch(1.38)
    return lambda x: pitch(x)


def old():
    pitch, tone, thin = Pitch(1.12), Tone(6.5), Filter(260, 4200)

    def work(x):
        shake = tone(len(x))
        return level(thin(pitch(x, 1.12 + .05 * float(shake[len(x) // 2]))) * (.72 + .28 * shake), 1.8)
    return work


def announcer():
    pitch, body, air = Pitch(.86), Filter(60, 260), Filter(2500, 7000)

    def work(x):
        low = pitch(x)
        return level(low + 1.2 * body(low) + .7 * air(low), 2.2)
    return work


def telephone():
    line = Filter(420, 3000)
    return lambda x: level(line(x), 6) * .6


def alien():
    pitch, tone, echo = Pitch(1.3), Tone(140), Echo(.03, .5)

    def work(x):
        high = pitch(x)
        return echo(high * (.5 + .5 * tone(len(x))))
    return work


def cave():
    far, near = Echo(.31, .5), Echo(.17, .4)
    return lambda x: far(near(x)) * .7


# nome -> (receita, como mais a pessoa pode chamar)
EFFECTS = {
    'robô': (robot, 'robo robotica robotizada maquina ciborgue'),
    'monstro': (monster, 'demonio capeta dragao lobisomem fera besta'),
    'gigante': (giant, 'grossa grave ogro'),
    'esquilo': (squirrel, 'alvin helio gas tico fina fininha ratinho'),
    'criança': (child, 'crianca bebe menino menina moleque aguda'),
    'velhinho': (old, 'velho velha velhinha vovo vo idoso idosa'),
    'locutor': (announcer, 'narrador radialista rodeio propaganda apresentador'),
    'telefone': (telephone, 'radio walkie talkie orelhao interfone'),
    'alienígena': (alien, 'alienigena alien extraterrestre et marciano'),
    'caverna': (cave, 'eco igreja catedral banheiro estadio'),
}


def main():
    sys.path.insert(0, str(Path(__file__).parent))
    import fluxo
    work = EFFECTS[sys.argv[1]][0]()
    fluxo.run(work, BLOCK, RATE, sys.argv[2], sys.argv[3], lambda: print(json.dumps({'pronto': True}), flush=True))


if __name__ == '__main__':
    main()
