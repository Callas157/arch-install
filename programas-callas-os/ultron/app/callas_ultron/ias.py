"""As inteligências do Ultron: quem responde agora, e quem assume quando uma bate no limite ou cai.

O papo e os pedidos simples ficam com a IA deste computador, se ela estiver pronta. O resto vai para as gratuitas da nuvem,
em ordem. Cada chave é da pessoa. O Claude não entra aqui, por decisão do dono do projeto.
"""

import json
import logging
import os
import re
import threading
import time

import httpx

from . import local, read_key

log = logging.getLogger('ultron.callas')

# Conferido em 29/12/2026 nas páginas oficiais da Groq e do Google; OpenRouter e NVIDIA mudam os limites sem avisar.
PROVIDERS = {
    'nvidia': {'title': 'NVIDIA', 'of': 'da NVIDIA', 'key': 'NVIDIA_API_KEY', 'starts': 'nvapi-', 'site': 'https://build.nvidia.com/settings/api-keys',
               'base': 'https://integrate.api.nvidia.com/v1', 'models': ['nvidia/nemotron-3.5-lightning-30b-a3b', 'nvidia/nemotron-3-ultra-550b-a55b'],
               'effort': 'none', 'about': 'A principal. Pode usar o que você manda para melhorar os produtos dela.'},
    'groq': {'title': 'Groq', 'of': 'da Groq', 'key': 'GROQ_API_KEY', 'starts': 'gsk_', 'site': 'https://console.groq.com/keys',
             'base': 'https://api.groq.com/openai/v1', 'models': ['openai/gpt-oss-120b', 'qwen/qwen3.8-27b', 'openai/gpt-oss-20b'],
             'effort': 'low', 'about': 'Muito rápida, com limite pequeno por dia. Diz que não treina com o que você manda.'},
    'gemini': {'title': 'Google Gemini', 'of': 'do Google Gemini', 'key': 'GEMINI_API_KEY', 'starts': '', 'site': 'https://aistudio.google.com/api-keys',
               'base': 'https://generativelanguage.googleapis.com/v1beta/openai', 'models': ['gemini-3.8-flash', 'gemini-3.5-flash-lite', 'gemma-4-31b-it'],
               'effort': 'low', 'about': 'No plano gratuito, o Google pode ler e usar o que você manda.'},
    'openrouter': {'title': 'OpenRouter', 'of': 'da OpenRouter', 'key': 'OPENROUTER_API_KEY', 'starts': 'sk-or-', 'site': 'https://openrouter.ai/settings/keys',
                   'base': 'https://openrouter.ai/api/v1', 'models': ['nvidia/nemotron-3-ultra-550b-a55b:free', 'z-ai/glm-5.3:free',
                                                                    'google/gemma-4-31b-it:free'],
                   'effort': 'none', 'about': 'Reserva com vários modelos. O uso do que você manda depende de cada um.'},
}
FIRST = ('groq', 'gemini', 'nvidia', 'openrouter')  # a ordem na primeira tela: a NVIDIA nega a chave a algumas contas
EYES = (('groq', 'qwen/qwen3.8-27b'), ('gemini', 'gemini-3.8-flash'), ('gemini', 'gemini-3.5-flash-lite'))
ROOM = {'groq': 19000}  # 8.000 tokens por minuto, em letras: o pedido, as ferramentas e o espaço da resposta
HARD = {'nvidia': 'nvidia/nemotron-3-ultra-550b-a55b'}  # achar a causa de um problema pede o modelo maior
LOCAL = 'local'

DOWN = {}      # (IA, modelo) -> até quando não perguntar de novo
REFUSED = {}   # IA -> a chave que ela recusou
LAST = {'who': '', 'signature': ''}
_TRIES = {}    # (IA, modelo) -> limites seguidos sem uma resposta no meio
_offline = 0   # sem internet até quando
_told = {}
_use = threading.local()
tell = lambda text: None  # noqa: E731 -- o aplicativo troca por um aviso na janela

