#!/usr/bin/python3
"""Refaz o pacote determinístico que a Central instala. Uso: empacotar.py [pasta do OpenUltron]

Sem a pasta, baixa o OpenUltron no commit fixado."""
import gzip
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

COMMIT = 'a0a112fea928fd486051dd5a2f3d97886caa6201'
base = Path(__file__).resolve().parent


def arquivos(openultron):
    for caminho in sorted((base / 'app').rglob('*')):
        if caminho.is_file() and '__pycache__' not in caminho.parts:
            yield str(caminho.relative_to(base)), caminho
    # Só o código: sem as animações, a página e o que é do Windows.
    for caminho in sorted((openultron / 'src/ultron').rglob('*')):
        if caminho.is_file() and caminho.suffix in ('.py', '.json', '.toml', '.md') and '__pycache__' not in caminho.parts:
            yield 'app/openultron/' + str(caminho.relative_to(openultron / 'src')), caminho
    for nome in ('LICENSE', 'NOTICE'):
        yield 'app/openultron/' + nome, openultron / nome


def pacote(openultron):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w', format=tarfile.PAX_FORMAT) as arquivo:
        for nome, caminho in arquivos(openultron):
            conteudo = caminho.read_bytes()
            item = tarfile.TarInfo(nome)
            item.size, item.mode, item.mtime = len(conteudo), 0o644, 0
            arquivo.addfile(item, io.BytesIO(conteudo))
    return gzip.compress(buffer.getvalue(), mtime=0)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as rascunho:
        pasta = Path(sys.argv[1] if len(sys.argv) > 1 else rascunho).resolve()
        if len(sys.argv) < 2:
            for comando in (['init', '-q'], ['fetch', '-q', '--depth=1', 'https://github.com/codeWithNitish01/OpenUltron', COMMIT],
                            ['checkout', '-q', 'FETCH_HEAD']):
                subprocess.run(['git', '-C', str(pasta), *comando], check=True)
        atual = subprocess.run(['git', '-C', str(pasta), 'rev-parse', 'HEAD'], check=True, capture_output=True, text=True).stdout.strip()
        if atual != COMMIT:
            sys.exit(f'O OpenUltron está no commit {atual}; o fixado é {COMMIT}.')
        (base / 'callas-ultron.tar.gz').write_bytes(pacote(pasta))
