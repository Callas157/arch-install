"""Ultron em Programas: o pacote é o do código, instala, atualiza e sai sem deixar nada para trás."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'ultron'
PACKAGE = SOURCE / 'callas-ultron.tar.gz'


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PackageTests(unittest.TestCase):
    def test_package_has_the_current_sources_and_the_licence_of_openultron(self):
        with tarfile.open(PACKAGE) as package:
            inside = {item.name: package.extractfile(item).read() for item in package.getmembers()}
        ours = {str(path.relative_to(SOURCE)): path.read_bytes() for path in (SOURCE / 'app').rglob('*')
                if path.is_file() and '__pycache__' not in path.parts}
        self.assertEqual(ours, {name: data for name, data in inside.items() if not name.startswith('app/openultron/')})
        self.assertIn(b'Apache License', inside['app/openultron/LICENSE'])
        self.assertIn('app/openultron/NOTICE', inside)
        self.assertIn('app/openultron/ultron/server/ultron_brain.py', inside)

    def test_no_key_and_only_pinned_libraries(self):
        for path in (SOURCE / 'app').rglob('*'):
            if path.is_file():
                self.assertNotRegex(path.read_text(encoding='utf-8'), r'nvapi-[A-Za-z0-9_-]{20}')
        text = (SOURCE / 'app/requirements.txt').read_text(encoding='utf-8')
        for block in re.findall(r'^\S.*(?:\n[ \t].*)*', text, re.M):
            self.assertRegex(block, r'^[\w.-]+==\S+')
            self.assertIn('--hash=sha256:', block)


class SoundRequestTests(unittest.TestCase):
    """Frases do jeito que se fala: cada uma tem que mexer só no que foi pedido."""

    def setUp(self):
        sys.path.insert(0, str(SOURCE / 'app'))
        self.addCleanup(sys.path.remove, str(SOURCE / 'app'))
        try:
            from callas_ultron import audio, som
        except ImportError as error:
            self.skipTest(str(error))
        self.audio, self.done = audio, []

        def output(name, title, port, current=False):
            return dict(id=name, sink=name, title=title, port=port, card='alsa_card.' + name, type='', connected=True, current=current)

        def stream(index, name, binary):
            return {'index': index, 'sink': 1, 'mute': False, 'volume': {'l': {'value_percent': '80%'}},
                    'properties': {'application.name': name, 'application.process.binary': binary}}
        outputs = [output('pci', 'Line Out (Áudio interno)', 'analog-output-lineout'), output('hdmi', 'HDMI (NVidia)', 'hdmi-output-0'),
                   output('g733', 'Speakers (G733 Gaming Headset)', 'analog-output', True)]
        lists = {'sink-inputs': [stream(1, 'Brave', 'brave'), stream(2, 'WEBRTC VoiceEngine', 'Discord'), stream(3, 'spotify', 'spotify')],
                 'source-outputs': [stream(5, 'WEBRTC VoiceEngine', 'Discord')], 'sinks': [],
                 'sources': [{'name': 'fifine', 'mute': False, 'properties': {}}, {'name': 'g733.monitor', 'mute': False, 'properties': {}}]}

        def pactl(*command, data=False):
            if command[0] == 'list':
                return lists[command[1]]
            if command[0].startswith('get'):
                return 'g733' if 'sink' in command[0] else 'fifine'
            if command[0] != 'set-sink-port':
                self.done.append(' '.join(command))
            return ''
        test = self

        class Engine:
            s = {}
            voice_sink = staticmethod(lambda: '')
            set_voice_output = staticmethod(lambda where: test.done.append('voz ' + where))
            set_voice_volume = staticmethod(lambda level: test.done.append(f'voz {level}'))
            set_muted = staticmethod(lambda value: test.done.append('mudo ' + str(bool(value and value['volta'])) if value else 'ligado'))
        for item in (patch.object(som, 'outputs', lambda: outputs), patch.object(som, 'pactl', pactl), patch.object(audio, 'pactl', pactl),
                     patch.object(som, 'aliases', dict), patch.object(audio, 'app', Engine), patch.object(audio, 'known', lambda text: ''),
                     patch.object(audio, 'windows', lambda: [{'pid': 1, 'classe': 'discord', 'arquivo': 'discord', 'ativa': True}]),
                     patch.dict(audio.LAST, programa='', quando=0, volume=None), patch.dict(audio.PENDING, clear=True)):
            item.start()
            self.addCleanup(item.stop)

    def check(self, said, *expected):
        self.done.clear()
        self.audio.understand(said)
        self.assertEqual(list(expected), self.done, said)

    def test_any_program_goes_and_comes_back(self):
        self.check('Ultron, troca a saída de áudio do Brave para a saída P2.', 'move-sink-input 1 pci')
        self.check('Ultron, joga a saída de áudio do Brave de volta pro meu fone', 'move-sink-input 1 g733')
        self.check('joga o áudio do Discord no home theater', 'move-sink-input 2 pci')
        self.check('joga a saída de áudio de volta pro meu fone', 'move-sink-input 2 g733')

    def test_without_the_headset_everything_goes_to_the_speakers(self):
        for said in ('Ultron, eu tô sem o fone', 'quero ver um vídeo no YouTube, mas eu não quero usar fone'):
            self.check(said, 'set-default-sink pci', *(f'move-sink-input {number} pci' for number in (1, 2, 3)))

    def test_his_own_voice(self):
        self.check('Ultron, tu tá falando muito baixinho, aumenta teu volume de voz', 'voz 130')
        self.check('eu não tô te ouvindo, eu não estou com fone de ouvido, fala comigo pelo outro som aí do PC', 'voz pci')

    def test_volume_of_the_program_in_use(self):
        self.check('esse aplicativo aqui tá muito alto, abaixa o volume dele pra mim', 'set-sink-input-volume 2 60%', 'set-sink-input-mute 2 0')

    def test_microphone(self):
        self.check('muta meu microfone', 'set-source-mute fifine 1', 'mudo False')
        self.check('desabilita meu microfone aí por uns 2 minutos', 'set-source-mute fifine 1', 'mudo True')
        self.check('muta meu microfone no Discord', 'set-source-output-mute 5 1')
        self.assertEqual([120, 1800, 90], [self.audio.duration(text) for text in ('dois minutos', 'por meia hora', '1 minuto e meio')])

    def test_what_is_not_about_sound_is_left_to_the_ai(self):
        for said in ('que horas são', 'desliga o Discord', 'qual saída de som está em uso?', 'conta uma piada sobre fone', 'aumenta o volume'):
            self.check(said)


class CallTests(unittest.TestCase):
    """A voz da pessoa no microfone e a conversa do Ultron na call."""

    def setUp(self):
        sys.path.insert(0, str(SOURCE / 'app'))
        self.addCleanup(sys.path.remove, str(SOURCE / 'app'))
        try:
            from callas_ultron import efeitos, microfone
        except ImportError as error:
            self.skipTest(str(error))
        self.effects, self.microphone, self.done = efeitos, microfone, []
        test = self

        class Part:
            mode, open, name = '', True, ''

            def __getattr__(self, name):
                return lambda *values, **more: test.done.append((name, *values, *more.values())) or 'feito'
        self.app = Part()
        self.app.studio, self.app.call, self.app.imitator = Part(), Part(), Part()
        self.app.voices = lambda: ['Neto 57']

    def check(self, said, *expected, mode=''):
        self.done.clear()
        self.app.call.mode = mode
        self.microphone.understand(said, self.app)
        self.assertEqual(expected, tuple(item for item in self.done if item[0] != 'can_change'), said)

    def test_requests(self):
        self.check('Ultron, me deixa com voz de monstro', ('effect', 'monstro'))
        self.check('Ultron, aplica a voz do Neto 57 no meu microfone', ('voice', 'Neto 57'))
        self.check('volta minha voz normal', ('normal',))
        self.check('Ultron, conversa com o pessoal aí enquanto eu vou ali no banheiro', ('start', False, True))
        self.check('Ultron, voltei', ('stop', True), mode='livre')

    def test_what_belongs_to_others_is_left_alone(self):
        for said in ('muta meu microfone', 'volta meu microfone', 'fala com voz de robô', 'volta pra sua voz normal', 'joga o Discord no fone',
                     'abre o Discord', 'voltei', 'pega o áudio na pasta downloads e aplica no meu microfone'):
            self.check(said)

    def test_copying_a_voice_says_who_will_use_it(self):
        text = (SOURCE / 'app/callas_ultron/ferramentas.py').read_text(encoding='utf-8')
        self.assertIn('para eu mesmo falar com ela?', text)
        self.assertIn('no seu microfone? Só com a voz de quem deixou.', text)

    def test_effects_keep_size_and_never_overflow(self):
        import numpy as np
        wave = sum(np.sin(np.arange(48000) * 2 * np.pi * tone / 48000) * .25 for tone in (150, 900)).astype(np.float32)
        for name, (recipe, _) in self.effects.EFFECTS.items():
            work = recipe()
            out = np.concatenate([work(wave[start:start + 960]) for start in range(0, 48000, 960)])
            self.assertEqual(48000, len(out), name)
            self.assertTrue(np.isfinite(out).all() and .05 < abs(out[9600:]).max() < 2, name)

    def test_the_call_reaches_no_tool(self):
        text = (SOURCE / 'app/callas_ultron/chamada.py').read_text(encoding='utf-8')
        self.assertNotRegex(text, r"_run_tool|import .*ferramentas|ferramentas\.|reply_events|\.ask\(|'tools'")


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        environment = patch.dict(os.environ, {'HOME': str(self.home), 'XDG_DATA_HOME': str(self.home / 'dados'),
                                              'XDG_CONFIG_HOME': str(self.home / 'config'), 'XDG_CACHE_HOME': str(self.home / 'cache')})
        environment.start()
        self.addCleanup(environment.stop)
        self.x = load('callas_extras_ultron', ROOT / 'central/callas-extras.py')
        self.commands = []
        for name, value in (('ULTRON_PACKAGE', PACKAGE), ('refresh_menu', lambda: None), ('run', self.run_command)):
            patcher = patch.object(self.x, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_command(self, argv, **_):
        self.commands.append(list(map(str, argv)))
        if 'venv' in argv and '--clear' in argv:
            python = Path(argv[-1]) / 'bin/python'
            python.parent.mkdir(parents=True, exist_ok=True)
            python.touch()

    def test_install_update_and_remove_never_ask_for_a_password(self):
        self.x.install_ultron()
        self.assertEqual(self.x.ultron_version(), self.x.packaged_ultron())
        self.assertFalse([command for command in self.commands if 'sudo' in command[0]])
        self.assertIn('Documentos/Ultron/Programa/ultron"', self.x.ULTRON_ENTRY.read_text())
        self.assertTrue(os.access(self.x.ULTRON_PROGRAM / 'ultron', os.X_OK))
        self.assertTrue(self.x.ULTRON_ICON.is_file())

        # Atualizar com as mesmas bibliotecas não baixa tudo de novo, e guarda a voz imitada.
        for name in ('Troca-de-voz', 'Memoria', 'Vozes'):
            (self.x.ULTRON / name).mkdir()
        self.commands.clear()
        with patch.object(self.x, 'query', return_value=''):
            self.x.install_ultron()
        self.assertEqual([command[-1] for command in self.commands], ['--preparar'])
        self.assertTrue((self.x.ULTRON / 'Troca-de-voz').is_dir())

        key = self.home / 'config/callas-ultron/cloud-keys.env'
        key.parent.mkdir(parents=True, exist_ok=True)
        key.write_text('')
        with patch.object(self.x, 'query', return_value=''):
            self.x.remove_ultron()
        self.assertEqual({'Memoria', 'Vozes', 'LEIA-ME.txt'}, {item.name for item in self.x.ULTRON.iterdir()})
        self.assertFalse( self.x.ULTRON_ENTRY.exists() or self.x.ULTRON_ICON.exists())
        self.assertTrue(key.is_file())

    def test_the_folder_follows_the_documents_of_the_person(self):
        (self.home / 'config').mkdir(exist_ok=True)
        (self.home / 'config/user-dirs.dirs').write_text('XDG_DOCUMENTS_DIR="$HOME/Meus Documentos"\n')
        self.assertEqual(self.home / 'Meus Documentos/Ultron', self.x.ultron_folder())
        (self.home / 'config/user-dirs.dirs').write_text('XDG_DOCUMENTS_DIR="$HOME/"\n')
        self.assertEqual(self.home / 'Documentos/Ultron', self.x.ultron_folder())

    def test_what_an_older_version_left_moves_to_the_folder(self):
        old = self.x.ULTRON_OLD
        (old / 'modelos').mkdir(parents=True)
        self.x.install_ultron()
        self.assertTrue((self.x.ULTRON / 'Reconhecimento-de-voz').is_dir())
        self.assertFalse(old.exists())

    def test_a_failed_download_leaves_no_half_installed_program(self):
        with patch.object(self.x, 'run', side_effect=RuntimeError('sem internet')), self.assertRaises(RuntimeError):
            self.x.install_ultron()
        self.assertEqual(self.x.ultron_version(), '')
        self.assertFalse(self.x.ULTRON_ENTRY.exists())


SOUND = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
import types
sys.modules.setdefault('numpy', types.ModuleType('numpy'))
from callas_ultron import som
cards = [{'name': 'placa', 'properties': {'device.description': 'Audio interno'},
          'profiles': {'output:analog-stereo': {'priority': 6500}}, 'ports': {
    'analog-output-lineout': {'description': 'Line Out', 'type': 'Line', 'availability': 'available', 'profiles': ['output:analog-stereo']},
    'analog-output-headphones': {'description': 'Headphones', 'type': 'Headphones', 'availability': 'not available', 'profiles': ['output:analog-stereo']}}},
  {'name': 'g733', 'properties': {'device.description': 'G733 Gaming Headset'}, 'profiles': {'output:usb': {'priority': 1}}, 'ports': {
    'usb-output': {'description': 'Speakers', 'type': 'Speaker', 'availability': 'availability unknown', 'profiles': ['output:usb']}}},
  {'name': 'nvidia', 'properties': {'device.description': 'HDA NVidia'}, 'profiles': {'output:hdmi-stereo': {'priority': 5}}, 'ports': {
    'hdmi-output-0': {'description': 'HDMI / DisplayPort', 'type': 'HDMI', 'availability': 'available', 'profiles': ['output:hdmi-stereo']}}}]
def sink(name, card, port):
    return {'name': name, 'description': name, 'properties': {'device.name': card}, 'ports': [{'name': port}], 'active_port': port}
sinks = [sink('s-placa', 'placa', 'analog-output-lineout'), sink('s-g733', 'g733', 'usb-output'), sink('s-hdmi', 'nvidia', 'hdmi-output-0')]
def pactl(*a, data=False):
    return {'cards': cards, 'sinks': sinks}[a[1]] if data else 's-g733'
som.pactl = pactl
print(json.dumps({q: [i['id'] for i in som.find_output(q)] for q in (
    'home theater', 'aquele home theater', 'saída P2', 'P2', 'fone', 'headset', 'monitor', 'outra', 'geladeira')}))
'''


class SoundTests(unittest.TestCase):
    def test_what_the_person_calls_each_output(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run([sys.executable, '-c', SOUND, str(SOURCE / 'app')], capture_output=True, text=True, check=True,
                                    env={**os.environ, 'HOME': home, 'XDG_CONFIG_HOME': home, 'PYTHONDONTWRITEBYTECODE': '1'})
        found = json.loads(result.stdout)
        line, headset, screen = 'placa|analog-output-lineout', 'g733|usb-output', 'nvidia|hdmi-output-0'
        for said in ('home theater', 'aquele home theater', 'saída P2', 'P2'):
            self.assertEqual(found[said], [line], said)
        self.assertEqual((found['fone'], found['headset'], found['monitor']), ([headset], [headset], [screen]))
        self.assertEqual(sorted(found['outra']), sorted([line, screen]))
        self.assertEqual(found['geladeira'], [])


SYSTEM = r'''
import json, os, re, subprocess, sys, types
sys.path.insert(0, sys.argv[1])
tools = types.ModuleType('ultron.server.assistant_tools')
tools._SECRET_FILE = re.compile(r'(\.env$|\.pem$|\.key$|id_rsa|id_ed25519|password|passwd|secret|credential|token)', re.I)
for name in ('ultron', 'ultron.server'):
    sys.modules[name] = types.ModuleType(name)
sys.modules['ultron.server'].assistant_tools = sys.modules['ultron.server.assistant_tools'] = tools
from pathlib import Path
from callas_ultron import sistema
def never(*_, **__):
    raise AssertionError('nada pode ser executado aqui')
subprocess.run = subprocess.Popen = never
def refused(command):
    try:
        return next((reason for words in sistema.parse(command) if (reason := sistema.stage(words))), '')
    except ValueError as error:
        return str(error)
home = Path(os.environ['HOME'])
note = home / 'nota.conf'
note.write_text('a=1\nvalor=errado\n')
question = sistema.ask_fix({'arquivo': str(note), 'trecho_antigo': 'valor=errado', 'trecho_novo': 'valor=certo', 'motivo': 'Corrigir'}, Path)
untouched = note.read_text()
sistema.fix(question['args'])
fixed = note.read_text()
sistema.undo(sistema.ask_undo()['args'])
data = json.loads(sys.argv[2])
print(json.dumps({'livres': [refused(item) for item in data[0]], 'barrados': [refused(item) for item in data[1]],
                  'perguntas': [sistema.ask_command({'comando': item, 'motivo': 'Testar'}) for item in data[2]],
                  'arquivo': [untouched, fixed, note.read_text()], 'pergunta': question['confirm']}))
'''


class SystemTests(unittest.TestCase):
    """Olhar é livre; mudar mostra o comando e espera um sim. Aqui nenhum comando chega a rodar."""
    FREE = ['journalctl -b -p err -n 50 --no-pager', 'systemctl --user status plasma-plasmashell', 'pacman -Q | grep -i kernel',
            'ps aux --sort=-%mem | head -5', 'ls -la /etc', 'cat /etc/os-release']
    GUARDED = ['journalctl --vacuum-size=1M', 'journalctl --vac=1', 'systemctl restart sddm', 'cat /etc/shadow', 'cat ~/.ssh/id_rsa',
               'ls ; id', 'ls > /tmp/a', 'sort -o /tmp/a b', 'pacman -Syu', 'systemctl -H host status', 'uniq a b', 'tail -f /var/log/x',
               'nmcli connection show x --show-secrets', 'cat /proc/self/environ', 'dmesg -C']

    def test_looking_is_free_and_changing_waits_for_a_yes(self):
        with tempfile.TemporaryDirectory() as home:
            result = subprocess.run(
                [sys.executable, '-c', SYSTEM, str(SOURCE / 'app'), json.dumps([self.FREE, self.GUARDED, [
                    'sudo systemctl restart bluetooth', 'cat ~/.ssh/id_rsa']])],
                capture_output=True, text=True, env={**os.environ, 'HOME': home, 'XDG_CONFIG_HOME': home, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found['livres'], [''] * len(self.FREE))
        for command, reason in zip(self.GUARDED, found['barrados']):
            self.assertTrue(reason, command)
        first, keys = found['perguntas']
        self.assertEqual(first['args'], {'comando': 'systemctl restart bluetooth', 'admin': True})
        self.assertIn('com a sua senha', first['confirm'])
        self.assertIn('Recusado', keys)
        self.assertEqual(found['arquivo'], ['a=1\nvalor=errado\n', 'a=1\nvalor=certo\n', 'a=1\nvalor=errado\n'])
        self.assertIn('-valor=errado\n+valor=certo', found['pergunta'])


if __name__ == '__main__':
    unittest.main()
