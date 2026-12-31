"""A Central Callas OS pelo canal dela: ver o que está na tela, abrir qualquer área e acionar o que há nela."""

import json
import os
import socket
import time


def _send(request):
    path = os.path.join(os.environ.get('TMPDIR', '/tmp'), f'callas-update-gui-{os.getuid()}')
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(15)
        line.connect(path)
        line.sendall(('ultron\n' + json.dumps(request)).encode())
        answer = b''
        while data := line.recv(65536):
            answer += data
    return json.loads(answer) if answer else None


def ask(request, open_app):
    """A resposta da Central; abre a Central se ela estiver fechada. RuntimeError quando ela não entende o pedido."""
    for turn in range(30):
        try:
            answer = _send(request)
            break
        except (OSError, ValueError):
            if not turn:
                open_app()
            time.sleep(.7)
    else:
        raise RuntimeError('Não consegui falar com a Central.')
    if answer is None:
        raise RuntimeError('A Central aberta ainda é a antiga. Feche e abra a Central e me peça de novo.')
    return answer
