"""Seção do mouse: botões, macros, DPI e sensor, luz e energia."""
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import mouse, sessao, teclas
from .desenhos import TAMANHOS, mouse as desenho_do_mouse
from .paginas import Pagina
from .visual import Chave, Cor, Cores, Desenho, Deslizante, Fluxo, Lista, SemRoda, botao, cartao, linha, opcoes, texto

MODOS = ((mouse.ATE_TECLA, 'Sem parar, até apertar de novo'), (mouse.SEGURANDO, 'Enquanto eu segurar o botão'),
         (mouse.VEZES, 'Um número de vezes'))
PASSOS_VISIVEIS = 9
EXPLICA = {mouse.ATE_TECLA: 'Aperte o botão {0} para começar e aperte de novo para parar.',
           mouse.SEGURANDO: 'Repete enquanto o botão {0} estiver apertado e para quando você soltar.',
           mouse.VEZES: 'Cada toque no botão {0} repete os passos esse número de vezes, até 255, e para sozinho.'}


class Numero(SemRoda, QSpinBox):
    pass


class CapturaAtalho(QDialog):
    """Escuta uma combinação e devolve o código que o mouse entende."""

    def __init__(self, pai):
        super().__init__(pai)
        self.setWindowTitle('Atalho do teclado')
        self.setMinimumWidth(380)
        self.codigo, self.modificadores = None, 0
        coluna = QVBoxLayout(self)
        coluna.setContentsMargins(22, 20, 22, 20)
        self.rotulo = texto('Aperte a combinação de teclas…', 'secao')
        coluna.addWidget(self.rotulo)
        fileira = QHBoxLayout()
        self.usar = botao('Usar', self.accept, True)
        self.usar.setEnabled(False)
        fileira.addStretch()
        for peca in (botao('Cancelar', self.reject), self.usar):
            peca.setFocusPolicy(Qt.NoFocus)
            peca.setAutoDefault(False)
            fileira.addWidget(peca)
        coluna.addLayout(fileira)

    def event(self, evento):
        if evento.type() in (QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride):
            tecla = teclas.EVDEV.get(evento.nativeScanCode() - 8)
            if evento.type() != QEvent.ShortcutOverride and tecla and not evento.isAutoRepeat():
                self.tecla(tecla, evento.type() == QEvent.KeyPress)
            evento.accept()
            return True
        return super().event(evento)

    def tecla(self, tecla, desceu):
        if 0xE0 <= tecla <= 0xE7:
            bit = 1 << tecla - 0xE0
            self.modificadores = self.modificadores | bit if desceu else self.modificadores & ~bit
        elif desceu:
            self.codigo = (0x11, self.modificadores, tecla)
            self.rotulo.setText(teclas.nome_do_atalho(self.modificadores, tecla))
            self.usar.setEnabled(True)


class EscolhaBotao(Lista):
    """O que um botão do mouse faz."""
    PERSONALIZADO = 'atalho'

    def __init__(self, pagina):
        super().__init__()
        self.pagina, self.valor = pagina, ('codigo', (1, 0, 0))
        self.activated.connect(self.escolheu)

    def preencher(self, macros):
        self.blockSignals(True)
        self.clear()
        for grupo, funcoes in teclas.FUNCOES:
            for nome, codigo in funcoes:
                self.addItem(f'{grupo}: {nome}', ('codigo', codigo))
        for numero, macro in enumerate(macros):
            self.addItem('Macro: ' + macro.nome, ('macro', numero))
        self.addItem('Outro atalho do teclado…', self.PERSONALIZADO)
        self.blockSignals(False)
        self.por(self.valor)

    def posicao(self, valor):
        return next((i for i in range(self.count()) if self.itemData(i) == valor), -1)

    def por(self, valor):
        self.valor = valor
        if self.posicao(valor) < 0:
            nome = teclas.nome_da_funcao(valor[1]) if valor[0] == 'codigo' else 'Macro gravada no mouse'
            self.insertItem(self.count() - 1, nome, valor)
        self.setCurrentIndex(self.posicao(valor))

    def escolheu(self, indice):
        dado = self.itemData(indice)
        if dado == self.PERSONALIZADO:
            captura = CapturaAtalho(self.window())
            self.por(('codigo', captura.codigo) if captura.exec() and captura.codigo else self.valor)
        else:
            self.valor = dado
        self.pagina.macros.mostrar()
        self.pagina.mudou()


class MouseNumerado(QWidget):
    """O mouse visto de cima, com um número clicável em cada botão."""
    escolheu = Signal(int)
    # Centro de cada número no desenho; os que ficariam em cima de botão pequeno saem para o lado, com uma linha.
    LUGARES = {0: (43, 62), 1: (88, 62), 2: (65, 40), 6: (3, 92), 7: (3, 126), 4: (96, 86), 5: (96, 109)}
    PONTAS = {4: (70, 87), 5: (70, 100)}
    MARGEM = 14  # em volta do desenho, para os números do lado

    def __init__(self):
        super().__init__()
        self.setFixedSize(236, 340)
        self.svg = Desenho()
        self.grupo, self.numeros = QButtonGroup(self), {}
        for nome, posicao in teclas.BOTOES:
            numero = self.numeros[posicao] = QPushButton(str(teclas.NUMEROS[posicao]), self, objectName='numero')
            numero.setCheckable(True)
            numero.setFixedSize(28, 28)
            numero.setCursor(Qt.PointingHandCursor)
            numero.setAccessibleName(f'Botão {teclas.NUMEROS[posicao]}: {nome}')
            self.grupo.addButton(numero, posicao)
            numero.move(self.ponto(self.LUGARES[posicao]).toPoint() - QPoint(14, 14))
        self.grupo.idClicked.connect(self.escolheu.emit)

    @property
    def area(self):
        largo, alto = TAMANHOS['mouse']
        escala = min((self.width() - 2 * self.MARGEM) / largo, self.height() / alto)
        return QRectF((self.width() - largo * escala) / 2, (self.height() - alto * escala) / 2, largo * escala, alto * escala)

    def ponto(self, lugar):
        area, (largo, alto) = self.area, TAMANHOS['mouse']
        return QPointF(area.left() + lugar[0] * area.width() / largo, area.top() + lugar[1] * area.height() / alto)

    def marcar(self, posicao, com_macro):
        self.svg.por(desenho_do_mouse(marcado=posicao))
        self.numeros[posicao].setChecked(True)
        for chave, numero in self.numeros.items():
            numero.setProperty('macro', chave in com_macro)
            numero.style().unpolish(numero)
            numero.style().polish(numero)
        self.update()

    def paintEvent(self, _):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        self.svg.pintar(pintor, self.area, self.devicePixelRatioF())
        pintor.setPen(QPen(QColor('#7f97ab'), 1.4))
        for posicao, ponta in self.PONTAS.items():
            pintor.drawLine(self.ponto(ponta), self.ponto(self.LUGARES[posicao]))


