#!/usr/bin/python3
"""Desenha o Cursor RGB do Callas OS e gera o tema de cursores que a Central instala.

Uso: python3 cursor/gerar-cursor.py. Precisa de Pillow e numpy, só aqui; a Central não precisa deles.
Mudou algum desenho? Aumente VERSAO: é por ela que a Central oferece Atualizar.
"""
import gzip
import io
import json
import math
from pathlib import Path
import struct
import tarfile

import numpy
from PIL import Image, ImageDraw, ImageFilter

BASE = Path(__file__).resolve().parent
VERSAO = '1.1'
# Tamanho escolhido no KDE -> lado da imagem. O desenho ocupa uma grade de 32 por 32, como o tamanho 24 do Breeze.
TAMANHOS = {24: 32, 36: 48, 48: 64}
QUADROS, DURACAO = 30, 66  # Uma volta completa das cores em cerca de dois segundos.
DETALHE = 6  # Desenha maior e reduz, para as bordas saírem lisas.
FUNDO = (12, 14, 22)
CONTORNO = 1.5  # Espessura do arco-íris, na grade de 32.


# --- traços: cada um cresce "g" pontos para todos os lados, e é assim que nascem os contornos ---

def linha(*pontos, largura=1.6):
    def pintar(desenho, e, g):
        raio = (largura / 2 + g) * e
        for x, y in pontos:
            desenho.ellipse((x * e - raio, y * e - raio, x * e + raio, y * e + raio), fill=255)
        for a, b in zip(pontos, pontos[1:]):
            comprimento = math.dist(a, b) or 1
            nx, ny = (a[1] - b[1]) / comprimento * raio, (b[0] - a[0]) / comprimento * raio
            desenho.polygon([(a[0] * e + nx, a[1] * e + ny), (b[0] * e + nx, b[1] * e + ny),
                             (b[0] * e - nx, b[1] * e - ny), (a[0] * e - nx, a[1] * e - ny)], fill=255)
    return pintar


def forma(*pontos):
    contorno = linha(*pontos, pontos[0], largura=0)

    def pintar(desenho, e, g):
        desenho.polygon([(x * e, y * e) for x, y in pontos], fill=255)
        contorno(desenho, e, max(g, .2))
    return pintar


def canto(*pontos):
    """Forma de cantos vivos: o contorno fica por dentro do desenho, em vez de arredondar para fora."""
    contorno = linha(*pontos, pontos[0], largura=0)

    def pintar(desenho, e, g):
        desenho.polygon([(x * e, y * e) for x, y in pontos], fill=255)
        if g > CONTORNO:
            contorno(desenho, e, g - CONTORNO)
        elif g < CONTORNO:
            contorno(Apagar(desenho), e, CONTORNO - g)
    return pintar


class Apagar:
    def __init__(self, desenho):
        self.desenho = desenho

    def ellipse(self, area, fill):
        self.desenho.ellipse(area, fill=0)

    def polygon(self, pontos, fill):
        self.desenho.polygon(pontos, fill=0)


def arco(x, y, raio, inicio=0, fim=360, largura=1.6):
    passos = max(8, int(abs(fim - inicio) / 6))
    angulos = [math.radians(inicio + (fim - inicio) * i / passos) for i in range(passos + 1)]
    return linha(*((x + raio * math.cos(a), y + raio * math.sin(a)) for a in angulos), largura=largura)


def girar(pontos, graus, centro=(16, 16)):
    c, s = math.cos(math.radians(graus)), math.sin(math.radians(graus))
    return [(centro[0] + (x - centro[0]) * c - (y - centro[1]) * s,
             centro[1] + (x - centro[0]) * s + (y - centro[1]) * c) for x, y in pontos]


SETA = canto((2, 1.5), (2, 22.8), (6.9, 18.2), (10.2, 25.8), (13.9, 24.2), (10.6, 16.8), (17.2, 16.8))
DUPLA = [(4, 16), (10, 10), (10, 14.2), (22, 14.2), (22, 10), (28, 16), (22, 22), (22, 17.8), (10, 17.8), (10, 22)]
QUATRO = [ponto for lado in range(4) for ponto in girar(
    [(14.4, 14.4), (14.4, 8.6), (11.4, 8.6), (16, 3.8), (20.6, 8.6), (17.6, 8.6)], 90 * lado)]
