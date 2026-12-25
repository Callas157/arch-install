"""Cliente mínimo do D-Bus da sessão, só com a biblioteca padrão."""
import os
import socket
import struct

FIXOS = {'y': ('B', 1), 'b': ('I', 4), 'n': ('h', 2), 'q': ('H', 2), 'i': ('i', 4), 'u': ('I', 4), 'x': ('q', 8), 't': ('Q', 8), 'd': ('d', 8)}
CHAMADA, RESPOSTA, ERRO, SINAL = 1, 2, 3, 4
CAMPOS = {'caminho': (1, 'o'), 'interface': (2, 's'), 'membro': (3, 's'), 'erro': (4, 's'), 'resposta_a': (5, 'u'),
          'destino': (6, 's'), 'remetente': (7, 's'), 'assinatura': (8, 'g')}
NOMES = {codigo: nome for nome, (codigo, _) in CAMPOS.items()}


def tipos(assinatura):
    """Separa a assinatura em tipos completos: 'ia{sv}' vira ['i', 'a{sv}']."""
    partes, inicio, fundo = [], 0, 0
    for posicao, letra in enumerate(assinatura):
        fundo += (letra in '({') - (letra in ')}')
        if fundo == 0 and letra != 'a':
            partes.append(assinatura[inicio:posicao + 1])
            inicio = posicao + 1
    return partes


def alinhamento(tipo):
    return FIXOS[tipo][1] if tipo in FIXOS else {'g': 1, 'v': 1, '(': 8, '{': 8}.get(tipo[0], 4)


def escrever(saida, tipo, valor):
    """Acrescenta o valor a `saida`. Um 'v' é o par (assinatura, valor); um dicionário é um dict."""
    saida.extend(bytes(-len(saida) % alinhamento(tipo)))
    if tipo in FIXOS:
        saida.extend(struct.pack('<' + FIXOS[tipo][0], valor))
    elif tipo in 'so':
        texto = valor.encode()
        saida.extend(struct.pack('<I', len(texto)) + texto + b'\0')
    elif tipo == 'g':
        saida.extend(bytes([len(valor)]) + valor.encode() + b'\0')
    elif tipo == 'v':
        escrever(saida, 'g', valor[0])
        escrever(saida, *valor)
    elif tipo[0] == 'a':
        marca, item = len(saida), tipo[1:]
        saida.extend(bytes(4))
        saida.extend(bytes(-len(saida) % alinhamento(item)))
        inicio = len(saida)
        if item == 'y':
            saida.extend(valor)
        else:
            for parte in valor.items() if isinstance(valor, dict) else valor:
                escrever(saida, item, parte)
        struct.pack_into('<I', saida, marca, len(saida) - inicio)
    else:
        for parte, interno in zip(tipos(tipo[1:-1]), valor, strict=True):
            escrever(saida, parte, interno)


def ler(dados, posicao, tipo, ordem='<'):
    """Devolve (valor, próxima posição). O valor de um 'v' vem direto, sem a assinatura."""
    posicao += -posicao % alinhamento(tipo)
    if tipo in FIXOS:
        formato, tamanho = FIXOS[tipo]
        valor = struct.unpack_from(ordem + formato, dados, posicao)[0]
        return bool(valor) if tipo == 'b' else valor, posicao + tamanho
    if tipo in 'so':
        tamanho = struct.unpack_from(ordem + 'I', dados, posicao)[0]
        return bytes(dados[posicao + 4:posicao + 4 + tamanho]).decode(), posicao + 5 + tamanho
    if tipo == 'g':
        fim = posicao + 1 + dados[posicao]
        return bytes(dados[posicao + 1:fim]).decode(), fim + 1
    if tipo == 'v':
        assinatura, posicao = ler(dados, posicao, 'g', ordem)
        return ler(dados, posicao, assinatura, ordem)
    if tipo[0] == 'a':
        tamanho, posicao = ler(dados, posicao, 'u', ordem)
        posicao += -posicao % alinhamento(tipo[1:])
        fim, itens = posicao + tamanho, []
        while posicao < fim:
            item, posicao = ler(dados, posicao, tipo[1:], ordem)
            itens.append(item)
        return dict(itens) if tipo[1] == '{' else itens, posicao
    partes = []
    for parte in tipos(tipo[1:-1]):
        valor, posicao = ler(dados, posicao, parte, ordem)
        partes.append(valor)
    return tuple(partes), posicao


