"""Seção do mouse: botões, macros, DPI e sensor, luz e energia."""
import time

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLineEdit, QListWidget,
                               QMessageBox, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import mouse, teclas
from .paginas import Pagina
from .visual import Cor, Deslizante, Lista, SemRoda, botao, cartao, linha, texto

MODOS = ((mouse.VEZES, 'Um número de vezes'), (mouse.SEGURANDO, 'Enquanto o botão estiver apertado'),
         (mouse.ATE_TECLA, 'Até apertar qualquer tecla'))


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
        self.pagina.mudou()


class EditorMacro(QWidget):
    def __init__(self, pagina):
        super().__init__()
        self.pagina, self.macros = pagina, []
        self.gravando, self.instante, self.carregando = False, 0.0, False
        fora = QVBoxLayout(self)
        fora.setContentsMargins(0, 12, 0, 0)
        coluna = cartao(fora, 'Macros', 'Crie a macro aqui e escolha em Botões qual botão a executa.')
        corpo = QHBoxLayout()
        coluna.addLayout(corpo)
        esquerda = QVBoxLayout()
        self.lista = QListWidget()
        self.lista.setAccessibleName('Macros')
        self.lista.setMaximumWidth(210)
        self.lista.currentRowChanged.connect(lambda _: self.mostrar())
        esquerda.addWidget(self.lista)
        esquerda.addWidget(botao('Nova macro', self.nova))
        self.apagar = botao('Apagar macro', self.remover)
        esquerda.addWidget(self.apagar)
        corpo.addLayout(esquerda)
        self.direita = QWidget()
        lado = QVBoxLayout(self.direita)
        lado.setContentsMargins(6, 0, 0, 0)
        self.nome = QLineEdit()
        self.nome.setMaxLength(20)
        self.nome.setAccessibleName('Nome da macro')
        self.nome.setPlaceholderText('Nome da macro')
        self.nome.textEdited.connect(self.renomear)
        lado.addWidget(self.nome)
        fileira = QHBoxLayout()
        self.gravar = botao('Gravar teclas', self.alternar, True)
        self.gravar.setFocusPolicy(Qt.NoFocus)
        fileira.addWidget(self.gravar)
        self.clique = Lista()
        self.clique.addItem('Inserir clique…', 0)
        for codigo, nome in teclas.CLIQUES.items():
            self.clique.addItem(nome, codigo)
        self.clique.activated.connect(self.inserir_clique)
        self.clique.setAccessibleName('Inserir clique do mouse')
        fileira.addWidget(self.clique, 1)
        lado.addLayout(fileira)
        self.tabela = QTableWidget(0, 3)
        self.tabela.setHorizontalHeaderLabels(['Tecla', 'Ação', 'Espera (ms)'])
        self.tabela.setAccessibleName('Passos da macro')
        self.tabela.verticalHeader().hide()
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabela.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.tabela.setMinimumHeight(230)
        self.tabela.itemChanged.connect(self.editou)
        lado.addWidget(self.tabela)
        fileira = QHBoxLayout()
        for nome, acao in (('Subir', lambda: self.mover(-1)), ('Descer', lambda: self.mover(1)),
                           ('Remover passo', self.tirar), ('Limpar', self.limpar)):
            fileira.addWidget(botao(nome, acao))
        lado.addLayout(fileira)
        self.modo, self.vezes = Lista(), Numero()
        for codigo, nome in MODOS:
            self.modo.addItem(nome, codigo)
        self.vezes.setRange(1, 255)
        self.modo.activated.connect(self.repeticao)
        self.vezes.valueChanged.connect(self.repeticao)
        linha(lado, 'Repetir', self.modo, self.vezes)
        self.contagem = texto('', 'fraco')
        lado.addWidget(self.contagem)
        corpo.addWidget(self.direita, 1)
        self.mostrar()

    @property
    def atual(self):
        numero = self.lista.currentRow()
        return self.macros[numero] if 0 <= numero < len(self.macros) else None

    def por(self, macros, selecionada=0):
        self.macros = macros
        self.lista.blockSignals(True)
        self.lista.clear()
        self.lista.addItems([macro.nome for macro in macros])
        self.lista.setCurrentRow(min(selecionada, len(macros) - 1))
        self.lista.blockSignals(False)
        self.mostrar()

    def mostrar(self):
        macro, self.carregando = self.atual, True
        if self.gravando:
            self.parar()
        self.direita.setEnabled(macro is not None)
        self.apagar.setEnabled(macro is not None)
        self.nome.setText(macro.nome if macro else '')
        self.modo.setCurrentIndex(self.modo.findData(macro.modo if macro else mouse.VEZES))
        self.vezes.setValue(macro.vezes if macro else 1)
        self.vezes.setVisible(self.modo.currentData() == mouse.VEZES)
        self.carregando = False
        self.passos()

    def passos(self, linha_atual=None):
        macro, self.carregando = self.atual, True
        self.tabela.setRowCount(len(macro.passos) if macro else 0)
        for numero, (codigo, desceu, espera) in enumerate(macro.passos if macro else ()):
            for coluna, valor in enumerate((teclas.nome_da_tecla(codigo), 'Apertar' if desceu else 'Soltar', str(espera))):
                item = QTableWidgetItem(valor)
                if coluna < 2:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                self.tabela.setItem(numero, coluna, item)
        if linha_atual is not None:
            self.tabela.selectRow(linha_atual)
        self.contagem.setText(f'{len(macro.pares())} de {mouse.MAX_PASSOS} passos. Dê dois cliques na espera para mudar o tempo.'
                              if macro else 'Crie uma macro para começar.')
        self.carregando = False

    def nova(self):
        self.macros.append(mouse.Macro(f'Macro {len(self.macros) + 1}'))
        self.por(self.macros, len(self.macros) - 1)
        self.pagina.macros_mudaram()

    def remover(self):
        numero = self.lista.currentRow()
        if any(escolha.valor == ('macro', numero) for escolha in self.pagina.escolhas.values()):
            self.contagem.setText('Um botão usa esta macro. Escolha outra função para ele em Botões e apague depois.')
            return
        del self.macros[numero]
        for escolha in self.pagina.escolhas.values():
            if escolha.valor[0] == 'macro' and escolha.valor[1] > numero:
                escolha.valor = ('macro', escolha.valor[1] - 1)
        self.por(self.macros, max(0, numero - 1))
        self.pagina.macros_mudaram()

    def renomear(self, nome):
        self.atual.nome = nome.strip() or 'Macro'
        self.lista.currentItem().setText(self.atual.nome)
        self.pagina.macros_mudaram()

    def repeticao(self, *_):
        if self.atual and not self.carregando:
            self.atual.modo, self.atual.vezes = self.modo.currentData(), self.vezes.value()
            self.vezes.setVisible(self.atual.modo == mouse.VEZES)
            self.pagina.macros_mudaram()

    def editou(self, item):
        if self.carregando:
            return
        passo = self.atual.passos[item.row()]
        try:
            passo[2] = max(10, min(mouse.MAX_ESPERA, round(int(item.text()) / 10) * 10))
        except ValueError:
            pass
        self.passos(item.row())
        self.pagina.macros_mudaram()

    def mudou_passos(self, linha_atual=None):
        self.passos(linha_atual)
        self.pagina.macros_mudaram()

    def mover(self, passo):
        origem, passos = self.tabela.currentRow(), self.atual.passos
        if 0 <= origem < len(passos) and 0 <= origem + passo < len(passos):
            passos.insert(origem + passo, passos.pop(origem))
            self.mudou_passos(origem + passo)

    def tirar(self):
        linhas = sorted({indice.row() for indice in self.tabela.selectedIndexes()}, reverse=True)
        for numero in linhas:
            del self.atual.passos[numero]
        self.mudou_passos()

    def limpar(self):
        self.atual.passos.clear()
        self.mudou_passos()

    def inserir_clique(self, _):
        codigo = self.clique.currentData()
        self.clique.setCurrentIndex(0)
        if codigo:
            self.atual.passos += [[codigo, True, 30], [codigo, False, 30]]
            self.mudou_passos(len(self.atual.passos) - 1)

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
        for codigo in self.presas:
            self.atual.passos.append([codigo, False, 10])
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

    def montar(self):
        self.ajustes, self.guardadas, self.lendo, self.montando = None, {}, False, False
        self.abas = QTabWidget()
        self.abas.setDocumentMode(True)
        self.abas.tabBar().setDrawBase(False)
        self.coluna.addWidget(self.abas)
        self.montar_botoes()
        self.macros = EditorMacro(self)
        self.abas.addTab(self.macros, 'Macros')
        self.montar_dpi()
        self.montar_luz()
        self.rodape.addWidget(botao('Ler do mouse', lambda: self.ler(True)))
        self.aplicar = botao('Aplicar no mouse', self.gravar, True)
        self.rodape.addWidget(self.aplicar)
        self.liberar(False)

    def aba(self, titulo):
        area = QWidget()
        coluna = QVBoxLayout(area)
        coluna.setContentsMargins(0, 12, 0, 0)
        self.abas.addTab(area, titulo)
        return coluna

    def montar_botoes(self):
        fora = self.aba('Botões')
        coluna = cartao(fora, 'O que cada botão faz')
        self.escolhas = {}
        for nome, posicao in teclas.BOTOES:
            self.escolhas[posicao] = EscolhaBotao(self)
            linha(coluna, nome, self.escolhas[posicao])
        fora.addStretch()

    def montar_dpi(self):
        fora = self.aba('DPI e sensor')
        coluna = cartao(fora, 'Níveis de DPI', 'O botão de DPI do mouse passa por estes níveis. A cor mostra qual está em uso.')
        self.quantos, self.em_uso = Numero(), Lista()
        self.quantos.setRange(1, 8)
        self.quantos.valueChanged.connect(self.ajustar_niveis)
        linha(coluna, 'Quantidade de níveis', self.quantos)
        self.niveis = []
        for numero in range(8):
            valor, cor = Numero(), Cor()
            valor.setRange(50, 26000)
            valor.setSingleStep(50)
            valor.setMinimumWidth(110)
            rotulo = linha(coluna, f'Nível {numero + 1}', valor, cor)
            valor.valueChanged.connect(self.mudou)
            cor.mudou.connect(self.mudou)
            self.niveis.append((valor, cor, rotulo))
        self.em_uso.activated.connect(self.mudou)
        linha(coluna, 'Nível em uso', self.em_uso)
        coluna = cartao(fora, 'Sensor')
        self.taxa = Lista()
        for codigo, hertz in mouse.TAXAS:
            self.taxa.addItem(f'{hertz} Hz', codigo)
        self.taxa.activated.connect(self.mudou)
        linha(coluna, 'Taxa de resposta', self.taxa)
        self.sensor = {'sincronia': QCheckBox('Sincronizar o movimento (Motion Sync)'),
                       'ondulacao': QCheckBox('Reduzir tremido em DPI alto (Ripple Control)'),
                       'linha': QCheckBox('Endireitar linhas (Angle Snap)')}
        for caixa in self.sensor.values():
            caixa.clicked.connect(self.mudou)
            coluna.addWidget(caixa)
        fora.addStretch()

    def montar_luz(self):
        fora = self.aba('Luz e energia')
        coluna = cartao(fora, 'Luz')
        self.modo, self.cor = Lista(), Cor()
        for codigo, nome in mouse.LUZES:
            self.modo.addItem(nome, codigo)
        self.brilho, self.velocidade = Deslizante(1, 8, lambda v: f'{v} de 8'), Deslizante(4, 8, lambda v: f'{v - 3} de 5')
        linha(coluna, 'Efeito', self.modo, self.cor)
        self.rotulo_brilho = linha(coluna, 'Brilho', self.brilho)
        self.rotulo_velocidade = linha(coluna, 'Velocidade', self.velocidade)
        self.modo.activated.connect(lambda _: (self.ajustar_luz(), self.mudou()))
        coluna = cartao(fora, 'Energia e botões')
        self.dormir = Deslizante(1, 60, lambda v: f'{v / 2:g} min'.replace('.', ','))
        self.fundo = Deslizante(1, 60, lambda v: f'{v} min')
        self.resposta = Deslizante(4, 50, lambda v: f'{v} ms', 2)
        linha(coluna, 'Apagar a luz após', self.dormir)
        linha(coluna, 'Hibernar após', self.fundo)
        linha(coluna, 'Tempo de resposta do clique', self.resposta)
        for peca in (self.cor, self.brilho, self.velocidade, self.dormir, self.fundo, self.resposta):
            peca.mudou.connect(self.mudou)
        fora.addStretch()

    # --- estado da página ---

    def liberar(self, ligado):
        self.abas.setEnabled(ligado)
        self.aplicar.setEnabled(ligado and self.tem_mudanca())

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
        self.ajustes, self.guardadas = resultado
        biblioteca = self.biblioteca()
        ligadas = {}
        for posicao, macro in self.guardadas.items():
            if macro is None:
                continue
            numero = next((i for i, outra in enumerate(biblioteca) if outra.igual(macro)), None)
            if numero is None:
                nome = next((n for n, p in teclas.BOTOES if p == posicao), str(posicao + 1))
                macro.nome = macro.nome or nome[:20]
                biblioteca.append(macro)
                numero = len(biblioteca) - 1
            ligadas[posicao] = ('macro', numero)
        self.preencher(biblioteca, ligadas)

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
        self.macros.por(biblioteca)
        for escolha in self.escolhas.values():
            escolha.preencher(biblioteca)
        dpis = a.dpis()
        for (valor, cor, _), dpi, tom in zip(self.niveis, dpis + [800] * 8, a.cores()):
            valor.setValue(dpi)
            cor.por(tom)
        self.quantos.setValue(len(dpis))
        self.ajustar_niveis()
        self.em_uso.setCurrentIndex(min(a.dpi_atual, len(dpis) - 1))
        for nome, ligado in a.sensor().items():
            self.sensor[nome].setChecked(ligado)
        self.taxa.setCurrentIndex(self.taxa.findData(a.taxa))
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
        self.liberar(True)

    def ajustar_niveis(self, *_):
        total, atual = self.quantos.value(), max(0, self.em_uso.currentIndex())
        for numero, (valor, cor, rotulo) in enumerate(self.niveis):
            for peca in (valor, cor, rotulo):
                peca.setVisible(numero < total)
        self.em_uso.clear()
        self.em_uso.addItems([f'Nível {numero + 1}' for numero in range(total)])
        self.em_uso.setCurrentIndex(min(atual, total - 1))
        self.mudou()

    def ajustar_luz(self):
        modo = self.modo.currentData()
        self.cor.setVisible(modo in (1, 2))
        for peca in (self.brilho, self.rotulo_brilho):
            peca.setVisible(modo == 1)
        for peca in (self.velocidade, self.rotulo_velocidade):
            peca.setVisible(modo in (2, 3, 4, 6, 7))

    def macros_mudaram(self):
        for escolha in self.escolhas.values():
            escolha.preencher(self.macros.macros)
        self.guardar_macros()
        self.mudou()

    def guardar_macros(self):
        self.central.config.por('macros', [macro.dados() for macro in self.macros.macros])

    def mudou(self, *_):
        if not self.montando and self.ajustes is not None and not self.lendo:
            self.aplicar.setEnabled(self.tem_mudanca())
            self.aviso.setText('Há mudanças que ainda não foram gravadas no mouse.' if self.aplicar.isEnabled() else '')

    def recolher(self):
        """(ajustes com as escolhas da tela, macros que precisam ir para o mouse)."""
        a = mouse.Ajustes(self.ajustes.originais)
        enviar = []
        for posicao, escolha in self.escolhas.items():
            tipo, valor = escolha.valor
            if tipo == 'codigo':
                a.definir_botao(posicao, valor)
                continue
            macro, guardada = self.macros.macros[valor], self.guardadas.get(posicao)
            if guardada is None or not guardada.igual(macro):
                enviar.append((posicao, macro))
                a.definir_botao(posicao, (0x12, 0, posicao + 1))
        total = self.quantos.value()
        a.definir_dpis([valor.value() for valor, _, _ in self.niveis[:total]], [cor.ler() for _, cor, _ in self.niveis[:total]],
                       self.em_uso.currentIndex())
        a.definir_sensor(**{nome: caixa.isChecked() for nome, caixa in self.sensor.items()})
        a.taxa = self.taxa.currentData()
        a.definir_luz(self.modo.currentData(), self.velocidade.ler(), self.brilho.ler(), self.cor.ler(), self.dormir.ler() / 2,
                      self.fundo.ler(), self.resposta.ler())
        return a, enviar

    def tem_mudanca(self):
        if self.ajustes is None:
            return False
        a, enviar = self.recolher()
        return bool(enviar or a.alterados())

    def gravar(self):
        try:
            a, enviar = self.recolher()
            a.verificar_botoes()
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
                self.aviso.setText('Pronto: o mouse confirmou as mudanças.')
        self.pedir(lambda: self.aparelho.gravar_ajustes(a.alterados(), enviar), feito, 'Gravando no mouse…')