# O que pede uma cabeça maior ou dados de fora. O resto a IA daqui resolve.
_NEEDS_MORE = re.compile(
    r'\b(pesquis\w+|procur\w+ (na|pela) (internet|web)|not[íi]cias?|pre[çc]os?|cota[çc][ãa]o|quem (ganhou|venceu)|resultado|[úu]ltim[oa]s?|'
    r'lan[çc](ou|amento|ad[oa])|expli\w+|por ?qu[eê]|compar\w+|diferen[çc]a|resum\w+|traduz\w*|tradu[çc][ãa]o|escrev\w+|reda[çc][ãa]o|hist[óo]ria|'
    r'c[óo]digo|script|program(ar|a[çc][ãa]o)|calcul\w+|analis\w+|an[áa]lise|planej\w+|passo a passo|tela|imagem|foto|pdf|documento|arquivo|'
    r'recomend\w+|sugest\w+|melhor(es)?|ideias?|me ensin\w+)\b', re.I)


def base_of(who):
    if who == 'nvidia' and os.environ.get('ULTRON_API_BASE'):
        return os.environ['ULTRON_API_BASE'].rstrip('/')
    return os.environ.get('ULTRON_BASE_' + who.upper(), PROVIDERS[who]['base']).rstrip('/')


def key_of(who):
    return read_key(PROVIDERS[who]['key'])


def usable(who):
    key = key_of(who)
    return bool(key) and REFUSED.get(who) != key


def anyone():
    """Há alguém para responder? Sem isso a janela pede uma chave."""
    return any(key_of(who) for who in PROVIDERS) or local.installed()


def simple(request):
    return len(request) < 220 and not _NEEDS_MORE.search(request)


def order(hard=False, easy=False):
    """Quem tentar, do primeiro ao último: pares (IA, modelo)."""
    now, cloud = time.time(), []
    for who, data in PROVIDERS.items():
        if not usable(who):
            continue
        models = list(data['models'])
        if who in HARD:
            models.sort(key=lambda name: (name != HARD[who]) if hard else (name == HARD[who]))
        cloud += [(who, model) for model in models if DOWN.get((who, model), 0) <= now]
    if _offline > now:
        cloud = []
    here = [(LOCAL, 'local')] if local.installed() and not local.blocked() else []
    if here and easy and not hard and local.ready():
        return here + cloud
    if here and easy and not local.ready():
        local.wake()  # carrega enquanto a nuvem responde; a próxima já é daqui
    return cloud + here


def target(who, model):
    """Endereço, cabeçalho e modelo de uma IA."""
    if who == LOCAL:
        return local.url() + '/v1/chat/completions', {'Authorization': 'Bearer ' + local.secret()}, 'local'
    return base_of(who) + '/chat/completions', {'Authorization': 'Bearer ' + key_of(who)}, model


def title(who):
    return 'IA deste computador' if who == LOCAL else PROVIDERS[who]['title']


# --- limites e quedas -------------------------------------------------------------


def _seconds(text):
    """'2m59.5s', '7.66s', '450ms' ou '30' em segundos."""
    text = str(text or '').strip()
    if re.fullmatch(r'\d+(\.\d+)?', text):
        return float(text)
    parts = re.findall(r'(\d+(?:\.\d+)?)(ms|h|m|s)', text)
    return sum(float(number) * {'h': 3600, 'm': 60, 's': 1, 'ms': .001}[unit] for number, unit in parts)


