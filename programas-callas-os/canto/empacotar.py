#!/usr/bin/python3
"""Compila a Central IA e refaz o pacote determinístico que a Central instala."""
import gzip
import io
import os
from pathlib import Path
import re
import subprocess
import tarfile

base = Path(__file__).resolve().parent


def pacote():
    versao = re.search(r'^version = "(.+)"', (base / 'Cargo.toml').read_text(encoding='utf-8'), re.M)[1]
    itens = {'callas-canto': (base / 'target/release/callas-canto').read_bytes(), 'VERSION': (versao + '\n').encode(),
             'callas-canto.svg': (base / 'callas-canto.svg').read_bytes(), 'novidades.json': (base / 'novidades.json').read_bytes(), 'fontes-OFL.txt': (base / 'fontes/OFL.txt').read_bytes()}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w') as tar:
        for nome, dados in sorted(itens.items()):
            item = tarfile.TarInfo('app/' + nome)
            item.size, item.mode = len(dados), 0o755 if nome == 'callas-canto' else 0o644
            tar.addfile(item, io.BytesIO(dados))
    return gzip.compress(buffer.getvalue(), 9, mtime=0)


if __name__ == '__main__':
    # Sem o caminho da pasta de quem compilou dentro do programa, no Rust e no C++ do Whisper.
    casa = str(Path.home())
    troca = f'-ffile-prefix-map={casa}=/casa -ffile-prefix-map={base}=/canto'
    ambiente = {**os.environ, 'CFLAGS': troca, 'CXXFLAGS': troca}
    subprocess.run(['cargo', 'build', '--release', '--locked', '--config', f'build.rustflags=["--remap-path-prefix={casa}=/casa", "--remap-path-prefix={base}=/canto"]'],
                   cwd=base, check=True, env=ambiente)
    simbolos = subprocess.run(['objdump', '-T', base / 'target/release/callas-canto'], capture_output=True, text=True, check=True).stdout
    novos = [linha for linha in simbolos.splitlines() if ' w ' not in linha
             and any(int(n) > 39 for n in re.findall(r'GLIBC_2\.(\d+)', linha))]
    if novos:
        raise SystemExit('Não abriria em Fedora, Debian e Ubuntu atuais:\n' + '\n'.join(novos))
    destino = base / 'callas-canto.tar.gz'
    destino.write_bytes(pacote())
    print(f'{destino.name}: {destino.stat().st_size / 1e6:.1f} MB')
