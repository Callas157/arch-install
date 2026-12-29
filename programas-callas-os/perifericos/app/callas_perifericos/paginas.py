"""Telas do fone, do controle, de avisos e Sobre. A tela inicial, o mouse e o teclado têm arquivos próprios."""
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from . import NOME, REPOSITORIO, __version__, alerta, fone, sistema, voz as vozes
from .visual import (LARGURA, LOGO, Aviso, Barra, Carga, Chave, Cores, Deslizante, Figura, Fluxo, Quadro, botao, cartao, linha, opcoes, texto)


class Pagina(QWidget):
    """Uma tela: a faixa com o aparelho em cima, os quadros com as partes dele e, embaixo, a parte aberta."""
    chave = titulo = ''
    descricao = ''
    partes = ()  # (nome, título, o que é) de cada quadro; sem partes, tudo fica à vista

    def __init__(self, central):
        super().__init__(objectName='fundo')
        self.central = central
        fora = QVBoxLayout(self)
        fora.setContentsMargins(0, 0, 0, 0)
        fora.setSpacing(0)
        self.topo = QWidget(objectName='fundo')
        alto = QVBoxLayout(self.topo)
        alto.setContentsMargins(24, 16, 24, 0)
        alto.setSpacing(12)
        alto.addWidget(self.montar_faixa())
        self.quadros, self.colunas = {}, {}
        for numero, (nome, titulo, sobre) in enumerate(self.partes):
            quadro = self.quadros[nome] = Quadro(titulo, sobre, numero * 2 >= len(self.partes))
            quadro.clicked.connect(lambda _, nome=nome: self.abrir_parte(nome))
        if self.partes:
            alto.addWidget(Fluxo(list(self.quadros.values()), 150, len(self.partes)))
        fora.addWidget(self.topo)
        self.rolagem = QScrollArea()
        self.rolagem.setWidgetResizable(True)
        self.rolagem.setFrameShape(QFrame.NoFrame)
        self.rolagem.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        fora.addWidget(self.rolagem, 1)
        corpo = QWidget(objectName='fundo')
        self.coluna = QVBoxLayout(corpo)
        self.coluna.setSpacing(12)
        self.pilha = QWidget(objectName='fundo')
        dentro = QVBoxLayout(self.pilha)
        dentro.setContentsMargins(0, 0, 0, 0)
        for nome in self.quadros:
            area = QWidget(objectName='fundo')
            self.colunas[nome] = QVBoxLayout(area)
            self.colunas[nome].setContentsMargins(0, 0, 0, 0)
            self.colunas[nome].setSpacing(12)
            dentro.addWidget(area)
        if self.partes:
            self.coluna.addWidget(self.pilha)
        self.rolagem.setWidget(corpo)
        self.rolagem.viewport().setAutoFillBackground(False)
        self.rolagem.verticalScrollBar().rangeChanged.connect(lambda *_: self.margens())
        self.setFocusPolicy(Qt.ClickFocus)
        corpo.setAutoFillBackground(False)
        # Avisos e botões de gravar ficam fora da rolagem, sempre à vista.
        self.base = QWidget(objectName='fundo')
        self.rodape = QHBoxLayout(self.base)
        self.rodape.setSpacing(10)
        self.aviso = Aviso()
        self.rodape.addWidget(self.aviso, 1)
        fora.addWidget(self.base)
        self.montar()
        self.aviso.setText(self.aviso.text())
        for coluna in self.colunas.values():
            coluna.addStretch()
        self.coluna.addStretch()
        if self.quadros:
            self.abrir_parte(next(iter(self.quadros)))
        self.margens()

    def montar_faixa(self):
        self.faixa = QFrame(objectName='faixa')
        fileira = QHBoxLayout(self.faixa)
        fileira.setContentsMargins(18, 8, 26, 8)
        fileira.setSpacing(18)
        self.voltar = botao('Voltar', lambda: self.central.abrir('baterias'))
        fileira.addWidget(self.voltar)
        self.figura = Figura()
        fileira.addWidget(self.figura)
        nomes = QVBoxLayout()
        nomes.setSpacing(3)
        nomes.addStretch()
        self.nome = texto(self.titulo, 'titulo')
        nomes.addWidget(self.nome)
        self.situacao = texto(self.descricao, 'fraco')
        nomes.addWidget(self.situacao)
        nomes.addStretch()
        fileira.addLayout(nomes, 1)
        self.medidor = QWidget(objectName='fundo')
        self.medidor.setFixedWidth(230)
        lado = QVBoxLayout(self.medidor)
        lado.setContentsMargins(0, 0, 0, 0)
        lado.setSpacing(6)
        lado.addStretch()
        self.resumo, self.carga = QLabel(objectName='carga'), Carga()
        lado.addWidget(self.resumo)
        lado.addWidget(self.carga)
        lado.addStretch()
        fileira.addWidget(self.medidor)
        return self.faixa

    def margens(self):
        """Em tela cheia, tudo fica junto no centro; em janela baixa, a faixa e os quadros cedem lugar aos ajustes."""
        lado = max(24, (self.width() - LARGURA) // 2)
        self.topo.layout().setContentsMargins(lado, 14, lado, 0)
        barra = self.rolagem.verticalScrollBar()  # quando ela aparece, os painéis continuam alinhados com a faixa
        self.coluna.setContentsMargins(lado, 12, lado - (barra.sizeHint().width() if barra.maximum() else 0), 14)
        self.rodape.setContentsMargins(lado, 10, lado, 14)
        faixa = 80 if self.height() < 560 else 104 if self.height() < 700 else 164
        estreita = self.width() < 900
        self.faixa.setFixedHeight(faixa)
        self.nome.setStyleSheet('font-size: 21px;' if estreita else '')
        self.medidor.setFixedWidth(180 if estreita else 230)
        proporcao = self.figura.desenho.svg.viewBoxF()
        alto = faixa - 18
        if proporcao.height():
            self.figura.setFixedSize(min(150 if estreita else 330, round(alto * proporcao.width() / proporcao.height())), alto)
        for quadro in self.quadros.values():
            quadro.setFixedHeight(54 if faixa < 164 else 70)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.margens()

    def desenhar(self):
        """O aparelho da faixa, com a luz que ele está usando."""
        self.figura.por(self.central.desenho(self.chave))
        self.margens()

    def abrir_parte(self, nome):
        for chave, quadro in self.quadros.items():
            quadro.setChecked(chave == nome)
            self.colunas[chave].parentWidget().setVisible(chave == nome)
        self.rolagem.verticalScrollBar().setValue(0)

    def sem_aparelho(self):
        """Telas do próprio programa: no lugar do aparelho, o ícone."""
        self.medidor.hide()
        self.figura.por(LOGO.read_bytes())

    @property
    def aparelho(self):
        return self.central.aparelhos[self.chave]

    def montar(self):
        pass

    def mostrar(self, leitura):
        self.resumo.setText(leitura.valor.capitalize())
        self.carga.mostrar(leitura)
        self.situacao.setText(leitura.situacao() + ('. ' + leitura.nota if leitura.nota else ''))
        self.desenhar()

    def abrir(self):
        pass

    def pedir(self, tarefa, feito, espera=''):
        self.aviso.setText(espera)

        def resposta(resultado, erro):
            self.aviso.setText(erro)
            feito(resultado, erro)
        self.central.pedir(self.aparelho, tarefa, resposta)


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
        coluna.setSpacing(12)
        self.efeito, self.cor = opcoes(dict(EFEITOS)), Cores()
        self.efeito.por(fone.FIXA)
        self.periodo = Deslizante(1000, 20000, lambda v: f'{v / 1000:.1f} s'.replace('.', ','), 500)
        self.brilho = Deslizante(5, 100, lambda v: f'{v}%', 5)
        self.nome = linha(coluna, titulo, self.efeito)
        self.rotulo_cor = linha(coluna, 'Cor', self.cor)
        self.rotulos = [linha(coluna, 'Duração do ciclo', self.periodo), linha(coluna, 'Brilho', self.brilho)]
        self.efeito.mudou.connect(lambda _: (self.ajustar(), mudou()))
        for peca in (self.cor, self.periodo, self.brilho):
            peca.mudou.connect(lambda _: mudou())
        self.ajustar()

    def ajustar(self):
        codigo = self.efeito.ler()
        for peca in (self.cor, self.rotulo_cor):
            peca.setVisible(codigo in (fone.FIXA, fone.RESPIRAR))
        for peca in (self.periodo, self.brilho, *self.rotulos):
            peca.setVisible(codigo in (fone.RESPIRAR, fone.CICLO))

    def ler(self):
        return {'efeito': self.efeito.ler(), 'cor': self.cor.ler(), 'periodo': self.periodo.ler(),
                'brilho': self.brilho.ler()}

    def por(self, luz):
        self.efeito.por(luz['efeito'] if luz['efeito'] in dict(EFEITOS) else fone.DESLIGADA)
        self.cor.por(luz.get('cor', self.cor.ler()))
        self.periodo.por(luz.get('periodo', 5000))
        self.brilho.por(luz.get('brilho', 100))
        self.ajustar()


class PaginaFone(Pagina):
    chave, titulo = 'fone', 'Logitech G733'
    partes = (('luzes', 'Luzes', 'Cor e efeito das duas fitas'), ('som', 'Equalizador', 'Graves, vozes e agudos'),
              ('energia', 'Microfone', 'Ouvir a própria voz e desligar'), ('voz', 'Voz da bateria', 'Fala a carga no fone'))

    def montar(self):
        self.carregado, self.pendentes = False, {}
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        luzes = cartao(self.colunas['luzes'], 'Luzes', 'A mudança vale na hora e volta sozinha quando o fone liga de novo.')
        self.juntas = Chave('Mesmo efeito nas duas luzes')
        self.juntas.setChecked(True)
        luzes.addWidget(self.juntas)
        self.luzes = [Luz('Luz 1', self.mudou_luz), Luz('Luz 2', self.mudou_luz)]
        for luz in self.luzes:
            luzes.addWidget(luz)
        self.juntas.clicked.connect(lambda: (self.separar(), self.mudou_luz()))
        self.separar()
        som = cartao(self.colunas['som'], 'Equalizador')
        self.preset = opcoes(dict(enumerate(PRESETS)))
        self.preset.mudou.connect(lambda numero: self.escolher_preset(list(PRESETS)[numero]))
        som.addWidget(self.preset)
        grade = QGridLayout()
        self.faixas, self.valores = [], []
        for numero, frequencia in enumerate(fone.FAIXAS):
            valor, barra = QLabel('0'), Barra(Qt.Vertical)
            valor.setAlignment(Qt.AlignCenter)
            valor.setMinimumWidth(34)
            barra.setRange(-12, 12)
            barra.setMinimumHeight(150)
            nome = f'{frequencia // 1000}k' if frequencia >= 1000 else str(frequencia)
            barra.setAccessibleName(nome + ' Hz')
            barra.valueChanged.connect(lambda v, rotulo=valor: (rotulo.setText(f'{v:+d}' if v else '0'), self.mudou_faixa()))
            rotulo = QLabel(nome, objectName='fraco')
            rotulo.setAlignment(Qt.AlignCenter)
            for posicao, peca in enumerate((valor, barra, rotulo)):
                grade.addWidget(peca, posicao, numero, Qt.AlignHCenter)
            grade.setColumnStretch(numero, 1)
            self.faixas.append(barra)
            self.valores.append(valor)
        som.addLayout(grade)
        som.addWidget(texto('Frequência em hertz: graves à esquerda, agudos à direita.', 'fraco'))
        outros = cartao(self.colunas['energia'], 'Microfone e energia')
        self.retorno = Deslizante(0, 100, lambda v: f'{v}%' if v else 'Desligado')
        self.desligar = Deslizante(0, 60, lambda v: f'{v} min' if v else 'Nunca')
        linha(outros, 'Ouvir a própria voz', self.retorno)
        linha(outros, 'Desligar sem uso após', self.desligar)
        self.retorno.mudou.connect(lambda v: self.agendar('retorno', lambda: self.aparelho.definir_retorno(v)))
        self.desligar.mudou.connect(lambda v: self.agendar('desligar', lambda: self.aparelho.definir_desligar(v)))
        self.areas = [parte.parentWidget() for parte in (luzes, som, outros)]
        self.liberar(False)
        # A voz é do aplicativo, não do fone: dá para ligar e ouvir com o fone desligado.
        voz = cartao(self.colunas['voz'], 'Voz da bateria', 'Fala a carga quando o fone liga e a cada toque curto no botão de ligar.')
        self.voz = Chave('Falar a bateria no fone')
        self.voz.setChecked(bool(self.central.config.ler('voz', True)))
        self.voz.clicked.connect(lambda ligada: (self.central.config.por('voz', ligada), self.contar()))
        voz.addWidget(self.voz)
        self.modelo = opcoes(dict(enumerate(vozes.MODELOS.values())))
        self.modelo.por(list(vozes.MODELOS).index(self.central.voz.modelo))
        self.modelo.mudou.connect(self.escolher_voz)
        linha(voz, 'Modelo de voz', self.modelo)
        self.volume = Deslizante(10, 100, lambda v: f'{v}%', 5)
        self.volume.por(self.central.voz.volume)
        self.provar = QTimer(self, singleShot=True, interval=500)  # fala uma vez, quando a barra para de andar
        self.provar.timeout.connect(lambda: self.ouvir.click())
        self.volume.mudou.connect(lambda v: (self.central.config.por('voz_volume', v), self.provar.start()))
        linha(voz, 'Volume da voz', self.volume)
        self.ouvir = botao('Ouvir agora', lambda: self.central.voz.procurar(self.aparelho.leitura.nivel))
        voz.addWidget(self.ouvir, 0, Qt.AlignLeft)
        voz.addWidget(texto('Voz feminina feita em elevenlabs.io', 'fraco'))  # crédito que o plano gratuito exige
        self.contar()

    def liberar(self, ligado):
        for area in self.areas:
            area.setEnabled(ligado)

    def separar(self):
        juntas = self.juntas.isChecked()
        self.luzes[0].nome.setText('Efeito' if juntas else 'Luz 1')
        self.luzes[1].setVisible(not juntas)

    def contar(self):
        """O que está valendo aparece nos quadros, sem precisar abrir cada um."""
        self.quadros['voz'].contar(vozes.MODELOS[self.central.voz.modelo] if self.voz.isChecked() else 'Desligada')
        if self.carregado:
            efeitos = [dict(EFEITOS).get(luz.ler()['efeito'], '') for luz in self.luzes]
            self.quadros['luzes'].contar(efeitos[0] if efeitos[0] == efeitos[1] else ' e '.join(efeitos))
            self.quadros['som'].contar(self.nome_do_preset())
            self.quadros['energia'].contar(f'Desliga após {self.desligar.ler()} min' if self.desligar.ler() else 'Não desliga sozinho')

    def escolher_voz(self, numero):
        """A escolha já fala a carga, para a pessoa ouvir a diferença."""
        self.central.config.por('voz_modelo', list(vozes.MODELOS)[numero])
        self.contar()
        self.ouvir.click()

    def mostrar(self, leitura):
        super().mostrar(leitura)
        self.ouvir.setEnabled(leitura.nivel is not None)
        if not leitura.ligado:
            self.carregado = False
            self.liberar(False)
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
        self.separar()
        self.por_faixas(dados['equalizador'])
        self.retorno.por(dados['retorno'])
        self.desligar.por(dados['desligar'])
        self.liberar(True)
        self.contar()
        self.central.guardar_luz('fone', [luz.ler() for luz in self.luzes])

    def por_faixas(self, valores):
        for barra, valor in zip(self.faixas, valores):
            barra.blockSignals(True)
            barra.setValue(valor)
            barra.blockSignals(False)
        for rotulo, valor in zip(self.valores, valores):
            rotulo.setText(f'{valor:+d}' if valor else '0')
        self.nomear_preset()

    def nome_do_preset(self):
        atual = [barra.value() for barra in self.faixas]
        return next((nome for nome, valores in PRESETS.items() if valores == atual), 'Personalizado')

    def nomear_preset(self):
        nome = self.nome_do_preset()
        self.preset.por(list(PRESETS).index(nome) if nome in PRESETS else None)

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
        self.central.guardar_luz('fone', valores)
        self.agendar('luzes', lambda: self.aparelho.definir_luzes(valores))

    def agendar(self, chave, tarefa):
        """Arrastar um controle gera muitos valores; só o último de cada ajuste é enviado."""
        self.pendentes[chave] = tarefa
        self.contar()
        self.relogio.start()

    def enviar(self):
        tarefas, self.pendentes = list(self.pendentes.values()), {}
        for tarefa in tarefas:
            self.pedir(tarefa, lambda *_: None)


class PaginaControle(Pagina):
    chave, titulo = 'controle', 'Controle Xbox'

    def montar(self):
        self.luzes = cartao(self.coluna, 'Luz da logo do Xbox',
                            'É a única luz do controle: o botão Xbox, no centro. Arraste até Apagada para notar a diferença.')
        self.brilho = Deslizante(0, 100, lambda v: f'{v}%' if v else 'Apagada')
        linha(self.luzes, 'Brilho', self.brilho)
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        self.brilho.mudou.connect(lambda valor: (self.central.guardar_luz('controle', valor), self.relogio.start()))
        self.luzes.parentWidget().setEnabled(False)
        coluna = cartao(self.coluna, 'Bateria')
        coluna.addWidget(texto('O controle informa só quatro níveis ao sistema: cheia, normal, baixa e crítica. '
                               'Quando o driver informar a porcentagem, ela aparece aqui.', 'fraco'))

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
                self.central.guardar_luz('controle', valor)
        self.pedir(self.aparelho.brilho, lido)


class PaginaGeral(Pagina):
    chave, titulo, descricao = 'geral', 'Avisos e início', 'Quando o programa abre e quando ele chama você'

    def montar(self):
        self.sem_aparelho()
        coluna = cartao(self.coluna, 'Início')
        self.inicio = Chave('Iniciar com o sistema, só com o ícone ao lado do relógio')
        self.inicio.clicked.connect(self.mudar_inicio)
        coluna.addWidget(self.inicio)
        coluna = cartao(self.coluna, 'Bateria fraca')
        self.alerta = Chave(f'Avisar quando a bateria de um aparelho chegar a {alerta.LIMITE}%')
        self.alerta.clicked.connect(lambda ligado: (self.central.config.por('avisar', ligado), self.som.setEnabled(ligado)))
        coluna.addWidget(self.alerta)
        self.som = Chave('Tocar um som junto com o aviso')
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
    chave, titulo, descricao = 'sobre', NOME, f'Versão {__version__}'

    def montar(self):
        self.sem_aparelho()
        coluna = cartao(self.coluna, 'O que ele faz')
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