PALMA = forma((9.5, 17), (22.5, 15), (22.5, 21), (20.5, 27), (12.5, 27), (9.5, 22))


def mao(alturas, polegar):
    """Dedos de quatro alturas diferentes, da esquerda para a direita."""
    dedos = [linha((10.6 + 3.7 * i, topo), (10.6 + 3.7 * i, 20), largura=3.5) for i, topo in enumerate(alturas)]
    riscos = [linha((12.45 + 3.7 * i, max(alturas[i:i + 2]) + 1.2), (12.45 + 3.7 * i, 18.4), largura=.7) for i in range(3)]
    return [*dedos, linha(*polegar, largura=3.4), PALMA], riscos


# nome: (partes com miolo escuro, partes só de luz, ponto do clique, cor); "luz" recebe o quadro quando algo gira.
APONTAR, RISCOS = mao((5, 12, 12.6, 13.6), ((9.8, 21), (6.2, 16.6)))
ABERTA, RISCOS_ABERTA = mao((8, 6, 6.6, 9), ((9.8, 21.6), (5.4, 17)))
FECHADA, RISCOS_FECHADA = mao((13.4, 12.6, 12.8, 13.8), ((10, 20), (8.4, 17.4)))
LUPA = [arco(14, 14, 8), linha((20, 20), (27, 27), largura=2.6)]
DESENHOS = {
    'left_ptr': ([SETA], [], (2, 1), 'rgb'),
    'help': ([SETA], [arco(24.5, 19, 3, -180, 60), linha((26, 21.6), (24.5, 23), (24.5, 24.6)),
                       linha((24.5, 28), (24.5, 28.1), largura=2)], (2, 1), 'rgb'),
    'copy': ([SETA], [linha((24, 19), (24, 28)), linha((19.5, 23.5), (28.5, 23.5))], (2, 1), 'rgb'),
    'progress': ([SETA], [lambda q: arco(24, 24, 4.2, 360 * q, 360 * q + 260, largura=2)], (2, 1), 'rgb'),
    'wait': ([], [lambda q: arco(16, 16, 9.5, 360 * q, 360 * q + 280, largura=3.2)], (16, 16), 'rgb'),
    'crosshair': ([], [*(linha(*girar([(16, 3.5), (16, 11.5)], 90 * i), largura=1.4) for i in range(4)),
                       linha((16, 16), (16, 16.1), largura=2)], (16, 16), 'rgb'),
    'text': ([], [linha((12, 5), (14.6, 5.4), (16, 7), (16, 25), (14.6, 26.6), (12, 27)), linha((20, 5), (17.4, 5.4), (16, 7)),
                  linha((16, 25), (17.4, 26.6), (20, 27))], (16, 16), 'rgb'),
    'vertical-text': ([], [linha(*girar([(12, 5), (14.6, 5.4), (16, 7), (16, 25), (14.6, 26.6), (12, 27)], 90)),
                           linha(*girar([(20, 5), (17.4, 5.4), (16, 7)], 90)),
                           linha(*girar([(16, 25), (17.4, 26.6), (20, 27)], 90))], (16, 16), 'rgb'),
    'pencil': ([forma((4, 28), (6, 21), (22, 5), (27, 10), (11, 26))], [linha((19, 8), (24, 13), largura=.9)], (3, 29), 'rgb'),
    'not-allowed': ([], [arco(16, 16, 9.5, largura=2.8), linha((9.4, 9.4), (22.6, 22.6), largura=2.8)], (16, 16), 'alerta'),
    'size_hor': ([canto(*DUPLA)], [], (16, 16), 'rgb'),
    'size_ver': ([canto(*girar(DUPLA, 90))], [], (16, 16), 'rgb'),
    'size_fdiag': ([canto(*girar(DUPLA, 45))], [], (16, 16), 'rgb'),
    'size_bdiag': ([canto(*girar(DUPLA, -45))], [], (16, 16), 'rgb'),
    'size_all': ([canto(*QUATRO)], [], (16, 16), 'rgb'),
    'up_arrow': ([canto((16, 4), (24, 13), (18.6, 13), (18.6, 27), (13.4, 27), (13.4, 13), (8, 13))], [], (16, 3), 'rgb'),
    'pointer': (APONTAR, RISCOS, (10, 3), 'rgb'),
    'openhand': (ABERTA, RISCOS_ABERTA, (16, 16), 'rgb'),
    'closedhand': (FECHADA, RISCOS_FECHADA, (16, 16), 'rgb'),
    'zoom-in': ([], [*LUPA, linha((14, 10.5), (14, 17.5)), linha((10.5, 14), (17.5, 14))], (14, 14), 'rgb'),
    'zoom-out': ([], [*LUPA, linha((10.5, 14), (17.5, 14))], (14, 14), 'rgb'),
}

