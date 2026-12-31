"""Lê o Discord pela acessibilidade do sistema (AT-SPI) e diz onde está o item pedido pelo nome: servidores, canais, calls e botões.
Com "clicar", o próprio item é acionado, sem mexer no ponteiro da pessoa; se não der, o Ultron usa o mouse.

Roda no Python do sistema, que tem o gi; por isso não importa nada do Ultron. Recebe o pedido em JSON no primeiro argumento e
responde em JSON. Lê nomes de servidores, canais e botões; mensagens, só as da conversa privada aberta e só quando o pedido é "mensagens"."""

import difflib
import json
import re
import sys
import time
import unicodedata


def plain(text):
    """Sem enfeite, emoji nem acento: 𝓒𝓸𝓷𝓿𝓮𝓻𝓼𝓪𝓼 vira conversas."""
    text = unicodedata.normalize('NFKD', unicodedata.normalize('NFKC', str(text)))
    return ' '.join(re.findall(r'[a-z0-9]+', ''.join(c for c in text.lower() if not unicodedata.combining(c))))


# O que se fala em volta do nome: "a primeira callzinha de 10 pessoas" é a Callzinha.
FILLER = re.compile(r'\b(de \d+( pessoas)?|\d+ pessoas|primeir[ao]|segund[ao]|bate papo( de voz)?|canal( de (voz|texto))?|servidor|chat|o|a|os|as|na|no|da|do)\b')


def _bare(name):
    return ' '.join(FILLER.sub(' ', plain(name)).split())


def best(wanted, names):
    """O índice do nome mais parecido com o pedido, ou None."""
    whole = plain(wanted).replace(' ', '')
    for index, name in enumerate(names):  # o nome inteiro, como está: "Fúria da Noite" tem um "da" que é dele
        if whole and plain(name).replace(' ', '') == whole and _bare(wanted) not in ('', 'call', 'canal'):
            return index
    mine, found = _bare(wanted), []  # o enchimento sai dos dois lados
    if mine in ('', 'call', 'canal'):  # "a call" não diz qual: melhor perguntar do que adivinhar
        return None
    for index, name in enumerate(names):
        theirs = _bare(name) or plain(name)
        if not mine or not theirs:
            continue
        if re.search(rf'\b{re.escape(mine)}\b', theirs):
            score = 2 + len(mine) / len(theirs)
        elif mine.replace(' ', '') in theirs.replace(' ', ''):
            score = 1.5
        elif len(theirs.replace(' ', '')) >= 5 and theirs.replace(' ', '') in mine.replace(' ', ''):
            score = 1.2 + len(theirs) / 100  # o nome inteiro veio no meio de uma frase
        else:
            score = max(difflib.SequenceMatcher(None, mine, part).ratio() for part in (theirs, *theirs.split()))
            if score < .75:
                continue
        found.append((score, -index, index))
    return max(found)[2] if found else None


def walk(node, above=(), seen=None):
    """(item, papel, nome, nomes de quem está acima), em profundidade."""
    seen = [0] if seen is None else seen
    seen[0] += 1
    if seen[0] > 12000 or len(above) > 40:
        return
    try:
        name, role = node.get_name() or '', node.get_role_name() or ''
        children = node.get_child_count()
    except Exception:  # noqa: BLE001 -- um item que sumiu no meio não para a leitura
        return
    yield node, role, name, above
    for index in range(min(children, 300)):
        try:
            child = node.get_child_at_index(index)
        except Exception:  # noqa: BLE001
            continue
        if child is not None:
            yield from walk(child, (*above, plain(name)), seen)


DIRECT = re.compile(r'\((mensagem direta|direct message)', re.I)


def nick(node):
    """O nome de usuário de verdade de uma conversa privada: é o nome da foto, "seuneto157, Não perturbar"."""
    for _, role, name, _ in walk(node):
        found = re.match(r'([a-z0-9._]{2,32})(,|$)', name) if role == 'image' else None
        if found:
            return found[1]
    return ''


def person(wanted, names, nicks):
    """Primeiro o nome de usuário, depois o apelido, por fim o parecido. Devolve os índices que servem (mais de um: perguntar)."""
    mine = plain(wanted).replace(' ', '')
    for values in (nicks, names):
        if exact := [index for index, value in enumerate(values) if mine and plain(value).replace(' ', '') == mine]:
            return exact
    bare = _bare(wanted)
    part = [index for index, (name, user) in enumerate(zip(names, nicks))
            if bare and (re.search(rf'\b{re.escape(bare)}\b', _bare(name)) or bare.replace(' ', '') in plain(user).replace(' ', ''))]
    if part:
        return part
    index = best(wanted, names)
    return [] if index is None else [index]