def failed(who, model, error):
    """Anota por quanto tempo deixar esta IA quieta, e avisa quando ela sai de cena."""
    global _offline
    now, place = time.time(), (who, model)
    answer = error.response if isinstance(error, httpx.HTTPStatusError) else None
    if who == LOCAL:
        log.warning('IA local: %s', type(error).__name__)
        if answer is None:
            local.stop()
        return
    if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)):
        if _TRIES.get('ligação') == who or not any(usable(other) for other in PROVIDERS if other != who):
            _offline = now + 20
        _TRIES['ligação'] = who
        DOWN[place] = now + 20
        return
    code = answer.status_code if answer is not None else 0
    try:
        words = answer.read().decode(errors='replace')[:3000] if answer is not None else ''
    except (httpx.HTTPError, httpx.StreamError):
        words = ''
    if code in (401, 403) or code == 400 and re.search(r'API key (not valid|expired)|valid API key', words, re.I):
        REFUSED[who] = key_of(who)
        tell(f"A chave {PROVIDERS[who]['of']} não foi aceita. Confira em Inteligências, nos três pontinhos.")
        return
    if code in (402, 429):
        wait = _seconds(answer.headers.get('retry-after')) or _seconds((re.search(r'(?:try again in|retryDelay"?:\s*"?)\s*([\d.hms]+)', words) or [0, ''])[1])
        daily = re.search(r'per[ _-]?day|daily|\b[RT]PD\b|free-models-per-day', words, re.I) or (
            'quota' in words.lower() and not re.search(r'per[ _-]?minute', words, re.I))
        _TRIES[place] = _TRIES.get(place, 0) + 1
        wait = max(wait, 1800 if daily else min(900, 30 * 2 ** (_TRIES[place] - 1)))
        DOWN[place] = now + min(wait, 6 * 3600)
        if who == 'openrouter' and daily:  # ali o limite do dia é um só para todos os modelos
            DOWN.update({(who, other): DOWN[place] for other in PROVIDERS[who]['models']})
    elif code in (404, 410):
        DOWN[place] = now + 12 * 3600
    elif code == 413 or code == 400:
        DOWN[place] = now + 60  # este pedido não serve para ela; os próximos podem servir
    else:
        DOWN[place] = now + 45
    log.warning('%s (%s): %s, volta em %d s', title(who), model, code or type(error).__name__, DOWN[place] - now)


def answered(who, model, partner=''):
    global _offline
    before, LAST['who'] = LAST['who'], who
    _TRIES.pop((who, model), None)
    _TRIES.pop('ligação', None)
    if who != LOCAL:
        _offline = 0
    if before and before not in (who, LOCAL) and who != before and rest(before) > 60 and time.time() - _told.get(before, 0) > 3600:
        _told[before] = time.time()
        tell(f'A {title(before)} chegou no limite por enquanto. Continuo com a {title(who)}.')


def rest(who):
    """Segundos até a IA voltar, se todos os modelos dela estão parados."""
    if who == LOCAL:
        return 0
    return max(0, min(DOWN.get((who, model), 0) for model in PROVIDERS[who]['models']) - time.time())


def situation(who):
    """O estado de uma IA em poucas palavras, para a janela."""
    if not key_of(who):
        return 'Sem chave'
    if not usable(who):
        return 'Chave recusada'
    if wait := rest(who):
        return 'Descansando até ' + time.strftime('%H:%M', time.localtime(time.time() + wait + 30))
    return 'Respondeu por último' if LAST['who'] == who else 'Pronta'


def tidy(messages):
    """Uma instrução só, e no começo: o Qwen, daqui e da nuvem, recusa a conversa quando há outra no meio."""
    orders = [item for item in messages if item['role'] == 'system']
    if not orders or len(orders) == 1 and messages[0] is orders[0]:
        return messages
    return [{**orders[0], 'content': '\n\n'.join(item['content'] for item in orders)}, *(item for item in messages if item['role'] != 'system')]


def length(messages):
    return sum(len(str(item.get('content') or '')) + len(json.dumps(item.get('tool_calls') or '')) for item in messages)


def fit(messages, room):
    """A conversa no tamanho que a IA aceita: saem as falas antigas e, se faltar, o fim dos textos longos."""
    messages = list(messages)
    while length(messages) > room:
        last = max((place for place, item in enumerate(messages) if item['role'] == 'user'), default=0)
        old = next((place for place, item in enumerate(messages[:last]) if item['role'] != 'system'), None)
        if old is not None:
            del messages[old]
            continue
        longest = max(range(len(messages)), key=lambda place: len(str(messages[place].get('content') or '')))
        text = str(messages[longest].get('content') or '')
        keep = max(3500 if messages[longest]['role'] == 'system' else 600, len(text) - (length(messages) - room) - 20)
        if keep >= len(text) - 20:
            break
        messages[longest] = {**messages[longest], 'content': text[:keep] + '\n(cortado aqui)'}
    return messages


