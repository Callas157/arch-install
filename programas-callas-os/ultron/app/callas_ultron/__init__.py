"""Ultron para o Callas OS: um aplicativo de área de trabalho sobre o OpenUltron.

O OpenUltron (https://github.com/codeWithNitish01/OpenUltron, licença Apache 2.0) entra sem
alterações; este pacote importa o cérebro dele e ajusta por cima o que depende do Windows ou
do inglês. Tudo roda em um processo só, sem abrir porta na rede.
"""

import os
import shutil
from pathlib import Path

VERSION = '1.51.0'

_SETTINGS = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'callas-ultron'
# Tudo mora em uma pasta só, que a Central escolhe: Documentos/Ultron. O que tem milhares de arquivos fica em pastas
# ocultas dentro dela, para a busca do Plasma não perder tempo ali.
FOLDER = Path(os.environ.get('ULTRON_PASTA') or
              Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-ultron')
PROGRAM = FOLDER / 'Programa'
MODELS = FOLDER / 'Reconhecimento-de-voz'
CHANGER = FOLDER / 'Troca-de-voz'
VOICES = FOLDER / 'Vozes'
LOGS = FOLDER / 'Registros'
CONFIG = FOLDER / 'Memoria'  # o que ele lembra, o jeito dele e as escolhas da pessoa
KEYS = _SETTINGS / 'cloud-keys.env'  # a chave fica fora: quem copiar a pasta para outro lugar não leva a senha junto

# O OpenUltron lê estas escolhas ao ser importado.
os.environ['OPENJARVIS_HOME'] = str(CONFIG)
for name, value in {
    'ULTRON_PROVIDER': 'nvidia',
    'ULTRON_BRIEF_TIME': '',  # o resumo da manhã dele traz notícias da Índia
    'ULTRON_VOICE': 'pt-BR-AntonioNeural',
    'HF_HUB_DISABLE_TELEMETRY': '1',
    'HF_HOME': str(MODELS),
}.items():
    os.environ.setdefault(name, value)


def settle():
    """Cria as pastas e traz o que uma versão antiga guardava em outro lugar. Devolve o que contar à pessoa."""
    from . import copia
    text = copia.bring_back()  # antes de alguém abrir a memória
    for folder in (CONFIG, VOICES, LOGS):
        folder.mkdir(parents=True, exist_ok=True)
    CONFIG.chmod(0o700)
    if _SETTINGS.is_dir():
        for item in list(_SETTINGS.iterdir()):
            if item.name in ('cloud-keys.env', 'cloud-keys.novo', 'pasta', 'voltar'):
                continue
            if item.name == 'vozes':
                for voice in item.iterdir():
                    if not (VOICES / voice.name).exists():
                        shutil.move(voice, VOICES / voice.name)
                shutil.rmtree(item, ignore_errors=True)
            elif item.suffix in ('.log', '.1'):
                item.unlink()
            elif not (CONFIG / item.name).exists():
                shutil.move(item, CONFIG / item.name)
    link = CONFIG / KEYS.name  # o OpenUltron procura a chave ao lado da memória
    if not link.is_symlink():
        link.unlink(missing_ok=True)
        link.symlink_to(KEYS)
    return text


def read_key(which='NVIDIA_API_KEY'):
    try:
        for line in KEYS.read_text(encoding='utf-8').splitlines():
            name, found, value = line.partition('=')
            if found and name.strip() == which:
                return value.strip().strip('"\'')
    except OSError:
        pass
    return ''


def save_key(value, which='NVIDIA_API_KEY'):
    """Só este usuário lê o arquivo, desde o primeiro instante."""
    KEYS.parent.mkdir(parents=True, exist_ok=True)
    others = []
    if KEYS.is_file():
        others = [line for line in KEYS.read_text(encoding='utf-8').splitlines()
                  if line.partition('=')[0].strip() != which]
    temporary = KEYS.with_suffix('.novo')
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w', encoding='utf-8') as out:
        out.write('\n'.join([*others, *([which + '=' + value] if value else [])]) + '\n')
    temporary.replace(KEYS)


# Os programas que ele abre e os comandos que roda não herdam nem a chave nem as bibliotecas dele.
for name in ('NVIDIA_API_KEY', 'GROQ_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'OPENROUTER_API_KEY', 'DEEPSEEK_API_KEY', 'XAI_API_KEY', 'ZAI_API_KEY', 'OPENCODE_API_KEY', 'MISTRAL_API_KEY', 'CEREBRAS_API_KEY', 'COHERE_API_KEY', 'PYTHONPATH', 'ULTRON_PASTA'):
    os.environ.pop(name, None)
