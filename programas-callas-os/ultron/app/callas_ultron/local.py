"""A inteligência deste computador: o modelo Qwen 3.5 (Apache 2.0) no llama.cpp (MIT), sem internet e sem limite.

Ela usa a placa de vídeo só quando há folga. Jogo pesado, ou memória curta, a deixa desligada: quem responde é a nuvem.
"""

import ctypes
import hashlib
import io
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tarfile
import threading
import time
from pathlib import Path

import httpx

from . import FOLDER, LOGS, baixados

log = logging.getLogger('ultron.callas')
HOME = FOLDER / 'IA-local'
ENGINE = HOME / '.motor'
LOCK_FILE = Path(__file__).with_name('motor-local.txt')
QWEN = 'https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/'
MODEL = {'name': 'Qwen3.5-9B-Q4_K_M.gguf', 'size': 5680522464,
         'sha256': '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8', 'url': QWEN + 'Qwen3.5-9B-Q4_K_M.gguf'}
# Os olhos dela: com este arquivo ela vê a tela, e a foto não sai do computador.
EYES = {'name': 'Qwen3.5-9B-mmproj-F16.gguf', 'size': 918166080,
        'sha256': 'f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f', 'url': QWEN + 'mmproj-F16.gguf'}
# A de até a 1.28, menor. Continua valendo enquanto a nova não termina de baixar, e depois sai do disco.
SMALL = ('Qwen3.5-4B-Q4_K_M.gguf', 'Qwen3.5-4B-mmproj-F16.gguf')
MAMBA = ('https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.10.0-1.tar.bz2',
         'ac4e93e4e20c41525042e7c789efc6a3a615a954dfed52afebe83ddafe4199ad')
ENGINE_SIZE = 210_000_000  # o motor, somado no conda-forge
NEEDS = 4.5 * 2**30    # o mínimo livre na placa para valer a pena; o que não couber nela roda no processador
ALL = 8.4 * 2**30      # com isto livre a maior cabe inteira na placa, já contando a parte que enxerga
VOICE = 4.5 * 2**30    # o que fica reservado para a voz copiada, que também roda na placa
CARD = 7.5 * 2**30     # placas menores ficam com a nuvem
HEAVY = 1.2 * 2**30    # um programa que usa mais que isto na placa é um jogo pesado
HEAVY_RAM = 4 * 2**30  # um jogo marcado que usa isto de RAM continua pesado, mesmo que a placa não conte
SETTLE = 60            # um jogo que acabou de abrir ainda está crescendo
ROOM = 8 * 2**30       # sem isto livre, a IA daqui não sobe: ela mais o jogo fecham o que a pessoa está usando
IDLE = 900
WARM = 60              # quanto esperar pela leitura do começo da conversa
# O que fica sempre aberto na área de trabalho e não é jogo.
DESKTOP = re.compile(r'(kwin\w*|plasmashell|xwayland|xorg|sddm\w*|krunner|dolphin|brave|chrome|chromium|firefox|zen|discord\w*|vesktop|steam|steamwebhelper|'
                     r'spotify|obs|code|electron|konsole|mpv|vlc|smartvideo\w*|callas\w*|python[\d.]*|llama-server)', re.I)
LAUNCHERS = re.compile(r'(epicgameslauncher|epicwebhelper|eossdk\w*|battle\.net|agent|steam|steamwebhelper|services|explorer|winedevice|plugplay|svchost|rpcss|'
                       r'tabtip|conhost|start|unrealcefsubprocess|galaxyclient\w*|eadesktop|eabackgroundservice)(\.exe)?', re.I)

opening = lambda: None  # noqa: E731 -- o começo de toda conversa, para ela já deixar lido
notify = lambda text: None  # noqa: E731 -- o aplicativo troca pelo andamento na janela
reserve = lambda: 0  # noqa: E731 -- quanto da placa outro programa dele ainda vai pedir
_lock = threading.RLock()
_state = {'process': None, 'port': 0, 'key': '', 'ready': False, 'used': 0.0, 'busy': False, 'games': {}, 'checked': 0.0, 'why': '', 'failed': 0.0}


# --- a placa e os jogos -------------------------------------------------------------


class _Process(ctypes.Structure):
    _fields_ = [('pid', ctypes.c_uint), ('memory', ctypes.c_ulonglong), ('gpu', ctypes.c_uint), ('compute', ctypes.c_uint)]