def effort_of(who, model):
    if model.startswith('gemma-'):
        return 'minimal'  # nela o raciocínio só liga ou desliga
    return 'none' if model.startswith('qwen/') else PROVIDERS[who]['effort']


# --- dentro do cérebro do OpenUltron -------------------------------------------------


def install(brain):
    """O cérebro continua o mesmo; só o "para quem perguntar" passa a ser daqui."""
    stream = brain._chat_stream
    original = brain._endpoint
    brain._endpoint = lambda model: target(*_use.now) if getattr(_use, 'now', None) else original(model)
    brain._spare_model = lambda url, model, error: ''
    brain._ACCEPT_REASONING_EFFORT = tuple(re.sub(r'^https?://', '', base_of(who)).split('/')[0] for who in PROVIDERS)
    brain._refuses_reasoning_effort = lambda url, answer: answer.status_code == 400 and bool(re.search('reasoning|thinking', answer.text, re.I))

    def chat_stream(messages, *arguments, hard=False, easy=False, **options):
        options = {name: value for name, value in options.items() if name not in ('model', 'effort')}
        candidates, last = order(hard, easy), None
        if not candidates and local.installed() and not local.blocked():
            candidates = [(LOCAL, 'local')]
        turn = getattr(_use, 'turn', None)
        if turn in candidates:  # quem começou o pedido termina, com as ferramentas que chamou
            candidates.remove(turn)
            candidates.insert(0, turn)
        tools = len(json.dumps(brain._tools(False), ensure_ascii=False))
        small = [item for item in candidates if item[0] in ROOM and length(messages) + tools > ROOM[item[0]]]
        if any(who not in ROOM and who != LOCAL for who, _ in candidates):  # um texto grande vai inteiro para quem tem espaço
            candidates = [item for item in candidates if item not in small and item[0] != LOCAL] + small + [
                item for item in candidates if item[0] == LOCAL] if small else candidates
        for who, model in candidates:
            if who == LOCAL and not local.wait():
                continue
            begun = False
            _use.now = (who, model)
            mine = tidy(messages if LAST['signature'] == who else brain._unsigned(messages))
            if who in ROOM:
                mine = fit(mine, ROOM[who] - tools)
            effort = 'low' if hard and not model.startswith('gemma-') else None if who == LOCAL else effort_of(who, model)
            try:
                run = stream(mine, *arguments, model='callas', effort=effort, spare=True, local_down=True, waits=(), **options)
                while True:
                    try:
                        piece = next(run)
                    except StopIteration as end:
                        answered(who, model)
                        LAST['signature'], _use.turn = who, (who, model)
                        return end.value
                    begun = True
                    yield piece
            except Exception as error:  # noqa: BLE001
                last = error.__cause__ or error
                failed(who, model, last)
                if begun:
                    raise
            finally:
                _use.now = None
        raise last or RuntimeError('ninguém')
    return chat_stream


def begin():
    """Um pedido novo pode começar por qualquer IA."""
    _use.turn = None


def complete(messages, tokens=300, temperature=.8, easy=True, timeout=20):
    """Uma resposta inteira, sem ferramentas: a conversa na call usa assim."""
    last = None
    for who, model in order(easy=easy):
        if who == LOCAL and not local.wait():
            continue
        url, headers, name = target(who, model)
        body = {'model': name, 'messages': tidy(messages), 'max_tokens': tokens, 'temperature': temperature}
        if who != LOCAL:
            body['reasoning_effort'] = effort_of(who, model)
            if body['reasoning_effort'] == 'low':
                body['max_tokens'] = tokens + 600  # o que ela pensa também conta
        try:
            answer = httpx.post(url, json=body, headers=headers, timeout=httpx.Timeout(timeout, connect=4))
            if answer.status_code == 400 and body.pop('reasoning_effort', None):
                answer = httpx.post(url, json=body, headers=headers, timeout=httpx.Timeout(timeout, connect=4))
            answer.raise_for_status()
            text = answer.json()['choices'][0]['message'].get('content') or ''
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
            last = error
            failed(who, model, error)
            continue
        answered(who, model)
        return re.sub(r'<think>.*?</think>', '', text, flags=re.S).strip()
    raise last or RuntimeError('ninguém')


