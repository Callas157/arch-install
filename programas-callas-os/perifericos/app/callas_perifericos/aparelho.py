"""Base dos monitores: cada aparelho tem uma linha de execução dona da sua conexão."""
import queue
import threading
import time

from .estado import Leitura


class Aparelho(threading.Thread):
    chave = nome = ''
    pausa = 0.0

    def __init__(self, memoria, publicar):
        super().__init__(name='callas-' + self.chave, daemon=True)
        self.memoria, self.publicar = memoria, publicar
        self.fila, self.fim = queue.Queue(), threading.Event()
        salvo = memoria.ler(self.chave, {})
        self.leitura = Leitura(nivel=salvo.get('nivel'), faixa=salvo.get('faixa', ''), quando=salvo.get('quando', 0.0),
                               estimada=salvo.get('estimada', False))
        self._publicada = None

    def atualizar(self, **campos):
        """Troca a leitura; só avisa a interface e grava em disco quando algo mudou."""
        nova = Leitura(**{**self.leitura.__dict__, **campos})
        self.leitura = nova
        visivel = (nova.nivel, nova.faixa, nova.ligado, nova.cabo, nova.receptor, nova.nota, nova.estimada)
        salvo = self.memoria.ler(self.chave, {})
        mudou = (salvo.get('nivel'), salvo.get('faixa', '')) != (nova.nivel, nova.faixa)
        if nova.conhecida and (mudou or nova.quando - salvo.get('quando', 0) > 300 or
                               visivel != self._publicada and nova.quando != salvo.get('quando')):
            self.memoria.por(self.chave, {'nivel': nova.nivel, 'faixa': nova.faixa, 'quando': nova.quando,
                                          'estimada': nova.estimada})
        if visivel != self._publicada:
            self._publicada = visivel
            self.publicar(self.chave, nova)

    def pedir(self, tarefa, resposta):
        """Executa `tarefa()` na linha do aparelho; `resposta(resultado, erro)` é chamada nela também."""
        self.fila.put((tarefa, resposta))

    def run(self):
        while not self.fim.is_set():
            try:
                self.passo()
            except PermissionError:
                self.desconectar()
                self.atualizar(ligado=False, nota='Sem permissão para ler. Instale pela Central e reconecte o receptor.')
                self.fim.wait(2)
            except OSError:
                self.desconectar()
                self.fim.wait(1)
            try:
                tarefa, resposta = self.fila.get(timeout=self.pausa) if self.pausa else self.fila.get_nowait()
            except queue.Empty:
                continue
            if self.fim.is_set():
                break
            try:
                resultado, erro = tarefa(), ''
            except OSError as falha:
                resultado, erro = None, str(falha) if type(falha) is OSError and falha.args and \
                    isinstance(falha.args[0], str) else f'{self.nome} não respondeu. Ligue ou mexa nele e tente de novo.'
            except Exception as falha:
                resultado, erro = None, str(falha) or type(falha).__name__
            resposta(resultado, erro)
        self.desconectar()

    def parar(self):
        self.fim.set()
        self.fila.put((lambda: None, lambda *_: None))

    def passo(self):
        raise NotImplementedError

    def desconectar(self):
        pass

    @staticmethod
    def agora():
        return time.time()
