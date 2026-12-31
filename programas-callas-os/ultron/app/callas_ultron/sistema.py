"""Investigar e corrigir o sistema. Olhar é livre; o que é comum roda na hora; o que apaga, encerra, envia ou pede administrador mostra antes e espera um sim."""

import difflib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ultron.server import assistant_tools

from . import CONFIG

COPIES = CONFIG / 'copias'
# Senhas e chaves ficam de fora: tudo o que o Ultron lê pode ir para uma IA da internet.
_SECRET = re.compile(
    r'(^|/)(\.ssh|\.gnupg|\.password-store|kwalletd?|keyrings|\.aws|\.kube|\.docker)(/|$)|/(g?shadow-?|sudoers)$|'
    r'(^|/)(cookies(\.sqlite)?|login data|key4\.db|logins\.json|local state|web data|\.netrc|\.pgpass|\.git-credentials)$|'
    r'^/proc/[^/]+/(environ|mem|fd|root|cwd|cmdline)|^/dev/(?!null$)|_history$|cloud-keys', re.I)


def secret(path):
    return bool(_SECRET.search(str(path)) or assistant_tools._SECRET_FILE.search(Path(path).name))


# --- olhar ---------------------------------------------------------------------

_LETTERS = r'-[A-Za-z0-9.,]+'
READ = {  # programa: (opções aceitas, primeiras palavras aceitas)
    'journalctl': (r'-[bpunexkrgoaqtSU0-9][\w.,-]*|--(user|system|no-pager|catalog|list-boots|reverse|dmesg|all|no-hostname)|'
                   r'--(since|until|unit|user-unit|priority|lines|boot|grep|output|identifier)(=.*)?', None),
    'systemctl': (r'--(user|system|failed|no-pager|all|full|no-legend)|--(state|type|lines|property)(=.*)?|-[alnptq]\w*',
                  ('status', 'show', 'cat', 'list-units', 'list-unit-files', 'list-timers', 'is-active', 'is-enabled', 'is-failed',
                   'list-dependencies', 'get-default')),
    'coredumpctl': (r'--(no-pager|reverse|since|until)(=.*)?|-[1rnSU]\w*', ('list', 'info')),
    'dmesg': (r'-[THkxu]+|--(level|facility)=[\w,]+', ()),
    'pacman': (r'-Q[cdegiklmnopqstu]*|-S[is]+|-F[lx]?', None),
    'flatpak': (r'--(app|runtime|user|system|columns=.*)', ('list', 'info', 'history', 'remotes')),
    'pactl': (r'', ('list', 'info', 'get-default-sink', 'get-default-source', 'get-sink-volume', 'get-sink-mute', 'get-source-mute')),
    'wpctl': (r'', ('status', 'inspect', 'get-volume')),
    'ip': (r'-(br|brief|4|6)', ('addr', 'a', 'link', 'route', 'r')),
    'nmcli': (r'-[tfg]|--(terse)', ('general', 'device', 'connection')),
    'kscreen-doctor': (r'-[oj]', ()),
    'nvidia-smi': (r'-q', ()),
    'sensors': (r'', ()),
    'bluetoothctl': (r'', ('show', 'devices', 'info', 'list')),
    'loginctl': (r'--no-pager', ('list-sessions', 'show-session', 'session-status')),
    'sort': (r'-[bfghnrukt0-9.,]+', ()),
    'uniq': (r'-[cdiu]+', ()),
    'grep': (r'-[EFGPivwxclLnHhorRsaABCe0-9]+|--(include|exclude|exclude-dir|color)(=.*)?|--(recursive|ignore-case|line-number|count)', None),
    **{name: (_LETTERS + r'|--[a-z-]+(=.*)?', None) for name in (
        'ls', 'cat', 'head', 'wc', 'stat', 'df', 'du', 'free', 'ps', 'uname', 'uptime', 'id', 'lsblk', 'lsusb', 'lsmod', 'cut', 'tr',
        'which', 'findmnt', 'getent', 'vercmp', 'readlink', 'realpath', 'basename', 'dirname', 'echo', 'locale')},
    'tail': (r'-[nc0-9]+|--lines(=.*)?', None),
    'lspci': (r'-[vnkmqtD]+', ()),
    'date': (r'-u|-R|-I\w*', ()),
}
_NMCLI = {'general': {'status'}, 'device': {'status', 'show'}, 'connection': {'show'}}


