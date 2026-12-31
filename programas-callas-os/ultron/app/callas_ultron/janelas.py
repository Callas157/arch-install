"""Mexe nas janelas abertas, pelo próprio KWin: trazer, levar para outro monitor, encaixar, minimizar, fechar."""

import json
import re

from . import som

ask = None  # função que roda um script no KWin e devolve o que ele respondeu
ACTIONS = ('listar', 'trazer para frente', 'mover para monitor', 'trocar os monitores', 'metade esquerda', 'metade direita', 'maximizar', 'tela cheia',
           'restaurar', 'minimizar', 'minimizar todas', 'fechar')
BROWSERS = r'brave|firefox|chrome|chromium|vivaldi|opera|edge|zen|librewolf|falkon'

LIST = '''const answer = {
  ponteiro: {x: workspace.cursorPos.x, y: workspace.cursorPos.y},
  monitores: workspace.screenOrder.map(s => ({nome: s.name, x: s.geometry.x, y: s.geometry.y, largura: s.geometry.width, altura: s.geometry.height})),
  janelas: workspace.stackingOrder.filter(w => w.normalWindow && w.resourceClass != "plasmashell").reverse().map(w => ({
    id: String(w.internalId), classe: String(w.resourceClass), arquivo: String(w.desktopFileName), titulo: String(w.caption).slice(0, 90),
    monitor: w.output ? w.output.name : "", ativa: w === workspace.activeWindow, minimizada: w.minimized, cheia: w.fullScreen,
    cx: w.clientGeometry ? w.clientGeometry.x : w.frameGeometry.x, cy: w.clientGeometry ? w.clientGeometry.y : w.frameGeometry.y,
    x: w.frameGeometry.x, y: w.frameGeometry.y, largura: w.frameGeometry.width, altura: w.frameGeometry.height}))};
'''
SEND = 'callDBus("br.com.callas.ultron", "/Ultron", "br.com.callas.ultron", "janelas", JSON.stringify(answer));\n'
ACT = '''const orders = %s;
const find = id => workspace.stackingOrder.find(w => String(w.internalId) === id);
const show = w => {
  w.minimized = false;
  if (w.desktops && w.desktops.length && !w.desktops.some(d => d === workspace.currentDesktop)) workspace.currentDesktop = w.desktops[0];
  workspace.activeWindow = w;
};
for (const order of orders) {
  const w = find(order.id);
  if (!w) continue;
  if (order.monitor) {
    const output = workspace.screens.find(s => s.name === order.monitor);
    if (output && w.output !== output) {
      const full = w.fullScreen, hidden = w.minimized;
      if (full) w.fullScreen = false;
      w.minimized = false;
      workspace.sendClientToScreen(w, output);
      if (full) w.fullScreen = true;
      if (hidden && order.fica) w.minimized = true;
    }
  }
  switch (order.acao) {
    case "mostrar": show(w); break;
    case "metade esquerda": case "metade direita":
      show(w); if (w.fullScreen) w.fullScreen = false;
      w.setMaximize(false, false);
      if (order.acao === "metade esquerda") workspace.slotWindowQuickTileLeft(); else workspace.slotWindowQuickTileRight();
      break;
    case "maximizar": show(w); if (w.fullScreen) w.fullScreen = false; w.setMaximize(true, true); break;
    case "tela cheia": show(w); w.fullScreen = true; break;
    case "restaurar": show(w); w.fullScreen = false; w.setMaximize(false, false); break;
    case "minimizar": w.minimized = true; break;
    case "fechar": w.closeWindow(); break;
  }
}
'''


def pointer_back(state, move):
    """Devolve o ponteiro para onde a pessoa o deixou. `state` é o que look() disse antes de ele ser mexido."""
    where, screens = state.get('ponteiro'), state.get('monitores')
    if not where or not screens:
        return
    left, top = min(item['x'] for item in screens), min(item['y'] for item in screens)
    wide = max(item['x'] + item['largura'] for item in screens) - left
    tall = max(item['y'] + item['altura'] for item in screens) - top
    move((where['x'] - left) / wide, (where['y'] - top) / tall)


def look():
    found = ask(LIST + SEND) if ask else None
    if not isinstance(found, dict) or 'janelas' not in found:
        raise RuntimeError('o KDE não respondeu quais janelas estão abertas.')
    return found


def name_of(window):
    from .ferramentas import find_program, title_of
    path = find_program(window['arquivo']) if window['arquivo'] else None
    return title_of(path) if path else re.split(r'[.]', window['classe'])[-1].replace('-', ' ').title() or window['titulo'] or 'janela'


def pick(wanted, windows):
    """As janelas do programa pedido, da frente para trás. Vazio ou "este" é a que a pessoa está usando."""
    text = som.plain(wanted)
    others = [item for item in windows if item['classe'] != 'callas-ultron']
    if not text or re.fullmatch(r'(est[ea]|ess[ea]|aquel[ea]|atual|a? ?janela|programa|janela atual|(est|ess)[ea] (janela|programa)|ativa)', text):
        front = [item for item in others if item['ativa']] or [item for item in others if not item['minimizada']]
        return front[:1]
    if text in ('tudo', 'todas', 'todos', 'todas as janelas'):
        return others
    words = [word for word in text.split() if word not in ('o', 'a', 'do', 'da', 'de', 'meu', 'minha', 'janela', 'programa')]
    if set(words) & {'navegador', 'browser', 'internet'}:
        rest = [word for word in words if word not in ('navegador', 'browser', 'internet')]
        found = [item for item in others if re.search(BROWSERS, som.plain(item['classe'] + ' ' + item['arquivo']))]
        return [item for item in found if all(word in card(item) for word in rest)] or found
    exact = [item for item in windows if all(word in card(item) for word in words)]
    return exact or [item for item in windows if any(len(word) > 3 and word in card(item) for word in words)] or [
        item for item in windows if som.plain(item['titulo']) and text in som.plain(item['titulo'])]


