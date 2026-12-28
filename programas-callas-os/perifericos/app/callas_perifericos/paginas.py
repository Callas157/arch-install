"""Seções da janela: Baterias, Fone, Controle, Geral e Sobre. O mouse e o teclado têm arquivos próprios."""
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QScrollArea, QVBoxLayout, QWidget

from . import NOME, REPOSITORIO, __version__, alerta, fone, sistema, voz as vozes
from .visual import CINZA, Barra, Cor, Deslizante, Lista, AZUL, botao, cartao, icone, linha, logo, texto


class Pagina(QWidget):
    chave = titulo = ''

    def __init__(self, central):
        super().__init__()
        self.central = central
        fora = QVBoxLayout(self)
        fora.setContentsMargins(0, 0, 0, 0)
        fora.setSpacing(0)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.NoFrame)
        fora.addWidget(rolagem, 1)
        corpo = QWidget()
        self.coluna = QVBoxLayout(corpo)
        self.coluna.setContentsMargins(28, 24, 28, 24)
        self.coluna.setSpacing(14)
        rolagem.setWidget(corpo)
        topo = QHBoxLayout()
        topo.addWidget(texto(self.titulo, 'titulo'), 1)
        self.resumo = QLabel(objectName='secao')
        topo.addWidget(self.resumo)
        self.coluna.addLayout(topo)
        self.situacao = texto('', 'fraco')
        self.coluna.addWidget(self.situacao)
        # Avisos e botões de gravar ficam fora da rolagem, sempre à vista.
        self.rodape = QHBoxLayout()
        self.rodape.setContentsMargins(28, 10, 28, 16)
        self.rodape.setSpacing(10)
        self.aviso = texto('', 'fraco')
        self.rodape.addWidget(self.aviso, 1)
        fora.addLayout(self.rodape)
        self.montar()
        self.coluna.addStretch()

    @property
    def aparelho(self):
        return self.central.aparelhos[self.chave]

    def montar(self):
        pass

    def mostrar(self, leitura):
        self.resumo.setText(leitura.curta)
        self.situacao.setText(leitura.situacao() + ('. ' + leitura.nota if leitura.nota else ''))

    def abrir(self):
        pass

    def pedir(self, tarefa, feito, espera=''):
        self.aviso.setText(espera)

        def resposta(resultado, erro):
            self.aviso.setText(erro)
            feito(resultado, erro)
        self.central.pedir(self.aparelho, tarefa, resposta)


class PaginaBaterias(Pagina):
    chave, titulo = 'baterias', 'Baterias'

    def montar(self):
        self.situacao.setText('Clique em um aparelho para abrir os ajustes dele.')
        self.cartoes = {}
        for chave, aparelho in self.central.aparelhos.items():
            coluna = cartao(self.coluna)
            quadro = coluna.parentWidget()
            topo = QHBoxLayout()
            figura = QLabel()
            topo.addWidget(figura)
            nomes = QVBoxLayout()
            nomes.setSpacing(2)
            nomes.addWidget(texto(aparelho.nome, 'secao'))
            situacao = texto('', 'fraco')
            nomes.addWidget(situacao)
            topo.addLayout(nomes, 1)
            carga = QLabel(objectName='carga')
            topo.addWidget(carga)
            topo.addWidget(botao('Abrir', lambda c=chave: self.central.abrir(c)))
            coluna.addLayout(topo)
            barra = QProgressBar()
            barra.setTextVisible(False)
            barra.setAccessibleName('Bateria: ' + aparelho.nome)
            coluna.addWidget(barra)
            self.cartoes[chave] = quadro, figura, situacao, carga, barra
        self.vazio = texto('Nenhum aparelho compatível encontrado. Conecte o receptor USB.', 'fraco')
        self.coluna.addWidget(self.vazio)

    def atualizar(self, chave, leitura):
        quadro, figura, situacao, carga, barra = self.cartoes[chave]
        quadro.setVisible(self.central.visivel(chave))
        figura.setPixmap(icone(chave, AZUL if leitura.ligado else CINZA).pixmap(32, 32))
        situacao.setText(leitura.situacao() + ('. ' + leitura.nota if leitura.nota else ''))
        carga.setText(leitura.valor)
        faixas = {'cheia': 100, 'alta': 80, 'normal': 60, 'baixa': 20, 'crítica': 5}
        barra.setVisible(leitura.conhecida)
        barra.setValue(leitura.nivel if leitura.nivel is not None else faixas.get(leitura.faixa, 0))
        barra.setProperty('baixa', leitura.baixa)
        barra.style().unpolish(barra)
        barra.style().polish(barra)
        self.vazio.setVisible(not any(map(self.central.visivel, self.cartoes)))


