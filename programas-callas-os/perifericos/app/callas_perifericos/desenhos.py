"""Os quatro aparelhos desenhados, com a luz na cor que cada um está usando. São SVGs montados na hora, sem imagem pronta."""
import colorsys
import math

ACESO, APAGADO = '#57cff4', '#2a3947'
ARCO = '#ff5b6e', '#ffb13d', '#5fe08a', '#57cff4', '#6f8cff', '#b98cff'
# Largura das teclas do F75, linha a linha; None é um espaço e 'botao' é o volume, no canto.
TECLAS = ((1, None, 1, 1, 1, 1, None, 1, 1, 1, 1, None, 1, 1, 1, 1, 'botao'),
          (1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 1),
          (1.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.5, 1),
          (1.75, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.25, 1),
          (2.25, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.75, 1, 1),
          (1.25, 1.25, 1.25, 6.25, 1, 1, 1, 1, 1, 1))
CORES_TECLADO = (('Vermelho', '#ff3b3b'), ('Verde', '#2fd94f'), ('Azul', '#3f6bff'), ('Amarelo', '#ffd52e'), ('Rosa', '#ff4fd0'),
         ('Ciano', '#2fe0f0'), ('Branco', '#ffffff'), ('Arco-íris', ''))
# Nome e desenho de cada efeito: a força da luz, de 0 a 1, em cada ponto de uma miniatura de 12 x 4 teclas.
EFEITOS_TECLADO = (
    (6, 'Cor fixa', lambda x, y: 1),
    (7, 'Respiração', lambda x, y: 1 - math.hypot(x - 5.5, (y - 1.5) * 2) / 8),
    (4, 'Ciclo de cores', lambda x, y: 1),
    (0, 'Ondas horizontais', lambda x, y: (x % 6) / 5),
    (2, 'Ondas verticais', lambda x, y: (y + 1) / 4),
    (1, 'Estrelas', lambda x, y: (x * 7 + y * 5) % 11 in (0, 4)),
    (3, 'Expansão dupla', lambda x, y: abs(x - 5.5) / 5.5),
    (5, 'Caleidoscópio', lambda x, y: (abs(x - 5.5) + abs(y - 1.5)) % 3 / 2),
    (8, 'Cruzamento', lambda x, y: (x if y % 2 else 11 - x) / 11),
    (9, 'Aurora', lambda x, y: .5 + .5 * math.sin(x / 2 + y)),
    (10, 'Respiração por tecla', lambda x, y: {(3, 1): 1, (8, 2): .7, (6, 0): .4}.get((x, y), 0)),
    (11, 'Panorama', lambda x, y: 1 - abs(x - 5.5) / 6),
    (12, 'Serpente', lambda x, y: (y == 1 and 2 <= x <= 7) or (x == 7 and y == 2) or (y == 3 and 7 <= x <= 9)),
    (13, 'Tornado', lambda x, y: .5 + .5 * math.sin(math.atan2(y - 1.5, x - 5.5) * 2 + math.hypot(x - 5.5, y - 1.5))),
    (14, 'Três acima e abaixo', lambda x, y: (x // 3 + y // 2) % 2),
    (15, 'Chuva', lambda x, y: max(0, 1 - ((x * 5) % 7 - y) % 7 / 3)),
    (16, 'Cata-vento', lambda x, y: (x > 5) != (y > 1)),
    (17, 'Senoidal', lambda x, y: abs(y - 1.5 - 1.5 * math.sin(x / 1.75)) < .8),
    (18, 'Cavalgada', lambda x, y: ((x + y) % 4) / 3),
    (19, 'Entrelaçado', lambda x, y: (x + y) % 2))
TAMANHOS = {'fone': (220, 220), 'mouse': (130, 220), 'teclado': (520, 220), 'controle': (300, 220)}


def mistura(fundo, cor, parte):
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (fundo, cor))
    return '#' + ''.join(f'{round(x + (y - x) * max(0, min(1, parte))):02x}' for x, y in zip(a, b))


def arco(parte):
    return '#' + ''.join(f'{round(c * 255):02x}' for c in colorsys.hsv_to_rgb(parte % 1, .68, 1))


def moldura(nome, corpo, definicoes=''):
    largura, altura = TAMANHOS[nome]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {largura} {altura}"><defs>'
            '<linearGradient id="casco" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#34414f"/>'
            '<stop offset=".45" stop-color="#1b242e"/><stop offset="1" stop-color="#0e141b"/></linearGradient>'
            '<linearGradient id="fundo" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a232d"/>'
            '<stop offset="1" stop-color="#0a0f14"/></linearGradient>'
            '<linearGradient id="borda" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7f97ab"/>'
            f'<stop offset="1" stop-color="#2c3946"/></linearGradient>{definicoes}</defs>{corpo}</svg>').encode()