class _Memory(ctypes.Structure):
    _fields_ = [('total', ctypes.c_ulonglong), ('free', ctypes.c_ulonglong), ('used', ctypes.c_ulonglong)]


_nvml = None


def nvidia():
    global _nvml
    if _nvml is None:
        try:
            library, card = ctypes.CDLL('libnvidia-ml.so.1'), ctypes.c_void_p()
            good = library.nvmlInit_v2() == 0 and library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)) == 0
            _nvml = (library, card) if good else ()
        except (OSError, AttributeError):
            _nvml = ()
    return _nvml


def card():
    """(memória total, memória livre) da placa de vídeo, ou None."""
    if found := nvidia():
        memory = _Memory()
        if found[0].nvmlDeviceGetMemoryInfo(found[1], ctypes.byref(memory)) == 0:
            return memory.total, memory.free
    sizes = []
    for path in Path('/sys/class/drm').glob('card*/device/mem_info_vram_total'):
        try:
            total = int(path.read_text())
            sizes.append((total, total - int(path.with_name('mem_info_vram_used').read_text())))
        except (OSError, ValueError):
            continue
    return max(sizes, default=None)


def on_card():
    """Quanto cada programa usa da placa: {pid: bytes}. Vazio quando a placa não conta."""
    found, usage = nvidia(), {}
    if not found:
        return usage
    for name in ('nvmlDeviceGetGraphicsRunningProcesses_v3', 'nvmlDeviceGetComputeRunningProcesses_v3'):
        count, items = ctypes.c_uint(256), (_Process * 256)()
        try:
            if getattr(found[0], name)(found[1], ctypes.byref(count), items) == 0:
                for item in items[:count.value]:
                    if item.memory < 2**60:  # o valor que não existe vem como um número enorme
                        usage[item.pid] = max(usage.get(item.pid, 0), item.memory)
        except AttributeError:
            continue
    return usage


def name_of(pid):
    try:
        parts = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
    except OSError:
        return ''
    for part in parts[:4]:  # no Proton, o jogo vem depois dos programas que o abrem
        text = part.decode(errors='replace')
        if text.lower().endswith('.exe'):
            return re.split(r'[\\/]', text)[-1]
    return re.split(r'[\\/]', parts[0].decode(errors='replace'))[-1].split(' ')[0]


def memory_free():
    """RAM que o Linux ainda pode entregar, em bytes."""
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def rss_of(pid):
    """Memória que este processo está usando de verdade, em bytes."""
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return 0
    return 0


def games():
    """Os jogos abertos: {pid: nome}. A Steam, o Heroic e o Lutris marcam os deles; os do Windows terminam em .exe."""
    found, mine = {}, os.getuid()
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid != mine:
                continue
            name = name_of(path.name)
            marks = (path / 'environ').read_bytes()
        except OSError:
            continue
        marked = re.search(rb'(?:^|\0)(SteamAppId=[1-9]|HEROIC_APP_NAME=.|LUTRIS_GAME_UUID=.)', marks)
        if name and (marked or name.lower().endswith('.exe')) and not LAUNCHERS.fullmatch(name) and not re.fullmatch(
                r'(ba|z|da)?sh|reaper|python[\d.]*|proton|wine\w*(-preloader)?|pressure-vessel.*|pv-.*|srt-.*|steam-launch.*|bwrap|gamemoderun|mangohud|env', name):
            found[int(path.name)] = name
    return found


def heavy_game():
    """O jogo pesado aberto agora, ou ''. Na dúvida, a placa é do jogo."""
    now, usage, open_games = time.time(), on_card(), games()
    seen = _state['games'] = {pid: _state['games'].get(pid, now) for pid in open_games}
    own = _state['process'].pid if _state['process'] else 0
    for pid, memory in usage.items():
        name = open_games.get(pid) or name_of(pid)
        if memory >= HEAVY and pid not in (own, os.getpid()) and not DESKTOP.fullmatch(name):
            return re.sub(r'\.exe$', '', name, flags=re.I) or 'um jogo'
    for pid, name in open_games.items():
        # Jogo que já enche a RAM continua pesado o tempo todo, mesmo que a placa não conte ele.
        if rss_of(pid) >= HEAVY_RAM or not usage or now - seen[pid] < SETTLE:
            return re.sub(r'\.exe$', '', name, flags=re.I)
    return ''