EFEITOS = ((fone.DESLIGADA, 'Desligada'), (fone.FIXA, 'Cor fixa'), (fone.RESPIRAR, 'Respirar'),
           (fone.CICLO, 'Troca de cores'))
PRESETS = {'Neutro': [0] * 10, 'Mais graves': [5, 5, 4, 2, 0, 0, 0, 0, 0, 0],
           'Vozes': [-3, -2, -1, 0, 2, 3, 3, 2, 0, -1], 'Passos em jogos': [-4, -3, -2, 0, 1, 2, 4, 4, 2, 0]}


class Luz(QWidget):
    """Efeito de uma das luzes do fone."""

    def __init__(self, titulo, mudou):
        super().__init__()
        coluna = QVBoxLayout(self)
        coluna.setContentsMargins(0, 0, 0, 0)
        self.efeito, self.cor = Lista(), Cor()
        for codigo, nome in EFEITOS:
            self.efeito.addItem(nome, codigo)
        self.periodo = Deslizante(1000, 20000, lambda v: f'{v / 1000:.1f} s'.replace('.', ','), 500)
        self.brilho = Deslizante(5, 100, lambda v: f'{v}%', 5)
        linha(coluna, titulo, self.efeito, self.cor)
        self.rotulos = [linha(coluna, 'Duração do ciclo', self.periodo), linha(coluna, 'Brilho', self.brilho)]
        self.efeito.activated.connect(lambda _: (self.ajustar(), mudou()))
        for peca in (self.cor, self.periodo, self.brilho):
            peca.mudou.connect(lambda _: mudou())
        self.ajustar()

    def ajustar(self):
        codigo = self.efeito.currentData()
        self.cor.setVisible(codigo in (fone.FIXA, fone.RESPIRAR))
        for peca in (self.periodo, self.brilho, *self.rotulos):
            peca.setVisible(codigo in (fone.RESPIRAR, fone.CICLO))

    def ler(self):
        return {'efeito': self.efeito.currentData(), 'cor': self.cor.ler(), 'periodo': self.periodo.ler(),
                'brilho': self.brilho.ler()}

    def por(self, luz):
        self.efeito.setCurrentIndex(max(0, self.efeito.findData(luz['efeito'])))
        self.cor.por(luz.get('cor', self.cor.ler()))
        self.periodo.por(luz.get('periodo', 5000))
        self.brilho.por(luz.get('brilho', 100))
        self.ajustar()


