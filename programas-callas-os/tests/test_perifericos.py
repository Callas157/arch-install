"""Callas Periféricos: protocolos conferidos com blocos reais, memória da carga e menu."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'perifericos/app'))
from callas_perifericos import controle, estado, fone, mouse, teclado, teclas  # noqa: E402

# Lidos de um Attack Shark X6 pelo receptor 1d57:fa60.
REAIS = {
    4: '043a0100003f00010f171f3f6f070000000000000002000002ff000000ff000000ffffff0000ffffff00ffff4000ffffff010e72',
    5: '0511015003a800ff00010401ff', 6: '060b0101fe00000000',
    8: '083d010200000300000400000d00000e00000f00001200070500003c0000010000010000010000010000010000010000010000'
       '0a000009000000a7'}
MACRO = '09850701000000010000000000000000000000000000000000000000' + '2e' + '01f181f1' * 23
MACRO = bytes.fromhex(MACRO).ljust(129, b'\0') + bytes.fromhex('2c37')


def ajustes():
    return mouse.Ajustes({r: mouse.conferir(r, bytes.fromhex(texto)) for r, texto in REAIS.items()})


class Pasta(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)
        self.memoria = estado.Arquivo(self.pasta / 'estado.json')
        self.avisos = []

    def criar(self, classe):
        return classe(self.memoria, lambda chave, leitura: self.avisos.append(leitura))


class MouseTests(Pasta):
    def test_real_blocks_are_understood(self):
        a = ajustes()
        self.assertEqual(a.dpis(), [800, 1200, 1600, 3200, 5600, 26000])
        self.assertEqual((a.dpi_atual, a.taxa, a.luz()['modo'], a.luz()['dormir_fundo']), (1, 1, 5, 10))
        self.assertEqual(a.botao(6), (0x12, 0, 7))
        self.assertEqual(a.alterados(), [])

    def test_rewriting_the_same_values_changes_nothing(self):
        a = ajustes()
        a.definir_dpis(a.dpis(), a.cores(), a.dpi_atual)
        a.definir_sensor(**a.sensor())
        a.definir_luz(**a.luz())
        a.taxa = a.taxa
        self.assertEqual(a.alterados(), [])

    def test_only_the_changed_block_is_sent_with_a_valid_sum(self):
        a = ajustes()
        a.definir_botao(6, (6, 0, 0))
        bloco, = a.alterados()
        self.assertEqual((bloco[0], bloco[1], len(bloco)), (8, 59, 59))
        self.assertEqual(bloco[57:], (sum(bloco[3:57])).to_bytes(2, 'big'))

    def test_damaged_block_is_refused(self):
        for relatorio in REAIS:
            dados = bytearray.fromhex(REAIS[relatorio])
            dados[3] ^= 1
            with self.assertRaises(RuntimeError):
                mouse.conferir(relatorio, dados)

    def test_macro_of_the_original_software_round_trips(self):
        macro = mouse.Macro.lida(MACRO, 7)
        self.assertEqual((len(macro.passos), macro.modo, macro.vezes), (46, mouse.ATE_TECLA, 1))
        self.assertEqual(macro.passos[:2], [[0xF1, True, 10], [0xF1, False, 10]])
        paginas = macro.pacotes(7)
        logico = b''.join(pagina[4:] for pagina in paginas)
        self.assertEqual(logico[:126], MACRO[3:129])
        self.assertEqual(logico[126:128], MACRO[129:131][::-1])
        self.assertEqual([len(pagina) for pagina in paginas], [64] * 3)

    def test_long_waits_and_limits(self):
        macro = mouse.Macro('Longa', [[4, True, 1900], [4, False, 10]])
        self.assertEqual(macro.pares(), [(10, 4), (9, 3), (0x81, 4)])
        for passos in ([], [[4, True, 10]], [[4, True, 10], [4, False, 10]] * 26):
            with self.assertRaises(ValueError):
                mouse.Macro('Ruim', passos).verificar()

    def test_firmware_report_is_never_sent(self):
        aparelho = self.criar(mouse.Mouse)
        aparelho.porta = object()
        aparelho.no_cabo = True
        for operacao in (lambda: aparelho.enviar(bytes([0x10, 1])), lambda: aparelho.ler_bloco(0x10, 8)):
            with self.assertRaises(ValueError):
                operacao()

    def test_left_click_cannot_disappear(self):
        a = ajustes()
        a.definir_botao(0, (3, 0, 0))
        with self.assertRaises(ValueError):
            a.verificar_botoes()

    def test_false_full_charge_does_not_replace_the_cable_reading(self):
        aparelho = self.criar(mouse.Mouse)
        aparelho.no_cabo = True
        aparelho.receber(bytes.fromhex('0310400306'))
        self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.cabo), (60, True))
        aparelho.no_cabo = False
        aparelho.receber(bytes.fromhex('031040010a'))
        self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.cabo), (60, False))
        self.assertTrue(aparelho.leitura.nota)
        # Um X6 que informa a carga de verdade na bateria passa a valer sempre.
        aparelho.receber(bytes.fromhex('0310400109'))
        aparelho.receber(bytes.fromhex('031040010a'))
        self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.nota), (100, ''))

    def test_sem_fio_a_carga_desce_no_ritmo_aprendido(self):
        carga, h = mouse.carga_confiavel, {}
        self.assertEqual(carga(0x10, 100, False, h, 2)[:2], (None, False))   # sem medida no cabo, o 100% não vale nada
        nivel, estimada, h = carga(0x10, 100, True, h)
        self.assertEqual((nivel, estimada), (100, False))
        for _ in range(5):
            nivel, estimada, h = carga(0x10, 100, False, h, 3600)
        self.assertEqual((nivel, estimada), (95, True))       # ainda não há ritmo: vale o inicial, 1% por hora
        _, _, parcial = carga(0x10, 100, True, h, estavel=False)
        self.assertEqual(parcial, h)                          # a primeira medida do cabo não ensina nada
        nivel, _, h = carga(0x10, 80, True, h)
        self.assertEqual((nivel, h['ritmo'], h['uso']), (80, 4.0, 0.0))
        nivel, estimada, h = carga(0x10, 100, False, h, 5 * 3600)
        self.assertEqual((nivel, estimada), (60, True))
        self.assertEqual(carga(0x10, 100, False, h, 900 * 3600)[0], 1)
        self.assertEqual(carga(0xE5, 63, False, h, 2)[:2], (63, False))  # outros lotes informam a carga real

    def test_carregando_em_100_nao_e_carga_completa(self):
        # O X6 do Callas disse 03 10 40 03 0a por 51 minutos e só então 02 (cheia).
        aparelho = self.criar(mouse.Mouse)
        aparelho.no_cabo = True
        aparelho.receber(bytes.fromhex('031040030a'))
        self.assertEqual((aparelho.leitura.curta, aparelho.leitura.situacao()), ('— carregando', 'No cabo, carregando'))
        self.assertNotIn('cabo', aparelho.historico)
        aparelho.receber(bytes.fromhex('031040020a'))
        self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.situacao()), (100, 'No cabo, carga completa'))
        carga = mouse.carga_confiavel
        _, _, h = carga(0x10, 100, False, aparelho.historico, 60 * 3600)
        self.assertEqual(carga(0x10, 100, True, h, 0, cheia=False)[:2], (40, True))  # ligar o cabo não pula para 100%
        nivel, _, h = carga(0x10, 100, True, h, 3600, cheia=False)
        self.assertEqual(nivel, 80)
        nivel, _, h = carga(0x10, 100, True, h, 3600, cheia=False)
        self.assertEqual(nivel, 95)                       # sem o aviso de cheia, não passa daqui
        self.assertEqual(carga(0x10, 100, False, h, 5 * 3600)[0], 90)
        self.assertEqual(carga(0x10, 100, True, h, 2)[:2], (100, False))

    def test_cabo_e_receptor_juntos_trocam_sozinhos(self):
        aparelho = self.criar(mouse.Mouse)
        portas = {mouse.CABO: '/dev/cabo', mouse.RECEPTOR: '/dev/receptor'}
        quadros = {'/dev/cabo': '0310400308', '/dev/receptor': '031040010a'}

        class Porta:
            def __init__(self, caminho):
                self.caminho = caminho

            def ler(self, espera):
                return bytes.fromhex(quadros[self.caminho])

            def fechar(self):
                pass
        with patch.object(mouse, 'localizar', lambda vid, pid, interface: portas.get(pid)), patch.object(mouse, 'Hidraw', Porta):
            aparelho.passo()
            self.assertEqual(aparelho.leitura.curta, '80% carregando')
            del portas[mouse.CABO]
            aparelho.busca = 0
            aparelho.passo()
            self.assertEqual(aparelho.leitura.curta, '~80%')
            portas[mouse.CABO] = '/dev/cabo'
            aparelho.busca = 0
            aparelho.passo()
            self.assertEqual(aparelho.leitura.curta, '80% carregando')

    def test_link_noise_is_not_a_reading(self):
        aparelho = self.criar(mouse.Mouse)
        for ruido in ('03e5010000', '0310500006', '03'):
            aparelho.receber(bytes.fromhex(ruido))
        self.assertEqual(self.avisos, [])


class RegistroDaBateriaTests(Pasta):
    def linhas(self, aparelho):
        return [linha.split(';') for linha in aparelho.registro.caminho.read_text(encoding='utf-8').splitlines()[1:]]

    def test_guarda_o_que_muda_sem_repetir_o_mesmo_aviso(self):
        aparelho = self.criar(mouse.Mouse)
        for quadro in ('031040010a', '031040010a', '031040010a', '0310400109'):
            aparelho.receber(bytes.fromhex(quadro))
        self.assertEqual([(linha[1], linha[3]) for linha in self.linhas(aparelho)],
                         [('aviso', '031040010a'), ('aviso', '0310400109')])
        self.assertEqual(self.linhas(aparelho)[1][4], '90%')

    def test_resumo_conta_os_avisos_e_recomeca(self):
        aparelho = self.criar(mouse.Mouse)
        for _ in range(3):
            aparelho.receber(bytes.fromhex('031040010a'))
        aparelho.resumir()
        aparelho.receber(bytes.fromhex('031040010a'))
        eventos = [(linha[1], linha[6]) for linha in self.linhas(aparelho)]
        self.assertEqual(eventos, [('aviso', ''), ('resumo', '3'), ('aviso', '')])

    def test_arquivo_grande_vira_o_anterior(self):
        aparelho = self.criar(mouse.Mouse)
        aparelho.registro.tamanho = 200
        for numero in range(10):
            aparelho.receber(bytes([3, 0x10, 0x40, 1, numero]))
        caminho = aparelho.registro.caminho
        self.assertTrue(aparelho.registro.anterior.is_file())
        self.assertLess(caminho.stat().st_size, 400)
        self.assertTrue(caminho.read_text(encoding='utf-8').startswith('data;'))

    def test_pergunta_ao_mouse_so_com_a_opcao_ligada_e_ele_acordado(self):
        aparelho = self.criar(mouse.Mouse)
        aparelho.porta = type('Porta', (), dict(ler=lambda *_: None, ate=lambda *_: None))()
        aparelho.caminho = '/dev/receptor'
        with patch.object(mouse, 'localizar', lambda *_: None), patch.object(aparelho, 'ler_bloco') as ler:
            aparelho.busca = time.monotonic() + 100
            aparelho.ultimo = time.monotonic()
            aparelho.passo()
            ler.assert_not_called()  # opção desligada
            aparelho.perguntar_de_hora_em_hora(True)
            aparelho.ultimo = time.monotonic() - 7
            aparelho.passo()
            ler.assert_not_called()  # dormindo
            aparelho.ultimo = time.monotonic()
            aparelho.passo()
            aparelho.passo()
        ler.assert_called_once_with(mouse.TAXA, mouse.BLOCOS[mouse.TAXA])
        self.assertIn('pergunta respondida', [linha[1] for linha in self.linhas(aparelho)])

    def test_tirar_tudo_e_anotado_uma_vez_e_falha_de_leitura_nao_repete(self):
        aparelho = self.criar(mouse.Mouse)
        portas, falha = {mouse.CABO: '/dev/cabo', mouse.RECEPTOR: '/dev/receptor'}, []

        class Porta:
            def __init__(self, caminho):
                pass

            def ler(self, espera):
                if falha:
                    raise OSError('falhou')

            def fechar(self):
                pass

        def volta():
            aparelho.busca = 0
            try:
                aparelho.passo()
            except OSError:
                aparelho.desconectar()  # o que run() faz
        with patch.object(mouse, 'localizar', lambda vid, pid, interface: portas.get(pid)), patch.object(mouse, 'Hidraw', Porta):
            volta()
            del portas[mouse.CABO]
            volta()
            falha.append(True)
            for _ in range(5):
                volta()
            portas.clear()
            with patch.object(aparelho.fim, 'wait'):
                volta()
                volta()
        self.assertEqual([(linha[1], linha[2]) for linha in self.linhas(aparelho)],
                         [('app aberto', 'cabo'), ('conexão', 'sem fio'), ('conexão', 'nenhuma')])
        self.assertEqual((aparelho.leitura.ligado, aparelho.leitura.receptor), (False, False))

    def test_perguntar_nao_segura_a_linha_do_mouse(self):
        aparelho = self.criar(mouse.Mouse)
        with patch.object(aparelho, 'ler_bloco'), patch.object(aparelho, 'esperar') as esperar:
            aparelho.perguntar()
        esperar.assert_not_called()

    def test_aviso_que_muda_sempre_tem_limite(self):
        aparelho = self.criar(mouse.Mouse)
        for numero in range(200):
            aparelho.receber(bytes([3, 0x10, 0x50, 0, numero]))
        self.assertEqual(len(self.linhas(aparelho)), mouse.VARIADOS)

    def test_sem_resposta_fica_anotado_e_o_app_segue(self):
        aparelho = self.criar(mouse.Mouse)
        aparelho.porta = type('Porta', (), dict(ler=lambda *_: None, ate=lambda *_: None))()
        aparelho.busca, aparelho.ultimo = time.monotonic() + 100, time.monotonic()
        aparelho.perguntar_de_hora_em_hora(True)
        with patch.object(aparelho, 'ler_bloco', side_effect=OSError('calado')):
            aparelho.passo()
        self.assertIn('pergunta sem resposta', [linha[1] for linha in self.linhas(aparelho)])


class TecladoTests(Pasta):
    def test_reply_and_cable(self):
        self.assertEqual(teclado.interpretar(bytes.fromhex('aa55cc330e5a01')), 90)
        self.assertIsNone(teclado.interpretar(bytes.fromhex('aa55cc330eff')))
        aparelho = self.criar(teclado.Teclado)
        portas = {teclado.RECEPTOR: '/dev/r'}
        with patch.object(teclado, 'localizar', lambda vid, pid, interface: portas.get(pid)), \
                patch.object(aparelho, 'consultar', side_effect=lambda caminho: 90 if caminho == '/dev/r' else None):
            aparelho.passo()
            self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.cabo), (90, False))
            portas[teclado.CABO] = '/dev/c'
            aparelho.passo()
        self.assertEqual((aparelho.leitura.curta, aparelho.leitura.ligado), ('90% carregando', True))

    def test_parado_so_e_consultado_antes_da_hora_se_chegou_algo_dele(self):
        aparelho = self.criar(teclado.Teclado)
        agora, contador = [100.0], [7]
        with patch.object(teclado, 'localizar', lambda vid, pid, interface: '/dev/r' if pid == teclado.RECEPTOR else None), \
                patch.object(teclado, 'trafego', lambda caminho: contador[0]), \
                patch.object(teclado.time, 'monotonic', lambda: agora[0]), \
                patch.object(aparelho, 'consultar', return_value=None) as consultar:
            aparelho.passo()
            agora[0] += 10
            aparelho.passo()
            self.assertEqual(consultar.call_count, 1)  # silêncio: nada é enviado
            contador[0], consultar.return_value = 8, 80
            aparelho.passo()
            self.assertEqual((consultar.call_count, aparelho.leitura.ligado), (2, True))
            contador[0] = 9
            agora[0] += 10
            aparelho.passo()
            self.assertEqual(consultar.call_count, 2)  # ligado: segue uma vez por minuto

    def test_luz_segue_o_formato_do_fabricante_e_recusa_valor_fora_da_faixa(self):
        pacote = teclado.pacote_luz(6, 4, 2, 5)
        self.assertEqual((len(pacote), pacote[:12].hex()), (65, '00aa55cc3307060402000500'))
        self.assertEqual(set(pacote[11:]), {0})
        for ruim in ((20, 4, 2, 0), (6, 5, 2, 0), (6, 4, 5, 0), (6, 4, 2, 8), (6, -1, 2, 0)):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                teclado.pacote_luz(*ruim)

    def test_repouso_usa_so_as_opcoes_que_o_teclado_conhece(self):
        self.assertEqual({m: teclado.pacote_repouso(m)[:7].hex()[-4:] for m in teclado.REPOUSO},
                         {2: '0c01', 5: '0c02', 8: '0c02', 10: '0c02', 15: '0c02'})
        self.assertEqual(len(teclado.pacote_repouso(2)), 65)
        for ruim in (0, 1, 30, None):
            with self.subTest(ruim=ruim), self.assertRaises(ValueError):
                teclado.pacote_repouso(ruim)
        aparelho = self.criar(teclado.Teclado)
        with patch.object(aparelho, 'enviar') as enviar:
            with self.assertRaisesRegex(OSError, 'primeiro um efeito'):
                aparelho.definir_repouso(5)
            enviar.assert_not_called()
            aparelho.definir_repouso(15)
        self.assertEqual(aparelho.repouso(), 15)

    def test_app_apaga_no_tempo_escolhido_e_acende_na_primeira_tecla(self):
        aparelho, luz = self.criar(teclado.Teclado), {'efeito': 6, 'brilho': 3, 'velocidade': 2, 'cor': 0}
        relogio, contador, enviados = [1000.0], [50], []

        def passar(segundos, por_segundo=0):
            for _ in range(segundos):
                relogio[0] += 1
                contador[0] += por_segundo + (relogio[0] % 5 == 0)  # o aviso do próprio teclado, a cada 5 s
                aparelho.descansar(relogio[0])
        with patch.object(teclado.time, 'monotonic', lambda: relogio[0]), \
                patch.object(teclado, 'localizar', lambda vid, pid, interface: '/dev/r' if pid == teclado.RECEPTOR else None), \
                patch.object(teclado, 'trafego', lambda caminho: contador[0]), patch.object(aparelho, 'enviar', enviados.append):
            aparelho.leitura = estado.Leitura(nivel=80, ligado=True, receptor=True)
            aparelho.definir_luz(luz)
            aparelho.definir_repouso(5)
            enviados.clear()
            passar(290)
            passar(2, 2)  # uma tecla antes do fim recomeça a contagem
            passar(290)
            self.assertEqual(enviados, [])
            passar(20)
            apagada = teclado.pacote_luz(**{**luz, 'brilho': 0})
            self.assertEqual(enviados, [apagada])
            passar(600)
            self.assertEqual(enviados, [apagada])  # parado, continua apagado e não repete
            passar(1, 2)
            self.assertEqual(enviados, [apagada, teclado.pacote_luz(**luz)])
            self.assertEqual(aparelho.luz(), luz)
            passar(310)
            self.assertEqual(enviados[2:], [apagada])
            aparelho.fim.set()
            aparelho.desconectar()  # fechar o app devolve a luz
            self.assertEqual(enviados[3:], [teclado.pacote_luz(**luz)])
            enviados.clear()
            aparelho.definir_repouso(15)
            enviados.clear()
            passar(1200)
            self.assertEqual(enviados, [])  # 2 e 15 são do próprio teclado

    def test_luz_vai_uma_vez_so_pela_ligacao_que_respondeu(self):
        aparelho, enviados, luz = self.criar(teclado.Teclado), [], {'efeito': 6, 'brilho': 3, 'velocidade': 2, 'cor': 0}

        class Porta:
            def __init__(self, caminho):
                self.caminho = caminho

            def escrever(self, dados):
                enviados.append((self.caminho, dados))

            def fechar(self):
                pass
        with patch.object(teclado, 'localizar', lambda vid, pid, interface: '/dev/c' if pid == teclado.CABO else '/dev/r'), \
                patch.object(teclado, 'Hidraw', Porta), patch.object(aparelho, 'consultar') as consultar:
            consultar.side_effect = lambda caminho: None
            with self.assertRaisesRegex(OSError, 'nada foi alterado'):
                aparelho.definir_luz(luz)
            self.assertEqual((enviados, aparelho.luz()), ([], None))
            consultar.side_effect = lambda caminho: 80 if caminho == '/dev/c' else None
            aparelho.definir_luz(luz)
        self.assertEqual(enviados, [('/dev/c', teclado.pacote_luz(**luz))])
        self.assertEqual(aparelho.luz(), luz)


class FoneTests(Pasta):
    def test_voltage(self):
        self.assertEqual(fone.carga(bytes.fromhex('0ef201')), (53, False))
        self.assertEqual(fone.carga(bytes.fromhex('105a03')), (100, True))
        self.assertIsNone(fone.carga(bytes(3)))
        self.assertEqual((fone.porcentagem(3000), fone.porcentagem(5000)), (0, 100))

    def test_effects_round_trip(self):
        for luz in ({'efeito': 1, 'cor': '102030'}, {'efeito': 10, 'cor': '102030', 'periodo': 3000, 'brilho': 80},
                    {'efeito': 3, 'periodo': 5000, 'brilho': 100}, {'efeito': 0}):
            self.assertEqual(fone.efeito_lido(luz['efeito'], fone.efeito_bytes(luz)), luz)

    def test_switching_off_keeps_the_last_charge_after_a_restart(self):
        aparelho = self.criar(fone.Fone)
        aparelho.registrar((53, False))
        aparelho.registrar(None)
        self.assertEqual((aparelho.leitura.nivel, aparelho.leitura.ligado), (53, False))
        outro = fone.Fone(estado.Arquivo(self.pasta / 'estado.json'), lambda *_: None)
        self.assertEqual((outro.leitura.nivel, outro.leitura.ligado), (53, False))
        self.assertIn('última carga', outro.leitura.situacao())


    def test_voz_so_quando_o_fone_liga_de_verdade(self):
        aparelho, falas = self.criar(fone.Fone), []
        aparelho.falar = lambda nivel, ao_ligar: falas.append((nivel, ao_ligar))
        aparelho.registrar((80, False))  # o app abriu com o fone já ligado
        aparelho.registrar(None, certeza=False)  # uma resposta perdida no rádio
        aparelho.registrar((80, False))
        self.assertEqual(falas, [])
        aparelho.registrar(None)
        aparelho.registrar((80, False))
        aparelho.registrar((80, False))
        self.assertEqual(falas, [(80, True)])
        for _ in range(2):
            aparelho.registrar(None, certeza=False)
        aparelho.registrar((79, False))
        self.assertEqual(falas[1:], [(79, True)])


    def test_toque_no_botao_de_ligar_fala_a_carga(self):
        aparelho, falas = self.criar(fone.Fone), []
        aparelho.falar = lambda nivel, ao_ligar: falas.append((nivel, ao_ligar))
        aviso = lambda estado_: bytes.fromhex('11ff0500' + estado_).ljust(20, b'\0')  # lidos de um G733
        aparelho.indices = {fone.BATERIA: 8, fone.BOTOES: 5}
        aparelho.novidade(aviso('02'))
        self.assertEqual(falas, [])  # desligado: nada a dizer
        aparelho.registrar((72, False))
        for estado_ in ('02', '00', '01', '00'):  # 01 é outro botão
            aparelho.novidade(aviso(estado_))
        aparelho.novidade(bytes.fromhex('11ff080b0f6b01').ljust(20, b'\0'))  # resposta comum da bateria
        self.assertEqual(falas, [(72, False)])
        aparelho.indices = {}
        with patch.object(aparelho, 'perguntar', return_value=b'\0'):
            aparelho.conhecer_botoes()  # fone sem esse aviso
        aparelho.novidade(aviso('02'))
        self.assertEqual(len(falas), 1)


class ControleTests(Pasta):
    def test_driver_levels(self):
        fonte = self.pasta / 'gip0.0'
        fonte.mkdir()
        texto = ('POWER_SUPPLY_STATUS=Discharging\nPOWER_SUPPLY_CAPACITY_LEVEL=Full\nPOWER_SUPPLY_SCOPE=Device\n'
                 'POWER_SUPPLY_MODEL_NAME=Microsoft Xbox Controller\n')
        (fonte / 'uevent').write_text(texto)
        with patch.object(controle, 'FONTES', self.pasta):
            self.assertEqual(controle.bateria(), {'nivel': None, 'faixa': 'cheia', 'cabo': False})
            (fonte / 'uevent').write_text(texto + 'POWER_SUPPLY_CAPACITY=70\n')
            self.assertEqual(controle.bateria()['nivel'], 70)
            (fonte / 'uevent').write_text(texto.replace('SCOPE=Device', 'SCOPE=System'))
            self.assertIsNone(controle.bateria())


class TeclasTests(unittest.TestCase):
    def test_physical_keys(self):
        self.assertEqual([teclas.nome_da_tecla(teclas.EVDEV[codigo]) for codigo in (16, 30, 44, 2, 11, 59, 88)],
                         ['Q', 'A', 'Z', '1', '0', 'F1', 'F12'])
        self.assertTrue(set(teclas.EVDEV.values()) <= set(teclas.NOMES))
        self.assertEqual(teclas.nome_da_funcao((0x11, 3, 0x04)), 'Ctrl + Shift + A')



class CaboTests(unittest.TestCase):
    def test_cabo_e_receptor_dao_os_mesmos_ajustes(self):
        for relatorio, texto in REAIS.items():
            receptor = bytes.fromhex(texto)
            cabo = bytes([relatorio, receptor[1] - 2]) + receptor[2:]
            self.assertEqual(mouse.conferir(relatorio, cabo), mouse.conferir(relatorio, receptor))
            with self.assertRaises(RuntimeError):
                mouse.conferir(relatorio, bytes([relatorio, receptor[1] + 1]) + receptor[2:])


class GravacaoTests(Pasta):
    def setUp(self):
        super().setUp()
        self.mouse = self.criar(mouse.Mouse)
        self.mouse.no_cabo = True
        self.mouse.porta = type('Porta', (), dict(gravar_ajuste=lambda *_: None, ate=lambda *_: None))()  # rádio sem confirmação

    def test_releitura_vale_mais_que_a_confirmacao(self):
        novo = ajustes()
        novo.taxa = 2
        with patch.object(self.mouse, 'ler_bloco'), \
                patch.object(self.mouse, 'ler_ajustes', return_value=(mouse.Ajustes(novo.blocos), {})):
            self.mouse.gravar_ajustes(novo.alterados())
        with patch.object(self.mouse, 'ler_bloco'), patch.object(self.mouse, 'ler_ajustes', return_value=(ajustes(), {})), \
                self.assertRaisesRegex(RuntimeError, 'não guardou'):
            self.mouse.gravar_ajustes(novo.alterados())

    def test_mouse_dormindo_nao_recebe_nada(self):
        with patch.object(self.mouse, 'ler_bloco', side_effect=OSError('dormindo')), \
                patch.object(self.mouse, 'enviar') as enviar, self.assertRaises(OSError):
            self.mouse.gravar_ajustes([b'x'], [(6, mouse.Macro('m', [[4, True, 10], [4, False, 10]]))])
        enviar.assert_not_called()


class SemFioTests(Pasta):
    """Porta de rádio simulada: confirma, silencia ou adormece."""

    def setUp(self):
        super().setUp()
        self.mouse, self.enviados, self.confirma = self.criar(mouse.Mouse), [], True
        teste = self

        class Porta:
            def gravar_ajuste(self, dados):
                teste.enviados.append(bytes(dados))

            def ate(self, espera, aceita):
                ultimo = teste.enviados[-1] if teste.enviados else b'\0\0\0\0'
                if teste.confirma == 'botões' and ultimo[0] == mouse.MACRO:
                    return None
                if teste.confirma and (ultimo[0] != mouse.MACRO or ultimo[3] == 2):
                    return aceita(bytes([3, 0x10, 0x50, 0, ultimo[0]]))
                return None
        self.mouse.porta = Porta()
        self.mouse.ultimo = time.monotonic()
        self.mouse.guardar(ajustes(), {})

    def nova_taxa(self):
        novo = ajustes()
        novo.taxa = 2
        return novo.alterados()

    def test_abrir_a_pagina_nao_usa_o_radio(self):
        lidos, _ = self.mouse.ler_ajustes()
        self.assertEqual(lidos.originais, ajustes().originais)
        self.assertEqual(self.enviados, [])

    def test_mouse_dormindo_nao_recebe_nada(self):
        self.mouse.ultimo = time.monotonic() - 7
        for operacao in (lambda: self.mouse.ler_ajustes(True), lambda: self.mouse.gravar_ajustes(self.nova_taxa())):
            with self.assertRaisesRegex(OSError, 'dormindo'):
                self.mouse.esperar = lambda segundos: None
                operacao()
        self.assertEqual(self.enviados, [])

    def test_grava_com_confirmacao_e_atualiza_a_copia(self):
        macro = mouse.Macro('m', [[4, True, 10], [4, False, 10]])
        novos, macros = self.mouse.gravar_ajustes(self.nova_taxa(), [(6, macro)])
        # A ordem do programa oficial: os botões vão antes das macros, mesmo sem mudança neles.
        self.assertEqual([dados[0] for dados in self.enviados], [mouse.TAXA, mouse.BOTOES] + [mouse.MACRO] * 3)
        self.assertEqual(self.enviados[2][9:29], bytes(20))  # como ele, sem o nome da macro
        self.assertEqual(novos.taxa, 2)
        self.assertTrue(macros[6].igual(macro))
        self.assertEqual(self.mouse.ler_ajustes()[0].taxa, 2)

    def test_para_na_primeira_falha(self):
        self.confirma = False
        novo = ajustes()
        novo.taxa = 2
        novo.definir_botao(6, (1, 0, 0))
        with self.assertRaisesRegex(OSError, 'interrompida'):
            self.mouse.gravar_ajustes(novo.alterados())
        self.assertEqual(len({dados[0] for dados in self.enviados}), 1)
        self.assertLessEqual(len(self.enviados), 10)
        self.assertEqual(self.mouse.ler_ajustes()[0].taxa, 1)
        self.enviados.clear()
        self.confirma = 'botões'
        with self.assertRaisesRegex(RuntimeError, 'não guardou a macro'):
            self.mouse.gravar_ajustes([], [(6, mouse.Macro('m', [[4, True, 10], [4, False, 10]]))])
        self.assertEqual([dados[0] for dados in self.enviados], [mouse.BOTOES] + [mouse.MACRO] * 15)
        self.assertNotIn(6, self.mouse.ler_ajustes()[1])  # a cópia não diz que a macro chegou

    def test_cada_parte_da_macro_recebe_o_tempo_do_programa_oficial(self):
        esperas = []
        with patch.object(self.mouse, 'esperar', side_effect=esperas.append):
            self.mouse.enviar_macro(7, mouse.Macro('m', [[0xF1, True, 10], [0xF1, False, 10]], mouse.ATE_TECLA))
        self.assertEqual([round(espera, 1) for espera in esperas], [1.0, 1.0, 1.0, 0.5])

    def test_nivel_avulso_do_mouse_vira_medida(self):
        self.mouse.receber(bytes.fromhex('031040010a'))
        self.assertEqual((self.mouse.leitura.nivel, self.mouse.leitura.valor), (None, '—'))
        self.mouse.receber(bytes.fromhex('0310600700'))
        self.mouse.receber(bytes.fromhex('031040010a'))
        self.assertEqual((self.mouse.leitura.nivel, self.mouse.leitura.estimada), (70, True))


class PacoteTests(unittest.TestCase):
    def test_pacote_corresponde_aos_fontes(self):
        spec = importlib.util.spec_from_file_location('empacotar', ROOT / 'perifericos/empacotar.py')
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        self.assertEqual((ROOT / 'perifericos/callas-perifericos.tar.gz').read_bytes(), modulo.pacote())


class AntigosTests(unittest.TestCase):
    def test_desligar_e_voltar_deixa_tudo_como_estava(self):
        from callas_perifericos import sistema
        with tempfile.TemporaryDirectory() as pasta, patch.object(sistema, 'CONFIG', Path(pasta) / 'c'), \
                patch.object(sistema, 'COPIAS', Path(pasta) / 's'), patch.object(sistema, 'SISTEMA', Path(pasta) / 'etc'), \
                patch.object(sistema, 'comando'):
            inicio = Path(pasta) / 'c/autostart'
            inicio.mkdir(parents=True)
            (Path(pasta) / 'etc').mkdir()
            (inicio / 'callas-baterias.desktop').write_text('original')
            (Path(pasta) / 'etc/solaar.desktop').write_text('do sistema')
            sistema.desligar_antigos()
            sistema.desligar_antigos()  # repetir não perde a cópia
            self.assertIn('Hidden=true', (inicio / 'callas-baterias.desktop').read_text())
            self.assertIn('Hidden=true', (inicio / 'solaar.desktop').read_text())
            sistema.religar_antigos()
            self.assertEqual((inicio / 'callas-baterias.desktop').read_text(), 'original')
            self.assertFalse((inicio / 'solaar.desktop').exists())
            self.assertFalse(sistema.antigos_desligados())
            (inicio / 'freewolf-battery.desktop').write_text('[Desktop Entry]\nHidden=true\n')
            self.assertEqual(sistema.antigos_presentes(), ['callas-baterias.desktop', 'solaar.desktop'])  # oculto não conta


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtWidgets import QApplication
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        from callas_perifericos import app, estado, mouse
        self.app, self.estado, self.m = app, estado, mouse
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for nome in ('CONFIG', 'ESTADO'):
            troca = patch.object(estado, nome, Path(pasta.name) / nome)
            troca.start()
            self.addCleanup(troca.stop)
        self.central = app.Central(iniciar=False)

    def leitura(self, chave, **dados):
        base = dict(nivel=None, faixa='', ligado=True, cabo=False, receptor=True, quando=0, nota='')
        leitura = self.estado.Leitura(**{**base, **dados})
        self.central.aparelhos[chave].leitura = leitura
        self.central.recebeu(chave, leitura)

    def visiveis(self):
        return [acao.text() for acao in self.central.linhas.values() if acao.isVisible()]

    def test_lista_mostra_so_o_que_esta_em_uso(self):
        self.leitura('mouse', nivel=70, ligado=False)  # carga guardada de outro dia
        self.assertEqual(self.visiveis(), [])
        for chave, dados, linha in (('fone', {'nivel': 15}, 'Logitech G733: 15%'), ('mouse', {'nivel': 70}, 'Attack Shark X6: 70%'),
                                    ('teclado', {'nivel': 90}, 'FreeWolf F75: 90%'), ('controle', {'faixa': 'cheia'}, 'Controle Xbox: cheia')):
            with self.subTest(chave=chave):
                espera = self.central.esperas[chave]
                self.assertEqual(espera.interval(), 60000)
                self.leitura(chave, **dados)
                self.assertEqual(self.visiveis(), [linha])
                self.leitura(chave, **dados, ligado=False)
                self.assertEqual(self.visiveis(), [linha])  # ainda dentro do minuto
                self.assertTrue(espera.isActive())
                self.leitura(chave, **dados)  # voltou antes: a contagem é cancelada
                self.assertFalse(espera.isActive())
                self.leitura(chave, **dados, ligado=False)
                espera.timeout.emit()
                self.assertEqual((self.visiveis(), self.central.bandeja.toolTip()), ([], 'Callas Periféricos'))
                self.assertTrue(self.central.visivel(chave))  # na janela, a última carga continua
                self.leitura(chave, **dados)
                self.assertEqual(self.visiveis(), [linha])  # volta na hora
                self.central.ocultar(chave)

    def test_minuto_conta_de_verdade_e_nao_recomeca(self):
        espera = self.central.esperas['fone']
        espera.setInterval(80)
        self.leitura('fone', nivel=50)
        self.leitura('fone', nivel=50, ligado=False)
        fim = time.monotonic() + 2
        while self.visiveis() and time.monotonic() < fim:
            self.leitura('fone', nivel=50, ligado=False, nota=str(time.monotonic()))
            self.qt.processEvents()
        self.assertEqual(self.visiveis(), [])

    def test_item_do_kde_fica_no_grupo_da_internet(self):
        from callas_perifericos import barramento, item
        with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'GNOME'}):
            self.assertNotIsInstance(item.criar(self.central.bandeja.icon()), item.BandejaKDE)
        with patch.dict(os.environ, {'XDG_CURRENT_DESKTOP': 'KDE'}):
            bandeja = item.criar(self.central.bandeja.icon())
        self.assertIsInstance(bandeja, item.BandejaKDE)
        bandeja.setContextMenu(self.central.menu)
        self.leitura('fone', nivel=50)
        bandeja.setToolTip(self.central.bandeja.toolTip())

        def pedir(interface, membro, *corpo):
            assinatura, resposta = bandeja.atender({'interface': interface, 'membro': membro, 'corpo': corpo})
            dados = bytearray(barramento.montar(barramento.RESPOSTA, 1, assinatura, resposta, resposta_a=1))
            return barramento.separar(dados)['corpo']  # ida e volta pelo formato do D-Bus
        dados = pedir(item.PROPRIEDADES, 'GetAll', item.ITEM)[0]
        self.assertEqual((dados['Category'], dados['Title'], dados['ToolTip'][2]), ('Hardware', 'Periféricos Callas', 'Logitech G733: 50%'))
        self.assertTrue(all(len(pixels) == largura * altura * 4 for largura, altura, pixels in dados['IconPixmap']))
        linhas = pedir(item.MENU, 'GetLayout', 0, -1, [])[1][2]
        self.assertEqual([propriedades.get('label', '--') for _, propriedades, _ in linhas if propriedades['visible']],
                         ['Logitech G733: 50%', '--', 'Abrir configurações', 'Sobre', 'Sair'])
        sobre = next(numero for numero, propriedades, _ in linhas if propriedades.get('label') == 'Sobre')
        with patch.object(self.central, 'abrir') as abrir:
            pedir(item.MENU, 'Event', sobre, 'clicked', 0, 0)
            self.qt.processEvents()
            abrir.assert_called_once_with('sobre')
        with self.assertRaises(LookupError):
            pedir(item.ITEM, 'Inexistente')

    def test_sem_dbus_o_icone_do_qt_assume(self):
        from callas_perifericos import item
        bandeja = item.BandejaKDE(self.central.bandeja.icon())
        bandeja.setContextMenu(self.central.menu)
        with patch.object(item, 'Barramento', side_effect=OSError), patch.object(item.QSystemTrayIcon, 'show') as mostrar:
            bandeja.show()
            mostrar.assert_called_once()

    def test_icone_da_bandeja_e_branco_e_so_marca_quem_esta_na_lista(self):
        def cores():
            imagem = self.central.bandeja.icon().pixmap(22, 22).toImage()
            return {imagem.pixelColor(x, y).name() for x in range(22) for y in range(22) if imagem.pixelColor(x, y).alpha() == 255}
        self.assertEqual(cores(), {'#ffffff'})
        self.leitura('fone', nivel=15)
        self.assertIn('#ff5c5c', cores())
        self.leitura('fone', nivel=15, ligado=False)
        self.central.ocultar('fone')
        self.assertEqual(cores(), {'#ffffff'})

    def test_clicar_no_aparelho_abre_a_secao_dele(self):
        self.leitura('teclado', nivel=90)
        self.assertIsNone(self.central.janela)  # nada abre sozinho
        self.central.linhas['teclado'].trigger()
        self.assertIs(self.central.janela.pilha.currentWidget(), self.central.janela.paginas['teclado'])
        self.central.janela.close()
        self.assertFalse(self.central.janela.isVisible())

    def test_brilho_do_teclado_so_envia_depois_de_escolher_o_efeito(self):
        aparelho = self.central.aparelhos['teclado']
        with patch.object(aparelho, 'definir_luz') as definir, \
                patch.object(self.central, 'pedir', lambda dono, tarefa, resposta: resposta(tarefa(), '')):
            self.central.abrir('teclado')
            pagina = self.central.janela.paginas['teclado']
            self.leitura('teclado', nivel=90, ligado=False)
            self.assertFalse(pagina.luzes.isEnabled())
            self.leitura('teclado', nivel=90)
            self.assertEqual((pagina.cartoes[6].isEnabled(), pagina.brilho.isEnabled()), (True, False))
            pagina.enviar()
            self.assertFalse(pagina.relogio.isActive())
            definir.assert_not_called()  # abrir a página e ligar o teclado não mudam a luz
            pagina.cartoes[teclado.FIXO].click()
            self.assertEqual((pagina.brilho.isEnabled(), pagina.velocidade.isHidden(), pagina.cor.isHidden()), (True, True, False))
            pagina.cor.botoes[2].click()
            for valor in (3, 2, 1):
                pagina.brilho.barra.setValue(valor)
            self.assertTrue(pagina.relogio.isActive())
            pagina.relogio.timeout.emit()
            definir.assert_called_once_with({'efeito': 6, 'brilho': 1, 'velocidade': 2, 'cor': 2})
            with patch.object(aparelho, 'definir_repouso') as repouso:
                self.leitura('teclado', nivel=89)
                repouso.assert_not_called()
                pagina.repouso.botoes[5].click()
                repouso.assert_called_once_with(5)
                self.assertIsNone(pagina.repouso.ler())  # o aparelho não guardou, então não fica marcado
        self.central.janela.close()

    def test_barra_do_teclado_com_o_mouse(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        self.central.abrir('teclado')
        pagina = self.central.janela.paginas['teclado']
        self.leitura('teclado', nivel=90)
        with patch.object(pagina, 'pedir'):
            pagina.cartoes[0].click()
            self.qt.processEvents()
            barra = pagina.brilho.barra
            for fracao, valor in ((0.02, 0), (0.25, 1), (0.5, 2), (0.75, 3), (0.98, 4)):
                QTest.mouseClick(barra, Qt.LeftButton, Qt.NoModifier, QPoint(round(barra.width() * fracao), barra.height() // 2))
                self.assertEqual(barra.value(), valor)
            meio = barra.height() // 2
            QTest.mousePress(barra, Qt.LeftButton, Qt.NoModifier, QPoint(barra.width() - 12, meio))
            QTest.mouseMove(barra, QPoint(barra.width() // 2, meio))
            self.assertEqual(barra.value(), 2)  # arrasta a partir do ponto clicado
            QTest.mouseRelease(barra, Qt.LeftButton, Qt.NoModifier, QPoint(barra.width() // 2, meio))
        pagina.relogio.stop()
        self.central.janela.close()

    def test_pagina_do_teclado_se_ajusta_ao_tamanho_da_janela(self):
        from PySide6.QtWidgets import QScrollArea
        from callas_perifericos import pagina_teclado
        self.assertEqual(sorted(codigo for codigo, *_ in pagina_teclado.EFEITOS), list(range(teclado.EFEITOS)))
        self.central.abrir('teclado')
        janela, pagina = self.central.janela, self.central.janela.paginas['teclado']
        grade, corpo = pagina.cartoes[6].parentWidget(), pagina.coluna.parentWidget()
        for largura, colunas in ((800, 4), (1100, 5), (2560, 5), (800, 4)):
            with self.subTest(largura=largura):
                janela.resize(largura, 700)
                for _ in range(4):
                    self.qt.processEvents()
                self.assertEqual(grade.colunas, colunas)
                self.assertLessEqual(corpo.width(), janela.width())
                self.assertEqual(pagina.findChild(QScrollArea).horizontalScrollBar().maximum(), 0)
        janela.close()

    def test_alerta_aos_10_por_cento_uma_vez_por_descarga(self):
        with patch.object(self.app.alerta, 'avisar') as avisar:
            self.leitura('fone', nivel=11)
            self.leitura('mouse', nivel=9, cabo=True)        # carregando
            self.leitura('teclado', nivel=5, ligado=False)   # só a última carga guardada
            avisar.assert_not_called()
            for nivel in (10, 9, 11, 10):  # oscilar em volta de 10% não repete o alerta
                self.leitura('fone', nivel=nivel)
            avisar.assert_called_once()
            self.assertEqual(avisar.call_args.args[1:], ('Logitech G733', '10%', True))
            self.leitura('mouse', nivel=9, estimada=True)    # saiu do cabo ainda baixo
            self.assertEqual(avisar.call_args.args[1:], ('Attack Shark X6', '~9%', True))
            self.leitura('fone', nivel=60)
            self.leitura('fone', nivel=10)
            self.assertEqual(avisar.call_count, 3)

    def test_alerta_do_controle_usa_o_nivel_e_respeita_as_opcoes(self):
        with patch.object(self.app.alerta, 'avisar') as avisar:
            self.leitura('controle', faixa='normal')
            avisar.assert_not_called()
            self.central.config.por('som', False)
            self.leitura('controle', faixa='baixa')
            self.assertEqual(avisar.call_args.args[1:], ('Controle Xbox', 'baixa', False))
            self.central.config.por('avisar', False)
            self.leitura('fone', nivel=5)
            avisar.assert_called_once()

    def test_alerta_sem_notify_send_usa_o_icone_da_bandeja(self):
        from callas_perifericos import alerta
        with patch.object(alerta.shutil, 'which', return_value=None), \
                patch.object(self.central.bandeja, 'showMessage') as mostrar:
            alerta.avisar(self.central, 'Logitech G733', '10%', True)
            mostrar.assert_called_once()

    def test_clicar_na_notificacao_abre_o_aplicativo(self):
        from callas_perifericos import alerta
        falso = self.estado.ESTADO / 'notify-send'
        falso.parent.mkdir(parents=True, exist_ok=True)
        falso.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$0.txt"\necho default\n')
        falso.chmod(0o755)
        with patch.object(alerta.shutil, 'which', lambda nome: str(falso) if nome == 'notify-send' else None), \
                patch.object(self.central, 'abrir') as abrir:
            alerta.avisar(self.central, 'Logitech G733', '10%', False)
            limite = time.monotonic() + 5
            while not abrir.called and time.monotonic() < limite:
                self.qt.processEvents()
            abrir.assert_called_once()
        self.assertIn('Logitech G733: bateria em 10%', Path(str(falso) + '.txt').read_text())

    def test_voz_da_bateria_sai_no_fone_e_pode_ser_desligada(self):
        from callas_perifericos import voz
        self.assertEqual({pasta.name for pasta in voz.FRASES.iterdir()}, set(voz.MODELOS))
        for modelo in voz.MODELOS:
            self.assertEqual(sorted(int(frase.stem) for frase in (voz.FRASES / modelo).glob('*.ogg')), list(range(101)))
        lista = b'50\talsa_output.pci\tPipeWire\n51\talsa_output.usb-Logitech_G733_Gaming_Headset-00.analog-stereo\tPipeWire\n'
        saida = 'alsa_output.usb-Logitech_G733_Gaming_Headset-00.analog-stereo'
        self.assertEqual((voz.saida_do_fone(lista), voz.saida_do_fone(b'')), (saida, ''))
        pedidos = []

        def executar(central, programa, argumentos, terminou=None):
            pedidos.append((programa, *argumentos))
            if terminou:
                terminou(lista)
        with patch.object(voz, 'executar', executar), patch.object(voz, 'ESPERA', 0), \
                patch.object(voz.shutil, 'which', lambda nome: nome):
            def ligar():
                pedidos.clear()
                self.central.voz.ocupada.stop()
                self.central.aparelhos['fone'].registrar(None)
                self.central.aparelhos['fone'].registrar((80, False))
                limite = time.monotonic() + .3
                while time.monotonic() < limite:
                    self.qt.processEvents()
                return pedidos[1:]
            self.assertEqual(ligar(), [('pw-play', '--target=' + saida, '--volume=1.0000', str(voz.FRASES / 'masculina/80.ogg'))])
            self.central.abrir('fone')
            pagina = self.central.janela.paginas['fone']
            with patch.object(pagina, 'pedir'):
                pagina.voz.click()
                self.assertEqual(ligar(), [])
            pagina.ouvir.click()  # ouvir na hora vale mesmo com a voz automática desligada
            self.assertEqual(len(pedidos), 2)
            pedidos.clear()
            pagina.modelo.botoes[list(voz.MODELOS).index('feminina')].click()  # escolher já fala com a voz nova
            self.assertEqual(pedidos[1][-1], str(voz.FRASES / 'feminina/80.ogg'))
            pedidos.clear()
            pagina.volume.barra.setValue(10)  # soltar a barra fala no volume novo, que fica guardado
            limite = time.monotonic() + 3
            while len(pedidos) < 2 and time.monotonic() < limite:
                self.qt.processEvents()
            self.assertEqual((self.central.voz.volume, pedidos[1][2]), (50, '--volume=0.1250'))
            self.central.config.por('voz_modelo', 'apagada')
            self.assertEqual(self.central.voz.modelo, 'masculina')
        with patch.object(voz.shutil, 'which', lambda nome: nome if nome == 'paplay' else None):
            self.assertEqual(voz.comando('80.ogg', saida, 50), ('paplay', ['--device=' + saida, '--volume=32768', '80.ogg']))
        with patch.object(voz.shutil, 'which', return_value=None):
            self.central.voz.procurar(80)  # sem tocador, nada acontece
        self.central.janela.close()

    def test_mesa_mostra_so_os_aparelhos_conhecidos_e_cabe_na_janela(self):
        self.central.abrir()
        janela = self.central.janela
        inicio = janela.paginas['baterias']
        self.qt.processEvents()
        self.assertTrue(inicio.vazio.isVisible())
        for chave, dados in (('fone', {'nivel': 80}), ('teclado', {'nivel': 62}), ('mouse', {'nivel': 45}), ('controle', {'faixa': 'cheia'})):
            self.leitura(chave, **dados)
        self.assertFalse(inicio.vazio.isVisible())
        for tamanho in ((800, 500), (960, 1040), (1100, 780), (2560, 1400)):
            with self.subTest(tamanho=tamanho):
                janela.resize(*tamanho)
                for _ in range(4):
                    self.qt.processEvents()
                areas = [peca.geometry() for peca in inicio.aparelhos.values()]
                for i, area in enumerate(areas):
                    self.assertTrue(inicio.rect().contains(area))
                    self.assertFalse(any(area.intersects(outra) for outra in areas[i + 1:]))
        alturas = [inicio.aparelhos[chave].y() for chave in ('fone', 'teclado', 'mouse', 'controle')]
        self.assertEqual(len(set(alturas[:3])), 1)  # tela cheia: três em cima e o controle embaixo
        self.assertGreater(alturas[3], alturas[0])
        inicio.aparelhos['mouse'].click()
        self.assertIs(janela.pilha.currentWidget(), janela.paginas['mouse'])
        janela.paginas['mouse'].voltar.click()
        self.assertIs(janela.pilha.currentWidget(), inicio)
        janela.close()

    def test_partes_de_cada_aparelho_abrem_uma_por_vez(self):
        for chave in ('fone', 'teclado', 'mouse'):
            self.central.abrir(chave)
            pagina = self.central.janela.paginas[chave]
            for parte, *_ in pagina.partes:
                with self.subTest(chave=chave, parte=parte):
                    pagina.quadros[parte].click()
                    self.assertEqual([nome for nome, peca in pagina.colunas.items() if peca.parentWidget().isVisible()], [parte])
                    self.assertTrue(pagina.quadros[parte].isChecked())
        self.central.janela.close()

    def test_desenhos_acompanham_a_luz_e_apagam_com_o_aparelho(self):
        from PySide6.QtCore import QByteArray
        from PySide6.QtSvg import QSvgRenderer
        from callas_perifericos import desenhos
        for chave in desenhos.TAMANHOS:
            aparelho = self.central.aparelhos[chave]
            aceso, apagado = [], []
            for ligado, lista in ((True, aceso), (False, apagado)):
                self.leitura(chave, nivel=50, faixa='normal', ligado=ligado)
                lista.append(self.central.desenho(chave))
                self.assertTrue(QSvgRenderer(QByteArray(lista[0])).isValid(), aparelho.nome)
            self.assertNotEqual(aceso, apagado)
        self.leitura('mouse', nivel=50)
        antes = self.central.desenho('mouse')
        self.central.guardar_luz('mouse', 'ff0000')
        self.assertNotEqual(self.central.desenho('mouse'), antes)

    def test_sobre_leva_ao_repositorio(self):
        from callas_perifericos import paginas
        self.central.abrir('sobre')
        pagina = self.central.janela.pilha.currentWidget()
        self.assertEqual(pagina.chave, 'sobre')
        with patch.object(paginas.QDesktopServices, 'openUrl') as abrir:
            pagina.repositorio.click()
        self.assertEqual(abrir.call_args.args[0].toString(), 'https://github.com/Callas157/arch-install')

    def test_cartao_dos_antigos_so_aparece_se_houver_algum(self):
        from callas_perifericos import sistema
        for presentes, visivel in (([], False), (['solaar.desktop'], True)):
            with patch.object(sistema, 'antigos_presentes', return_value=presentes), \
                    patch.object(sistema, 'antigos_desligados', return_value=False):
                self.central.abrir('geral')
                self.assertEqual(self.central.janela.paginas['geral'].antigos.isVisible(), visivel)

    def test_mouse_envia_so_o_que_mudou(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        pagina.recebeu((ajustes(), {}), '')
        self.assertFalse(pagina.tem_mudanca())
        pagina.niveis[0][0].setValue(1000)
        novos, macros = pagina.recolher()
        self.assertEqual([bloco[0] for bloco in novos.alterados()], [self.m.DPI])
        self.assertEqual(macros, [])
        pagina.macros.escolher_botao(6)
        pagina.macros.nova()
        pagina.macros.atual.passos += [[4, True, 10], [4, False, 10]]
        novos, macros = pagina.recolher()
        self.assertEqual([posicao for posicao, _ in macros], [6])
        self.assertEqual(novos.botao(6), (0x12, 0, 7))

    def test_macro_e_escolhida_pelo_numero_do_botao(self):
        from callas_perifericos import teclas
        # Os números do programa original: 4 é o lateral da frente (posição 6 no mouse) e 5, o de trás (posição 7).
        self.assertEqual((teclas.NUMEROS[6], teclas.NUMEROS[7]), (4, 5))
        self.assertEqual(sorted(teclas.NUMEROS.values()), list(range(1, 8)))
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        pagina.recebeu((ajustes(), {}), '')
        editor = pagina.macros
        self.assertEqual({p: n.text() for p, n in editor.mapa.numeros.items()}, {p: str(n) for p, n in teclas.NUMEROS.items()})
        antes = pagina.escolhas[7].valor
        editor.mapa.numeros[7].click()
        self.assertIsNone(editor.atual)
        editor.criar.click()
        editor.atual.passos += [[4, True, 10], [4, False, 10]]
        novos, macros = pagina.recolher()
        self.assertEqual([posicao for posicao, _ in macros], [7])
        self.assertEqual(novos.botao(7), (0x12, 0, 8))
        self.assertTrue(editor.mapa.numeros[7].property('macro'))
        editor.mapa.numeros[0].click()  # a mesma macro em outro botão
        editor.qual.setCurrentIndex(editor.qual.findData(0))
        editor.qual.activated.emit(editor.qual.currentIndex())
        self.assertEqual(sorted(posicao for posicao, _ in pagina.recolher()[1]), [0, 7])
        self.assertIn('5', editor.situacao.text())
        editor.mapa.numeros[2].click()
        editor.criar.click()
        self.assertEqual(pagina.escolhas[2].valor, ('macro', 1))
        editor.mapa.numeros[0].click()
        editor.apagar.click()  # os dois botões voltam ao que faziam, e a outra macro continua no lugar dela
        self.assertEqual((pagina.escolhas[0].valor, pagina.escolhas[7].valor), (('codigo', (2, 0, 0)), antes))
        self.assertEqual((pagina.escolhas[2].valor, len(editor.macros)), (('macro', 0), 1))
        self.central.janela.close()

    def test_clique_automatico_liga_e_desliga_no_mesmo_botao(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        pagina.recebeu((ajustes(), {}), '')
        editor = pagina.macros
        editor.mapa.numeros[7].click()
        editor.criar_automatico.click()
        self.assertIn('botão 5', editor.explica.text())
        self.assertFalse(editor.vezes.isVisible())
        [(posicao, macro)] = pagina.recolher()[1]
        pacote = macro.pacotes(posicao + 1)[0]
        self.assertEqual((pacote[2], pacote[4]), (8, self.m.ATE_TECLA))  # posição do botão 5 e repetição sem parar
        # Igual, byte por byte, à que o programa original gravou no mouse do Callas, e é isso que a lista mostra.
        original = self.m.Macro.lida(MACRO, 7)
        self.assertTrue(macro.igual(original))
        self.assertEqual((editor.tabela.rowCount(), pacote[4:64]), (46, MACRO[3:63]))
        novos = pagina.recolher()[0]
        pagina.recebeu((self.m.Ajustes(novos.blocos), {7: self.m.Macro.de_dados(macro.dados())}), '')
        self.assertEqual((len(editor.macros), pagina.tem_mudanca()), (1, False))
        self.assertIn('Gravada', editor.situacao.text())
        # Sem mudança, ainda dá para gravar de novo na parte das macros.
        pagina.abrir_parte('macros')
        self.assertTrue(pagina.aplicar.isEnabled())
        with patch.object(pagina, 'pedir') as pedir, patch.object(pagina.aparelho, 'gravar_ajustes') as gravar:
            pagina.gravar()
            pedir.call_args.args[0]()
        self.assertEqual([p for p, _ in gravar.call_args.args[1]], [7])
        pagina.lendo = False
        pagina.liberar(True)
        pagina.abrir_parte('dpi')
        self.assertFalse(pagina.aplicar.isEnabled())
        editor.modo.setCurrentIndex(editor.modo.findData(self.m.VEZES))
        editor.modo.activated.emit(editor.modo.currentIndex())
        self.assertTrue(editor.vezes.isVisibleTo(editor))
        self.assertEqual(editor.atual.modo, self.m.VEZES)
        editor.mapa.numeros[6].click()
        editor.criar_automatico.click()
        self.assertEqual([m.nome for m in editor.macros], ['Clique automático', 'Clique automático 2'])
        self.central.janela.close()

    def test_macro_apagada_e_criada_igual_volta_para_o_botao(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        copia = {'ajustes': ajustes(), 'macros': {}}

        def aplicar():  # o que `gravar_ajustes` faz sem fio: a cópia guarda as macros antigas
            novos, enviar = pagina.recolher()
            copia['macros'].update({posicao: macro for posicao, macro in enviar})
            copia['ajustes'] = self.m.Ajustes(novos.blocos)
            pagina.recebeu((copia['ajustes'], dict(copia['macros'])), '')
        pagina.recebeu((copia['ajustes'], {}), '')
        editor = pagina.macros
        editor.mapa.numeros[7].click()
        for _ in range(3):
            editor.criar_automatico.click()
            self.assertTrue(pagina.tem_mudanca())
            aplicar()
            self.assertEqual((copia['ajustes'].botao(7), editor.escolha.valor), ((0x12, 0, 8), ('macro', 0)))
            editor.apagar.click()
            aplicar()
            self.assertEqual((copia['ajustes'].botao(7), editor.atual), ((5, 0, 0), None))
        self.central.janela.close()

    def test_gravador_mede_as_esperas_e_solta_as_teclas(self):
        self.central.abrir('mouse')
        editor = self.central.janela.paginas['mouse'].macros
        editor.nova()
        editor.alternar()
        editor.registrar(4, True, 10.0)
        editor.registrar(4, False, 10.05)
        editor.registrar(5, True, 10.25)
        editor.registrar(6, False, 10.3)  # já estava apertada antes de gravar
        editor.parar()
        self.assertEqual(editor.atual.passos, [[4, True, 50], [4, False, 200], [5, True, 10], [5, False, 10]])
        editor.atual.verificar()

    def test_aviso_quando_o_sistema_ainda_junta_os_cliques_rapidos(self):
        from callas_perifericos import sessao
        pasta = Path(self.central.config.arquivo).parent if hasattr(self.central.config, 'arquivo') else Path(tempfile.mkdtemp())
        proc, quirks = pasta / 'proc', pasta / 'local-overrides.quirks'
        (proc / '7').mkdir(parents=True)
        (proc / 'stat').write_text('cpu 1\nbtime 1000\n')
        (proc / '7/comm').write_text('kwin_wayland\n')
        (proc / '7/stat').write_text('7 (kwin_wayland) S ' + '0 ' * 18 + str(50 * os.sysconf('SC_CLK_TCK')) + ' 0\n')
        with patch.object(sessao, 'PROC', proc), patch.object(sessao, 'QUIRKS', quirks):
            pagina, editor = self.abrir_macro()
            editor.automatico()
            self.assertIn('Atualize pela Central', editor.situacao.text())
            quirks.write_text('[Callas Attack Shark X6 receptor]\n')
            os.utime(quirks, (1060, 1060))  # gravado depois de a sessão começar
            editor.situar()
            self.assertIn('entre de novo', editor.situacao.text())
            os.utime(quirks, (1040, 1040))
            editor.situar()
            self.assertNotIn('Falta um passo', editor.situacao.text())
            quirks.unlink()
            editor.espera.setValue(30)
            editor.igualar()  # com 30 ms o sistema não junta os cliques
            self.assertNotIn('Falta um passo', editor.situacao.text())
        self.central.janela.close()

    def abrir_macro(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        pagina.recebeu((ajustes(), {}), '')
        editor = pagina.macros
        editor.mapa.numeros[7].click()
        editor.criar.click()
        return pagina, editor

    def test_passos_sao_montados_livremente(self):
        pagina, editor = self.abrir_macro()
        self.assertEqual(editor.atual.modo, self.m.ATE_TECLA)
        editor.quantas.setValue(3)
        editor.par.click()  # apertar e soltar, três vezes
        self.assertEqual(editor.atual.passos, [[0xF1, True, 10], [0xF1, False, 10]] * 3)
        editor.quantas.setValue(1)
        editor.espera.setValue(50)
        editor.tecla.setCurrentIndex(editor.tecla.findData(4))
        editor.tabela.clearSelection()
        editor.tabela.selectRow(1)  # entra depois do passo marcado
        editor.aperta.click()
        editor.solta.click()
        self.assertEqual(editor.atual.passos[1:5], [[0xF1, False, 10], [4, True, 50], [4, False, 50], [0xF1, True, 10]])
        editor.tabela.clearSelection()
        editor.passos([2, 3])
        editor.duplicar()
        self.assertEqual(editor.atual.passos[4:6], [[4, True, 50], [4, False, 50]])
        editor.mover(-1)
        self.assertEqual((editor.marcadas(), editor.atual.passos[3]), ([3, 4], [4, True, 50]))
        editor.tirar()
        self.assertEqual(len(editor.atual.passos), 8)
        editor.tabela.item(0, 3).setText('37')
        self.assertEqual(editor.atual.passos[0][2], 40)
        editor.inverter(0, 2)
        self.assertFalse(editor.atual.passos[0][1])
        editor.espera.setValue(20)
        editor.igualar()
        self.assertEqual({passo[2] for passo in editor.atual.passos}, {20})
        editor.limpar()
        editor.quantas.setValue(25)
        editor.par.click()
        self.assertEqual((len(editor.atual.passos), editor.par.isEnabled()), (50, False))
        editor.passos([0, 1])
        editor.duplicar()
        self.assertIn('Não cabe', editor.contagem.text())
        editor.tirar()
        editor.adicionar(True, False)
        self.assertIn('Couberam só 1 de 25', editor.contagem.text())
        self.assertIn('Ainda não está no mouse', editor.situacao.text())
        self.central.janela.close()

    def test_macro_curta_das_versoes_antigas_mostra_o_que_esta_no_mouse(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        par = [[0xF1, True, 10], [0xF1, False, 10]]
        self.central.config.por('macros', [self.m.Macro('Clique automático', par * 2, self.m.ATE_TECLA).dados()])
        a = ajustes()
        a.definir_botao(6, (6, 0, 0))
        a.definir_botao(7, (0x12, 0, 8))
        pagina.recebeu((self.m.Ajustes(a.blocos), {7: self.m.Macro('Clique automático', par * 22, self.m.ATE_TECLA)}), '')
        self.assertEqual([(m.nome, len(m.passos)) for m in pagina.macros.macros], [('Clique automático', 44)])
        self.assertEqual((pagina.escolhas[7].valor, pagina.tem_mudanca()), (('macro', 0), False))
        self.central.janela.close()

    def test_registro_fica_disponivel_com_o_mouse_dormindo(self):
        self.central.abrir('mouse')
        pagina = self.central.janela.paginas['mouse']
        pagina.liberar(False)
        self.assertTrue(pagina.perguntar.isEnabledTo(pagina))
        self.assertFalse(pagina.taxa.isEnabledTo(pagina))
        self.assertFalse(pagina.macros.isEnabledTo(pagina))
        self.central.janela.close()

    def test_area_de_teste_conta_os_cliques_e_acusa_botao_sem_macro(self):
        from PySide6.QtCore import Qt
        pagina, editor = self.abrir_macro()
        teste = editor.teste
        for numero in range(51):
            teste.recebeu(Qt.LeftButton, 10 + numero * .02)
        self.assertEqual((teste.titulo.text(), teste.conta.text()), ('51 cliques', '50 por segundo. Clicando…'))
        teste.conferir()
        self.assertIn('Parou', teste.conta.text())
        teste.recebeu(Qt.LeftButton, 20)
        self.assertEqual(teste.titulo.text(), '1 clique')
        teste.recebeu(Qt.BackButton, 20.1)
        self.assertIn('sem macro', teste.conta.text())
        self.central.janela.close()


if __name__ == '__main__':
    unittest.main()
