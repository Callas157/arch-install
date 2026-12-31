"""As inteligências do Ultron: quem responde agora, e quem assume quando uma bate no limite ou cai.

O papo e os pedidos simples ficam com a IA deste computador, se ela estiver pronta. O resto vai para as gratuitas da nuvem,
em ordem. Cada chave é da pessoa. O Claude não entra aqui, por decisão do dono do projeto.
"""

import contextlib
import json
import logging
import os
import re
import threading
import time

import httpx

from . import aprender, local, read_key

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
               'effort': 'low', 'about': 'Faz a conversa ao vivo. No plano gratuito, o Google pode ouvir, ler e usar o que você manda.'},
    'deepseek': {'title': 'DeepSeek', 'of': 'da DeepSeek', 'key': 'DEEPSEEK_API_KEY', 'starts': '', 'site': 'https://platform.deepseek.com/api_keys',
                 'base': 'https://api.deepseek.com', 'models': ['deepseek-flash', 'deepseek-v4-pro'], 'effort': 'none', 'extra': {'thinking': {'type': 'disabled'}},
                 'about': 'Muito boa e barata, mas não é gratuita: a chave só responde com saldo na conta. Os servidores ficam na China.'},
    'zai': {'title': 'Z.ai (GLM)', 'of': 'da Z.ai', 'key': 'ZAI_API_KEY', 'starts': '', 'site': 'https://z.ai/manage-apikey/apikey-list',
            'base': 'https://api.z.ai/api/paas/v4', 'models': ['glm-4.7-flash', 'glm-4.5-flash'], 'effort': 'none', 'extra': {'thinking': {'type': 'disabled'}},
            'about': 'Tem modelos gratuitos. No site, crie a chave do tipo Standard. Os servidores ficam na China.'},
    'openrouter': {'title': 'OpenRouter', 'of': 'da OpenRouter', 'key': 'OPENROUTER_API_KEY', 'starts': 'sk-or-', 'site': 'https://openrouter.ai/settings/keys',
                   'base': 'https://openrouter.ai/api/v1', 'models': ['nvidia/nemotron-3-ultra-550b-a55b:free', 'z-ai/glm-5.3:free',
                                                                    'google/gemma-4-31b-it:free'],
                   'effort': 'none', 'about': 'Reserva com vários modelos. O uso do que você manda depende de cada um.'},
    # Conferido em 31/12/2026 na documentação oficial. Só o 4.3 aceita responder sem raciocinar, e é o mais barato.
    'xai': {'title': 'Grok (xAI)', 'of': 'do Grok', 'key': 'XAI_API_KEY', 'starts': '', 'site': 'https://console.x.ai/team/default/api-keys',
            'base': 'https://api.grok.com/v1', 'models': ['grok-4.3', 'grok-4.7'], 'effort': 'none',
            'about': 'A IA do X, do Elon Musk. Não é a Groq. É paga: a chave só responde com crédito comprado na conta.'},
    'opencode': {'title': 'OpenCode', 'of': 'da OpenCode', 'key': 'OPENCODE_API_KEY', 'starts': '', 'site': 'https://opencode.ai/console', 'more': True,
                 'base': 'https://opencode.ai/inference/openai/v1', 'models': ['glm-5.3-flash', 'deepseek-v4.1-flash'], 'effort': 'none', 'extra': {},
                 'about': 'Precisa de créditos ou do plano Go. Os modelos gratuitos dela só funcionam dentro do próprio OpenCode.'},
    'mistral': {'title': 'Mistral', 'of': 'da Mistral', 'key': 'MISTRAL_API_KEY', 'starts': '', 'site': 'https://console.mistral.ai/api-keys', 'more': True,
                'base': 'https://api.mistral.ai/v1', 'models': ['mistral-small-latest', 'mistral-large-latest'], 'effort': 'none', 'extra': {},
                'about': 'Empresa francesa. O plano de teste pede um telefone confirmado.'},
    'cerebras': {'title': 'Cerebras', 'of': 'da Cerebras', 'key': 'CEREBRAS_API_KEY', 'starts': '', 'site': 'https://cloud.cerebras.ai', 'more': True,
                 'base': 'https://api.cerebras.ai/v1', 'models': ['gpt-oss-120b', 'qwen-3.8-27b'], 'effort': 'none', 'extra': {},
                 'about': 'Muito rápida. Tem um período de teste com limite baixo.'},
    'cohere': {'title': 'Cohere', 'of': 'da Cohere', 'key': 'COHERE_API_KEY', 'starts': '', 'site': 'https://dashboard.cohere.com/api-keys', 'more': True,
               'base': 'https://api.cohere.ai/compatibility/v1', 'models': ['command-a-plus-05-2026'], 'effort': 'none', 'extra': {},
               'about': 'A chave de teste é grátis, com poucos pedidos por mês.'},
}
FIRST = ('groq', 'gemini', 'nvidia', 'openrouter')  # a ordem na primeira tela: a NVIDIA nega a chave a algumas contas
EYES = (('groq', 'qwen/qwen3.8-27b'), ('gemini', 'gemini-3.8-flash'), ('gemini', 'gemini-3.5-flash-lite'))
ROOM = {'groq': 19000}  # 8.000 tokens por minuto, em letras: o pedido, as ferramentas e o espaço da resposta
HARD = {'nvidia': 'nvidia/nemotron-3-ultra-550b-a55b', 'deepseek': 'deepseek-v4-pro', 'xai': 'grok-4.7'}  # achar a causa de um problema pede o modelo maior
LOCAL = 'local'