class Teste(QFrame):
    """Conta os cliques que o mouse manda de verdade, para conferir a macro sem sair daqui."""
    PAUSA = 0.4  # segundos sem clique para dar a sequência por encerrada

    def __init__(self):
        super().__init__(objectName='nivel')
        self.setFixedHeight(118)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName('Área de teste da macro')
        coluna = QVBoxLayout(self)
        coluna.setContentsMargins(12, 10, 12, 10)
        coluna.setSpacing(4)
        self.titulo, self.conta = texto('', 'secao'), texto('', 'fraco')
        for rotulo in (self.titulo, self.conta):
            rotulo.setAlignment(Qt.AlignCenter)
            rotulo.setAttribute(Qt.WA_TransparentForMouseEvents)
            coluna.addWidget(rotulo)
        self.relogio = QTimer(self, interval=100)
        self.relogio.timeout.connect(self.conferir)
        self.numero = 0
        self.zerar(5)

    def zerar(self, numero):
        if numero == self.numero:
            return
        self.numero, self.cliques, self.inicio, self.ultimo = numero, 0, 0.0, 0.0
        self.relogio.stop()
        self.titulo.setText('Teste aqui')
        self.conta.setText(f'Grave no mouse, ponha o ponteiro neste quadro e aperte o botão {numero}.')

    def mousePressEvent(self, evento):
        self.recebeu(evento.button(), time.monotonic())
        evento.accept()

    mouseDoubleClickEvent = mousePressEvent

    def recebeu(self, qual, agora):
        if qual in (Qt.BackButton, Qt.ForwardButton):
            self.titulo.setText('Veio Voltar' if qual == Qt.BackButton else 'Veio Avançar')
            self.conta.setText('Este botão do mouse está sem macro. Clique em Aplicar no mouse e teste de novo.')
            self.cliques = 0
            self.relogio.stop()
            return
        if not self.cliques or agora - self.ultimo > self.PAUSA:
            self.cliques, self.inicio = 0, agora
        self.cliques, self.ultimo = self.cliques + 1, agora
        self.titulo.setText('1 clique' if self.cliques == 1 else f'{self.cliques} cliques')
        self.conta.setText(self.ritmo() + 'Clicando…')
        self.relogio.start()

    def ritmo(self):
        passou = self.ultimo - self.inicio
        return f'{round((self.cliques - 1) / passou)} por segundo. ' if self.cliques > 4 and passou > 0 else ''

    def conferir(self):
        if time.monotonic() - self.ultimo > self.PAUSA:
            self.relogio.stop()
            self.conta.setText(self.ritmo() + 'Parou.')