class PaginaFone(Pagina):
    chave, titulo = 'fone', 'Logitech G733'

    def montar(self):
        self.carregado, self.pendentes = False, {}
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        self.area = QWidget()
        coluna = QVBoxLayout(self.area)
        coluna.setContentsMargins(0, 0, 0, 0)
        coluna.setSpacing(14)
        luzes = cartao(coluna, 'Luzes', 'A mudança vale na hora e volta sozinha quando o fone liga de novo.')
        self.juntas = QCheckBox('Mesmo efeito nas duas luzes')
        self.juntas.setChecked(True)
        luzes.addWidget(self.juntas)
        self.luzes = [Luz('Luz 1', self.mudou_luz), Luz('Luz 2', self.mudou_luz)]
        for luz in self.luzes:
            luzes.addWidget(luz)
        self.juntas.clicked.connect(lambda: (self.luzes[1].setVisible(not self.juntas.isChecked()), self.mudou_luz()))
        som = cartao(coluna, 'Equalizador')
        self.preset = Lista()
        self.preset.addItems([*PRESETS, 'Personalizado'])
        self.preset.textActivated.connect(self.escolher_preset)
        linha(som, 'Modelo pronto', self.preset)
        grade = QGridLayout()
        self.faixas, self.valores = [], []
        for numero, frequencia in enumerate(fone.FAIXAS):
            valor, barra = QLabel('0'), Barra(Qt.Vertical)
            valor.setAlignment(Qt.AlignCenter)
            barra.setRange(-12, 12)
            barra.setMinimumHeight(120)
            nome = f'{frequencia // 1000}k' if frequencia >= 1000 else str(frequencia)
            barra.setAccessibleName(nome + ' Hz')
            barra.valueChanged.connect(lambda v, rotulo=valor: (rotulo.setText(f'{v:+d}' if v else '0'), self.mudou_faixa()))
            rotulo = QLabel(nome, objectName='fraco')
            rotulo.setAlignment(Qt.AlignCenter)
            for posicao, peca in enumerate((valor, barra, rotulo)):
                grade.addWidget(peca, posicao, numero, Qt.AlignHCenter)
            self.faixas.append(barra)
            self.valores.append(valor)
        som.addLayout(grade)
        outros = cartao(coluna, 'Microfone e energia')
        self.retorno = Deslizante(0, 100, lambda v: f'{v}%' if v else 'Desligado')
        self.desligar = Deslizante(0, 60, lambda v: f'{v} min' if v else 'Nunca')
        linha(outros, 'Ouvir a própria voz', self.retorno)
        linha(outros, 'Desligar sem uso após', self.desligar)
        self.retorno.mudou.connect(lambda v: self.agendar('retorno', lambda: self.aparelho.definir_retorno(v)))
        self.desligar.mudou.connect(lambda v: self.agendar('desligar', lambda: self.aparelho.definir_desligar(v)))
        self.area.setEnabled(False)
        # A voz é do aplicativo, não do fone: dá para ligar e ouvir com o fone desligado.
        voz = cartao(self.coluna, 'Voz da bateria')
        self.voz = QCheckBox('Falar a bateria quando o fone ligar ou ao dar um toque no botão de ligar')
        self.voz.setChecked(bool(self.central.config.ler('voz', True)))
        self.voz.clicked.connect(lambda ligada: self.central.config.por('voz', ligada))
        voz.addWidget(self.voz)
        self.modelo = Lista()
        for codigo, nome in vozes.MODELOS.items():
            self.modelo.addItem(nome, codigo)
        self.modelo.setCurrentIndex(self.modelo.findData(self.central.voz.modelo))
        self.modelo.activated.connect(self.escolher_voz)
        linha(voz, 'Modelo de voz', self.modelo)
        self.ouvir = botao('Ouvir agora', lambda: self.central.voz.procurar(self.aparelho.leitura.nivel))
        voz.addWidget(self.ouvir, 0, Qt.AlignLeft)
        self.coluna.addWidget(self.area)

    def escolher_voz(self, _):
        """A escolha já fala a carga, para a pessoa ouvir a diferença."""
        self.central.config.por('voz_modelo', self.modelo.currentData())
        self.ouvir.click()

    def mostrar(self, leitura):
        super().mostrar(leitura)
        self.ouvir.setEnabled(leitura.nivel is not None)
        if not leitura.ligado:
            self.carregado = False
            self.area.setEnabled(False)
            self.aviso.setText('Ligue o fone para ajustar.')
        elif self.isVisible() and not self.carregado:
            self.abrir()

    def abrir(self):
        if not self.carregado and self.aparelho.leitura.ligado:
            self.carregado = True
            self.pedir(self.aparelho.ler_tudo, self.preencher, 'Lendo o fone…')

    def preencher(self, dados, erro):
        if erro:
            self.carregado = False
            return
        for luz, valor in zip(self.luzes, dados['luzes']):
            luz.por(valor)
        self.juntas.setChecked(len(dados['luzes']) < 2 or dados['luzes'][0] == dados['luzes'][1])
        self.luzes[1].setVisible(not self.juntas.isChecked())
        self.por_faixas(dados['equalizador'])
        self.retorno.por(dados['retorno'])
        self.desligar.por(dados['desligar'])
        self.area.setEnabled(True)

    def por_faixas(self, valores):
        for barra, valor in zip(self.faixas, valores):
            barra.blockSignals(True)
            barra.setValue(valor)
            barra.blockSignals(False)
        for rotulo, valor in zip(self.valores, valores):
            rotulo.setText(f'{valor:+d}' if valor else '0')
        self.nomear_preset()

    def nomear_preset(self):
        atual = [barra.value() for barra in self.faixas]
        self.preset.setCurrentText(next((nome for nome, valores in PRESETS.items() if valores == atual), 'Personalizado'))

    def escolher_preset(self, nome):
        if nome in PRESETS:
            self.por_faixas(PRESETS[nome])
            self.mudou_faixa()

    def mudou_faixa(self):
        self.nomear_preset()
        valores = [barra.value() for barra in self.faixas]
        self.agendar('equalizador', lambda: self.aparelho.definir_equalizador(valores))

    def mudou_luz(self):
        if self.juntas.isChecked():
            self.luzes[1].por(self.luzes[0].ler())
        valores = [luz.ler() for luz in self.luzes]
        self.agendar('luzes', lambda: self.aparelho.definir_luzes(valores))

    def agendar(self, chave, tarefa):
        """Arrastar um controle gera muitos valores; só o último de cada ajuste é enviado."""
        self.pendentes[chave] = tarefa
        self.relogio.start()

    def enviar(self):
        tarefas, self.pendentes = list(self.pendentes.values()), {}
        for tarefa in tarefas:
            self.pedir(tarefa, lambda *_: None)


