"""Preferências e última carga conhecida, guardadas no perfil do usuário."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import threading
import time

CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
ESTADO = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'callas-perifericos'
NIVEIS = {'Full': 'cheia', 'High': 'alta', 'Normal': 'normal', 'Low': 'baixa', 'Critical': 'crítica'}


def gravar(caminho, texto):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    fd, temporario = tempfile.mkstemp(prefix='.callas-', dir=caminho.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as saida:
            saida.write(texto)
        os.replace(temporario, caminho)
    finally:
        Path(temporario).unlink(missing_ok=True)


class Arquivo:
    """Um JSON pequeno, compartilhado entre a interface e os monitores."""

    def __init__(self, caminho):
        self.caminho, self.trava = caminho, threading.RLock()
        try:
            dados = json.loads(caminho.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            dados = {}
        self.dados = dados if isinstance(dados, dict) else {}

    def ler(self, chave, padrao=None):
        with self.trava:
            return self.dados.get(chave, padrao)

    def por(self, chave, valor):
        with self.trava:
            if self.dados.get(chave) == valor:
                return
            self.dados[chave] = valor
            try:
                gravar(self.caminho, json.dumps(self.dados, ensure_ascii=False, indent=1))
            except OSError:
                pass  # disco cheio ou perfil só de leitura: a leitura ao vivo continua


@dataclass(frozen=True)
class Leitura:
    nivel: int | None = None      # porcentagem
    faixa: str = ''               # quando o aparelho só informa um nível, como "cheia"
    ligado: bool = False
    cabo: bool = False
    receptor: bool = False
    quando: float = 0.0
    nota: str = ''
    estimada: bool = False

    @property
    def conhecida(self):
        return self.nivel is not None or bool(self.faixa)

    @property
    def valor(self):
        return ('~' if self.estimada else '') + f'{self.nivel}%' if self.nivel is not None else self.faixa or '—'

    @property
    def curta(self):
        return self.valor + (' carregando' if self.cabo else '')

    @property
    def baixa(self):
        return self.nivel is not None and self.nivel <= 20 or self.faixa in ('baixa', 'crítica')

    def situacao(self):
        if self.cabo:
            return 'No cabo, carregando' if self.nivel != 100 else 'No cabo, carga completa'
        if self.ligado:
            return 'Ligado'
        if self.conhecida and self.quando:
            return 'Desligado · última carga ' + momento(self.quando)
        return 'Desligado' if self.receptor else 'Desconectado'


def momento(quando, agora=None):
    agora = time.localtime(agora)
    alvo = time.localtime(quando)
    hora = time.strftime('%H:%M', alvo)
    if alvo[:3] == agora[:3]:
        return 'às ' + hora
    return time.strftime('em %d/%m às ', alvo) + hora
