#!/usr/bin/env python3
"""Converte o MP4 de referência em splash.png usando FFmpeg e Pillow."""
import io
from pathlib import Path
import subprocess

from PIL import Image, ImageChops

THEME = Path(__file__).resolve().parents[2] / "assets/plymouth/callas"
SOURCE = THEME / "Callas-OS-Alinhado-05-Sombra-profunda-Sem-Texto.mp4"
WIDTH, HEIGHT = 960, 720
FPS, FRAMES = 10, 50
PATCH_X, PATCH_WIDTH, COLUMNS = 560, 384, 5
MAX_BYTES = 4 * 1024 * 1024


def generate():
    raw = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(SOURCE), "-map", "0:v:0",
        "-vf", f"fps={FPS},scale={WIDTH}:{HEIGHT}:flags=lanczos",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ])
    frame_bytes = WIDTH * HEIGHT * 3
    if len(raw) != FRAMES * frame_bytes:
        raise ValueError(f"O vídeo deve gerar {FRAMES} quadros a {FPS} fps.")

    # A câmera não se move. Reutilize o primeiro quadro e sobreponha só
    # as mudanças da luz, do reflexo e da sinalização na faixa direita.
    region = (PATCH_X, 0, PATCH_X + PATCH_WIDTH, HEIGHT)
    base = Image.frombytes("RGB", (WIDTH, HEIGHT), raw[:frame_bytes])
    base_patch = base.crop(region)
    atlas = Image.new("RGBA", (PATCH_WIDTH * COLUMNS, HEIGHT * (1 + FRAMES // COLUMNS)))
    atlas.paste(base, (0, 0))
    transparent = Image.new("RGB", base_patch.size)
    opacity = [min(255, max(0, (delta - 3) * 64)) for delta in range(256)]
    mask = [0] + [255] * 255
    for index in range(FRAMES):
        offset = index * frame_bytes
        frame = Image.frombytes("RGB", base.size, raw[offset:offset + frame_bytes])
        patch = frame.crop(region)
        red, green, blue = ImageChops.difference(base_patch, patch).split()
        alpha = ImageChops.lighter(ImageChops.lighter(red, green), blue).point(opacity)
        patch = Image.composite(patch, transparent, alpha.point(mask))
        patch.putalpha(alpha)
        atlas.paste(patch, (index % COLUMNS * PATCH_WIDTH, (1 + index // COLUMNS) * HEIGHT))

    output = io.BytesIO()
    atlas.save(output, format="PNG", optimize=True)
    data = output.getvalue()
    if len(data) > MAX_BYTES:
        raise ValueError(f"splash.png excede o limite de download ({len(data)} bytes).")
    (THEME / "splash.png").write_bytes(data)


if __name__ == "__main__":
    generate()
