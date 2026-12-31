"""Lê o Discord pela acessibilidade do sistema (AT-SPI) e clica no item pelo nome: servidores, canais, calls e botões.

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


def best(wanted, names):
    """O índice do nome mais parecido com o pedido, ou None."""
    mine, found = plain(wanted), []
    for index, name in enumerate(names):
        theirs = plain(name)
        if not mine or not theirs:
            continue
        if re.search(rf'\b{re.escape(mine)}\b', theirs):
            score = 2 + len(mine) / len(theirs)
        elif mine.replace(' ', '') in theirs.replace(' ', ''):
            score = 1.5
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
    def under(above, word):
        return any(word in name for name in above)

    if kind == 'servidor':
        return [item for item in items if item[1] == 'tree item' and (under(item[3], 'servidor') or under(item[3], 'server'))]
    buttons = [item for item in items if item[1] in ('link', 'button', 'push button', 'list item', 'tree item') and item[2]]
    if kind == 'sair da call':
        return [item for item in buttons if re.fullmatch(r'desconectar|disconnect', plain(item[2]))]
    channels = [item for item in buttons if under(item[3], 'canais') or under(item[3], 'channels')]
    voice = re.compile(r'\b(canal de voz|voice channel)\b')
    return [item for item in channels if bool(voice.search(plain(item[2]))) == (kind == 'call')]


def short(name):
    """O nome sem o que o Discord fala em volta dele."""
    text = re.sub(r'\b(canal de voz|canal de texto|voice channel|text channel|\d+ men[çc](ão|ões)|não lid[oa]s?|unread)\b', ' ', name, flags=re.I)
    return ' '.join(text.replace('()', ' ').strip(' ,.-()').split())


def run(order, root, settle=time.sleep):
    kind, wanted = order.get('tipo', ''), order.get('nome', '')
    server = order.get('servidor', '')
    if server and kind in ('chat', 'call'):
        first = run({'tipo': 'servidor', 'nome': server}, root, settle)
        if 'erro' in first:
            return first
        settle(1.5)
    found = []
    for _ in range(6):  # ao ligar a acessibilidade, o programa leva um instante para montar a lista
        found = choose('servidor' if kind == 'lista' else kind, list(walk(root())) if root() is not None else [])
        if found:
            break
        settle(.5)
    if not found:
        return {'erro': 'sem lista'}
    names = [short(item[2]) for item in found]
    if kind == 'lista':
        return {'nomes': names[:100]}
    index = 0 if kind == 'sair da call' else best(wanted, names)
    if index is None:
        return {'erro': 'não achei', 'nomes': names[:40]}
    try:
        found[index][0].do_action(0)
    except Exception:  # noqa: BLE001
        return {'erro': 'não cliquei'}
    return {'clicou': names[index]}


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

    print(json.dumps(run(json.loads(sys.argv[1]), root), ensure_ascii=False))


if __name__ == '__main__':
    main()