def blocked():
    """Por que ela não pode usar a placa agora, em uma frase; '' quando pode. Barato: vale por 3 segundos."""
    if not installed():
        return ''
    if time.time() - _state['checked'] > 3:
        _state['checked'] = time.time()
        game = heavy_game()
        space = card()
        running = _state['process'] is not None
        free = memory_free()
        if game:
            why = f'A IA deste computador está fora da placa de vídeo por causa do jogo ({game}).'
        elif (not running and free < ROOM) or (running and free < 2 * 2**30):
            why = 'A memória do computador está curta. A IA daqui fica desligada para não fechar o que você está usando.'
        elif running or space and space[1] >= NEEDS:
            why = ''
        else:
            why = 'A placa de vídeo está sem espaço para a IA deste computador agora.'
        _state['why'] = why
    return _state['why']


# --- ligar e desligar ------------------------------------------------------------------


def fits():
    """Esta placa aguenta?"""
    space = card()
    return bool(space) and space[0] >= CARD


def model_file():
    return HOME / MODEL['name'] if (HOME / MODEL['name']).is_file() else HOME / SMALL[0]


def eyes_file():
    return HOME / (EYES['name'] if model_file().name == MODEL['name'] else SMALL[1])


def installed():
    return (HOME / 'pronta').is_file() and model_file().is_file() and (ENGINE / 'bin/llama-server').is_file()


def sees():
    return installed() and eyes_file().is_file()


def layers(free, size):
    """Quantas camadas do modelo vão para a placa. O resto roda no processador, usando a memória do computador."""
    if free >= ALL:
        return 99
    return max(0, min(33, int((free - 2.8 * 2**30) / (size / 33))))


def look(picture, prompt, timeout=40):
    """O que ela vê na foto (JPEG em base64). RuntimeError com o motivo quando não dá."""
    if not installed():
        raise RuntimeError('Para ver a tela preciso da IA deste computador. Baixe em Inteligências.')
    if not sees():
        raise RuntimeError('A IA deste computador ainda está baixando a parte que enxerga.' if _state['busy'] else
                           'Falta a parte da IA deste computador que enxerga. Feche e abra o Ultron para ele baixar.')
    if why := blocked():
        raise RuntimeError(why + ' Sem ela eu não olho a tela.')
    if not wait():
        raise RuntimeError('A IA deste computador não abriu agora. Tente de novo daqui a pouco.')
    _state['used'] = time.time()
    try:
        answer = httpx.post(url() + '/v1/chat/completions', timeout=timeout, trust_env=False, headers={'Authorization': 'Bearer ' + secret()}, json={
            'max_tokens': 300, 'temperature': .1, 'messages': [{'role': 'user', 'content': [
                {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + picture}}, {'type': 'text', 'text': prompt}]}]})
        answer.raise_for_status()
        return str(answer.json()['choices'][0]['message'].get('content') or '').strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
        log.warning('A IA local não leu a imagem: %s', type(error).__name__)
        raise RuntimeError('A IA deste computador não conseguiu ler a tela agora.') from error


def upgrade():
    """Quem já tinha a IA daqui ganha a maior, e a parte que enxerga, sem precisar pedir."""
    if not installed() or (HOME / MODEL['name']).is_file() and (HOME / EYES['name']).is_file():
        return drop_small()
    if shutil.disk_usage(HOME).free < MODEL['size'] + EYES['size'] + 2 * 2**30:
        return
    with _lock:
        if _state['busy']:
            return
        _state['busy'] = True
    error = 'O download foi interrompido.'
    meter = baixados.Download('ia-local', 'Baixar a IA mais esperta deste computador para o Ultron', MODEL['size'] + EYES['size'], tell)
    try:
        # os olhos primeiro: assim a nova IA já entra enxergando
        for part, before in ((EYES, 0), (MODEL, EYES['size'])):
            if not (HOME / part['name']).is_file():
                meter.base = max(meter.base, before - meter.part)
                meter.step('Baixando a IA deste computador', part['size'])
                download(part['url'], HOME / part['name'], part['size'], part['sha256'], meter)
        stop()  # a próxima vez que ela abrir já é a nova
        drop_small()
        error = ''
    except (httpx.HTTPError, RuntimeError, OSError) as problem:
        error = str(problem)
        log.warning('IA local nova: %s', type(problem).__name__)
    finally:
        meter.finish(error)
        _state['busy'] = False
        notify('')


def drop_small():
    if (HOME / MODEL['name']).is_file() and (HOME / EYES['name']).is_file():
        for name in SMALL:
            (HOME / name).unlink(missing_ok=True)