MODE = {'now': 'auto', 'first': ''}  # 'auto', 'nuvem' ou 'local': a escolha da pessoa, por voz ou na janela
MODES = {'auto': 'Automático', 'nuvem': 'Só a nuvem', 'local': 'Só este computador'}
HEARING = ('whisper-large-v3-turbo', 'whisper-large-v3')

DOWN = {}      # (IA, modelo) -> até quando não perguntar de novo
REFUSED = {}   # IA -> a chave que ela recusou
LAST = {'who': '', 'signature': ''}
_TRIES = {}    # (IA, modelo) -> limites seguidos sem uma resposta no meio
_offline = 0   # sem internet até quando
_use = threading.local()
PATIENCE = 6  # numa conversa, quem não começa a responder neste tempo perde a vez para a próxima da fila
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
    cloud.sort(key=lambda item: item[0] != MODE['first'])  # a que a pessoa escolheu pelo nome vem antes
    if _offline > now:
        cloud = []
    here = [(LOCAL, 'local')] if local.installed() and not local.blocked() else []
    if MODE['now'] == 'nuvem':  # a daqui só entra se nenhuma da nuvem puder responder
        return cloud or here
    if MODE['now'] == 'local' and here:
        return here
    # No híbrido quem responde é a nuvem; a daqui aprende ao lado e assume quando a nuvem falta.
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
    if who == 'xai' and code in (402, 403, 429) and re.search(r'credit|spending limit|billing|licen[cs]e', words, re.I):
        DOWN.update({(who, other): now + 3600 for other in PROVIDERS[who]['models']})  # sem saldo: a chave está certa
        log.info('Grok: a conta está sem crédito')
        return
    if code in (401, 403) or code == 400 and re.search(r'API key (not valid|expired)|valid API key|incorrect API key', words, re.I):
        REFUSED[who] = key_of(who)
        tell(f"A chave {PROVIDERS[who]['of']} não foi aceita. Confira em Inteligências, nos três pontinhos.")
        return
    if code == 402 and who == 'deepseek':
        DOWN.update({(who, other): now + 3600 for other in PROVIDERS[who]['models']})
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
    log.info('Respondeu: %s (%s)', title(who), model)
    LAST['who'] = who  # trocar por causa de um limite não é assunto: a janela mostra quem está respondendo
    _TRIES.pop((who, model), None)
    _TRIES.pop('ligação', None)
    if who != LOCAL:
        _offline = 0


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
        return 'No limite até ' + time.strftime('%H:%M', time.localtime(time.time() + wait + 30))
    return 'Em uso' if LAST['who'] == who else 'Pronta'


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
    if model == 'grok-4.7':
        return 'low'  # este sempre raciocina e recusa "none"
    return 'none' if model.startswith('qwen/') else PROVIDERS[who]['effort']


