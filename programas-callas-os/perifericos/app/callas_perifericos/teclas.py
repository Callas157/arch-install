"""Códigos de teclas e funções que o mouse entende, com nomes em português."""

FUNCOES = (
    ('Mouse', (('Clique esquerdo', (2, 0, 0)), ('Clique direito', (3, 0, 0)), ('Clique do meio', (4, 0, 0)),
               ('Avançar', (6, 0, 0)), ('Voltar', (5, 0, 0)), ('Clique duplo', (7, 0, 0)),
               ('Tiro rápido', (8, 0, 0)), ('Rolar para cima', (9, 0, 0)), ('Rolar para baixo', (10, 0, 0)),
               ('Botão desligado', (1, 0, 0)))),
    ('DPI', (('Próximo DPI', (13, 0, 0)), ('Aumentar DPI', (14, 0, 0)), ('Diminuir DPI', (15, 0, 0)))),
    ('Mídia', (('Tocar ou pausar', (0x18, 0, 0)), ('Faixa anterior', (0x16, 0, 0)), ('Próxima faixa', (0x17, 0, 0)),
               ('Aumentar volume', (0x1B, 0, 0)), ('Diminuir volume', (0x1C, 0, 0)), ('Mudo', (0x1A, 0, 0)))),
    ('Atalhos', (('Copiar', (0x11, 1, 0x06)), ('Colar', (0x11, 1, 0x19)), ('Recortar', (0x11, 1, 0x1B)),
                 ('Desfazer', (0x11, 1, 0x1D)), ('Trocar de janela', (0x11, 4, 0x2B)),
                 ('Fechar janela', (0x11, 4, 0x3D)))),
)
# Na ordem e com os números do programa original: 1 a 7. Ao lado, a posição de cada botão na memória do mouse.
BOTOES = (('Esquerdo', 0), ('Direito', 1), ('Roda (clique)', 2), ('Lateral da frente', 6), ('Lateral de trás', 7),
          ('Atrás da roda, da frente', 4), ('Atrás da roda, de trás', 5))
NUMEROS = {posicao: numero for numero, (_, posicao) in enumerate(BOTOES, 1)}
DE_FABRICA = {0: (2, 0, 0), 1: (3, 0, 0), 2: (4, 0, 0), 6: (6, 0, 0), 7: (5, 0, 0), 4: (14, 0, 0), 5: (15, 0, 0)}
CLIQUES = {0xF1: 'Clique esquerdo', 0xF2: 'Clique direito', 0xF3: 'Clique do meio', 0xF4: 'Avançar', 0xF5: 'Voltar'}
MODIFICADORES = ((1, 'Ctrl'), (2, 'Shift'), (4, 'Alt'), (8, 'Meta'), (16, 'Ctrl direito'), (32, 'Shift direito'),
                 (64, 'AltGr'), (128, 'Meta direito'))

NOMES = {0x04 + i: chr(65 + i) for i in range(26)}
NOMES.update({0x1E + i: str((i + 1) % 10) for i in range(10)})
NOMES.update({0x3A + i: f'F{i + 1}' for i in range(12)})
NOMES.update({0x59 + i: f'Num {(i + 1) % 10}' for i in range(10)})
NOMES.update({
    0x28: 'Enter', 0x29: 'Esc', 0x2A: 'Backspace', 0x2B: 'Tab', 0x2C: 'Espaço', 0x2D: 'Tecla -', 0x2E: 'Tecla =',
    0x2F: 'Tecla à direita do P', 0x30: 'Segunda à direita do P', 0x31: 'Barra invertida', 0x33: 'Tecla à direita do L',
    0x34: 'Segunda à direita do L', 0x35: 'Tecla à esquerda do 1', 0x36: 'Vírgula', 0x37: 'Ponto', 0x38: 'Tecla à direita do ponto',
    0x39: 'Caps Lock', 0x46: 'Print Screen', 0x47: 'Scroll Lock', 0x48: 'Pause', 0x49: 'Insert', 0x4A: 'Home',
    0x4B: 'Page Up', 0x4C: 'Delete', 0x4D: 'End', 0x4E: 'Page Down', 0x4F: 'Direita', 0x50: 'Esquerda',
    0x51: 'Baixo', 0x52: 'Cima', 0x53: 'Num Lock', 0x54: 'Num /', 0x55: 'Num *', 0x56: 'Num -', 0x57: 'Num +',
    0x58: 'Num Enter', 0x63: 'Num .', 0x64: 'Tecla ao lado do Shift', 0x65: 'Menu', 0x87: 'Tecla / ?',
    0xE0: 'Ctrl', 0xE1: 'Shift', 0xE2: 'Alt', 0xE3: 'Meta', 0xE4: 'Ctrl direito', 0xE5: 'Shift direito',
    0xE6: 'AltGr', 0xE7: 'Meta direito'})
NOMES.update(CLIQUES)

# Código físico do Linux (evdev) -> código USB; independe do idioma do teclado.
EVDEV = {1: 0x29, 12: 0x2D, 13: 0x2E, 14: 0x2A, 15: 0x2B, 26: 0x2F, 27: 0x30, 28: 0x28, 29: 0xE0, 39: 0x33, 40: 0x34,
         41: 0x35, 42: 0xE1, 43: 0x31, 51: 0x36, 52: 0x37, 53: 0x38, 54: 0xE5, 55: 0x55, 56: 0xE2, 57: 0x2C, 58: 0x39,
         69: 0x53, 70: 0x47, 71: 0x5F, 72: 0x60, 73: 0x61, 74: 0x56, 75: 0x5C, 76: 0x5D, 77: 0x5E, 78: 0x57,
         79: 0x59, 80: 0x5A, 81: 0x5B, 82: 0x62, 83: 0x63, 86: 0x64, 87: 0x44, 88: 0x45, 89: 0x87, 96: 0x58,
         97: 0xE4, 98: 0x54, 99: 0x46, 100: 0xE6, 102: 0x4A, 103: 0x52, 104: 0x4B, 105: 0x50, 106: 0x4F, 107: 0x4D,
         108: 0x51, 109: 0x4E, 110: 0x49, 111: 0x4C, 119: 0x48, 125: 0xE3, 126: 0xE7, 127: 0x65}
EVDEV.update({2 + i: 0x1E + i for i in range(10)})
EVDEV.update({59 + i: 0x3A + i for i in range(10)})
for inicio, letras in ((16, 'QWERTYUIOP'), (30, 'ASDFGHJKL'), (44, 'ZXCVBNM')):
    EVDEV.update({inicio + i: ord(letra) - 61 for i, letra in enumerate(letras)})


def nome_da_tecla(codigo):
    return NOMES.get(codigo, f'Tecla {codigo:#04x}')


def nome_do_atalho(modificadores, tecla):
    partes = [nome for bit, nome in MODIFICADORES if modificadores & bit]
    return ' + '.join([*partes, nome_da_tecla(tecla)] if tecla else partes)


def nome_da_funcao(codigo):
    for _, funcoes in FUNCOES:
        for nome, valor in funcoes:
            if valor == tuple(codigo):
                return nome
    if codigo[0] == 0x11:
        return nome_do_atalho(codigo[1], codigo[2])
    return 'Função do programa original'