def see(picture, prompt):
    """Os olhos de quem não tem a NVIDIA nem a OpenRouter, que o OpenUltron já consulta antes."""
    for who, model in EYES:
        if not usable(who) or DOWN.get((who, model), 0) > time.time():
            continue
        url, headers, name = target(who, model)
        try:
            answer = httpx.post(url, headers=headers, timeout=25, json={'model': name, 'max_tokens': 1000, 'reasoning_effort': effort_of(who, model), 'messages': [{'role': 'user', 'content': [
                {'type': 'text', 'text': prompt}, {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + picture}}]}]})
            answer.raise_for_status()
            if text := (answer.json()['choices'][0]['message'].get('content') or '').strip():
                return text
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
            failed(who, model, error)
    return ''


def explain(error):
    """Por que ninguém respondeu, em uma frase que a pessoa entenda."""
    if not anyone():
        return 'Falta uma inteligência. Abra os três pontinhos e escolha Inteligências.'
    keys = [who for who in PROVIDERS if key_of(who)]
    if keys and not any(usable(who) for who in keys):
        return 'A chave não foi aceita. Confira em Inteligências, nos três pontinhos.'
    if _offline > time.time() or isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout)):
        return 'Estou sem internet. ' + (
            local.blocked() or 'A IA deste computador também não respondeu. Tente de novo daqui a pouco.' if local.installed() else
            'Com a IA deste computador eu responderia mesmo assim. Ela fica em Inteligências.')
    waits = [rest(who) for who in keys if usable(who)]
    if waits and all(waits):
        when = time.strftime('%H:%M', time.localtime(time.time() + min(waits) + 30))
        return (f'Todas as minhas inteligências estão no limite até umas {when}. ' +
                (local.blocked() or ('' if local.installed() else 'Com mais uma chave, ou a IA deste computador, eu não paro. Elas ficam em Inteligências.'))).strip()
    return 'Não consegui pensar em uma resposta agora. Tente de novo daqui a pouco.'


def check(who, value):
    """'certa', 'recusada' ou '' quando não deu para saber."""
    head = {'Authorization': 'Bearer ' + value}
    try:
        if who == 'nvidia':  # a lista de modelos dela é pública e não prova nada
            answer = httpx.post(base_of(who) + '/chat/completions', headers=head, timeout=20, json={
                'model': PROVIDERS[who]['models'][0], 'max_tokens': 1, 'messages': [{'role': 'user', 'content': 'oi'}]})
        else:
            answer = httpx.get(base_of(who) + ('/key' if who == 'openrouter' else '/models'), headers=head, timeout=20)
    except httpx.HTTPError:
        return ''
    if answer.status_code in (401, 403) or answer.status_code == 400 and who == 'gemini':
        return 'recusada'
    if answer.is_success or answer.status_code == 429:
        return 'certa'
    log.info('%s: conferir a chave deu %d', title(who), answer.status_code)
    return ''


def recognise(value):
    """De qual IA é uma chave colada, pelo começo dela."""
    return next((who for who, data in PROVIDERS.items() if data['starts'] and value.startswith(data['starts'])),
                'gemini' if re.match(r'AIza|AQ\.', value) else '')


def renew():
    """Uma chave nova apaga o que se sabia da antiga."""
    DOWN.clear()
    REFUSED.clear()
    _TRIES.clear()


def dump():
    return json.dumps({title(who): situation(who) for who in PROVIDERS} | {'IA deste computador': local.situation()}, ensure_ascii=False)