# As ferramentas de cada assunto. Para quem tem pouco espaço vão só as do assunto da conversa, e cabem mais pedidos por minuto.
SUBJECTS = (
    (r'\b(vo[zc]\w*|imit\w+|copi\w+|clon\w+|grav\w+|calls?|discord|microfone|amig\w+|galera|turma|pessoal|caras|fal[ae]\w*|piada|recado|efeito)\b',
     ('voz_no_microfone', 'imitar_voz', 'copiar_voz_da_call', 'conversar_na_call', 'falar_na_call', 'copiar_minha_voz', 'gravar_voz', 'usar_voz', 'esquecer_turma')),
    (r'\b(som|sons|[áa]udio|volume|sa[íi]das?|fones?|headset|home|p ?2|caixas?|falantes?|microfone|mic|mut\w+|mudo|alto|baix\w+|ouv\w+|escut\w+|aument\w+|'
     r'abaix\w+|diminu\w+|monitor|tv|m[úu]sica|spotify|youtube|joga|troca|muda|coloca|passa|mais|menos)\b',
     ('volume', 'microfone', 'mover_som_de_programa', 'trocar_saida_de_som', 'nomear_saida_de_som', 'saida_da_voz', 'listar_saidas_de_som')),
    (r'\b(bug|erros?|falh\w+|problemas?|corrig\w+|corre[çc]\w+|consert\w+|arrum\w+|trav\w+|quebr\w+|investig\w+|diagn\w+|funciona\w*|comando|terminal|'
     r'instal\w+|desinstal\w+|pc|computador|sistema|lent\w+|configur\w+|atualiz\w+|desfa\w+|internet|driver|placa)\b',
     ('investigar', 'corrigir_arquivo', 'executar_comando', 'desfazer_correcao')),
    (r'\b(lembr\w+|alarme|avis\w+|acord\w+|despert\w+|minutos?|horas?|amanh[ãa]|cancel\w+|tarde|noite)\b', ('set_reminder', 'cancel_reminder', 'list_reminders')),
    (r'\b(program\w*|c[óo]dig\w*|sites?|p[áa]ginas?|jogos?|scripts?|apps?|aplicativ\w+|projet\w+|cri\w+|fa[zç]\w*|desenvolv\w+|bot|abr\w+|par\w+|desfa\w+)\b', ('programar',)),
    (r'\b(cli[cq]\w*|escrev\w*|digit\w*|apert\w*|tecl\w*|mouse|atalho|rol[ae]\w*|desc[ea]\w*|sob[ea]\w*|preench\w*|pesquis\w*|mand\w*|envi\w*|respond\w*|'
     r'coment\w*|post\w*|abr[ae]\w*|fech\w*|selecion\w*|play|paus\w*|pul[ae]\w*|volt\w*|curt\w*|inscrev\w*)\b', ('mouse_e_teclado',)),
    (r'\b(discord|servidor\w*|server|canal|chat|call|mensagem)\b', ('discord',)),
    (r'\b(sempre|nunca|a partir|em diante|pra frente|para frente|toda vez|apresent\w+|nome|cham\w+|combin\w+|regras?|ordens?|falei|esque[çc]\w+)\b', ('combinado',)),
    (r'\b(c[óo]pias?|backup|guard\w+|salv\w+|hd|disco)\b', ('copia_de_seguranca',)),
)