def card(item):
    return som.plain(' '.join((item['classe'], item['arquivo'], name_of(item)))).replace('-', ' ')


def screen(wanted, current, screens):
    """O monitor de que se fala, visto de onde a janela está."""
    text = som.plain(wanted)
    side = sorted(screens, key=lambda item: item['x'])
    names = [item['nome'] for item in screens]  # o primeiro é o principal
    if not text or len(names) < 2:
        return ''
    if exact := next((name for name in names if som.plain(name) == text), ''):
        return exact
    if re.search(r'esquerd', text):
        return side[0]['nome']
    if re.search(r'direit', text):
        return side[-1]['nome']
    if re.search(r'\b(principal|primeiro|1|um)\b', text):
        return names[0]
    if re.search(r'\b(segundo|secundario|2|dois)\b', text):
        return names[1]
    if re.search(r'\b(terceiro|3|tres)\b', text):
        return names[2] if len(names) > 2 else ''
    return names[(names.index(current) + 1) % len(names)] if current in names else names[0]


def place(name, screens):
    if len(screens) < 2:
        return 'na tela'
    order = [item['nome'] for item in screens]
    side = sorted(screens, key=lambda item: item['x'])
    where = 'da esquerda' if side[0]['nome'] == name else 'da direita' if side[-1]['nome'] == name else 'do meio'
    return f"no monitor {where}" + (', o principal' if order and order[0] == name else '')


def listing(state):
    return [{'programa': name_of(item), 'titulo': item['titulo'], 'monitor': place(item['monitor'], state['monitores']),
             **({'em_uso': True} if item['ativa'] else {}), **({'minimizada': True} if item['minimizada'] else {})} for item in state['janelas']]


def act(text, said=''):
    action, wanted, monitor = text.get('acao', ''), text.get('programa', ''), text.get('monitor', '')
    state = look()
    windows, screens = state['janelas'], state['monitores']
    if action == 'listar':
        return {'untrusted': 'as janelas abertas', 'data': listing(state)}
    if action not in ACTIONS:
        return 'Ação desconhecida. As que existem: ' + ', '.join(ACTIONS) + '.'
    if action in ('mover para monitor', 'trocar os monitores') and len(screens) < 2:
        return 'Só há um monitor ligado.'
    if action == 'trocar os monitores':
        orders = [{'id': item['id'], 'monitor': screen('outro', item['monitor'], screens[:2])} for item in windows
                  if not item['minimizada'] and item['monitor'] in [one['nome'] for one in screens[:2]]]
        ask(ACT % json.dumps(orders) + LIST + SEND)
        return 'Pronto, troquei as janelas de um monitor para o outro.'
    if action == 'minimizar todas':
        ask(ACT % json.dumps([{'id': item['id'], 'acao': 'minimizar'} for item in windows]) + LIST + SEND)
        return 'Pronto, minimizei tudo.'
    found = pick(wanted, windows)
    if not found:
        return f'Não há janela aberta de {wanted or "nenhum programa"}. Abertas: ' + (', '.join(sorted({name_of(item) for item in windows})) or 'nenhuma') + '.'
    if not re.search(r'\b(tudo|todas|todos)\b', som.plain(wanted)):
        found = found[:1]
    if action == 'mover para monitor' and screen(monitor or 'outro', found[0]['monitor'], screens) == found[0]['monitor'] and re.search(r'\boutro\b', som.plain(said)):
        monitor = 'outro'  # "tá no outro monitor, joga pra esse aqui": só dá para ser o oposto
    kind = {'mover para monitor': 'mostrar', 'trazer para frente': 'mostrar'}.get(action, action)
    orders = [{'id': item['id'], 'acao': kind, 'monitor': screen(monitor or ('outro' if action == 'mover para monitor' else ''), item['monitor'], screens)}
              for item in reversed(found)]
    now = ask(ACT % json.dumps(orders) + LIST + SEND)
    name = name_of(found[0])
    if action == 'fechar':
        return f'Pedi para o {name} fechar. Se houver algo sem salvar, ele mesmo pergunta.'
    after = next((item for item in (now or {}).get('janelas', []) if item['id'] == found[0]['id']), None)
    if not after:
        return f'Não consegui confirmar o que aconteceu com {name}.'
    if orders[-1]['monitor'] and after['monitor'] != orders[-1]['monitor']:
        return f'O KDE não deixou levar {name} para o outro monitor.'
    done = {'mostrar': 'está na frente', 'maximizar': 'está maximizado', 'tela cheia': 'está em tela cheia', 'restaurar': 'voltou ao tamanho normal',
            'minimizar': 'foi minimizado'}.get(kind, 'está na ' + action)
    return f'Pronto, {name} {done}, {place(after["monitor"], screens)}.'