def brilho(nome, cor, forca=.55):
    return (f'<radialGradient id="{nome}"><stop offset="0" stop-color="{cor}" stop-opacity="{forca}"/>'
            f'<stop offset="1" stop-color="{cor}" stop-opacity="0"/></radialGradient>')


def fone(cores=(ACESO, ACESO), ligado=True):
    """De frente, com as duas fitas de luz do G733."""
    cores = cores if ligado else (APAGADO, APAGADO)
    concha = ('<rect x="24" y="100" width="46" height="92" rx="21" fill="#0b1015" stroke="#2b3742" stroke-width="1.5"/>'
              '<rect x="14" y="94" width="38" height="104" rx="18" fill="url(#casco)" stroke="url(#borda)" stroke-width="1.6"/>')
    lados = ''
    for numero, cor in enumerate(cores):
        luz = (f'<ellipse cx="33" cy="146" rx="33" ry="74" fill="url(#luz{numero})"/>' if ligado else '')
        fita = (f'<path d="M27 111q-4 35 0 70" fill="none" stroke="{cor}" stroke-width="6" stroke-linecap="round"/>'
                + (f'<path d="M27 114q-4 32 0 64" fill="none" stroke="#ffffff" stroke-opacity=".55" stroke-width="1.6" stroke-linecap="round"/>'
                   if ligado else ''))
        lados += f'<g{" transform=" + chr(34) + "matrix(-1 0 0 1 220 0)" + chr(34) if numero else ""}>{luz}{concha}{fita}</g>'
    corpo = ('<path d="M37 104C28 -14 192 -14 183 104" fill="none" stroke="#0b1015" stroke-width="17"/>'
             '<path d="M37 104C28 -14 192 -14 183 104" fill="none" stroke="url(#borda)" stroke-width="14"/>'
             '<path d="M37 104C28 -14 192 -14 183 104" fill="none" stroke="#1e2832" stroke-width="11.5"/>'
             '<path d="M50 80C62 28 158 28 170 80" fill="none" stroke="#0b1015" stroke-width="13"/>'
             '<path d="M50 80C62 28 158 28 170 80" fill="none" stroke="#33414f" stroke-width="10"/>'
             '<path d="M60 65C78 34 142 34 160 65" fill="none" stroke="#57cff4" stroke-opacity=".5" stroke-width="1.5" stroke-dasharray="7 5"/>'
             f'{lados}'
             '<path d="M42 190q12 22 44 18" fill="none" stroke="#0b1015" stroke-width="7" stroke-linecap="round"/>'
             '<path d="M42 190q12 22 44 18" fill="none" stroke="#3b4a58" stroke-width="4.5" stroke-linecap="round"/>'
             '<rect x="80" y="200" width="24" height="13" rx="6.5" fill="#1b242e" stroke="url(#borda)" stroke-width="1.4"/>')
    return moldura('fone', corpo, brilho('luz0', cores[0]) + brilho('luz1', cores[-1]))


