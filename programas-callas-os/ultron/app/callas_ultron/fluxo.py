"""Leva o microfone, bloco a bloco, por um efeito até o microfone do Ultron. Roda em processo próprio.

Usado pelos dois ambientes de Python (o do aplicativo e o do imitador): por isso só depende do NumPy.
A entrada padrão só serve para saber que o aplicativo continua aberto.
"""

import fcntl
import os
import struct
import subprocess
import sys
import termios
import threading

import numpy as np


def leave_with_parent():
    sys.stdin.read()
    os._exit(0)


def waiting(pipe):
    return struct.unpack('i', fcntl.ioctl(pipe, termios.FIONREAD, b'\0' * 4))[0]


def run(work, block, rate, source, sink, ready=lambda: None):
    """work(bloco float32) devolve um bloco do mesmo tamanho."""
    threading.Thread(target=leave_with_parent, daemon=True).start()
    form = ['--raw', '--format=s16le', '--channels=1', f'--rate={rate}', '--client-name=Ultron']
    ears = subprocess.Popen(['parec', *form, '--latency-msec=20', *(['--device=' + source] if source else [])], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE)
    mouth = subprocess.Popen(['pacat', '--playback', *form, '--latency-msec=60', '--device=' + sink], stdin=subprocess.PIPE)
    fcntl.fcntl(ears.stdout, 1031, max(65536, block * 16))  # F_SETPIPE_SZ
    size = block * 2
    try:
        mouth.stdin.write(bytes(size))  # folga de um bloco, para a voz não picotar
        mouth.stdin.flush()
        ready()
        while True:
            data = ears.stdout.read(size)
            if len(data) < size or mouth.poll() is not None:
                raise OSError('o som parou')
            while waiting(ears.stdout) > size * 2:  # ficou para trás: melhor perder um pedaço do que acumular atraso
                data = ears.stdout.read(size)
            out = work(np.frombuffer(data, np.int16).astype(np.float32) / 32768)
            mouth.stdin.write((np.clip(out, -1, 1) * 32767).astype(np.int16).tobytes())
            mouth.stdin.flush()
    finally:
        ears.terminate()
        mouth.terminate()