# Outros nomes da mesma forma no Linux; os números são de programas antigos do X11.
APELIDOS = {
    'left_ptr': 'default arrow top_left_arrow context-menu dnd-none dnd-link alias link wayland-cursor right_ptr '
                '3085a0e285430894940527032f8b26df 640fb0e74195791501fd1ed57b41487f a2a266d0498c3104214a47bd64ab0fc8',
    'help': 'question_arrow whats_this gumby dnd-ask left_ptr_help 5c6cd98b3f3ebcb1f9c7f1c204630408 '
            'd9ce0ab605698f320427677b458ad60b',
    'progress': 'left_ptr_watch half-busy 00000000000000020006000e7e9ffc3f 08e8e1c95fe2fc01f976f1e063a24ccd '
                '3ecb610c1bf2410f44200f48c40d3599',
    'wait': 'watch',
    'crosshair': 'cross tcross cross_reverse diamond_cross cell plus color-picker x-cursor',
    'text': 'xterm ibeam',
    'pencil': 'draft',
    'not-allowed': 'forbidden circle crossed_circle no-drop dnd-no-drop pirate 03b6e0fcb3499374a867c041f52298f0',
    'size_ver': 'size-ver down-arrow ns-resize n-resize s-resize row-resize split_v v_double_arrow sb_v_double_arrow '
                'top_side bottom_side double_arrow 00008160000006810000408080010102 2870a09082c103050810ffdffffe0204',
    'size_hor': 'size-hor left-arrow right-arrow ew-resize e-resize w-resize col-resize split_h h_double_arrow '
                'sb_h_double_arrow left_side right_side 028006030e0e7ebffc7f7070c0600140 '
                '14fef782d02440884392942c11205230',
    'size_fdiag': 'size-fdiag nwse-resize nw-resize se-resize top_left_corner bottom_right_corner bd_double_arrow '
                  'c7088f0f3e6c8088236ef8e1e3e70000',
    'size_bdiag': 'size-bdiag nesw-resize ne-resize sw-resize top_right_corner bottom_left_corner fd_double_arrow '
                  'fcf1c3c7cd4491d801f1e1c78f100000',
    'size_all': 'move all-scroll fleur 4498f0e0c1937ffe01fd06f973665830',
    'up_arrow': 'up-arrow center_ptr sb_up_arrow',
    'pointer': 'pointing_hand hand2 hand e29285e634086352946a0e7090d73106 9d800788f1b08800ae810202380a0822',
    'copy': 'dnd-copy 1081e37283d90000800003c07f3ef6bf 6407b0e94181790501fd1e167b474872 '
            'b66166c04f8c3109214a4fbd64a50fc8',
    'zoom-in': 'zoom_in',
    'zoom-out': 'zoom_out',
    'openhand': 'grab hand1 9081237383d90e509aa00f00170e968f',
    'closedhand': 'grabbing dnd-move fcf21c00b30f7e3f83fe0dfd12e71cff',
    'vertical-text': '048008013003cff3c00c801001200000',
}


def cores(lado, quadro, tipo):
    """Arco-íris na diagonal, que corre com o tempo; o aviso de proibido fica sempre em vermelho."""
    y, x = numpy.mgrid[0:lado, 0:lado] / lado
    if tipo == 'alerta':
        pulso = .5 + .5 * numpy.sin(2 * math.pi * (quadro + (x + y) / 2))
        return numpy.stack([numpy.full_like(x, 255), 30 + 80 * pulso, 50 + 40 * pulso], axis=-1)
    tom = ((x + y) * .75 - quadro) % 1
    return numpy.stack([255 * numpy.clip(numpy.abs((tom * 6 + falta) % 6 - 3) - 1, .06, 1) for falta in (0, 4, 2)], axis=-1)


