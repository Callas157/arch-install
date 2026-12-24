#!/usr/bin/python3
"""Refaz o pacote determinístico que a Central instala."""
import gzip
import io
from pathlib import Path
import tarfile

base = Path(__file__).resolve().parent


def pacote():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as arquivo:
        for caminho in sorted((base / 'app').rglob('*')):
            if caminho.is_file() and '__pycache__' not in caminho.parts:
                conteudo = caminho.read_bytes()
                item = tarfile.TarInfo(str(caminho.relative_to(base)))
                item.size, item.mode, item.mtime = len(conteudo), 0o644, 0
                arquivo.addfile(item, io.BytesIO(conteudo))
    return gzip.compress(buffer.getvalue(), mtime=0)


if __name__ == '__main__':
    (base / 'callas-perifericos.tar.gz').write_bytes(pacote())