def ready():
    process = _state['process']
    if process and process.poll() is not None:
        stop()
    return _state['ready']


def url():
    return f"http://127.0.0.1:{_state['port']}"


def secret():
    return _state['key']


def environment():
    keep = {name: value for name, value in os.environ.items() if not re.search(r'API_KEY|TOKEN|PYTHON', name)}
    return {**keep, 'LLAMA_API_KEY': _state['key']}


def leftovers():
    """Se o Ultron caiu sem avisar, o motor dele não pode continuar ocupando a placa."""
    for path in Path('/proc').iterdir():
        try:
            if path.name.isdigit() and os.readlink(path / 'exe') == str((ENGINE / 'bin/llama-server').resolve()):
                os.kill(int(path.name), signal.SIGTERM)
        except OSError:
            continue


def wake():
    """Carrega sem esperar. Leva alguns segundos."""
    with _lock:
        if _state['process'] or not installed() or blocked() or time.time() - _state['failed'] < 120:
            return
        leftovers()
        with socket.socket() as free:
            free.bind(('127.0.0.1', 0))
            _state['port'] = free.getsockname()[1]
        _state.update(key=secrets.token_urlsafe(24), ready=False, used=time.time())
        LOGS.mkdir(parents=True, exist_ok=True)
        space, model = card(), model_file()
        count = os.environ.get('ULTRON_LOCAL_CAMADAS') or str(layers(space[1] - reserve(), model.stat().st_size) if space else 99)
        log.info('IA local: %s, %s camadas na placa', model.name, count)
        with open(LOGS / 'ia-local.log', 'w') as errors:
            process = _state['process'] = subprocess.Popen(
                [str(ENGINE / 'bin/llama-server'), '-m', str(model), '--host', '127.0.0.1', '--port', str(_state['port']),
                 '-c', '16384', '-np', '1', '-ngl', count, '-t', '8', '--jinja', '--reasoning', 'off', '--no-ui', '--cache-ram', '0',
                 *(['--mmproj', str(eyes_file()), '--image-min-tokens', '1024'] if sees() else [])],
                stdin=subprocess.DEVNULL, stdout=errors, stderr=errors, env=environment(), start_new_session=True)

    def watch():
        while process.poll() is None and _state['process'] is process:
            if not _state['ready']:
                try:
                    if httpx.get(url() + '/health', timeout=2, trust_env=False).is_success:
                        if first := opening():
                            try:
                                httpx.post(url() + '/v1/chat/completions', timeout=WARM, trust_env=False,
                                           headers={'Authorization': 'Bearer ' + secret()}, json={**first, 'max_tokens': 1})
                            except httpx.TimeoutException:  # sem a placa, cada resposta levaria minutos: melhor ficar de fora
                                log.warning('A IA local está lenta demais neste computador')
                                _state['failed'] = time.time() + 3600
                                return stop()
                        _state['ready'] = True
                        log.info('IA local pronta')
                except httpx.HTTPError:
                    pass
            _state['checked'] = 0
            if why := blocked():
                log.info('IA local descarregada: %s', why)
                return stop()
            if time.time() - _state['used'] > IDLE:
                return stop()
            time.sleep(3 if _state['ready'] else .5)
        if _state['process'] is process:
            log.warning('A IA local fechou sozinha (%s)', process.returncode)
            _state['failed'] = time.time()
            stop()
    threading.Thread(target=watch, daemon=True, name='ultron-ia-local').start()


def wait(seconds=45):
    """Pronta para responder? Carrega, se for preciso."""
    _state['used'] = time.time()
    if not ready():
        wake()
    end = time.time() + seconds
    while time.time() < end and _state['process'] and not ready():
        time.sleep(.2)
    return ready()


def stop():
    with _lock:
        process, _state['process'], _state['ready'] = _state['process'], None, False
        _state['checked'] = 0
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()


def situation():
    if _state['busy']:
        return 'Baixando'
    if not installed():
        return 'Não baixada' if fits() else 'Esta placa de vídeo não tem memória suficiente'
    why = blocked()
    if ready():
        return 'Pronta'
    if 'jogo' in why:
        return 'Pausada pelo jogo'
    if 'memória' in why:
        return 'Pausada: memória curta'
    return 'Sem espaço na placa' if why else 'Dormindo'


# --- baixar e remover -------------------------------------------------------------------