def mouse(cor=ACESO, ligado=True, marcado=None):
    """Visto de cima: dois botões, a roda, os dois do lado e os dois atrás da roda. `marcado` acende um deles pela posição."""
    tom = {marcado: ACESO}
    cor = cor if ligado else APAGADO
    corpo = ((f'<ellipse cx="65" cy="112" rx="65" ry="108" fill="url(#luz)"/>' if ligado else '')
             + f'<rect x="16" y="82" width="7" height="25" rx="3" fill="{tom.get(6, "#33414f")}"/>'
             f'<rect x="15" y="112" width="7" height="25" rx="3" fill="{tom.get(7, "#33414f")}"/>'
             '<path d="M65 14C35 14 23 32 22 62c-1 26 2 36 0 66-1 46 14 78 43 78s44-32 43-78c-2-30 1-40 0-66C107 32 95 14 65 14z" '
             'fill="url(#casco)" stroke="url(#borda)" stroke-width="1.8"/>'
             '<path d="M22 100c12 7 27 10 43 10s31-3 43-10" fill="none" stroke="#070b0f" stroke-width="2.4"/>'
             '<path d="M65 15v95" stroke="#070b0f" stroke-width="2.4"/>'
             '<path d="M33 40c4-10 11-16 22-18" fill="none" stroke="#a9c0d4" stroke-opacity=".35" stroke-width="2.5" stroke-linecap="round"/>'
             '<rect x="56" y="38" width="18" height="40" rx="9" fill="#070b0f"/>'
             f'<rect x="59.5" y="43" width="11" height="30" rx="5.5" fill="{mistura("#0e141b", cor, .85 if ligado else .5)}"/>'
             '<path d="M60 50h10M60 55h10M60 60h10M60 65h10" stroke="#070b0f" stroke-opacity=".55" stroke-width="1.5"/>'
             f'<rect x="60" y="83" width="10" height="8" rx="3.5" fill="{tom.get(4, "#2a3642")}" stroke="#070b0f" stroke-width="1.5"/>'
             f'<rect x="60" y="96" width="10" height="8" rx="3.5" fill="{tom.get(5, "#2a3642")}" stroke="#070b0f" stroke-width="1.5"/>'
             f'<path d="M42 178c6 11 13 16 23 16s17-5 23-16" fill="none" stroke="{cor}" stroke-width="3.6" stroke-linecap="round"/>'
             f'<path d="M56 150l9-13 9 13-9 5z" fill="{mistura("#141c24", cor, .6)}"/>')
    return moldura('mouse', corpo, brilho('luz', cor, .42))


def teclado(luz=None, ligado=True):
    """Inclinado de leve, tecla a tecla. `luz(x, y)` devolve a cor da tecla, com x e y de 0 a 1."""
    luz = luz if luz and ligado else (lambda x, y: ACESO if ligado else APAGADO)
    teclas, passo = '', 29.6
    for numero, linha in enumerate(TECLAS):
        x, y = 23.0, 26 + numero * 28.6 + (4 if numero else 0)
        vazio = (474 - sum(t for t in linha if t not in (None, 'botao')) * passo - (passo if 'botao' in linha else 0)) / max(1, linha.count(None))
        for tecla in linha:
            if tecla is None:
                x += vazio
                continue
            if tecla == 'botao':
                teclas += (f'<circle cx="{x + 14:.1f}" cy="{y + 12:.1f}" r="13" fill="url(#casco)" stroke="url(#borda)" stroke-width="1.5"/>'
                           f'<path d="M{x + 14:.1f} {y + 3:.1f}v6" stroke="{luz(1, 0)}" stroke-width="2.2" stroke-linecap="round"/>')
                continue
            largura = tecla * passo
            cor = luz((x + largura / 2 - 23) / 474, numero / 5)
            teclas += (f'<rect x="{x - .4:.1f}" y="{y - .4:.1f}" width="{largura - 2.2:.1f}" height="26" rx="6" fill="{cor}" fill-opacity="{.6 if ligado else .5}"/>'
                       f'<rect x="{x + 1:.1f}" y="{y + 1:.1f}" width="{largura - 5:.1f}" height="21.5" rx="5" fill="{mistura("#141b23", cor, .16)}"/>'
                       f'<rect x="{x + 3.6:.1f}" y="{y + 2:.1f}" width="{largura - 10.2:.1f}" height="16" rx="4" fill="{mistura("#212b36", cor, .2)}"/>'
                       f'<rect x="{x + largura / 2 - 5:.1f}" y="{y + 8.6:.1f}" width="6" height="2.6" rx="1.3" fill="{cor}" fill-opacity=".95"/>')
            x += largura
    corpo = ('<rect x="6" y="12" width="508" height="200" rx="20" fill="#070b0f"/>'
             '<rect x="6" y="8" width="508" height="198" rx="20" fill="url(#casco)" stroke="url(#borda)" stroke-width="1.8"/>'
             '<rect x="16" y="18" width="488" height="182" rx="12" fill="#070a0e"/>' + teclas)
    return moldura('teclado', corpo)