def mascara(partes, lado, cresce):
    grande = Image.new('L', (lado * DETALHE, lado * DETALHE))
    desenho = ImageDraw.Draw(grande)
    for parte in partes:
        parte(desenho, lado * DETALHE / 32, cresce)
    return grande.resize((lado, lado), Image.Resampling.BOX)


def figura(nome, lado, quadro):
    miolo, luz, _, tipo = DESENHOS[nome]
    luz = [parte(quadro) if parte.__code__.co_argcount == 1 else parte for parte in luz]
    contorno = mascara([*miolo], lado, CONTORNO) if miolo else Image.new('L', (lado, lado))
    traco = mascara(luz, lado, 0)
    # De baixo para cima: brilho, borda escura (separa de fundos claros), contorno colorido, miolo escuro, traços.
    aceso = numpy.maximum(numpy.asarray(contorno), numpy.asarray(traco))
    brilho = numpy.asarray(Image.fromarray(aceso).filter(ImageFilter.GaussianBlur(lado / 32 * 1.5))) * .55
    borda = numpy.maximum(numpy.asarray(mascara([*miolo], lado, CONTORNO + .6)) if miolo else 0, numpy.asarray(mascara(luz, lado, .9)))
    colorido, escuro = cores(lado, quadro, tipo), numpy.array(FUNDO, float)
    cor, alfa = numpy.zeros((lado, lado, 3)), numpy.zeros((lado, lado, 1))  # Já multiplicadas, como o Xcursor pede.
    for tinta, camada in ((colorido, brilho), (escuro, borda * .8), (colorido, contorno),
                          (escuro, mascara(miolo, lado, 0) if miolo else None), (colorido, traco)):
        if camada is not None:
            peso = numpy.asarray(camada, float)[..., None] / 255
            cor, alfa = tinta * peso + cor * (1 - peso), peso + alfa * (1 - peso)
    # 32 tons por cor não mudam o que se vê e deixam o pacote bem menor.
    return ((numpy.concatenate([cor, alfa * 255], axis=-1).clip(0, 255) / 255 * 31).round() * 255 / 31).round().astype('uint8')


def xcursor(nome):
    """Arquivo no formato Xcursor, usado pelo KDE, pelo XWayland e pelos jogos."""
    partes = []
    x, y = DESENHOS[nome][2]
    for tamanho, lado in TAMANHOS.items():
        for quadro in range(QUADROS):
            pontos = figura(nome, lado, quadro / QUADROS)[..., [2, 1, 0, 3]].tobytes()
            partes.append((tamanho, struct.pack('<9I', 36, 0xfffd0002, tamanho, 1, lado, lado, x * lado // 32, y * lado // 32,
                                                DURACAO) + pontos))
    saida = [struct.pack('<4s3I', b'Xcur', 16, 0x10000, len(partes))]
    posicao = 16 + 12 * len(partes)
    for tamanho, parte in partes:
        saida.append(struct.pack('<3I', 0xfffd0002, tamanho, posicao))
        posicao += len(parte)
    return b''.join(saida + [parte for _, parte in partes])


def arquivos():
    conteudo = {'cursors/' + nome: xcursor(nome) for nome in DESENHOS}
    apelidos = {outro: nome for nome, outros in APELIDOS.items() for outro in outros.split()}
    conteudo['index.theme'] = ('[Icon Theme]\nName=Cursor RGB\nComment=Ponteiros RGB do Callas OS\n'
                               'Inherits=breeze_cursors\n').encode()
    conteudo['callas.json'] = (json.dumps({'versao': VERSAO, 'apelidos': apelidos}, indent=1, sort_keys=True) + '\n').encode()
    return conteudo


def pacote():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as arquivo:
        for nome, conteudo in sorted(arquivos().items()):
            item = tarfile.TarInfo(nome)
            item.size, item.mode, item.mtime = len(conteudo), 0o644, 0
            arquivo.addfile(item, io.BytesIO(conteudo))
    return gzip.compress(buffer.getvalue(), mtime=0)


if __name__ == '__main__':
    (BASE / 'callas-cursor-rgb.tar.gz').write_bytes(pacote())
