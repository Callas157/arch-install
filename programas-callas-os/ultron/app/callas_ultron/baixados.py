"""Quanto já baixou e a que velocidade, para a janela do Ultron e para a Central.

Só usa a biblioteca padrão: a Central também o carrega sozinho, para medir a instalação do Ultron.
Enquanto dura, o andamento fica em um arquivo da sessão, que a Central lê; ao terminar, o resultado vai para o Histórico dela.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

PLACE = Path(os.environ.get('XDG_RUNTIME_DIR') or f'/run/user/{os.getuid()}') / 'callas-downloads'
# Onde a Central guarda os registros: no Callas OS e nas outras distribuições.
LOGGERS = (['/usr/local/libexec/callas-logs'],
           ['/usr/bin/python3', str(Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'callas-central/callas-logs.py')])


def size_text(amount):
    if amount >= 999.5e6:
        return f'{amount / 1e9:.1f} GB'.replace('.', ',')
    return f'{amount / 1e6:.0f} MB'


def speed_text(speed):
    return f'{speed / 1e6:.0f} MB/s' if speed >= 9.95e6 else f'{speed / 1e6:.1f} MB/s'.replace('.', ',')


def family(pid):
    """O processo e os que ele abriu."""
    children = {}
    for entry in Path('/proc').iterdir():
        if entry.name.isdigit():
            try:
                children.setdefault(int((entry / 'stat').read_text().rpartition(')')[2].split()[1]), []).append(int(entry.name))
            except (OSError, ValueError, IndexError):
                continue
    found = [pid]
    for one in found:
        found += children.get(one, ())
    return set(found)


def sockets(text, pids):
    """{conexão: bytes recebidos} destes processos, na resposta do `ss -tinpH`."""
    found, mine = {}, None
    for line in text.splitlines():
        if not line[:1].isspace():
            fields = line.split()
            mine = tuple(fields[3:5]) if {int(pid) for pid in re.findall(r'pid=(\d+)', line)} & pids else None
        elif mine:
            amount = re.search(r'bytes_received:(\d+)', line)
            if amount:
                found[mine] = int(amount[1])
    return found


class Received:
    """O que um processo e os filhos dele receberam da internet até agora."""

    def __init__(self, pid):
        self.pid, self.total, self.before = pid, 0, {}

    def read(self):
        try:
            text = subprocess.run(['ss', '-tinpH'], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout
        except (OSError, subprocess.SubprocessError):
            return self.total
        now = sockets(text, family(self.pid))
        for place, amount in now.items():
            old = self.before.get(place, 0)
            self.total += amount - old if amount >= old else amount
        self.before = now
        return self.total


def folder_size(folders):
    total = 0
    for path in (path for folder in folders for path in Path(folder).rglob('*')):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_blocks * 512
        except OSError:
            continue
    return total


class Download:
    """Um download do começo ao fim, em uma ou mais partes. `tell(download)` é chamado a cada segundo."""

    def __init__(self, key, title, total, tell=lambda download: None, *, publish=True):
        self.key, self.title, self.total, self.tell, self.publish = key, title, total, tell, publish
        self.text, self.lines, self.started = '', [], time.time()
        self.base = self.part = self.done = self.speed = self.peak = self.received = 0
        self.samples = [(time.monotonic(), 0)]
        self.lock = threading.Lock()

    @property
    def percent(self):
        return min(99, int(self.done * 100 / self.total)) if self.total else 0

    def step(self, text, size=0):
        """Começa a parte seguinte. A anterior está inteira, mesmo que algo dela já estivesse no computador."""
        self.base += self.part
        self.text, self.part = text, size
        self.done = max(self.done, self.base)
        self.samples = [(time.monotonic(), 0)]
        self.speed = 0
        self.lines.append(text)
        self.show()

    def at(self, amount):
        """Quanto desta parte já chegou."""
        now = time.monotonic()
        with self.lock:
            last = self.samples[-1][1]
            self.received += max(0, amount - last)
            self.samples = [*(item for item in self.samples if now - item[0] < 5), (now, amount)]
            (start, first), elapsed = self.samples[0], now - self.samples[0][0]
            self.speed = max(0, (amount - first) / elapsed) if elapsed > .4 else self.speed
            self.peak = max(self.peak, self.speed)
            self.done = max(self.done, self.base + min(amount, self.part))
        self.show()

    def resume(self, amount):
        """O que já estava no disco conta no total, mas não na velocidade."""
        self.samples = [(time.monotonic(), amount)]
        self.done = max(self.done, self.base + min(amount, self.part))

    def show(self):
        self.tell(self)
        if not self.publish:
            return
        state = {'title': self.title, 'text': self.text, 'done': self.done, 'total': self.total, 'speed': round(self.speed),
                 'peak': round(self.peak), 'started': self.started, 'updated': time.time(), 'pid': os.getpid(), 'lines': self.lines[-40:]}
        try:
            PLACE.mkdir(mode=0o700, exist_ok=True)
            fd, new = tempfile.mkstemp(prefix='.', dir=PLACE)
            with os.fdopen(fd, 'w', encoding='utf-8') as out:
                json.dump(state, out, ensure_ascii=False)
            os.replace(new, PLACE / (self.key + '.json'))
        except OSError:
            pass  # sem a Central olhando, o download continua igual

    def run(self, command, folders=None, **options):
        """Roda um comando que baixa por conta própria. Mede as pastas, quando ele grava o arquivo como veio, ou a conexão dele."""
        with tempfile.TemporaryFile() as output:
            if folders is not None:
                self.resume(folder_size(folders))
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT, **options)
            meter = Received(process.pid)
            while True:
                try:
                    code = process.wait(1)
                    break
                except subprocess.TimeoutExpired:
                    self.at(meter.read() if folders is None else folder_size(folders))
            output.seek(0)
            text = output.read().decode('utf-8', 'replace')
        return subprocess.CompletedProcess(command, code, text, text)

    def finish(self, error=''):
        """Tira o andamento da Central e deixa o resultado no Histórico."""
        if not self.publish:
            return
        (PLACE / (self.key + '.json')).unlink(missing_ok=True)
        seconds = max(1, time.time() - self.started)
        time_text = f'{seconds / 60:.0f} min' if seconds >= 90 else f'{seconds:.0f} s'
        summary = error or f'Baixado e pronto para usar em {time_text}.'
        lines = [f'Operação: {self.title}', f"Resultado: {'não concluída' if error else 'concluída'}",
                 'Resumo: ' + ' '.join(summary.split()), '', *('==> ' + line for line in self.lines)]
        if self.received:
            lines += ['', f'Recebido da internet: {size_text(self.received)}', f'Maior velocidade: {speed_text(self.peak)}',
                      f'Tempo total: {time_text}']
        for logger in LOGGERS:
            if Path(logger[-1]).is_file():
                try:
                    subprocess.run([*logger, '--write', 'Aplicativos'], input='\n'.join(lines).encode(), stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, timeout=10, check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
                return


if __name__ == '__main__':
    sys.exit('Uso interno do Ultron.')