def montar(especie, serie, assinatura='', corpo=(), **campos):
    conteudo = bytearray()
    for tipo, valor in zip(tipos(assinatura), corpo, strict=True):
        escrever(conteudo, tipo, valor)
    if assinatura:
        campos['assinatura'] = assinatura
    mensagem = bytearray(struct.pack('<cBBBII', b'l', especie, 0, 1, len(conteudo), serie))
    escrever(mensagem, 'a(yv)', [(CAMPOS[nome][0], (CAMPOS[nome][1], valor)) for nome, valor in campos.items()])
    mensagem.extend(bytes(-len(mensagem) % 8))
    return bytes(mensagem + conteudo)


def separar(dados):
    """Tira a primeira mensagem completa de `dados` (bytearray); None se ela ainda não chegou inteira."""
    if len(dados) < 16:
        return None
    ordem = '<' if dados[0] == ord('l') else '>'
    tamanho, serie, campos = struct.unpack_from(ordem + 'III', dados, 4)
    inicio = 16 + campos + -campos % 8
    if len(dados) < inicio + tamanho:
        return None
    cabecalho, corpo = bytes(dados[:inicio]), bytes(dados[inicio:inicio + tamanho])
    del dados[:inicio + tamanho]
    mensagem = {'especie': cabecalho[1], 'serie': serie, 'quer_resposta': not cabecalho[2] & 1, 'corpo': [], 'membro': '', 'interface': ''}
    mensagem.update((NOMES[codigo], valor) for codigo, valor in ler(cabecalho, 12, 'a(yv)', ordem)[0] if codigo in NOMES)
    posicao = 0
    for tipo in tipos(mensagem.get('assinatura', '')):
        valor, posicao = ler(corpo, posicao, tipo, ordem)
        mensagem['corpo'].append(valor)
    return mensagem


def endereco():
    for opcao in os.environ.get('DBUS_SESSION_BUS_ADDRESS', '').split(';'):
        campos = dict(parte.split('=', 1) for parte in opcao.partition(':')[2].split(',') if '=' in parte)
        if opcao.startswith('unix:') and 'path' in campos:
            return campos['path']
        if opcao.startswith('unix:') and 'abstract' in campos:
            return '\0' + campos['abstract']
    return os.path.join(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'), 'bus')


class Barramento:
    def __init__(self):
        self.serie, self.recebido, self.fila = 0, bytearray(), []
        self.soquete = socket.socket(socket.AF_UNIX)
        try:
            self.soquete.settimeout(3)
            self.soquete.connect(endereco())
            self.soquete.sendall(b'\0AUTH EXTERNAL ' + str(os.getuid()).encode().hex().encode() + b'\r\n')
            resposta = b''
            while not resposta.endswith(b'\r\n'):
                if not (parte := self.soquete.recv(512)):
                    raise OSError('o D-Bus fechou a conexão')
                resposta += parte
            if not resposta.startswith(b'OK '):
                raise OSError('o D-Bus recusou a conexão')
            self.soquete.sendall(b'BEGIN\r\n')
            self.nome = self.do_sistema('Hello')[0]
        except BaseException:
            self.soquete.close()
            raise

    def enviar(self, especie, assinatura='', corpo=(), **campos):
        self.serie += 1
        self.soquete.sendall(montar(especie, self.serie, assinatura, corpo, **campos))
        return self.serie

    def chamar(self, destino, caminho, interface, membro, assinatura='', corpo=()):
        """Chama e espera a resposta; o que chegar no meio fica na fila."""
        serie = self.enviar(CHAMADA, assinatura, corpo, destino=destino, caminho=caminho, interface=interface, membro=membro)
        while True:
            while (mensagem := separar(self.recebido)) is not None:
                if mensagem.get('resposta_a') != serie:
                    self.fila.append(mensagem)
                elif mensagem['especie'] == ERRO:
                    raise OSError(f"{membro}: {mensagem.get('erro')}")
                else:
                    return mensagem['corpo']
            self.receber()

    def do_sistema(self, membro, assinatura='', corpo=()):
        return self.chamar('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', membro, assinatura, corpo)

    def receber(self):
        if not (dados := self.soquete.recv(65536)):
            raise OSError('o D-Bus fechou a conexão')
        self.recebido += dados

    def pendentes(self):
        """Mensagens já recebidas, na ordem de chegada."""
        while self.fila:
            yield self.fila.pop(0)
        while (mensagem := separar(self.recebido)) is not None:
            yield mensagem

    def fechar(self):
        self.soquete.close()