def lean(tools, messages):
    words = ' '.join(str(item.get('content') or '')[:1500] for item in messages if item['role'] in ('user', 'assistant'))
    used = {call['function']['name'] for item in messages for call in item.get('tool_calls') or []}
    out = {name for pattern, names in SUBJECTS if not re.search(pattern, words, re.I) for name in names} - used
    return [item for item in tools if item['function']['name'] not in out]


# --- dentro do cérebro do OpenUltron -------------------------------------------------


def install(brain):
    """O cérebro continua o mesmo; só o "para quem perguntar" passa a ser daqui."""
    stream = brain._chat_stream
    original = brain._endpoint
    brain._endpoint = lambda model: target(*_use.now) if getattr(_use, 'now', None) else original(model)
    brain._spare_model = lambda url, model, error: ''
    every = brain._tools
    brain._tools = lambda own_browser=True: getattr(_use, 'tools', None) or every(own_browser)
    brain._ACCEPT_REASONING_EFFORT = tuple(re.sub(r'^https?://', '', base_of(who)).split('/')[0] for who in PROVIDERS)
    brain._refuses_reasoning_effort = lambda url, answer: answer.status_code == 400 and bool(re.search('reasoning|thinking', answer.text, re.I))

    web = brain.httpx

    class Web:
        """O mesmo httpx, com o que cada IA pede a mais no corpo do pedido."""

        def __getattr__(self, name):
            return getattr(web, name)

        @staticmethod
        @contextlib.contextmanager
        def stream(method, url, **options):
            if (now := getattr(_use, 'now', None)) and isinstance(options.get('json'), dict):
                options['json'] = dress(now[0], options['json'])
                if wait := getattr(_use, 'wait', None):
                    options['timeout'] = httpx.Timeout(60, connect=2, read=wait)
            with web.stream(method, url, **options) as answer:
                if answer.status_code >= 400:
                    with contextlib.suppress(httpx.HTTPError):
                        answer.read()  # depois de fechada já não dá para saber o motivo: limite do dia, falta de saldo...
                yield answer

    if not isinstance(web, Web):
        brain.httpx = Web()

    def chat_stream(messages, *arguments, hard=False, easy=False, **options):
        options = {name: value for name, value in options.items() if name not in ('model', 'effort')}
        candidates, last = order(hard, easy), None
        if not candidates and local.installed() and not local.blocked():
            candidates = [(LOCAL, 'local')]
        turn = getattr(_use, 'turn', None)
        if turn in candidates:  # quem começou o pedido termina, com as ferramentas que chamou
            candidates.remove(turn)
            candidates.insert(0, turn)
        few = lean(every(False), messages[-7:])
        tools = len(json.dumps(few, ensure_ascii=False))
        small = [item for item in candidates if item[0] in ROOM and length(messages) + tools > ROOM[item[0]]]
        if any(who not in ROOM and who != LOCAL for who, _ in candidates):  # um texto grande vai inteiro para quem tem espaço
            candidates = [item for item in candidates if item not in small and item[0] != LOCAL] + small + [
                item for item in candidates if item[0] == LOCAL] if small else candidates
        whole = set()
        for who, model in candidates:
            if who == LOCAL and not local.wait():
                continue
            begun = False
            _use.now, _use.tools = (who, model), few if who in ROOM and (who, model) not in whole else None
            others = any(other not in (who, LOCAL) for other, _ in candidates[candidates.index((who, model)) + 1:])
            _use.wait = PATIENCE if others and not hard and who != LOCAL else None  # sem outra para tentar, ou trabalho demorado: espera
            mine = tidy(messages if LAST['signature'] == who else brain._unsigned(messages))
            if who == LOCAL:
                mine = aprender.with_lessons(mine)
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
                refused = last.response if isinstance(last, httpx.HTTPStatusError) else None
                if _use.tools and not begun and refused is not None and refused.status_code == 400 and b'tool' in refused.read():
                    whole.add((who, model))  # quis uma ferramenta que ficou de fora: mais uma vez, com todas
                    candidates.insert(candidates.index((who, model)) + 1, (who, model))
                    continue
                failed(who, model, last)
                if begun:
                    raise
            finally:
                _use.now = _use.tools = _use.wait = None
        raise last or RuntimeError('ninguém')
    return chat_stream


