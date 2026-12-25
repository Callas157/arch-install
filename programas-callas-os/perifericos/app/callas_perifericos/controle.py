"""Controle do Xbox. O driver do sistema já publica a bateria; o brilho passa pelo logind, sem senha."""
from pathlib import Path
import subprocess

from .aparelho import Aparelho
from .estado import NIVEIS

FONTES, LUZES, USB = Path('/sys/class/power_supply'), Path('/sys/class/leds'), Path('/sys/bus/usb/devices')
ADAPTADORES = {'02e6', '02fe', '02f9', '091e'}


def propriedades(caminho):
    try:
        linhas = (caminho / 'uevent').read_text(errors='replace').splitlines()
    except OSError:
        return {}
    return dict(linha.removeprefix('POWER_SUPPLY_').split('=', 1) for linha in linhas if '=' in linha)


def bateria():
    for fonte in sorted(FONTES.glob('*')):
        dados = propriedades(fonte)
        marca = (dados.get('MODEL_NAME', '') + fonte.name).lower()
        if dados.get('SCOPE') == 'Device' and ('xbox' in marca or fonte.name.startswith('gip')):
            nivel = dados.get('CAPACITY', '')
            return {'nivel': int(nivel) if nivel.isdecimal() and int(nivel) <= 100 else None,
                    'faixa': NIVEIS.get(dados.get('CAPACITY_LEVEL', ''), ''),
                    'cabo': dados.get('STATUS') == 'Charging'}
    return None


def adaptador():
    for aparelho in USB.glob('*'):
        try:
            if (aparelho / 'idVendor').read_text().strip() == '045e' and \
                    (aparelho / 'idProduct').read_text().strip() in ADAPTADORES:
                return True
        except OSError:
            continue
    return False


def luz():
    return next(iter(sorted(LUZES.glob('gip*:white:status'))), None)


class Controle(Aparelho):
    chave, nome, pausa = 'controle', 'Controle Xbox', 1.0

    def passo(self):
        dados = bateria()
        if dados is None:
            self.atualizar(ligado=False, cabo=False, receptor=adaptador(), nota='')
            return
        chegou = not self.leitura.ligado
        conhecida = dados['nivel'] is not None or dados['faixa']
        campos = {**dados, 'quando': self.agora()} if conhecida else {'cabo': dados['cabo']}
        self.atualizar(ligado=True, receptor=True, nota='', **campos)
        if chegou and (brilho := self.memoria.ler('controle_brilho')) is not None:
            try:
                self.definir_brilho(brilho)
            except (OSError, RuntimeError):
                pass

    def brilho(self):
        caminho = luz()
        if caminho is None:
            raise OSError('Ligue o controle para ajustar a luz.')
        return round(100 * int((caminho / 'brightness').read_text()) / int((caminho / 'max_brightness').read_text()))

    def definir_brilho(self, porcento):
        caminho = luz()
        if caminho is None:
            raise OSError('Ligue o controle para ajustar a luz.')
        valor = round(int((caminho / 'max_brightness').read_text()) * porcento / 100)
        feito = subprocess.run(['busctl', '--system', 'call', 'org.freedesktop.login1', '/org/freedesktop/login1/session/auto',
                                'org.freedesktop.login1.Session', 'SetBrightness', 'ssu', 'leds', caminho.name, str(valor)],
                               capture_output=True, text=True, timeout=5)
        if feito.returncode:
            raise RuntimeError('O sistema não deixou mudar a luz: ' + feito.stderr.strip())
        self.memoria.por('controle_brilho', porcento)