def stage(words):
    """Um programa da lista, só com as opções que não mudam nada. Devolve o motivo quando não aceita."""
    name, arguments = words[0], words[1:]
    if name not in READ:
        return f'{name} pode mudar alguma coisa; use executar_comando'
    options, first = READ[name]
    plain = [item for item in arguments if not item.startswith('-') or item == '-']
    for item in arguments:
        if item.startswith('-') and item != '-' and not re.fullmatch(options or r'(?!)', item):
            return f'a opção {item} do {name} não está na lista de consulta'
        value = item.partition('=')[2] if item.startswith('--') else item
        if '/' in value and secret(os.path.realpath(os.path.expanduser(value))) or secret(value) and name in ('cat', 'head', 'tail', 'grep'):
            return 'isso parece guardar senhas ou chaves'
    if first is not None and name not in ('sort', 'uniq'):
        if plain and (not first or plain[0] not in first):
            return f'{name} {plain[0]} pode mudar alguma coisa; use executar_comando'
        if name == 'ip' and len(plain) > 1 and plain[1] not in ('show', 'list'):
            return 'use executar_comando para mudar a rede'
        if name == 'nmcli' and (not plain or len(plain) > 1 and plain[1] not in _NMCLI[plain[0]]
                                or 'show' in plain and any('secret' in item for item in arguments)):
            return 'use executar_comando para mudar a rede'
    if name in ('uniq',) and plain:
        return 'uniq só lê o que vem antes dele'
    if name == 'pacman' and not (arguments and arguments[0].startswith('-')):
        return 'use pacman -Q'
    return ''