def dress(who, body):
    extra = PROVIDERS.get(who, {}).get('extra')
    return body if extra is None else {**{name: value for name, value in body.items() if name != 'reasoning_effort'}, **extra}


def unsigned(messages):
    """Sem o que só a IA anterior entende."""
    return [{**item, 'tool_calls': [{name: value for name, value in call.items() if name != 'extra_content'} for call in item['tool_calls']]}
            if item.get('tool_calls') else item for item in messages]


def step(who, model, messages, tools):
    """Uma volta de um trabalho longo: a mensagem inteira, com as ferramentas que ela quer usar."""
    url, headers, name = target(who, model)
    body = dress(who, {'model': name, 'messages': tidy(messages), 'tools': tools, 'max_tokens': 16000, 'temperature': .3, 'reasoning_effort': 'medium'})
    wait = httpx.Timeout(90, connect=6)
    answer = httpx.post(url, json=body, headers=headers, timeout=wait)
    if answer.status_code == 400 and body.pop('reasoning_effort', None):
        answer = httpx.post(url, json=body, headers=headers, timeout=wait)
    answer.raise_for_status()
    message = answer.json()['choices'][0]['message']
    kept = {'role': 'assistant', 'content': re.sub(r'<think>.*?</think>', '', message.get('content') or '', flags=re.S)}
    if calls := message.get('tool_calls'):
        kept['tool_calls'] = [{**call, 'id': call.get('id') or f'c{place}', 'type': 'function'} for place, call in enumerate(calls)]
    return kept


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
            body = dress(who, body)
            if body.get('reasoning_effort') == 'low':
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


def current(live):
    """Quem responde a próxima fala, pelo nome, para a janela. `live`: a conversa ao vivo vai atender."""
    if live:
        return PROVIDERS['gemini']['title']
    found = order()
    return title(found[0][0]) if found else ''


def wake_local():
    if MODE['now'] != 'nuvem':
        local.wake()


_CLOUD = r'(nuvem|online|on line)'
_HERE = r'(locais|local|offline|off line|(deste|desse|neste|nesse|do|no) (meu )?(computador|pc))'
_NAMES = {'opencode': r'open ?code|open ?cod', 'mistral': r'mistral', 'cerebras': r'cerebras', 'cohere': r'cohere', 'deepseek': r'deep ?se+[ck]\w*|dip ?si[ck]\w*', 'xai': r'x ?ai|(ia|inteligencia|gro\w+) d[oa] (x|twitter|elon|musk)( musk)?', 'zai': r'glm|z ?ai', 'groq': r'gro(q|k|c|g)\w*|grouk\w*', 'gemini': r'[gj]emini\w*|gemeni|ia d[oa] google', 'nvidia': r'(ia|inteligencia) da (nvidia|envidia|invidia)',
          'openrouter': r'open ?router|open ?rauter'}
_LEAVE = r'\b(deix\w+ de|par\w+ de|nao|sem|sai\w* d[ao]|tir\w+|deslig\w+|larg\w+|em vez d[aeo]|inves d[aeo])( (?!nuvem|online|local|locais|offline)\w+){0,4} '


_USE = r'\b(us[aeo]\w*|mud[ae]\w*|troc\w+|pass[ae]\w*|volt[ae]\w*|respond\w+|pens\w+)\b'