def controle(forca=1, ligado=True):
    """De frente. A única luz é a do botão Xbox, com a força do brilho escolhido."""
    cor = mistura(APAGADO, '#f4fbff', forca if ligado else 0)
    corpo = ('<path d="M62 44C68 22 112 20 118 34h64c6-14 50-12 56 10" fill="#0e141b" stroke="url(#borda)" stroke-width="1.6"/>'
             '<path d="M84 32c-34 0-44 18-54 62-8 34-18 72-12 96 5 21 25 22 40 4 14-17 24-34 42-34h100c18 0 28 17 42 34 15 18 35 17 40-4 '
             '6-24-4-62-12-96-10-44-20-62-54-62-14 0-18 8-32 8h-68c-14 0-18-8-32-8z" fill="url(#casco)" stroke="url(#borda)" stroke-width="1.8"/>'
             '<path d="M44 72c8-22 18-31 38-32" fill="none" stroke="#a9c0d4" stroke-opacity=".3" stroke-width="2.5" stroke-linecap="round"/>'
             + ''.join(f'<circle cx="{x}" cy="{y}" r="23" fill="#070b0f"/><circle cx="{x}" cy="{y}" r="17" fill="url(#casco)" stroke="#4c5d6d" stroke-width="1.5"/>'
                       f'<circle cx="{x}" cy="{y}" r="10" fill="#0e141b"/>' for x, y in ((82, 86), (186, 128)))
             + '<circle cx="114" cy="128" r="21" fill="#0a0f14"/><path d="M109 112h10v11h11v10h-11v11h-10v-11H98v-10h11z" fill="#3b4a58"/>'
             + ''.join(f'<circle cx="{x}" cy="{y}" r="10" fill="#0a0f14"/><circle cx="{x}" cy="{y}" r="6" fill="{c if ligado else mistura("#1b242e", c, .35)}"/>'
                       for x, y, c in ((218, 66, '#ffd35c'), (198, 86, '#6aa8ff'), (238, 86, '#ff7185'), (218, 106, '#62dc93')))
             + ('<circle cx="150" cy="60" r="30" fill="url(#luz)"/>' if ligado and forca else '')
             + f'<circle cx="150" cy="60" r="13" fill="#0a0f14" stroke="{cor}" stroke-width="1.6"/>'
             f'<path d="M144.5 53.500c4 1.5 8 7 10.5 13M155.5 53.500c-4 1.5-8 7-10.5 13" fill="none" stroke="{cor}" stroke-width="2.6" stroke-linecap="round"/>'
             '<rect x="127" y="82" width="12" height="7" rx="3.5" fill="#4c5d6d"/><rect x="161" y="82" width="12" height="7" rx="3.5" fill="#4c5d6d"/>'
             '<rect x="144" y="94" width="12" height="6" rx="3" fill="#4c5d6d"/>')
    return moldura('controle', corpo, brilho('luz', '#dff4ff', .5 * forca))


def luz_das_teclas(luz):
    """Cor de cada tecla no efeito, na cor e no brilho escolhidos. O F75 não informa a luz: vale a última enviada por aqui."""
    if not luz:
        return lambda x, y: arco(x * .8 + .5)
    efeito = next((desenho for codigo, _, desenho in EFEITOS_TECLADO if codigo == luz['efeito']), lambda x, y: 1)
    cor = CORES_TECLADO[luz['cor']][1] if luz['efeito'] not in (1, 4) else ''
    forca = (0, .5, .7, .85, 1)[luz['brilho']]
    return lambda x, y: mistura('#1b2530', cor or arco(x * .85), forca * float(efeito(round(x * 11), round(y * 3))))


DESENHOS = {'fone': fone, 'mouse': mouse, 'teclado': teclado, 'controle': controle}
