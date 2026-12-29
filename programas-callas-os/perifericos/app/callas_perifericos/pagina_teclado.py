"""Seção do teclado: brilho, cor, efeitos em cartões e tempo até o RGB apagar."""
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QButtonGroup, QPushButton, QSizePolicy, QSlider

from . import desenhos, teclado
from .desenhos import CORES_TECLADO as CORES, EFEITOS_TECLADO as EFEITOS
from .paginas import Pagina
from .visual import Barra, Deslizante, Escolha, Fluxo, amostra, cartao, linha, opcoes, texto

MARCADO = 'QPushButton:checked { background: #102a40; border: 2px solid #57cff4; }'


class BarraTeclado(Barra):
    """Depois de um clique, a roda do mouse também ajusta; antes dele, só rola a página."""

    def __init__(self, direcao):
        super().__init__(direcao)
        self.setPageStep(1)

    def wheelEvent(self, evento):
        if self.hasFocus():
            QSlider.wheelEvent(self, evento)
        else:
            evento.ignore()


class DeslizanteTeclado(Deslizante):
    classe = BarraTeclado


class CartaoEfeito(QPushButton):
    """Miniatura do efeito com o nome embaixo, na cor escolhida."""

    def __init__(self, nome, desenho):
        super().__init__()
        self.nome, self.desenho, self.cor, self.arco = nome, desenho, '', nome in ('Ciclo de cores', 'Estrelas')
        self.setCheckable(True)
        self.setAccessibleName(nome)
        self.setFixedHeight(92)
        self.setMinimumWidth(130)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(MARCADO)

    def paintEvent(self, evento):
        super().paintEvent(evento)
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setOpacity(1 if self.isEnabled() else .35)
        passo, lado = 9, 7
        esquerda, topo = (self.width() - 12 * passo + 2) / 2, 14
        pintor.setPen(Qt.NoPen)
        for x in range(12):
            for y in range(4):
                luz = min(1, max(0, float(self.desenho(x, y))))
                cor = QColor.fromHsvF(x / 12, .8, 1) if self.arco or not self.cor else QColor(self.cor)
                fundo = QColor('#1a2632')
                pintor.setBrush(QColor(*(round(a + (b - a) * luz) for a, b in zip(fundo.getRgb()[:3], cor.getRgb()[:3]))))
                pintor.drawRoundedRect(QRectF(esquerda + x * passo, topo + y * passo, lado, lado), 2, 2)
        pintor.setPen(QColor('#f1f6ff'))
        letra = self.font()
        letra.setPixelSize(12)
        pintor.setFont(letra)
        pintor.drawText(QRectF(4, 58, self.width() - 8, 28), Qt.AlignCenter, self.nome)