def choose(kind, items):
    """Só o que serve para o pedido."""
    def under(above, *words):
        return any(word in name for name in above for word in words)

    if kind == 'servidor':
        return [item for item in items if item[1] == 'tree item' and under(item[3], 'servidor', 'server')]
    if kind == 'campo':
        return [item for item in items if item[1] in ('entry', 'text') and re.match(r'(conversar|mensagem|message|enviar)', plain(item[2]))]
    buttons = [item for item in items if item[1] in ('link', 'button', 'push button', 'list item', 'tree item') and item[2]]
    if kind == 'sair da call':
        return [item for item in buttons if 'button' in item[1] and re.match(r'(desconectar|disconnect)\b', plain(item[2]))]
    if kind == 'pessoa':  # só as conversas privadas; "Amigos" e "Nitro" ficam na mesma lista
        return [item for item in buttons if item[1] in ('link', 'list item') and under(item[3], 'diretas', 'direct messages', 'privados')
                and DIRECT.search(item[2])]
    channels = [item for item in buttons if under(item[3], 'canais', 'channels')]
    voice = re.compile(r'\b(canal de voz|voice channel)\b')
    return [item for item in channels if bool(voice.search(plain(item[2]))) == (kind == 'call')]


def short(name):
    """O nome sem o que o Discord fala em volta dele."""
    name = re.split(r'\((?:canal de|voice channel|text channel|mensagem direta|direct message)', name, flags=re.I)[0] or name
    text = re.sub(r'\b(canal de voz|canal de texto|voice channel|text channel|\d+ men[çc](ão|ões)|não lid[oa]s?|unread)\b', ' ', name, flags=re.I)
    return ' '.join(text.replace('()', ' ').strip(' ,.-()').split())


def closest(wanted, names, most=3):
    mine = plain(wanted)
    return sorted(names, key=lambda name: difflib.SequenceMatcher(None, mine, plain(name)).ratio(), reverse=True)[:most]


# O nome de cada mensagem: "Autor[ Tag do servidor: X][ respondendo para Y] , texto , 17:28" (ou a data e a hora).
AFTER = re.compile(r' Tag do servidor:| Server Tag:| respondendo para | replying to | , ')


def messages(items, most=12):
    """As últimas mensagens da conversa aberta: (com quem é, [{autor, texto, hora}])."""
    listed = next((item for item in items if item[1] == 'list' and re.match(r'(mensagens em|messages in) ', item[2], re.I)), None)
    if not listed:
        return '', []
    other = re.sub(r'^(mensagens em|messages in) ', '', listed[2], flags=re.I).strip()
    found = []
    for node, role, name, _ in walk(listed[0]):
        if role != 'article' or ' , ' not in name:
            continue
        body, hour = name.rsplit(' , ', 1)
        if re.fullmatch(r'\s*\d{2}:\d{2}\s*', hour) and re.search(r' , \d{2}/\d{2}/\d{4}$', body):
            body, day = body.rsplit(' , ', 1)
            hour = f'{day}, {hour}'
        text = ' '.join(part[2] for part in walk(node) if part[1] == 'paragraph' and part[2])
        if not text:  # imagem e afins não têm parágrafo
            text = body.split(' , ', 1)[1] if ' , ' in body else ''
        found.append({'autor': AFTER.split(name)[0].strip(), 'texto': text.strip()[:600], 'hora': hour.strip(),
                      'resposta': bool(re.search(r' respondendo para | replying to ', name)), 'item': node})
    return other, found[-most:]


