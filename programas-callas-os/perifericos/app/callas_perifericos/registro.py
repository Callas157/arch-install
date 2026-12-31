"""Registro em texto do que o mouse informa, com tamanho limitado: o arquivo atual e o anterior."""
import os
import time

COLUNAS = 'data;evento;conexao;bruto;app_mostra;uso_h;avisos\n'
TAMANHO = 1_000_000  # uns dois meses de uso em cada arquivo


class Registro:
    def __init__(self, caminho, tamanho=TAMANHO):
        self.caminho, self.tamanho = caminho, tamanho
        self.anterior = caminho.with_name(caminho.stem + '-anterior' + caminho.suffix)

    def anotar(self, *campos):
        linha = ';'.join([time.strftime('%Y-%m-%d %H:%M:%S'), *map(str, campos)]) + '\n'
        try:
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            if self.caminho.is_file() and self.caminho.stat().st_size >= self.tamanho:
                os.replace(self.caminho, self.anterior)
            novo = not self.caminho.is_file()
            with self.caminho.open('a', encoding='utf-8') as saida:
                saida.write((COLUNAS if novo else '') + linha)
        except OSError:
            pass  # disco cheio ou perfil só de leitura: a leitura ao vivo continua