class PaginaTeclado(Pagina):
    chave, titulo = 'teclado', 'FreeWolf F75'

    partes = (('luz', 'Efeito e cor', 'Escolha um dos 20 efeitos'), ('tempo', 'Tempo da luz', 'Quando o RGB apaga sozinho'),
              ('sobre', 'Bateria e macros', 'O que o teclado informa'))

    def montar(self):
        luzes = cartao(self.colunas['luz'], 'Luz em uso', 'Escolha um efeito abaixo; depois é só ajustar aqui. O teclado recebe tudo '
                       'junto e não informa o que está em uso.')
        self.luzes = luzes.parentWidget()
        self.brilho = DeslizanteTeclado(0, teclado.BRILHO, lambda v: f'{v * 25}%' if v else 'Mínimo')
        self.velocidade = DeslizanteTeclado(0, teclado.VELOCIDADE, lambda v: f'{v + 1} de {teclado.VELOCIDADE + 1}')
        self.cor = Escolha({codigo: amostra(*cor) for codigo, cor in enumerate(CORES)})
        rotulo = linha(luzes, 'Brilho', self.brilho)
        self.rotulo_velocidade = linha(luzes, 'Velocidade', self.velocidade)
        self.rotulo_cor = linha(luzes, 'Cor', self.cor)
        for peca in (rotulo, self.rotulo_velocidade, self.rotulo_cor):
            peca.setMinimumWidth(100)  # cabe na menor janela
            peca.setMaximumWidth(100)
        efeitos = cartao(self.colunas['luz'], 'Efeitos')
        self.quadro_efeitos = efeitos.parentWidget()
        self.cartoes, self.efeito = {codigo: CartaoEfeito(nome, desenho) for codigo, nome, desenho in EFEITOS}, QButtonGroup(self)
        for codigo, peca in self.cartoes.items():
            self.efeito.addButton(peca, codigo)
        efeitos.addWidget(Fluxo(list(self.cartoes.values()), 150, 5))
        tempo = cartao(self.colunas['tempo'], 'Tempo até o RGB apagar', 'Sem uso, o teclado apaga as luzes para poupar bateria. Em 5, 8 '
                       'e 10 minutos, quem apaga e acende é este programa, que precisa ficar aberto ao lado do relógio.')
        self.descanso = tempo.parentWidget()
        self.repouso = opcoes({minutos: f'{minutos} min' for minutos in teclado.REPOUSO})
        tempo.addWidget(self.repouso)
        bateria = cartao(self.colunas['sobre'], 'Bateria')
        bateria.addWidget(texto('Em 2,4 GHz, a carga é lida a cada minuto. Com o cabo ligado e a chave do teclado em USB, '
                                'ele aparece como carregando.'))
        macros = cartao(self.colunas['sobre'], 'Macros')
        macros.addWidget(texto('Ainda não disponíveis neste aplicativo. O FreeWolf F75 usa um protocolo que não foi publicado. '
                               'As funções das teclas Fn continuam funcionando no próprio teclado: Fn + seta para cima ou para baixo '
                               'muda o brilho.'))
        self.relogio = QTimer(self, singleShot=True, interval=300)
        self.relogio.timeout.connect(self.enviar)
        luz = self.aparelho.luz() or {'efeito': None, 'brilho': teclado.BRILHO, 'velocidade': 2, 'cor': len(CORES) - 1}
        if luz['efeito'] in self.cartoes:
            self.cartoes[luz['efeito']].setChecked(True)
        self.brilho.por(luz['brilho'])
        self.velocidade.por(luz['velocidade'])
        self.cor.por(luz['cor'])
        self.repouso.por(self.aparelho.repouso())
        for sinal in (self.efeito.idClicked, self.brilho.mudou, self.velocidade.mudou, self.cor.mudou):
            sinal.connect(lambda _: self.mudou())
        self.repouso.mudou.connect(self.mudou_repouso)
        self.ajustar()
        self.ligar(False)

    def desenhar(self):
        """Mostra no teclado da faixa a luz marcada aqui, antes mesmo de ela ser enviada."""
        luz = self.marcada() if hasattr(self, 'cartoes') and self.escolhido() is not None else self.aparelho.luz()
        self.figura.por(desenhos.teclado(desenhos.luz_das_teclas(luz), self.aparelho.leitura.ligado))
        self.margens()

    def marcada(self):
        return {'efeito': self.escolhido(), 'brilho': self.brilho.ler(), 'velocidade': self.velocidade.ler(), 'cor': self.cor.ler()}

    def ligar(self, ligado):
        for quadro in (self.luzes, self.quadro_efeitos, self.descanso):
            quadro.setEnabled(ligado)

    def mostrar(self, leitura):
        super().mostrar(leitura)
        self.ligar(leitura.ligado)

    def escolhido(self):
        return self.efeito.checkedId() if self.efeito.checkedId() >= 0 else None

    def ajustar(self):
        efeito = self.escolhido()
        for peca in (self.brilho, self.cor, self.velocidade):
            peca.setEnabled(efeito is not None)
        for peca in (self.cor, self.rotulo_cor):
            peca.setVisible(efeito not in (teclado.ESTRELAS, teclado.ESPECTRO))
        for peca in (self.velocidade, self.rotulo_velocidade):
            peca.setVisible(efeito != teclado.FIXO)
        for peca in self.cartoes.values():
            peca.cor = CORES[self.cor.ler()][1]
            peca.update()
        self.contar()
        self.desenhar()

    def contar(self):
        efeito, minutos = self.escolhido(), self.aparelho.repouso()
        self.quadros['luz'].contar(next((nome for codigo, nome, _ in EFEITOS if codigo == efeito), 'Escolha um dos 20 efeitos'))
        self.quadros['tempo'].contar(f'Apaga após {minutos} min' if minutos else 'Quando o RGB apaga sozinho')

    def mudou(self):
        self.ajustar()
        if self.escolhido() is not None:
            self.relogio.start()

    def enviar(self):
        luz = self.marcada()
        if luz['efeito'] is not None:
            self.pedir(lambda: self.aparelho.definir_luz(luz), self.enviado)

    def mudou_repouso(self, minutos):
        self.pedir(lambda: self.aparelho.definir_repouso(minutos), self.tempo_enviado)

    def tempo_enviado(self, _, erro):
        self.repouso.por(self.aparelho.repouso())  # se falhou, volta a marcar o tempo que vale
        self.contar()
        self.enviado(_, erro)

    def enviado(self, _, erro):
        if not erro:
            self.aviso.setText('Enviado ao teclado.')
            self.central.redesenhar('teclado')
