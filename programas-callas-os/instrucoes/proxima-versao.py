#!/usr/bin/env python3
"""Mostra o número da próxima entrega. A regra está em versionamento.md, seção 2.

Uso, depois de atualizar a main: python3 programas-callas-os/instrucoes/proxima-versao.py
"""
import datetime
from pathlib import Path
import re

UPDATER = Path(__file__).resolve().parents[1] / 'atualizador'
DELIVERIES = 50
BRASILIA = datetime.timezone(datetime.timedelta(hours=-3))


def next_version(current):
    """Fifty deliveries make one step of what people read; their kind and size never count."""
    major, minor, delivery = map(int, current.split('.'))
    if delivery < DELIVERIES - 1:
        return f'{major}.{minor}.{delivery + 1}'
    return f'{major}.{minor + 1}.0' if minor < 9 else f'{major + 1}.0.0'


def main():
    current = (UPDATER / 'VERSION').read_text().strip()
    history = (UPDATER / 'CHANGELOG.md').read_text(encoding='utf-8')
    version = re.search(r'(?m)^## (\d+\.\d+\.\d+) — ', history)[1]
    if version != current:
        raise SystemExit(f'VERSION ({current}) e CHANGELOG ({version}) não combinam.')
    today = datetime.datetime.now(BRASILIA).date()
    print(f'## {next_version(current)} — {today}')
    print('\nFeita por: <sua IA e o modelo, como Claude Opus 5.6>')


if __name__ == '__main__':
    main()
