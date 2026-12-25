"""Acesso direto ao hidraw, só com a biblioteca padrão."""
import fcntl
import os
from pathlib import Path
import select
import time

SYS = Path('/sys/class/hidraw')


def localizar(vid, pid, interface):
    """/dev/hidrawN da interface pedida; o número muda a cada reconexão."""
    inicio, fim = f'usb:v{vid:04X}p{pid:04X}d', f'in{interface:02X}'
    for no in sorted(SYS.glob('hidraw*')):
        try:
            nome = (no / 'device/../modalias').read_text().strip()
        except OSError:
            continue
        if nome.startswith(inicio) and nome.endswith(fim):
            return '/dev/' + no.name
    return None


def trafego(caminho):
    """Contador de pacotes USB do receptor, mantido pelo sistema. Ler não envia nada ao aparelho."""
    try:
        return int((SYS / Path(caminho).name / 'device/../../urbnum').read_text())
    except (OSError, ValueError):
        return None


def _ioctl(numero, tamanho):
    return (3 << 30) | (tamanho << 16) | (ord('H') << 8) | numero


class Hidraw:
    def __init__(self, caminho):
        self.caminho = caminho
        self.fd = os.open(caminho, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)

    def fechar(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def escrever(self, dados):
        if os.write(self.fd, dados) != len(dados):
            raise OSError('envio incompleto')

    def ler(self, espera):
        """Próximo relatório recebido, ou None quando o tempo acaba."""
        if not select.select([self.fd], [], [], max(0, espera))[0]:
            return None
        try:
            dados = os.read(self.fd, 64)
        except BlockingIOError:
            return None
        if not dados:
            raise OSError('aparelho desconectado')
        return dados

    def ate(self, espera, aceita):
        """Lê até `aceita(relatório)` devolver algo diferente de None."""
        fim = time.monotonic() + espera
        while (resta := fim - time.monotonic()) > 0:
            dados = self.ler(resta)
            if dados is not None and (valor := aceita(dados)) is not None:
                return valor
        return None

    def gravar_ajuste(self, dados):
        fcntl.ioctl(self.fd, _ioctl(0x06, len(dados)), bytearray(dados))

    def ler_ajuste(self, relatorio, tamanho):
        dados = bytearray(tamanho)
        dados[0] = relatorio
        lidos = fcntl.ioctl(self.fd, _ioctl(0x07, tamanho), dados)
        return bytes(dados[:lidos])