class PaginaControle(Pagina):
    chave, titulo = 'controle', 'Controle Xbox'

    def montar(self):
        coluna = cartao(self.coluna, 'Bateria')
        coluna.addWidget(texto('O controle informa só quatro níveis ao sistema: cheia, normal, baixa e crítica. '
                               'Quando o driver informar a porcentagem, ela aparece aqui.'))
        self.luzes = cartao(self.coluna, 'Luz da logo do Xbox',
                            'É a única luz do controle: o botão Xbox, no centro. Arraste até Apagada para notar a diferença.')
        self.brilho = Deslizante(0, 100, lambda v: f'{v}%' if v else 'Apagada')
        linha(self.luzes, 'Brilho', self.brilho)
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        self.brilho.mudou.connect(lambda _: self.relogio.start())
        self.luzes.parentWidget().setEnabled(False)

    def enviar(self):
        valor = self.brilho.ler()
        self.pedir(lambda: self.aparelho.definir_brilho(valor), lambda *_: None)

    def mostrar(self, leitura):
        super().mostrar(leitura)
        if not leitura.ligado:
            self.luzes.parentWidget().setEnabled(False)
        elif self.isVisible():
            self.abrir()

    def abrir(self):
        def lido(valor, erro):
            self.luzes.parentWidget().setEnabled(not erro)
            if not erro and not self.relogio.isActive():
                self.brilho.por(valor)
        self.pedir(self.aparelho.brilho, lido)