def mode_in(said):
    """O modo pedido em "usa a nuvem", "deixa de usar a local", "volta para o automático"; '' quando não é isso."""
    from .som import plain
    text = plain(said)
    if len(text) > 400 or re.search(r'\b(som|audio|volume|luz|carro|arquivos?|pastas?|backup|copias?|sites?|fotos?|videos?|jogos?|salv\w+|guard\w+|chaves?)\b', text):
        return ''
    if re.search(_USE, text) and not re.search(r'\b(nao|para de|deixa de|sem)\b', text):
        for who, names in _NAMES.items():
            if re.search(rf'\b({names})\b', text):
                # Os dois nomes soam iguais. Escrito com K, ou citando o X, é o Grok, se a pessoa tiver a chave dele.
                return 'xai' if who == 'groq' and usable('xai') and re.search(r'\bgro(k|uk)\w*', text) else who
    if re.search(r'\b(computador|pc)\b', text) and not re.search(r'\b(ias?|inteligencias?|modelo|cerebro|versao)\b', text):
        return ''
    if not re.search(r'\b(us\w+|mud\w+|troc\w+|fic\w+|pass\w+|volt\w+|deix\w+|coloc\w+|bot\w+|vai|respond\w+|pens\w+|modo|par\w+ de)\b', text):
        return ''
    dropped = [name for name, words in (('nuvem', _CLOUD), ('local', _HERE)) if re.search(_LEAVE + words + r'\b', text)]
    wanted = [name for name, words in (('nuvem', _CLOUD), ('local', _HERE)) if re.search(r'\b' + words + r'\b', text) and name not in dropped]
    if (wanted or dropped) == ['local'] and wanted and len(text.split()) > 14:
        return ''  # ficar só com a daqui desliga a conversa ao vivo: precisa ser um pedido curto e claro
    if len(wanted) == 1 and (len(text.split()) < 9 or re.search(r'\b(versao|modo|ias?|inteligencias?|cerebro|modelo|voce|tu|ultron|voz)\b', text)):
        return wanted[0]
    if not wanted and len(dropped) == 1:
        return 'local' if dropped == ['nuvem'] else 'nuvem'
    return 'auto' if not wanted and re.search(r'\b(modo|inteligencias?|ias?) (no |em |para o )?automatic[oa]\b|\b(pro|para o|no) (modo )?automatico\b', text) else ''


def hear(sound, rate, hints):
    """A fala em texto pela Groq, no modo da nuvem. '' quando não deu, e aí este computador entende."""
    if MODE['now'] != 'nuvem' or not usable('groq') or _offline > time.time():
        return ''
    import io

    import soundfile
    for model in HEARING:
        if DOWN.get(('groq', model), 0) > time.time():
            continue
        file = io.BytesIO()
        soundfile.write(file, sound, rate, format='FLAC', subtype='PCM_16')
        try:
            answer = httpx.post(base_of('groq') + '/audio/transcriptions', headers={'Authorization': 'Bearer ' + key_of('groq')},
                                files={'file': ('fala.flac', file.getvalue(), 'audio/flac')},
                                data={'model': model, 'language': 'pt', 'temperature': '0', 'response_format': 'json', 'prompt': hints},
                                timeout=httpx.Timeout(5, connect=2))
            answer.raise_for_status()
            return str(answer.json().get('text') or '').strip() or ' '
        except (httpx.HTTPError, ValueError) as error:
            failed('groq', model, error)
            if not isinstance(error, httpx.HTTPStatusError):
                break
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
    if answer.status_code in (401, 403) or answer.status_code == 400 and who in ('gemini', 'xai'):
        return 'recusada'
    if answer.is_success or answer.status_code == 429:
        return 'certa'
    log.info('%s: conferir a chave deu %d', title(who), answer.status_code)
    return ''


def recognise(value):
    """De qual IA é uma chave colada, pelo começo dela."""
    return next((who for who, data in PROVIDERS.items() if data['starts'] and value.startswith(data['starts'])),
                'gemini' if re.match(r'AIza|AQ\.', value) else 'xai' if value.startswith('xai-') else '')


def renew():
    """Uma chave nova apaga o que se sabia da antiga."""
    DOWN.clear()
    REFUSED.clear()
    _TRIES.clear()


def dump():
    return json.dumps({title(who): situation(who) for who in PROVIDERS} | {'IA deste computador': local.situation()}, ensure_ascii=False)
