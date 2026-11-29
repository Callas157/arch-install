#!/usr/bin/env python3
"""Reproduce the Glass Collection wallpaper derivatives with Pillow."""
import argparse
import importlib.util
from pathlib import Path

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('appearance', ROOT / 'programas-callas-os/atualizador/callas-appearance.py')
appearance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(appearance)


def recolor(image, background, accent):
    grayscale = ImageOps.grayscale(image) if accent == '#a3a3a3' else image.convert('RGB').getchannel('B')
    return ImageOps.colorize(grayscale, '#08080a', '#f5f5f5',
                             appearance.mix(background, accent, .65), midpoint=145)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, default=ROOT / 'assets')
    args = parser.parse_args()
    assets = args.assets
    folder = assets / 'callas-glass'
    folder.mkdir(exist_ok=True)
    for theme, (_, accent, base, _) in appearance.THEMES.items():
        if theme == 'blue':
            continue
        for role in ('desktop', 'login'):
            source = appearance.wallpaper(assets, 'blue', role)
            target = appearance.wallpaper(assets, theme, role)
            with Image.open(source) as image:
                recolor(image, base, accent).save(target, quality=94, subsampling=0, optimize=True)
    with Image.open(assets / 'grub/background.png') as image:
        gray = ImageOps.grayscale(image)
        ImageOps.colorize(gray, '#030305', '#c1c1c2', '#303033').save(
            assets / 'grub/background-graphite.png', optimize=True)


if __name__ == '__main__':
    main()