class PaginaGeral(Pagina):
    chave, titulo = 'geral', 'Geral'

    def montar(self):
        self.situacao.hide()
        coluna = cartao(self.coluna, 'Início e avisos')
        self.inicio = QCheckBox('Iniciar com o sistema, só com o ícone ao lado do relógio')
        self.inicio.clicked.connect(self.mudar_inicio)
        coluna.addWidget(self.inicio)
        self.alerta = QCheckBox(f'Avisar quando a bateria de um aparelho chegar a {alerta.LIMITE}%')
        self.alerta.clicked.connect(lambda ligado: (self.central.config.por('avisar', ligado), self.som.setEnabled(ligado)))
        coluna.addWidget(self.alerta)
        self.som = QCheckBox('Tocar um som junto com o aviso')
        self.som.clicked.connect(lambda ligado: self.central.config.por('som', ligado))
        coluna.addWidget(self.som)
        coluna.addWidget(texto('O aviso aparece uma vez por descarga. O controle do Xbox não informa porcentagem: nele, '
                               'o aviso vem quando o nível fica baixo.', 'fraco'))
        coluna.addWidget(botao('Testar o aviso', lambda: alerta.avisar(self.central, 'Teste', f'{alerta.LIMITE}%', self.som.isChecked())),
                         0, Qt.AlignLeft)
        antigos = cartao(self.coluna, 'Ícones repetidos', 'O Callas Baterias ou o Solaar ainda abre com o sistema e mostra as '
                         'mesmas baterias. Este botão só impede que eles abram sozinhos: nada é desinstalado, e dá para voltar atrás.')
        self.antigos = antigos.parentWidget()
        self.trocar = botao('', self.mudar_antigos)
        antigos.addWidget(self.trocar, 0, Qt.AlignLeft)

    def abrir(self):
        self.inicio.setChecked(sistema.inicia_sozinho())
        self.alerta.setChecked(bool(self.central.config.ler('avisar', True)))
        self.som.setChecked(bool(self.central.config.ler('som', True)))
        self.som.setEnabled(self.alerta.isChecked())
        desligados = sistema.antigos_desligados()
        self.trocar.setText('Deixar os antigos abrirem de novo' if desligados else 'Não abrir mais os antigos')
        self.antigos.setVisible(desligados or bool(sistema.antigos_presentes()))

    def mudar_inicio(self, ligar):
        try:
            sistema.iniciar_sozinho(ligar)
            self.aviso.setText('')
        except OSError as erro:
            self.aviso.setText(f'Não consegui mudar o início automático: {erro.strerror}')
        self.abrir()

    def mudar_antigos(self):
        try:
            if sistema.antigos_desligados():
                sistema.religar_antigos()
                mensagem = 'Os antigos voltam a iniciar na próxima entrada no sistema.'
            else:
                sistema.desligar_antigos()
                mensagem = 'Callas Baterias e Solaar foram fechados e não iniciam mais com o sistema.'
        except OSError as erro:
            mensagem = f'Não consegui concluir: {erro.strerror}'
        self.abrir()
        self.aviso.setText(mensagem)


class PaginaSobre(Pagina):
    chave, titulo = 'sobre', 'Sobre'

    def montar(self):
        self.situacao.hide()
        coluna = cartao(self.coluna)
        topo = QHBoxLayout()
        topo.setSpacing(16)
        imagem = QLabel()
        imagem.setPixmap(logo().pixmap(64, 64))
        topo.addWidget(imagem, 0, Qt.AlignTop)
        nomes = QVBoxLayout()
        nomes.addWidget(texto(NOME, 'titulo'))
        nomes.addWidget(texto(f'Versão {__version__}', 'fraco'))
        topo.addLayout(nomes, 1)
        coluna.addLayout(topo)
        coluna.addWidget(texto('Bateria e ajustes do fone Logitech G733, do mouse Attack Shark X6, do teclado FreeWolf F75 e do '
                               'controle do Xbox, em um só ícone ao lado do relógio.'))
        distro = cartao(self.coluna, 'Parte do Callas OS')
        distro.addWidget(texto('O Callas OS é uma distribuição Linux brasileira, baseada no Arch Linux com KDE Plasma, feita para jogos '
                               'e uso diário. O Callas Periféricos nasceu nele e também funciona no Arch, CachyOS, Fedora e Bazzite, '
                               'pela Central Callas OS.'))
        fileira = QHBoxLayout()
        self.repositorio = botao('Abrir o Callas OS no GitHub', lambda: QDesktopServices.openUrl(QUrl(REPOSITORIO)), True)
        novidades = botao('Ver as novidades', lambda: QDesktopServices.openUrl(
            QUrl(REPOSITORIO + '/blob/main/programas-callas-os/atualizador/CHANGELOG.md')))
        fileira.addWidget(self.repositorio)
        fileira.addWidget(novidades)
        fileira.addStretch()
        distro.addLayout(fileira)
        creditos = cartao(self.coluna, 'Agradecimentos')
        creditos.addWidget(texto('Projetos livres que ajudaram a entender os aparelhos: Solaar no fone; rust-shark, ATKsoft, '
                                 'attack-shark-x11-driver e attack-shark-r1-rs no mouse; OpenRGBAK820Plugin no teclado.', 'fraco'))
