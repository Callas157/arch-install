#!/usr/bin/env python3
"""Imita o programa oficial do Copilot: a entrada pelo navegador e a conversa por JSON-RPC."""
import json, os, sys, time

home = os.environ['COPILOT_HOME']
base = os.path.dirname(home)
how = open(base + '/como').read()
account = home + '/config.json'
for k in ('GH_TOKEN', 'GITHUB_TOKEN', 'COPILOT_GITHUB_TOKEN'):
    assert k not in os.environ

if sys.argv[1] == 'login':
    assert sys.argv[2] == '--web-flow' and json.load(open(home + '/settings.json'))['storeTokenPlaintext'] is True
    if how == 'demora':
        time.sleep(60)
    if how == 'recusa':
        sys.exit('Login failed: access denied')
    open(account, 'w').write('// gerado\n{"tokens": {"https://github.com:fulano": "gho_' + 'S3nha' * 8 + '"}}')
    sys.exit()

assert sys.argv[1:4] == ['--headless', '--stdio', '--no-auto-update']


def send(v):
    b = json.dumps({'jsonrpc': '2.0', **v}).encode()
    sys.stdout.buffer.write(b'Content-Length: %d\r\n\r\n' % len(b) + b)
    sys.stdout.buffer.flush()


def event(kind, **data):
    send({'method': 'session.event', 'params': {'sessionId': sid, 'event': {'type': kind, 'data': data}}})


def say(*parts):
    for p in parts:
        event('assistant.message_delta', deltaContent=p)
    quota = {'premium': {'isUnlimitedEntitlement': False, 'remainingPercentage': 40, 'resetDate': '2099-01-01'},
             'chat': {'isUnlimitedEntitlement': True, 'remainingPercentage': 100}}
    event('assistant.usage', inputTokens=1200, outputTokens=34, quotaSnapshots=quota)


def request(call):
    event('external_tool.requested', requestId='pedido-' + call, toolCallId=call, toolName='executar', arguments=ARGS(call))


ERRORS = {'limite': ('rate_limit', 'Slow down'), 'cota': ('quota', 'No AI credits left'), 'errada': ('authentication', 'Bad token'),
          'fora': ('capacity', 'Busy'), 'pequena': ('context_limit', 'Too big'), 'modelo': ('query', 'Model "x" is not available.')}
ARGS = lambda c: {'comando': f'echo {c}-$((40+2))', 'resumo': 'x'}
sid = None
while True:
    size = 0
    while (h := sys.stdin.buffer.readline().strip()):
        size = int(h.split(b':')[1])
    if not size:
        break
    m = json.loads(sys.stdin.buffer.read(size))
    with open(base + '/pedidos', 'a') as f:
        f.write(json.dumps(m, ensure_ascii=False) + '\n')
    method, p, result = m['method'], m['params'], {}
    if method == 'auth.getStatus':
        result = {'isAuthenticated': True, 'login': 'fulano'}
    if method == 'models.list':
        if not os.path.exists(account):
            send({'id': m['id'], 'error': {'code': -32603, 'message': 'Request models.list failed with message: Not authenticated.'}})
            continue
        result = {'models': [{'id': 'claude-sonnet-5.6', 'name': 'Claude Sonnet 5.6', 'capabilities': {'limits': {'max_prompt_tokens': 200000}}},
                             {'id': 'velho', 'name': 'Velho', 'policy': {'state': 'disabled'}}]}
    if method == 'session.create':
        sid = p['sessionId']
        os.makedirs(home + '/session-state/' + sid)
    send({'id': m['id'], 'result': result})
    if method == 'session.send':
        if how in ERRORS:
            event('session.error', errorType=ERRORS[how][0], message=ERRORS[how][1])
        elif how == 'cai':
            say('Comecei a respond')
            sys.exit(1)
        elif how == 'age':
            say('Vou olhar.')
            calls = [{'toolCallId': c, 'name': 'executar', 'arguments': ARGS(c)} for c in ('um', 'dois')]
            event('assistant.message', content='Vou olhar.', toolRequests=calls)
            request('um')
        else:
            say('Oi, aqui é copilot. ', 'Tudo certo, **pronto**.')
            event('assistant.message', content='Oi, aqui é copilot. Tudo certo, **pronto**.', toolRequests=[])
            event('session.idle')
    if method == 'session.tools.handlePendingToolCall':
        # Uma ação de cada vez: a segunda só é pedida depois do resultado da primeira.
        if p['requestId'] == 'pedido-um':
            request('dois')
        else:
            say('Oi, aqui é copilot. ', 'Tudo certo, **pronto**.')
            event('assistant.message', content='Oi, aqui é copilot. Tudo certo, **pronto**.', toolRequests=[])
            event('session.idle')
