#!/usr/bin/env python3
"""Mostra o número da próxima entrega. A regra está em versionamento.md, seção 2.

Uso, depois de atualizar a main: python3 programas-callas-os/instrucoes/proxima-versao.py
"""
import datetime
from pathlib import Path
import re

UPDATER = Path(__file__).resolve().parents[1] / 'atualizador'
BRASILIA = datetime.timezone(datetime.timedelta(hours=-3))


def next_version(current, last, today):
    """The calendar moves what people read; the kind and the size of the change never do."""
    major, minor, delivery = map(int, current.split('.'))
    if (today.year, today.month) <= (last.year, last.month):
        return f'{major}.{minor}.{delivery + 1}'
    return f'{major}.{minor + 1}.0' if minor < 9 else f'{major + 1}.0.0'


def main():
    current = (UPDATER / 'VERSION').read_text().strip()
    history = (UPDATER / 'CHANGELOG.md').read_text(encoding='utf-8')
    version, date = re.search(r'(?m)^## (\d+\.\d+\.\d+) — (\d{4}-\d\d-\d\d)', history).groups()
    if version != current:
        raise SystemExit(f'VERSION ({current}) e CHANGELOG ({version}) não combinam.')
    today = datetime.datetime.now(BRASILIA).date()
    print(f'## {next_version(current, datetime.date.fromisoformat(date), today)} — {today}')


if __name__ == '__main__':
    main()
