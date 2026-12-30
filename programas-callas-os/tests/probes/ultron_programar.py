"""Um trabalho de programação de verdade, com a chave já guardada, em uma pasta temporária. Não fala, não abre nada e não mexe no PC.

Uso, com o Python do Ultron: python ultron_programar.py [pasta do OpenUltron/src]
"""

import builtins
import functools
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

print = functools.partial(builtins.print, flush=True)
folder = tempfile.mkdtemp(prefix='ultron-programar-')
os.environ['ULTRON_PASTA'] = folder
sys.path[:0] = [str(Path(__file__).resolve().parents[2] / 'ultron/app'), *sys.argv[1:]]
logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s', stream=sys.stdout)
logging.getLogger('httpx').setLevel(logging.WARNING)
from callas_ultron import cerebro, ias, programar  # noqa: E402, F401

start, said = time.monotonic(), []
programar.app = SimpleNamespace(emit=lambda kind, value: print(f'{time.monotonic() - start:6.1f} {value}'), tell_later=said.append)
job = programar.Job(programar.folder_of('caixa', 'cria'), 'x')
job.folder.mkdir(parents=True)
print('com caixa:', bool(programar.box(job.folder)))
for command in ('ls -A ~ | head', 'touch /etc/ultron-teste', 'touch ~/ultron-teste && echo so-na-caixa', 'echo oi > a && cat a && rm a', 'env | cut -d= -f1 | sort | tr "\\n" " "', 'node --version; npm --version; python3 --version'):
    print('$', command, '->', programar.run_command(job, command).replace('\n', ' | ')[:300])
print('a pasta pessoal não mudou:', not (Path.home() / 'ultron-teste').exists())
for request in ('Cria um jogo da velha para o navegador: index.html, estilo e lógica em arquivos separados, com placar, botão de recomeçar e um teste da lógica que rode com node.',
                'Agora coloca um modo contra o computador, que nunca perde, e testa isso.'):
    print(programar.start(request, 'jogo-da-velha'))
    while programar.working() and time.monotonic() - start < 540:
        time.sleep(1)
    if programar.working():
        programar.stop()
        time.sleep(3)
    print(f'{time.monotonic() - start:6.1f} FIM', said[-1:], )
place = programar.PROJECTS / 'jogo-da-velha'
for path in programar.files(place):
    print(path.relative_to(place), path.stat().st_size)
job.folder = place
print(programar.run_command(job, 'for f in $(ls *test* */*test* 2>/dev/null); do echo "== $f"; node "$f" 2>&1 | tail -15; done'))
print((place / 'index.html').read_text()[:1500] if (place / 'index.html').is_file() else 'sem index.html')
shutil.rmtree(folder)
os._exit(0)