class EditorMacro(QWidget):
    """Primeiro o botão, no desenho; ao lado, a macro dele: como repete e a lista de passos, montada livremente."""
    NENHUMA, NOVA, AUTOMATICO = -1, -2, -3

    def __init__(self, pagina):
        super().__init__()
        self.pagina, self.macros, self.posicao = pagina, [], 7
        self.gravando, self.instante, self.carregando = False, 0.0, False
        fora = QVBoxLayout(self)
        fora.setContentsMargins(0, 0, 0, 0)
        coluna = cartao(fora, 'Macros', 'Escolha o botão no desenho, monte os passos ao lado e clique em Aplicar no mouse.')
        corpo = QHBoxLayout()
        corpo.setSpacing(22)
        coluna.addLayout(corpo)
        esquerda = QVBoxLayout()
        esquerda.setSpacing(8)
        self.mapa = MouseNumerado()
        self.mapa.escolheu.connect(self.escolher_botao)
        esquerda.addWidget(self.mapa)
        self.legenda = texto('Em roxo, os botões que já têm macro.', 'fraco')
        self.legenda.setAlignment(Qt.AlignCenter)
        esquerda.addWidget(self.legenda)
        self.teste = Teste()
        self.teste.setFixedWidth(self.mapa.width())
        esquerda.addWidget(self.teste)
        esquerda.addStretch()
        corpo.addLayout(esquerda)
        lado = QVBoxLayout()
        lado.setSpacing(10)
        corpo.addLayout(lado, 1)
        self.titulo, self.situacao = texto('', 'painel'), texto('', 'fraco')
        self.situacao.setWordWrap(True)
        lado.addWidget(self.titulo)
        lado.addWidget(self.situacao)
        self.criar = botao('Montar uma macro', lambda: self.nova(), True)
        self.criar_automatico = botao('Criar clique automático', self.automatico)
        self.criar_automatico.setToolTip('Clique esquerdo sem parar: um toque no botão liga, outro desliga.')
        self.fileira(lado, self.criar, self.criar_automatico)
        self.qual = Lista()
        self.qual.activated.connect(self.escolher_macro)
        self.apagar = botao('Apagar macro', self.remover)
        self.rotulo_qual = linha(lado, 'Macro deste botão', self.qual, self.apagar)
        self.direita = QWidget()
        lado.addWidget(self.direita)
        lado.addStretch()
        lado = QVBoxLayout(self.direita)
        lado.setContentsMargins(0, 0, 0, 0)
        lado.setSpacing(10)
        self.nome = QLineEdit()
        self.nome.setMaxLength(20)
        self.nome.setPlaceholderText('Nome da macro')
        self.nome.textEdited.connect(self.renomear)
        self.modo, self.vezes = Lista(), Numero()
        for codigo, nome in MODOS:
            self.modo.addItem(nome, codigo)
        self.vezes.setRange(1, 255)
        self.modo.activated.connect(self.repeticao)
        self.vezes.valueChanged.connect(self.repeticao)
        rotulos = [self.rotulo_qual, linha(lado, 'Nome', self.nome), linha(lado, 'Repetir', self.modo, self.vezes)]
        self.explica = texto('', 'fraco')
        self.explica.setWordWrap(True)
        lado.addWidget(self.explica)
        lado.addWidget(self.montar_adicao(rotulos))
        for rotulo in rotulos:
            rotulo.setMinimumWidth(130)
        self.montar_lista(lado)

    @staticmethod
    def fileira(pai, *pecas):
        fileira = QHBoxLayout()
        fileira.setSpacing(8)
        for peca in pecas:
            fileira.addWidget(peca)
        fileira.addStretch()
        pai.addLayout(fileira)

    def montar_adicao(self, rotulos):
        quadro = QFrame(objectName='nivel')
        coluna = QVBoxLayout(quadro)
        coluna.setContentsMargins(14, 12, 14, 14)
        coluna.setSpacing(10)
        coluna.addWidget(texto('Adicionar passos', 'secao'))
        self.tecla = Lista()
        for codigo, nome in (*teclas.CLIQUES.items(), *((c, n) for c, n in teclas.NOMES.items() if c not in teclas.CLIQUES)):
            self.tecla.addItem(nome, codigo)
        self.gravar = botao('Gravar teclas', self.alternar)
        self.gravar.setFocusPolicy(Qt.NoFocus)
        self.espera, self.quantas = Numero(), Numero()
        self.espera.setRange(10, mouse.MAX_ESPERA)
        self.espera.setSingleStep(10)
        self.espera.setSuffix(' ms')
        self.quantas.setRange(1, mouse.MAX_PASSOS // 2)
        for peca in (self.espera, self.quantas):
            peca.setMinimumWidth(110)
        self.quantas.valueChanged.connect(lambda n: self.quantas.setSuffix(' vez' if n == 1 else ' vezes'))
        self.quantas.setSuffix(' vez')
        self.par = botao('Apertar e soltar', lambda: self.adicionar(True, False), True)
        self.aperta = botao('Só apertar', lambda: self.adicionar(True))
        self.solta = botao('Só soltar', lambda: self.adicionar(False))
        rotulos += [linha(coluna, 'Clique ou tecla', self.tecla, self.gravar),
                    linha(coluna, 'Espera e vezes', self.espera, self.quantas)]
        self.espera.setAccessibleName('Espera')
        self.quantas.setAccessibleName('Quantas vezes adicionar')
        self.fileira(coluna, self.par, self.aperta, self.solta)
        for peca in (self.gravar, self.apagar):
            peca.setAccessibleName('')  # em botão, vale o próprio texto
        for lista in (self.qual, self.modo, self.tecla):  # o nome mais comprido não pode empurrar a tela para fora
            lista.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            lista.setMinimumContentsLength(8)
        return quadro

    def montar_lista(self, lado):
        self.contagem = texto('', 'fraco')
        self.contagem.setWordWrap(True)
        lado.addWidget(self.contagem)
        self.tabela = QTableWidget(0, 4)
        self.tabela.setHorizontalHeaderLabels(['Passo', 'Clique ou tecla', 'Ação', 'Espera (ms)'])
        self.tabela.setAccessibleName('Passos da macro')
        self.tabela.verticalHeader().hide()
        self.tabela.verticalHeader().setDefaultSectionSize(32)
        cabecalho = self.tabela.horizontalHeader()
        cabecalho.setFixedHeight(36)
        cabecalho.setSectionResizeMode(QHeaderView.Stretch)
        cabecalho.setSectionResizeMode(0, QHeaderView.Fixed)
        self.tabela.setColumnWidth(0, 64)
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.setFixedHeight(40 + 32 * PASSOS_VISIVEIS)
        self.tabela.itemChanged.connect(self.editou)
        self.tabela.cellDoubleClicked.connect(self.inverter)
        lado.addWidget(self.tabela)
        self.ferramentas = [botao(nome, acao) for nome, acao in (
            ('Duplicar', self.duplicar), ('Subir', lambda: self.mover(-1)), ('Descer', lambda: self.mover(1)),
            ('Remover', self.tirar), ('Limpar', self.limpar))]
        self.fileira(lado, *self.ferramentas)
        self.todas = botao('Usar a espera acima em todos os passos', self.igualar)
        self.fileira(lado, self.todas)

    @property
    def escolha(self):
        """O que o botão marcado no desenho faz."""
        return self.pagina.escolhas[self.posicao]

    @property
    def atual(self):
        tipo, numero = self.escolha.valor
        return self.macros[numero] if tipo == 'macro' and 0 <= numero < len(self.macros) else None

    def por(self, macros):
        self.macros = macros
        self.mostrar()

    def escolher_botao(self, posicao):
        self.parar()
        self.posicao = posicao
        self.mostrar()
        self.pagina.mudou()

    def escolher_macro(self, _):
        numero = self.qual.currentData()
        if numero in (self.NOVA, self.AUTOMATICO):
            self.nova() if numero == self.NOVA else self.automatico()
            return
        self.parar()
        self.escolha.por(('macro', numero) if numero >= 0 else ('codigo', self.pagina.sem_macro(self.posicao)))
        self.mostrar()
        self.pagina.mudou()

    def mostrar(self):
        self.parar()
        macro, self.carregando = self.atual, True
        numero = teclas.NUMEROS[self.posicao]
        com_macro = {posicao for posicao, escolha in self.pagina.escolhas.items() if escolha.valor[0] == 'macro'}
        self.mapa.marcar(self.posicao, com_macro)
        self.legenda.setVisible(bool(com_macro))
        self.teste.zerar(numero)
        self.titulo.setText(f'Botão {numero}: {teclas.BOTOES[numero - 1][0]}')
        funcao = teclas.nome_da_funcao(self.pagina.sem_macro(self.posicao))
        for peca in (self.criar, self.criar_automatico):
            peca.setVisible(macro is None)
        self.qual.clear()
        self.qual.addItem(f'Nenhuma ({funcao})', self.NENHUMA)
        for indice, outra in enumerate(self.macros):
            self.qual.addItem(outra.nome, indice)
        self.qual.addItem('Montar outra macro…', self.NOVA)
        self.qual.addItem('Criar clique automático…', self.AUTOMATICO)
        self.qual.setCurrentIndex(self.qual.findData(self.escolha.valor[1] if macro else self.NENHUMA))
        for peca in (self.qual, self.rotulo_qual):
            peca.setVisible(bool(self.macros))
        self.apagar.setVisible(macro is not None)
        self.direita.setVisible(macro is not None)
        self.nome.setText(macro.nome if macro else '')
        self.modo.setCurrentIndex(self.modo.findData(macro.modo if macro else mouse.VEZES))
        self.vezes.setValue(macro.vezes if macro else 1)
        self.explicar()
        self.carregando = False
        self.situar()
        self.passos()

    def situar(self):
        """Diz se a macro já está no mouse: montar aqui não muda nada nele até aplicar."""
        macro, iguais = self.atual, [teclas.NUMEROS[posicao] for posicao, escolha in self.pagina.escolhas.items()
                                     if posicao != self.posicao and escolha.valor == self.escolha.valor]
        if macro is None:
            recado = f'Sem macro. Hoje faz: {teclas.nome_da_funcao(self.escolha.valor[1])}.'
        elif self.pagina.falta_gravar(self.posicao):
            recado = 'Ainda não está no mouse. Quando terminar, clique em Aplicar no mouse.'
        else:
            recado = 'Gravada no mouse. Se o botão não responder, clique em Aplicar no mouse para gravar de novo.'
        if macro and iguais:
            recado += f' O botão {" e o ".join(map(str, sorted(iguais)))} usa a mesma macro: mudar aqui muda lá também.'
        if macro and any(codigo in teclas.CLIQUES and espera < sessao.MINIMO for codigo, _, espera in macro.passos) \
                and (estado := sessao.cliques_rapidos()) != 'sim':
            recado += ' Falta um passo: ' + (
                'saia da sessão do computador e entre de novo, senão o sistema junta estes cliques rápidos em um só.' if estado == 'entrar'
                else f'o sistema junta cliques com espera abaixo de {sessao.MINIMO} ms em um só. Atualize pela Central ou aumente a espera.')
        self.situacao.setText(recado)

    def passos(self, linhas=()):
        macro, self.carregando = self.atual, True
        passos = macro.passos if macro else []
        self.tabela.setRowCount(len(passos))
        for numero, (codigo, desceu, espera) in enumerate(passos):
            for coluna, valor in enumerate((str(numero + 1), teclas.nome_da_tecla(codigo), 'Apertar' if desceu else 'Soltar', str(espera))):
                item = QTableWidgetItem(valor)
                if coluna < 3:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if coluna == 2:
                    item.setForeground(QColor('#91e3ff' if desceu else '#c3b0ff'))
                self.tabela.setItem(numero, coluna, item)
        self.tabela.clearSelection()
        for numero in linhas:
            for coluna in range(4):
                self.tabela.item(numero, coluna).setSelected(True)
        if linhas:
            self.tabela.scrollToItem(self.tabela.item(max(linhas), 0))
        usados = len(macro.pares()) if macro else 0
        self.contagem.setText(f'{usados} de {mouse.MAX_PASSOS} passos. Dois cliques na espera mudam o tempo; dois cliques na ação trocam '
                              'apertar por soltar.' if usados else 'Nenhum passo ainda. Adicione acima ou grave do teclado.')
        for peca in (*self.ferramentas, self.todas):
            peca.setEnabled(bool(usados))
        for peca in (self.par, self.aperta, self.solta):
            peca.setEnabled(usados < mouse.MAX_PASSOS)
        self.carregando = False

    def explicar(self):
        self.vezes.setVisible(self.modo.currentData() == mouse.VEZES)
        self.explica.setText(EXPLICA[self.modo.currentData()].format(teclas.NUMEROS[self.posicao]))

    def automatico(self):
        """O mesmo que o programa original gravou no mouse do Callas: 23 cliques de 10 ms, repetidos até o botão ser apertado de novo."""
        self.nova('Clique automático', [[0xF1, desceu, 10] for _ in range(mouse.CLIQUES_DA_VOLTA) for desceu in (True, False)])

    def nova(self, nome='', passos=(), modo=mouse.ATE_TECLA):
        usados = {macro.nome for macro in self.macros}
        self.parar()
        nomes = [nome] if nome and nome not in usados else (f'{nome or "Macro"} {n}' for n in range(1 if not nome else 2, 999))
        self.macros.append(mouse.Macro(next(n for n in nomes if n not in usados), list(passos), modo))
        self.escolha.valor = ('macro', len(self.macros) - 1)
        self.mostrar()
        self.pagina.macros_mudaram()

    def remover(self):
        """Os botões que usavam a macro voltam a fazer o que faziam."""
        self.parar()
        tirada = self.escolha.valor[1]
        del self.macros[tirada]
        for posicao, escolha in self.pagina.escolhas.items():
            tipo, numero = escolha.valor
            if tipo == 'macro' and numero == tirada:
                escolha.valor = ('codigo', self.pagina.sem_macro(posicao))
            elif tipo == 'macro' and numero > tirada:
                escolha.valor = ('macro', numero - 1)
        self.mostrar()
        self.pagina.macros_mudaram()

    def renomear(self, nome):
        self.atual.nome = nome.strip() or 'Macro'
        self.qual.setItemText(self.qual.currentIndex(), self.atual.nome)
        self.pagina.macros_mudaram()

    def repeticao(self, *_):
        if self.atual and not self.carregando:
            self.atual.modo, self.atual.vezes = self.modo.currentData(), self.vezes.value()
            self.explicar()
            self.pagina.macros_mudaram()

    # --- passos ---

    def marcadas(self):
        return sorted({indice.row() for indice in self.tabela.selectedIndexes()})

    def mudou_passos(self, linhas=()):
        self.passos(linhas)
        self.pagina.macros_mudaram()

    def inserir(self, novos):
        """Depois do último passo marcado ou, sem nenhum marcado, no fim. Só entra o que couber inteiro no mouse."""
        passos, marcadas = self.atual.passos, self.marcadas()
        if len(self.atual.pares()) + len(mouse.Macro('', novos).pares()) > mouse.MAX_PASSOS:
            return False
        lugar = marcadas[-1] + 1 if marcadas else len(passos)
        passos[lugar:lugar] = novos
        self.mudou_passos(range(lugar, lugar + len(novos)))
        return True

    def adicionar(self, *acoes):
        self.parar()
        self.espera.interpretText()
        self.quantas.interpretText()
        espera, quantas = round(self.espera.value() / 10) * 10, self.quantas.value()
        volta = [[self.tecla.currentData(), desceu, espera] for desceu in acoes]
        livres = (mouse.MAX_PASSOS - len(self.atual.pares())) // len(mouse.Macro('', volta).pares())
        cabem = min(quantas, livres)
        if cabem:
            self.inserir([list(passo) for _ in range(cabem) for passo in volta])
        if cabem < quantas:
            self.contagem.setText(f'Couberam só {cabem} de {quantas}: o mouse guarda até {mouse.MAX_PASSOS} passos por macro.')

    def duplicar(self):
        copia = [list(self.atual.passos[numero]) for numero in self.marcadas()]
        if not copia:
            self.contagem.setText('Marque na lista os passos que quer duplicar.')
        elif not self.inserir(copia):
            self.contagem.setText(f'Não cabe: o mouse guarda até {mouse.MAX_PASSOS} passos por macro.')

    def mover(self, passo):
        marcadas, passos = self.marcadas(), self.atual.passos
        if not marcadas or marcadas[0] + passo < 0 or marcadas[-1] + passo >= len(passos):
            return
        for numero in marcadas if passo < 0 else reversed(marcadas):
            passos.insert(numero + passo, passos.pop(numero))
        self.mudou_passos([numero + passo for numero in marcadas])

    def tirar(self):
        for numero in reversed(self.marcadas()):
            del self.atual.passos[numero]
        self.mudou_passos()

    def limpar(self):
        self.atual.passos.clear()
        self.mudou_passos()

    def igualar(self):
        self.espera.interpretText()
        for passo in self.atual.passos:
            passo[2] = round(self.espera.value() / 10) * 10
        self.mudou_passos()

    def inverter(self, numero, coluna):
        if coluna == 2:
            self.atual.passos[numero][1] = not self.atual.passos[numero][1]
            self.mudou_passos([numero])

    def editou(self, item):
        if self.carregando or item.column() != 3:
            return
        passo = self.atual.passos[item.row()]
        try:
            passo[2] = max(10, min(mouse.MAX_ESPERA, round(int(item.text()) / 10) * 10))
        except ValueError:
            pass
        self.mudou_passos([item.row()])

    # --- gravação pelo teclado ---

    def alternar(self):
        if self.gravando:
            self.parar()
            return
        self.gravando, self.instante, self.presas = True, 0.0, set()
        self.gravar.setText('Parar gravação')
        self.contagem.setText('Gravando: digite a sequência. Só as teclas apertadas nesta janela são gravadas.')
        self.grabKeyboard()

    def parar(self):
        if not self.gravando:
            return
        self.gravando = False
        self.releaseKeyboard()
        self.gravar.setText('Gravar teclas')
        if self.atual:
            self.atual.passos += [[codigo, False, 10] for codigo in self.presas]
            self.mudou_passos()

    def hideEvent(self, evento):
        self.parar()
        super().hideEvent(evento)

    def event(self, evento):
        tipos = QEvent.KeyPress, QEvent.KeyRelease, QEvent.ShortcutOverride
        if self.gravando and evento.type() in tipos:
            tecla = teclas.EVDEV.get(evento.nativeScanCode() - 8)
            if tecla and evento.type() != QEvent.ShortcutOverride and not evento.isAutoRepeat():
                self.registrar(tecla, evento.type() == QEvent.KeyPress, time.monotonic())
            evento.accept()
            return True
        return super().event(evento)

    def registrar(self, tecla, desceu, agora):
        if desceu == (tecla in self.presas):
            return  # soltura de uma tecla apertada antes da gravação
        passos = self.atual.passos
        if self.instante and passos:
            passos[-1][2] = max(10, min(mouse.MAX_ESPERA, round((agora - self.instante) * 100) * 10))
        self.instante = agora
        (self.presas.add if desceu else self.presas.discard)(tecla)
        passos.append([tecla, desceu, 10])
        self.passos()
        self.tabela.scrollToBottom()
        if len(self.atual.pares()) + len(self.presas) >= mouse.MAX_PASSOS:
            self.parar()


class PaginaMouse(Pagina):
    chave, titulo = 'mouse', 'Attack Shark X6'

    partes = (('botoes', 'Botões', 'O que cada um faz'), ('macros', 'Macros', 'Sequências de teclas'),
              ('dpi', 'DPI e sensor', 'Velocidade e resposta'), ('luz', 'Luz e energia', 'Cor, brilho e descanso'))

    def montar(self):
        self.ajustes, self.guardadas, self.lendo, self.montando = None, {}, False, False
        self.montar_botoes()
        self.macros = EditorMacro(self)
        self.colunas['macros'].addWidget(self.macros)
        self.macros.mostrar()
        self.montar_dpi()
        self.montar_luz()
        self.rodape.addWidget(botao('Ler do mouse', lambda: self.ler(True)))
        self.aplicar = botao('Aplicar no mouse', self.gravar, True)
        self.rodape.addWidget(self.aplicar)
        self.liberar(False)

    def montar_botoes(self):
        coluna = cartao(self.colunas['botoes'], 'O que cada botão faz')
        self.escolhas, celulas = {}, []
        for numero, (nome, posicao) in enumerate(teclas.BOTOES, 1):
            escolha = self.escolhas[posicao] = EscolhaBotao(self)
            escolha.setAccessibleName(nome)
            celula = QWidget(objectName='fundo')
            pilha = QVBoxLayout(celula)
            pilha.setContentsMargins(0, 0, 0, 0)
            pilha.setSpacing(5)
            pilha.addWidget(QLabel(f'{numero}. {nome}', objectName='fraco'))
            pilha.addWidget(escolha)
            celulas.append(celula)
        coluna.addWidget(Fluxo(celulas, 270, 3, 14))

    def montar_dpi(self):
        coluna = cartao(self.colunas['dpi'], 'Níveis de DPI', 'O botão de DPI do mouse passa por estes níveis, e a cor mostra qual está em '
                        'uso. Clique em Nível para usar um deles.')
        self.quantos, self.em_uso = Numero(), QButtonGroup(self)
        self.quantos.setRange(1, 8)
        self.quantos.valueChanged.connect(self.ajustar_niveis)
        linha(coluna, 'Quantidade de níveis', self.quantos)
        self.niveis = []
        for numero in range(8):
            quadro = QFrame(objectName='nivel')
            pilha = QVBoxLayout(quadro)
            pilha.setContentsMargins(12, 10, 12, 12)
            pilha.setSpacing(8)
            usar = QPushButton(f'Nível {numero + 1}', objectName='opcao')
            usar.setCheckable(True)
            usar.setCursor(Qt.PointingHandCursor)
            usar.setToolTip('Usar este nível')
            self.em_uso.addButton(usar, numero)
            pilha.addWidget(usar)
            valor, cor = Numero(), Cor()
            valor.setAccessibleName(f'DPI do nível {numero + 1}')
            cor.setAccessibleName(f'Cor do nível {numero + 1}')
            valor.setRange(50, 26000)
            valor.setSingleStep(50)
            fileira = QHBoxLayout()
            fileira.setSpacing(8)
            fileira.addWidget(valor, 1)
            fileira.addWidget(cor)
            pilha.addLayout(fileira)
            valor.valueChanged.connect(self.mudou)
            cor.mudou.connect(self.mudou)
            self.niveis.append((valor, cor, quadro))
        self.em_uso.idClicked.connect(lambda _: (self.marcar_nivel(), self.mudou()))
        coluna.addWidget(Fluxo([quadro for _, _, quadro in self.niveis], 200, 4))
        coluna = cartao(self.colunas['dpi'], 'Sensor')
        self.taxa = opcoes({codigo: f'{hertz} Hz' for codigo, hertz in mouse.TAXAS})
        self.taxa.mudou.connect(self.mudou)
        linha(coluna, 'Taxa de resposta', self.taxa)
        self.sensor = {'sincronia': Chave('Sincronizar o movimento (Motion Sync)'),
                       'ondulacao': Chave('Reduzir tremido em DPI alto (Ripple Control)'),
                       'linha': Chave('Endireitar linhas (Angle Snap)')}
        for caixa in self.sensor.values():
            caixa.clicked.connect(self.mudou)
            coluna.addWidget(caixa)

    def montar_luz(self):
        coluna = cartao(self.colunas['luz'], 'Luz')
        self.modo, self.cor = Lista(), Cores()
        for codigo, nome in mouse.LUZES:
            self.modo.addItem(nome, codigo)
        self.brilho, self.velocidade = Deslizante(1, 8, lambda v: f'{v} de 8'), Deslizante(4, 8, lambda v: f'{v - 3} de 5')
        linha(coluna, 'Efeito', self.modo)
        self.rotulo_cor = linha(coluna, 'Cor', self.cor)
        self.rotulo_brilho = linha(coluna, 'Brilho', self.brilho)
        self.rotulo_velocidade = linha(coluna, 'Velocidade', self.velocidade)
        self.modo.activated.connect(lambda _: (self.ajustar_luz(), self.mudou()))
        coluna = cartao(self.colunas['luz'], 'Energia e clique')
        self.dormir = Deslizante(1, 60, lambda v: f'{v / 2:g} min'.replace('.', ','))
        self.fundo = Deslizante(1, 60, lambda v: f'{v} min')
        self.resposta = Deslizante(4, 50, lambda v: f'{v} ms', 2)
        linha(coluna, 'Apagar a luz após', self.dormir)
        linha(coluna, 'Hibernar após', self.fundo)
        linha(coluna, 'Tempo de resposta do clique', self.resposta)
        for peca in (self.cor, self.brilho, self.velocidade, self.dormir, self.fundo, self.resposta):
            peca.mudou.connect(self.mudou)
        self.montar_registro()

    def montar_registro(self):
        coluna = cartao(self.colunas['luz'], 'Registro da bateria', 'O app anota sozinho o que o mouse informa, com e sem o cabo, '
                        'para dar para ver depois como a bateria se comportou.')
        self.registro = coluna.parentWidget()
        self.perguntar = Chave('Perguntar ao mouse de hora em hora')
        self.perguntar.setToolTip('Lê um ajuste do mouse e anota o que ele responde. Nada é gravado nele.')
        self.perguntar.setChecked(bool(self.aparelho.memoria.ler('mouse_perguntar')))
        self.perguntar.clicked.connect(self.aparelho.perguntar_de_hora_em_hora)
        coluna.addWidget(self.perguntar)
        linha(coluna, 'Arquivo do registro', botao('Abrir', self.abrir_registro))

    def abrir_registro(self):
        caminho = self.aparelho.registro.caminho
        if not caminho.is_file():
            self.aviso.setText('Ainda não há nada anotado.')
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho))):
            self.aviso.setText(f'O registro está em {caminho}')

    # --- estado da página ---

    def liberar(self, ligado):
        for coluna in self.colunas.values():  # o registro não depende do mouse acordado
            for indice in range(coluna.count()):
                peca = coluna.itemAt(indice).widget()
                if peca is not None and peca is not self.registro:
                    peca.setEnabled(ligado)
        self.aplicar.setEnabled(ligado and self.pode_aplicar())

    def mostrar(self, leitura):
        super().mostrar(leitura)
        if leitura.ligado and self.isVisible() and self.ajustes is None:
            self.abrir()
        elif not leitura.ligado and self.ajustes is None:
            self.aviso.setText('Mexa no mouse para ler os ajustes dele.')

    def abrir(self):
        if self.ajustes is None and self.aparelho.leitura.ligado:
            self.ler()

    def ler(self, do_mouse=False):
        if self.lendo:
            return
        if self.ajustes and self.tem_mudanca() and QMessageBox.question(
                self, 'Ler de novo', 'Descartar as mudanças que ainda não foram aplicadas?') != QMessageBox.Yes:
            return
        self.lendo = True
        self.liberar(False)
        self.pedir(lambda: self.aparelho.ler_ajustes(do_mouse), self.recebeu, 'Lendo os ajustes do mouse…')

    def recebeu(self, resultado, erro):
        self.lendo = False
        if erro:
            self.liberar(self.ajustes is not None)
            return
        self.ajustes, guardadas = resultado
        # A macro continua na memória do mouse depois que o botão volta a fazer outra coisa; só vale a que um botão usa.
        self.guardadas = {posicao: macro for posicao, macro in guardadas.items() if self.ajustes.botao(posicao)[0] == 0x12}
        biblioteca = self.biblioteca()
        ligadas = {}
        for posicao, macro in self.guardadas.items():
            if macro is None:
                continue
            numero = next((i for i, outra in enumerate(biblioteca) if outra.igual(macro)), None)
            if numero is None and (numero := next((i for i, outra in enumerate(biblioteca) if self.repetida(outra, macro)), None)) is not None:
                biblioteca[numero].passos = [list(passo) for passo in macro.passos]
            if numero is None:
                nome = next((n for n, p in teclas.BOTOES if p == posicao), str(posicao + 1))
                macro.nome = macro.nome or nome[:20]
                biblioteca.append(macro)
                numero = len(biblioteca) - 1
            ligadas[posicao] = ('macro', numero)
        self.preencher(biblioteca, ligadas)

    @staticmethod
    def repetida(curta, macro):
        """Versões até a 2.4 gravavam repetida a sequência curta de uma macro sem parar; agora a tela mostra o que está no mouse."""
        voltas = len(macro.passos) // len(curta.passos) if curta.passos else 0
        return voltas > 1 and curta.modo == macro.modo == mouse.ATE_TECLA and curta.passos * voltas == macro.passos

    def biblioteca(self):
        macros = []
        for dados in self.central.config.ler('macros', []):
            try:
                macros.append(mouse.Macro.de_dados(dados))
            except (KeyError, TypeError, ValueError):
                continue
        return macros

    def preencher(self, biblioteca, ligadas):
        a, self.montando = self.ajustes, True
        for posicao, escolha in self.escolhas.items():
            escolha.valor = ligadas.get(posicao, ('codigo', a.botao(posicao)))
        for escolha in self.escolhas.values():
            escolha.preencher(biblioteca)
        self.macros.por(biblioteca)
        dpis = a.dpis()
        for (valor, cor, _), dpi, tom in zip(self.niveis, dpis + [800] * 8, a.cores()):
            valor.setValue(dpi)
            cor.por(tom)
        self.quantos.setValue(len(dpis))
        self.ajustar_niveis()
        self.em_uso.button(min(a.dpi_atual, len(dpis) - 1)).setChecked(True)
        self.marcar_nivel()
        for nome, ligado in a.sensor().items():
            self.sensor[nome].setChecked(ligado)
        self.taxa.por(a.taxa)
        luz = a.luz()
        if self.modo.findData(luz['modo']) < 0:
            self.modo.addItem('Efeito do programa original', luz['modo'])
        self.modo.setCurrentIndex(self.modo.findData(luz['modo']))
        self.cor.por(luz['cor'])
        self.brilho.por(luz['brilho'])
        self.velocidade.por(luz['velocidade'])
        self.dormir.por(luz['dormir'] * 2)
        self.fundo.por(luz['dormir_fundo'])
        self.resposta.por(luz['resposta'])
        self.ajustar_luz()
        self.montando = False
        self.guardar_macros()
        self.contar()
        self.liberar(True)

    def ajustar_niveis(self, *_):
        total, atual = self.quantos.value(), max(0, self.em_uso.checkedId())
        for numero, (_, _, quadro) in enumerate(self.niveis):
            quadro.setVisible(numero < total)
        self.em_uso.button(min(atual, total - 1)).setChecked(True)
        self.marcar_nivel()
        self.mudou()

    def marcar_nivel(self):
        for numero, (_, _, quadro) in enumerate(self.niveis):
            quadro.setProperty('usado', numero == self.em_uso.checkedId())
            quadro.style().unpolish(quadro)
            quadro.style().polish(quadro)

    def contar(self):
        """O que está valendo aparece nos quadros, sem precisar abrir cada um."""
        quantas, nivel = len(self.macros.macros), max(0, self.em_uso.checkedId())
        self.quadros['macros'].contar('Nenhuma ainda' if not quantas else '1 macro' if quantas == 1 else f'{quantas} macros')
        taxa = dict(mouse.TAXAS).get(self.taxa.ler())
        self.quadros['dpi'].contar(f'{self.niveis[nivel][0].value()} DPI' + (f', {taxa} Hz' if taxa else ''))
        self.quadros['luz'].contar(self.modo.currentText())
        # O desenho mostra a cor escolhida; nos efeitos sem cor própria, a do nível de DPI ou uma do arco-íris.
        modo = self.modo.currentData()
        self.central.guardar_luz('mouse', '' if modo == 0 else self.cor.ler() if modo in (1, 2) else
                                 self.niveis[nivel][1].ler() if modo in (5, 6) else 'b98cff')

    def ajustar_luz(self):
        modo = self.modo.currentData()
        for peca in (self.cor, self.rotulo_cor):
            peca.setVisible(modo in (1, 2))
        for peca in (self.brilho, self.rotulo_brilho):
            peca.setVisible(modo == 1)
        for peca in (self.velocidade, self.rotulo_velocidade):
            peca.setVisible(modo in (2, 3, 4, 6, 7))

    def sem_macro(self, posicao):
        """O que o botão faz sem macro: a função que ele já tinha no mouse ou, se era outra macro, a de fábrica."""
        codigo = self.ajustes.botao(posicao) if self.ajustes else None
        return codigo if codigo and codigo[0] != 0x12 else teclas.DE_FABRICA[posicao]

    def macros_mudaram(self):
        for escolha in self.escolhas.values():
            escolha.preencher(self.macros.macros)
        self.guardar_macros()
        self.mudou()

    def guardar_macros(self):
        self.central.config.por('macros', [macro.dados() for macro in self.macros.macros])

    def mudou(self, *_):
        if not self.montando and self.ajustes is not None and not self.lendo:
            self.contar()
            self.aplicar.setEnabled(self.pode_aplicar())
            self.aviso.setText('Há mudanças que ainda não foram gravadas no mouse.' if self.tem_mudanca() else '')
            self.macros.situar()

    def recolher(self):
        """(ajustes com as escolhas da tela, macros que precisam ir para o mouse)."""
        a = mouse.Ajustes(self.ajustes.originais)
        enviar = []
        for posicao, escolha in self.escolhas.items():
            tipo, valor = escolha.valor
            if tipo == 'codigo':
                a.definir_botao(posicao, valor)
                continue
            if self.falta_gravar(posicao):
                enviar.append((posicao, self.macros.macros[valor]))
            a.definir_botao(posicao, (0x12, 0, posicao + 1))
        total = self.quantos.value()
        a.definir_dpis([valor.value() for valor, _, _ in self.niveis[:total]], [cor.ler() for _, cor, _ in self.niveis[:total]],
                       max(0, self.em_uso.checkedId()))
        a.definir_sensor(**{nome: caixa.isChecked() for nome, caixa in self.sensor.items()})
        a.taxa = self.taxa.ler() or self.ajustes.taxa
        a.definir_luz(self.modo.currentData(), self.velocidade.ler(), self.brilho.ler(), self.cor.ler(), self.dormir.ler() / 2,
                      self.fundo.ler(), self.resposta.ler())
        return a, enviar

    def falta_gravar(self, posicao):
        """A macro escolhida para o botão é diferente da que foi gravada nele?"""
        tipo, numero = self.escolhas[posicao].valor
        guardada = self.guardadas.get(posicao)
        return tipo == 'macro' and (guardada is None or not guardada.igual(self.macros.macros[numero]))

    def com_macro(self):
        return [(posicao, self.macros.macros[escolha.valor[1]]) for posicao, escolha in self.escolhas.items() if escolha.valor[0] == 'macro']

    def pode_aplicar(self):
        """Na parte das macros, aplicar regrava mesmo sem mudança: sem fio, não dá para saber se o mouse ainda tem a macro."""
        return self.tem_mudanca() or bool(self.com_macro()) and self.ajustes is not None and self.quadros['macros'].isChecked()

    def abrir_parte(self, nome):
        super().abrir_parte(nome)
        if self.ajustes is not None and not self.lendo:
            self.aplicar.setEnabled(self.pode_aplicar())

    def tem_mudanca(self):
        if self.ajustes is None:
            return False
        a, enviar = self.recolher()
        return bool(enviar or a.alterados())

    def gravar(self):
        try:
            self.macros.parar()
            a, enviar = self.recolher()
            a.verificar_botoes()
            # Mexeu nos botões ou nas macros, vão todas: assim nada antigo sobra na memória do mouse.
            if enviar or not a.alterados() or any(bloco[0] == mouse.BOTOES for bloco in a.alterados()):
                enviar = self.com_macro()
            for _, macro in enviar:
                macro.verificar()
        except ValueError as erro:
            self.aviso.setText(str(erro))
            return
        self.lendo = True
        self.liberar(False)

        def feito(resultado, erro):
            self.recebeu(resultado, erro)
            if not erro:
                self.aviso.setText('Pronto: o mouse confirmou as mudanças.' + (' Teste no quadro abaixo do desenho.' if enviar else ''))
        segundos = 2 + 4 * len(enviar)
        self.pedir(lambda: self.aparelho.gravar_ajustes(a.alterados(), enviar), feito,
                   f'Gravando no mouse, uns {segundos} segundos. Mexa nele de leve até terminar.')