def run(order, root, box, settle=time.sleep, read=lambda node: None, focused=lambda node: False):
    """`box(item)` é (x, y, largura, altura) dentro da janela, ou None."""
    kind, wanted = order.get('tipo', ''), order.get('nome', '')
    if kind == 'responder':  # o botão "Responder" da mensagem certa; ele só aparece com o ponteiro em cima dela
        said = messages(list(walk(root())) if root() is not None else [], 30)[1]
        mine = plain(wanted)
        fits = [item for item in said if not mine or mine in plain(item['autor']) or mine in plain(item['texto'])]
        if not fits:
            return {'erro': 'não achei'}
        target = fits[-1]
        answer = {'autor': target['autor'], 'texto': target['texto'][:200], 'hora': target['hora']}
        for node, role, name, _ in walk(target['item']):
            if 'button' in role and plain(name) in ('responder', 'reply'):
                if order.get('clicar'):
                    node.do_action(0)
                    return {**answer, 'clicado': True}
                return {**answer, 'botao': True}
        place = box(target['item'])
        return {**answer, **({'caixa': list(place)} if place and place[3] > 0 else {})}
    if kind == 'texto':  # o que está escrito no campo de mensagem, ou na caixa de edição que está com o cursor
        for _ in range(8):  # a árvore demora a remontar quando a acessibilidade acabou de ser religada
            items = list(walk(root())) if root() is not None else []
            boxes = [item[0] for item in items if item[1] in ('entry', 'text')]
            if order.get('de') == 'foco':
                boxes = [node for node in boxes if focused(node)]
            else:
                boxes = [item[0] for item in choose('campo', items)]
            text = read(boxes[0]) if boxes else None
            if text is not None:
                return {'texto': text.replace('\ufeff', '').replace('\u200b', '').strip()[:2000]}
            settle(.5)
        return {'erro': 'sem campo'}
    if kind == 'mensagens':
        for _ in range(6):
            other, said = messages(list(walk(root())) if root() is not None else [])
            if said:
                return {'conversa': other, 'mensagens': [{key: value for key, value in item.items() if key != 'item'} for item in said]}
            settle(.5)
        return {'erro': 'sem lista'}
    found = []
    for _ in range(6):  # ao ligar a acessibilidade, o programa leva um instante para montar a lista
        found = choose(order.get('de') or ('servidor' if kind == 'lista' else kind), list(walk(root())) if root() is not None else [])
        if found:
            break
        settle(.5)
    if not found:
        return {'erro': 'sem lista'}
    names = [short(item[2]) for item in found]
    if kind == 'lista':  # as trancadas por último
        locked = ['bloqueado' in plain(item[2]) or 'locked' in plain(item[2]) for item in found]
        return {'nomes': [name + (' (trancada)' if shut else '') for shut, name in sorted(zip(locked, names), key=lambda pair: pair[0])][:100]}
    nicks = [nick(item[0]) for item in found] if kind == 'pessoa' else []
    if kind == 'pessoa':
        fit = person(wanted, names, nicks)
        if len(fit) > 1:
            return {'erro': 'não achei', 'parecidos': [f'{names[i]} ({nicks[i]})' for i in fit[:4]]}
        index = fit[0] if fit else None
    else:
        index = 0 if kind in ('sair da call', 'campo') else best(wanted, names)
    if index is None:
        return {'erro': 'não achei', 'parecidos': closest(wanted, names)}
    place = box(found[index][0])
    if order.get('clicar'):
        try:
            if found[index][0].do_action(0) is not False:
                return {'nome': names[index], 'clicado': True, **({'usuario': nicks[index]} if nicks else {})}
        except Exception:  # noqa: BLE001 -- sem a ação, sobra o mouse
            pass
    if not place or place[2] <= 0 or place[3] <= 0:
        return {'erro': 'sem posição', 'nome': names[index]}
    return {'nome': names[index], 'caixa': list(place), **({'usuario': nicks[index]} if nicks else {})}


def main():
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi

    def root():
        desktop = Atspi.get_desktop(0)
        desktop.clear_cache_single()
        for index in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(index)
            if app is not None and re.search(r'discord|vesktop|webcord|equibop|legcord', app.get_name() or '', re.I):
                return app
        return None

    def box(node):
        try:
            area = Atspi.Component.get_extents(node, Atspi.CoordType.WINDOW)
        except Exception:  # noqa: BLE001
            return None
        return area.x, area.y, area.width, area.height

    def read(node):
        try:
            return Atspi.Text.get_text(node, 0, Atspi.Text.get_character_count(node))
        except Exception:  # noqa: BLE001
            return None

    def focused(node):
        try:
            return node.get_state_set().contains(Atspi.StateType.FOCUSED)
        except Exception:  # noqa: BLE001
            return False

    print(json.dumps(run(json.loads(sys.argv[1]), root, box, read=read, focused=focused), ensure_ascii=False))


if __name__ == '__main__':
    main()
