#!/usr/bin/env python3
"""Abre o programa oficial do Copilot com o servidor falso no lugar da conta. Só muda a criação da conversa."""
import json, os, subprocess, sys, threading

p = subprocess.Popen([os.environ['CANTO_COPILOT'], *sys.argv[1:]], stdin=subprocess.PIPE)
base, key = open(os.path.dirname(os.environ['COPILOT_HOME']) + '/como').read().split()


def pump():
    while (h := sys.stdin.buffer.readline()):
        size = int(h.split(b':')[1])
        sys.stdin.buffer.readline()
        m = json.loads(sys.stdin.buffer.read(size))
        if m['method'] == 'session.create':
            m['params']['model'] = 'falsa/m'
            m['params']['inference'] = {
                'providers': [{'name': 'falsa', 'type': 'openai', 'wireApi': 'completions', 'baseUrl': base, 'apiKey': key}],
                'models': [{'id': 'm', 'provider': 'falsa', 'name': 'm'}]}
        b = json.dumps(m).encode()
        p.stdin.write(b'Content-Length: %d\r\n\r\n' % len(b) + b)
        p.stdin.flush()
    p.stdin.close()


threading.Thread(target=pump, daemon=True).start()
sys.exit(p.wait())
