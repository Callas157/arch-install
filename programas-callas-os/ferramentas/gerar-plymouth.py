#!/usr/bin/env python3
"""Junta as camadas da inicialização em splash.png e grava as posições em callas.script.

Uso: gerar-plymouth.py PASTA_DAS_CAMADAS (a saída de logo/camadas.js). Requer Pillow.
"""
import io
import json
from pathlib import Path
import re
import sys

from PIL import Image, ImageChops, ImageDraw, ImageFilter
from PIL.PngImagePlugin import PngInfo

THEME = Path(__file__).resolve().parents[2] / 'assets/plymouth/callas'
SIZES = (1080, 1440, 2160)
LAYERS = ('corpo', 'nome', *(f'seg{index}' for index in range(11)), 'luz', 'trilho', 'barra', 'ponta')
BAR = (780, 862, 360, 7)  # posição e tamanho da barra em 1080p
ORIGIN = {'corpo': (610, 60), 'nome': (780, 698)}  # posição em 1080p; as luzes seguem o corpo
WIDTH = 2048
MAX_BYTES = 4 * 1024 * 1024


def light(image):
    """Luz somada sobre preto vira cor com transparência."""
    red, green, blue = image.split()
    alpha = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    pixels = [(r * 255 // a, g * 255 // a, b * 255 // a, a) if a > 2 else (0, 0, 0, 0)
              for r, g, b, a in zip(*(band.tobytes() for band in (red, green, blue, alpha)))]
    result = Image.new('RGBA', image.size)
    result.putdata(pixels)
    return result


def bar(size):
    """Barra inclinada como o nome: trilho grafite, luz em degradê e o brilho da ponta."""
    left, top, width, height = (round(value * size / 1080) for value in BAR)
    zoom, slant = 4, height // 2
    mask = Image.new('L', (width * zoom, height * zoom))
    ImageDraw.Draw(mask).polygon([(slant * zoom, 0), (width * zoom, 0),
                                  ((width - slant) * zoom, height * zoom), (0, height * zoom)], fill=255)
    mask = mask.resize((width, height), Image.LANCZOS)
    track = Image.new('RGBA', mask.size, (0x25, 0x2a, 0x30, 0))
    track.putalpha(mask)
    ramp = Image.new('RGBA', mask.size)
    draw = ImageDraw.Draw(ramp)
    for x in range(width):
        share = x / (width - 1)
        draw.line([(x, 0), (x, height)], fill=(
            round(0x1f + 0x6f * share), round(0x7f + 0x58 * share), round(0xc4 + 0x3b * share), 255))
    ramp.putalpha(mask)
    around = height * 3
    glow = Image.new('L', (around * 2, around * 2))
    ImageDraw.Draw(glow).ellipse([around - height, around - height, around + height, around + height], fill=255)
    glow = glow.filter(ImageFilter.GaussianBlur(height * 0.75))
    tip = Image.new('RGBA', glow.size, (0xb8, 0xe6, 0xff, 0))
    tip.putalpha(glow)
    return (('trilho', track, left, top), ('barra', ramp, left, top),
            ('ponta', tip, left - around, top + height // 2 - around))


def generate(source):
    pieces = []
    for size in SIZES:
        pieces.extend((image, size, name, left, top) for name, image, left, top in bar(size))
        for name in LAYERS[:-3]:
            image = Image.open(source / f'{name}-{size}.png').convert('RGB')
            opaque = name in ORIGIN
            image = image.convert('RGBA') if opaque else light(image)
            box = (image.convert('RGB') if opaque else image.getchannel('A')).getbbox()
            left, top = ORIGIN[name if opaque else 'corpo']
            pieces.append((image.crop(box), size, name, round(left * size / 1080) + box[0], round(top * size / 1080) + box[1]))
    glyphs = Image.open(source / 'glifos-2160.png').convert('RGB')
    alpha = glyphs.convert('L').point(lambda value: min(255, value * 255 // 151))
    ink = Image.new('RGBA', glyphs.size, (0x8f, 0x97, 0x9f, 0))
    ink.putalpha(alpha)
    pieces.append((ink, 0, 'glifos', 0, 0))

    x = y = shelf = 0
    lines, placed, strip = [], [], None
    for image, size, name, left, top in sorted(pieces, key=lambda piece: -piece[0].height):
        width, height = image.size
        if x + width > WIDTH:
            x, y, shelf = 0, y + shelf + 2, 0
        placed.append((image, (x, y)))
        if name == 'glifos':
            strip = {'y': y, 'height': height, 'glyphs': [[x + start, advance] for start, advance in
                                                          json.loads((source / 'glifos.json').read_text())]}
        else:
            lines.append((size, LAYERS.index(name), f'peca({size}, "{name}", {x}, {y}, {width}, {height}, {left}, {top});'))
        x, shelf = x + width + 2, max(shelf, height)
    atlas = Image.new('RGBA', (WIDTH, y + shelf))
    for image, position in placed:
        atlas.paste(image, position)
    info = PngInfo()
    info.add_text('callas-glifos', json.dumps(strip, separators=(',', ':')))
    output = io.BytesIO()
    atlas.save(output, format='PNG', optimize=True, pnginfo=info)
    if output.tell() > MAX_BYTES:
        raise ValueError(f'splash.png excede o limite de download ({output.tell()} bytes).')
    (THEME / 'splash.png').write_bytes(output.getvalue())
    script = THEME / 'callas.script'
    table = '\n'.join(line for *_, line in sorted(lines))
    text, count = re.subn(r'(# INÍCIO DAS PEÇAS[^\n]*\n).*?(# FIM DAS PEÇAS)', lambda m: m[1] + table + '\n' + m[2],
                          script.read_text(), flags=re.S)
    if count != 1:
        raise ValueError('Marcadores das peças ausentes em callas.script.')
    script.write_text(text)
    print(atlas.size, output.tell())


if __name__ == '__main__':
    generate(Path(sys.argv[1]))