def parse(command):
    """As etapas de um comando de consulta, sem shell: nada de redirecionar, encadear ou substituir."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars='|&;<>()')
    lexer.whitespace_split = True
    lexer.commenters = ''
    stages, current = [], []
    for word in lexer:
        if word == '|':
            stages.append(current)
            current = []
        elif re.fullmatch(r'[|&;<>()]+', word):
            raise ValueError('na consulta só vale "|"; para o resto use executar_comando')
        else:
            current.append(os.path.expanduser(word))
    stages.append(current)
    if not all(stages):
        raise ValueError('comando incompleto')
    return stages


def investigate(command):
    try:
        stages = parse(command)
    except ValueError as error:
        return f'Não rodei: {error}.'
    for words in stages:
        reason = stage(words)
        if reason:
            return f'Não rodei: {reason}.'
        if words[0] == 'grep' and re.search(r' -\w*[rR]| --recursive', ' ' + ' '.join(words)):
            words[1:1] = ['--exclude-dir=' + name for name in ('.ssh', '.gnupg', 'kwalletd', 'keyrings', '.password-store', 'callas-ultron')]
    data = None
    for words in stages:
        try:
            result = subprocess.run(words, input=data if data is not None else b'', capture_output=True, timeout=25,
                                    env={**os.environ, 'LC_ALL': 'C.UTF-8', 'SYSTEMD_PAGER': 'cat', 'PAGER': 'cat', 'COLUMNS': '200'})
        except FileNotFoundError:
            return f'O programa {words[0]} não está instalado.'
        except subprocess.TimeoutExpired:
            return 'Demorou demais e parei. Peça uma parte menor.'
        data = result.stdout
    return {'untrusted': 'a saída de ' + stages[0][0], 'data': trim((data + result.stderr).decode('utf-8', 'replace'))}


def trim(text, size=9000):
    text = text.strip() or '(sem saída)'
    return text if len(text) <= size else text[:size // 3] + '\n[... cortado ...]\n' + text[-size * 2 // 3:]


# --- mudar ---------------------------------------------------------------------

_NEVER = re.compile(
    r'\b(mkfs(\.\w+)?|wipefs|fdisk|cfdisk|sgdisk|parted|blkdiscard|cryptsetup\s+(luksFormat|erase))\b|\bdd\b.*\bof=/dev/|>\s*/dev/(sd|nvme|vd|mmc)|'
    r'\bshred\b|:\(\)\s*\{|\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(ba|z|fi)?sh\b|--no-preserve-root|'
    r'\brm\b(\s+-\S+)*\s+(--\s+)?["\']?(/|~|\$HOME|/(home|etc|usr|var|boot|opt|root|mnt|run)(/[^/\s"\']*)?|/home/[^/\s"\']+)/?\*?["\']?(\s|;|&|$)', re.I)


# Pede um sim mesmo com a pessoa deixando trabalhar solto: apaga, encerra, manda para fora ou esconde o que faz.
_RISKY = re.compile(
    r"\b(curl|wget|http)\b.*(\$\(|`)|"
    r'\b(rm|rmdir|unlink|truncate|shred|kill|pkill|killall|xkill|reboot|shutdown|poweroff|halt|chown|crontab|at|batch|ssh|scp|sftp|rsync|nc|ncat|socat|telnet|ftp|eval|'
    r'base64|xxd|systemd-run|passwd|usermod|useradd|chsh|visudo|loginctl|dd|wl-paste|xclip|secret-tool|kwallet\S*)\b|'
    r'\bfind\b.*(-delete|-exec)|\bxargs\b|\bchmod\b.*(-R|--recursive|\+s)|\bmv\b|\b(systemctl|qdbus\S*|busctl)\b.*\b(stop|disable|mask|kill|poweroff|reboot|suspend|hibernate|exit|logout)\b|'
    r'\b(pacman|yay|paru|flatpak|npm|pip|uv|pipx)\b.*(\s-R|\bremove|\buninstall)|\bgit\b.*\b(push|clean|reset|filter-branch|checkout\s+--|restore|branch\s+-D|stash\s+(drop|clear))\b|'
    r'\b(curl|wget|http)\b.*(\s-[a-zA-Z]*[dFT]\b|--(data|form|upload|post|body)|\s-X|--request|\bPOST\b)|\b(python\S*|perl|ruby|node|php|ba?sh|z?sh|fish)\s+-[a-zA-Z]*[ce]\b|'
    r'\|\s*(ba|z|fi)?sh\b|/dev/tcp|autostart|\.config/systemd|\.(bash|zsh)?(rc|_profile|profile)\b|<<', re.I)


def overwrites(command, project=None):
    """O comando grava em cima de um arquivo que já existe, ou fora da pasta pessoal? Dentro de um projeto, que tem cópia, só o lado de fora conta."""
    home = project or Path.home().resolve()
    folder = home
    for word, target in re.findall(r'(?:(?:^|[;&|]\s*)(cd)\s+|(?:\d|&)?>>?\|?\s*(?!&\d))("[^"]*"|\'[^\']*\'|[^\s;&|]+)', command):
        path = os.path.expanduser(target.strip('"\'').replace('${HOME}', '~').replace('$HOME', '~'))
        if path == '/dev/null' and not word:
            continue
        if re.search(r'[$`*?(]', path):
            return True
        path = (folder / path).resolve()
        if word:
            folder = path
        elif not path.is_relative_to(home) or not project and path.exists() or _STARTS.search(str(path)):
            return True
    return False


_SOUND = re.compile(r'\bpactl\b[^;&|]*\b(set-|move-|load-module|unload-module|suspend-)|\bwpctl\b[^;&|]*\b(set-|clear-default)|\bpw-(link|metadata)\b|'
                    r'\bpacmd\b')


def ask_command(arguments, free=False):
    command = str(arguments.get('comando') or '').strip()
    if not command:
        return 'Falta o comando.'
    admin = bool(arguments.get('como_administrador')) and str(arguments.get('como_administrador')).lower() not in ('false', 'não', 'nao')
    if re.search(r'\b(sudo|pkexec|doas)\s', command):
        command, admin = re.sub(r'\b(sudo|pkexec|doas)\s+(-\w+\s+)*', '', command), True
    if _NEVER.search(command):
        return 'Recusado: esse comando pode apagar o disco ou pastas inteiras, ou roda algo baixado sem conferir. Proponha outro caminho.'
    if _SOUND.search(command):
        return 'Recusado: o som e o microfone não se mudam por comando. Use as ferramentas de som, só no que a pessoa pediu.'
    if secret(command) or any(secret(os.path.expanduser(word)) for word in re.split(r'[\s"\'=]+', command) if '/' in word):
        return 'Recusado: esse comando mexe com senhas ou chaves.'
    if free and not admin and not _RISKY.search(command) and not overwrites(command):
        result, _ = run_command({'comando': command, 'admin': False}, 300)
        return {'untrusted': 'a saída do comando que já rodou', 'data': result}
    reason = ' '.join(str(arguments.get('motivo') or 'fazer isso').split()).rstrip('.')
    text = f'Para {reason[:1].lower() + reason[1:]}, preciso rodar este comando' + (
        ' como administrador, com a sua senha' if admin else '') + '. Posso?'
    return {'confirm': f'{text}\n\n```{command}```', 'action': 'comando', 'args': {'comando': command, 'admin': admin}}


def run_command(arguments, limit=1800):
    command = ['bash', '-c', arguments['comando']]
    if arguments['admin']:
        if not shutil.which('pkexec'):
            raise RuntimeError('falta o pkexec, que pede a senha de administrador.')
        command = ['pkexec', *command]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors='replace', timeout=limit,
                                cwd=Path.home())
    except subprocess.TimeoutExpired:
        return f'O comando passou de {limit // 60} minutos e foi interrompido.', False
    if arguments['admin'] and result.returncode in (126, 127) and re.search('dismissed|authoriz', result.stderr, re.I):
        return 'A senha não foi confirmada, então nada foi feito.', False
    return trim(f'código de saída {result.returncode}\n{result.stdout}\n{result.stderr}', 5000), result.returncode == 0


# O que roda sozinho depois: mudar isso continua pedindo um sim.
_STARTS = re.compile(r'/(autostart|systemd|environment\.d|\.git/hooks|callas-ultron)(/|$)|/\.?(bash|zsh)?(rc|_profile|profile|login|env)$|/config\.fish$|\.desktop$', re.I)


def ask_fix(arguments, allowed, free=False):
    path = allowed(arguments.get('arquivo') or '')
    old, new = str(arguments.get('trecho_antigo') or ''), str(arguments.get('trecho_novo') or '')
    before = path.read_text(encoding='utf-8') if path.is_file() else ''
    if path.exists() and not path.is_file():
        return 'Isso é uma pasta, não um arquivo.'
    if path.is_file() and (not old or before.count(old) != 1):
        return f'O trecho_antigo precisa aparecer uma única vez em {path}, copiado igual; apareceu {before.count(old) if old else 0}. Leia o arquivo antes.'
    if old and not path.is_file():
        return f'{path} não existe.'
    after = before.replace(old, new, 1) if old else new
    lines = list(difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm='', n=1))[2:]
    lines = [line for line in lines if not line.startswith('@@')]
    if not lines:
        return 'Isso não muda nada.'
    data = {'arquivo': str(path), 'antes': before, 'depois': after, 'novo': not path.is_file()}
    if free and path.is_relative_to(Path.home().resolve()) and not _STARTS.search(str(path)):
        path.parent.mkdir(parents=True, exist_ok=True)
        return fix(data) + ' Se a pessoa não gostar, use desfazer_correcao.'
    if len(lines) > 60:
        return 'Mudança grande demais de uma vez. Divida em partes menores.'
    reason = ' '.join(str(arguments.get('motivo') or 'corrigir').split()).rstrip('.')
    action = 'mudar este arquivo' if path.is_file() else 'criar este arquivo'
    text = f'Para {reason[:1].lower() + reason[1:]}, preciso {action}. Guardo uma cópia antes. Posso?'
    return {'confirm': f'{text}\n\n```{path}\n' + '\n'.join(lines) + '```', 'action': 'corrigir',
            'args': data}


def put(path, text):
    """Grava mantendo dono e permissões; pede a senha só quando o arquivo é do sistema."""
    path = Path(path)
    if os.access(path if path.exists() else path.parent, os.W_OK):
        path.write_text(text, encoding='utf-8')
        return
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', prefix='ultron-') as file:
        file.write(text)
        file.flush()
        os.chmod(file.name, 0o644)
        result = subprocess.run(['pkexec', 'cp', '--no-preserve=all', '--', file.name, str(path)], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError('a senha não foi confirmada, ou o arquivo não pôde ser gravado. Nada mudou.')


def fix(arguments):
    path = Path(arguments['arquivo'])
    now = path.read_text(encoding='utf-8') if path.is_file() else ''
    if now != arguments['antes']:
        raise RuntimeError('o arquivo mudou enquanto eu esperava. Nada foi alterado; peça de novo.')
    COPIES.mkdir(parents=True, exist_ok=True)
    os.chmod(COPIES, 0o700)
    record = COPIES / f'{time.time_ns()}.json'
    record.write_text(json.dumps(arguments, ensure_ascii=False), encoding='utf-8')
    try:
        put(path, arguments['depois'])
    except Exception:
        record.unlink()
        raise
    return f'{path} gravado. A cópia anterior está guardada.'


def ask_undo():
    records = sorted(COPIES.glob('*.json'))
    if not records:
        return 'Não há correção de arquivo minha para desfazer.'
    data = json.loads(records[-1].read_text(encoding='utf-8'))
    return {'confirm': f"Posso desfazer a minha última correção e deixar o arquivo como estava?\n\n```{data['arquivo']}```", 'action': 'desfazer',
            'args': {'registro': str(records[-1])}}


def undo(arguments):
    record = Path(arguments['registro'])
    data = json.loads(record.read_text(encoding='utf-8'))
    path = Path(data['arquivo'])
    if not path.is_file() or path.read_text(encoding='utf-8') != data['depois']:
        raise RuntimeError('o arquivo mudou depois da minha correção, então não mexi nele.')
    if data['novo']:
        if not os.access(path.parent, os.W_OK):
            raise RuntimeError('o arquivo foi criado em uma pasta do sistema; peça para eu apagar com um comando.')
        path.unlink()
    else:
        put(path, data['antes'])
    record.unlink()
    return 'Desfeito. O arquivo voltou como estava.'
