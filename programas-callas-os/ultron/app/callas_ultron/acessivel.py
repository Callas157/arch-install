"""Lê o Discord pela acessibilidade do sistema (AT-SPI) e diz onde está o item pedido pelo nome: servidores, canais, calls e botões.
Com "clicar", o próprio item é acionado, sem mexer no ponteiro da pessoa; se não der, o Ultron usa o mouse.

Roda no Python do sistema, que tem o gi; por isso não importa nada do Ultron. Recebe o pedido em JSON no primeiro argumento e
responde em JSON. Só lê nomes de servidores, canais e botões: nenhuma mensagem."""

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


def best(wanted, names):
    """O índice do nome mais parecido com o pedido, ou None."""
    mine, found = ' '.join(FILLER.sub(' ', plain(wanted)).split()), []
    if mine in ('', 'call', 'canal'):  # "a call" não diz qual: melhor perguntar do que adivinhar
        return None
    for index, name in enumerate(names):
        theirs = plain(name)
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
    if seen[0] > 5000 or len(above) > 40:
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
    if kind == 'pessoa':
        return [item for item in buttons if item[1] in ('link', 'list item') and under(item[3], 'diretas', 'direct messages')]
    channels = [item for item in buttons if under(item[3], 'canais', 'channels')]
    voice = re.compile(r'\b(canal de voz|voice channel)\b')
    return [item for item in channels if bool(voice.search(plain(item[2]))) == (kind == 'call')]


def short(name):
    """O nome sem o que o Discord fala em volta dele."""
    name = re.split(r'\((?:canal de|voice channel|text channel)', name, flags=re.I)[0] or name
    text = re.sub(r'\b(canal de voz|canal de texto|voice channel|text channel|\d+ men[çc](ão|ões)|não lid[oa]s?|unread)\b', ' ', name, flags=re.I)
    return ' '.join(text.replace('()', ' ').strip(' ,.-()').split())


def closest(wanted, names, most=3):
    mine = plain(wanted)
    return sorted(names, key=lambda name: difflib.SequenceMatcher(None, mine, plain(name)).ratio(), reverse=True)[:most]


def run(order, root, box, settle=time.sleep):
    """`box(item)` é (x, y, largura, altura) dentro da janela, ou None."""
    kind, wanted = order.get('tipo', ''), order.get('nome', '')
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
    index = 0 if kind in ('sair da call', 'campo') else best(wanted, names)
    if index is None:
        return {'erro': 'não achei', 'parecidos': closest(wanted, names)}
    place = box(found[index][0])
    if order.get('clicar'):
        try:
            if found[index][0].do_action(0) is not False:
                return {'nome': names[index], 'clicado': True}
        except Exception:  # noqa: BLE001 -- sem a ação, sobra o mouse
            pass
    if not place or place[2] <= 0 or place[3] <= 0:
        return {'erro': 'sem posição', 'nome': names[index]}
    return {'nome': names[index], 'caixa': list(place)}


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

    print(json.dumps(run(json.loads(sys.argv[1]), root, box), ensure_ascii=False))


if __name__ == '__main__':
    main()
