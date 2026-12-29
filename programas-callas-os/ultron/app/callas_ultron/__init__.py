"""Ultron para o Callas OS: um aplicativo de área de trabalho sobre o OpenUltron.

O OpenUltron (https://github.com/codeWithNitish01/OpenUltron, licença Apache 2.0) entra sem
alterações; este pacote importa o cérebro dele e ajusta por cima o que depende do Windows ou
do inglês. Tudo roda em um processo só, sem abrir porta na rede.
"""

import os
from pathlib import Path

VERSION = '1.0.0'

CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'callas-ultron'
DATA = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-ultron'
KEYS = CONFIG / 'cloud-keys.env'
VOICES = CONFIG / 'vozes'

# O OpenUltron lê estas escolhas ao ser importado.
os.environ['OPENJARVIS_HOME'] = str(CONFIG)
for name, value in {
    'ULTRON_PROVIDER': 'nvidia',
    'ULTRON_BRIEF_TIME': '',  # o resumo da manhã dele traz notícias da Índia
    'ULTRON_VOICE': 'pt-BR-AntonioNeural',
    'HF_HUB_DISABLE_TELEMETRY': '1',
    'HF_HOME': str(DATA / 'modelos'),  # tudo na mesma pasta: desinstalar libera o disco
}.items():
    os.environ.setdefault(name, value)


def read_key():
    try:
        for line in KEYS.read_text(encoding='utf-8').splitlines():
            name, found, value = line.partition('=')
            if found and name.strip() == 'NVIDIA_API_KEY':
                return value.strip().strip('"\'')
    except OSError:
        pass
    return ''


def save_key(value):
    """Só este usuário lê o arquivo, desde o primeiro instante."""
    CONFIG.mkdir(parents=True, exist_ok=True)
    others = []
    if KEYS.is_file():
        others = [line for line in KEYS.read_text(encoding='utf-8').splitlines()
                  if line.partition('=')[0].strip() != 'NVIDIA_API_KEY']
    temporary = KEYS.with_suffix('.novo')
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as out:
        out.write('\n'.join([*others, *(['NVIDIA_API_KEY=' + value] if value else [])]) + '\n')
    temporary.replace(KEYS)
    if value:
        os.environ['NVIDIA_API_KEY'] = value
    else:
        os.environ.pop('NVIDIA_API_KEY', None)


if key := read_key():
    os.environ['NVIDIA_API_KEY'] = key