def download(address, target, size, digest, meter):
    """Continua de onde parou, e só aceita o arquivo certo."""
    part = target.with_suffix('.parte')
    meter.resume(part.stat().st_size if part.is_file() else 0)
    for _ in range(6):
        have = part.stat().st_size if part.is_file() else 0
        if have >= size:
            break
        try:
            with httpx.stream('GET', address, headers={'Range': f'bytes={have}-'} if have else {}, timeout=30, follow_redirects=True) as answer:
                answer.raise_for_status()
                shown = 0
                with open(part, 'ab' if answer.status_code == 206 else 'wb') as out:
                    for piece in answer.iter_bytes(2**20):
                        out.write(piece)
                        if time.time() - shown > 1:
                            shown = time.time()
                            meter.at(out.tell())
        except httpx.HTTPError as error:
            log.info('Download da IA local: %s', type(error).__name__)
            time.sleep(2)
    with open(part, 'rb') as file:
        good = hashlib.file_digest(file, 'sha256').hexdigest() == digest
    if not good:
        if part.stat().st_size >= size:
            part.unlink()
        raise RuntimeError('O download não terminou. Confira a internet e tente de novo: ele continua de onde parou.')
    part.replace(target)


def tell(download):
    speed = f' · {baixados.speed_text(download.speed)}' if download.speed > 5e4 else ''
    notify(f'{download.text}: {download.percent}%{speed}')


def install():
    """Baixa o motor (uns 210 MB) e o modelo (5,7 GB) para a pasta do Ultron."""
    with _lock:
        if _state['busy']:
            return
        _state['busy'] = True
    error = 'O download foi interrompido.'
    meter = baixados.Download('ia-local', 'Baixar a IA deste computador para o Ultron', ENGINE_SIZE + MODEL['size'] + EYES['size'], tell)
    try:
        if not fits():
            raise RuntimeError('A IA deste computador precisa de uma placa de vídeo com 8 GB ou mais.')
        HOME.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(HOME).free < 9 * 2**30:
            raise RuntimeError('Faltam uns 9 GB livres no disco.')
        if not (ENGINE / 'bin/llama-server').is_file():
            meter.step('Baixando o motor da IA', ENGINE_SIZE)
            scratch = HOME / '.baixados'
            shutil.rmtree(scratch, ignore_errors=True)
            shutil.rmtree(ENGINE, ignore_errors=True)
            scratch.mkdir()
            try:
                pack = httpx.get(MAMBA[0], timeout=120, follow_redirects=True)
                pack.raise_for_status()
                if hashlib.sha256(pack.content).hexdigest() != MAMBA[1]:
                    raise RuntimeError('O download do motor veio diferente do esperado.')
                with tarfile.open(fileobj=io.BytesIO(pack.content)) as package:
                    package.extract('bin/micromamba', scratch, filter='data')
                result = meter.run(
                    [str(scratch / 'bin/micromamba'), 'create', '-y', '-q', '--no-rc', '-r', str(scratch), '-p', str(ENGINE), '-f', str(LOCK_FILE)],
                    env={**environment(), 'HOME': str(scratch)})
                if result.returncode or not (ENGINE / 'bin/llama-server').is_file():
                    log.error('Motor da IA local: %s', (result.stderr or result.stdout)[-1500:])
                    shutil.rmtree(ENGINE, ignore_errors=True)
                    raise RuntimeError('O motor da IA não instalou. Confira a internet e tente de novo.')
            finally:
                shutil.rmtree(scratch, ignore_errors=True)
        if not (HOME / MODEL['name']).is_file():
            meter.base = max(meter.base, ENGINE_SIZE - meter.part)
            meter.step('Baixando a IA deste computador', MODEL['size'])
            download(MODEL['url'], HOME / MODEL['name'], MODEL['size'], MODEL['sha256'], meter)
        if not (HOME / EYES['name']).is_file():
            meter.base = max(meter.base, ENGINE_SIZE + MODEL['size'] - meter.part)
            meter.step('Baixando a parte que vê a tela', EYES['size'])
            download(EYES['url'], HOME / EYES['name'], EYES['size'], EYES['sha256'], meter)
        (HOME / 'pronta').touch()
        _state['failed'] = 0
        error = ''
    except httpx.HTTPError as problem:
        error = 'O download não terminou. Confira a internet e tente de novo.'
        raise RuntimeError(error) from problem
    except (RuntimeError, OSError) as problem:
        error = str(problem)
        raise
    finally:
        meter.finish(error)
        _state['busy'] = False
        notify('')


def remove():
    stop()
    shutil.rmtree(HOME, ignore_errors=True)
