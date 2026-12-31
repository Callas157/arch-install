"""As conversas guardadas no computador, para ele lembrar depois de reiniciar. Só texto, com teto de tamanho: o mais antigo sai."""

import contextlib
import logging
import re
import sqlite3
import time
from datetime import datetime

from . import CONFIG

log = logging.getLogger(__name__)

FILE = CONFIG / 'conversas.db'
LIMIT = 30 * 2**20  # bytes; só texto, dá mais de um ano de conversa todo dia
FILLERS = set('a o as os um uma de da do das dos e em na no que para pra com por foi era eu tu voce ele ela me te se meu minha seu sua '
              'aquele aquela aquilo isso esse essa falei falou falamos disse pedi conversa conversamos sobre lembra lembrar quando'.split())


@contextlib.contextmanager
def _db():
    CONFIG.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(FILE, timeout=5)
    try:
        con.execute('CREATE VIRTUAL TABLE IF NOT EXISTS falas USING fts5(texto, quem UNINDEXED, quando UNINDEXED, '
                    'tokenize="unicode61 remove_diacritics 2")')
        with con:
            yield con
    finally:
        con.close()


def keep(entries, hide=str):
    """entries: [{'role', 'content'}] novas. `hide` tira o que for segredo antes de gravar."""
    rows = [(hide(str(item['content']))[:1500], item['role'], time.time()) for item in entries
            if item.get('role') in ('user', 'assistant') and str(item.get('content') or '').strip(' .')]
    if not rows:
        return
    try:
        with _db() as con:
            con.executemany('INSERT INTO falas VALUES (?,?,?)', rows)
        if FILE.stat().st_size > LIMIT:
            _shrink()
    except (OSError, sqlite3.Error):
        log.warning('Guardar a conversa no arquivo', exc_info=True)


def _shrink():
    with _db() as con:
        con.execute('DELETE FROM falas WHERE rowid IN (SELECT rowid FROM falas ORDER BY rowid LIMIT (SELECT count(*) / 5 + 1 FROM falas))')
    con = sqlite3.connect(FILE)
    try:
        con.execute('VACUUM')
    finally:
        con.close()


def search(words, most=12):
    """As falas que combinam com o pedido, em ordem de tempo; sem palavra que ajude, as últimas."""
    terms = [word for word in re.findall(r'\w+', str(words).casefold()) if len(word) > 1 and word not in FILLERS]
    if not FILE.is_file():
        return []
    try:
        with _db() as con:
            if terms:
                found = con.execute('SELECT rowid, quem, quando, texto FROM falas WHERE falas MATCH ? ORDER BY rank LIMIT ?',
                                    (' OR '.join(f'"{term}"*' for term in terms), most // 2)).fetchall()
                around = {row[0] + step for row in found for step in (0, 1)}  # a resposta vem logo depois da pergunta
                marks = ','.join('?' * len(around))
                found = con.execute(f'SELECT rowid, quem, quando, texto FROM falas WHERE rowid IN ({marks}) ORDER BY rowid', sorted(around)).fetchall()
            else:
                found = con.execute('SELECT rowid, quem, quando, texto FROM falas ORDER BY rowid DESC LIMIT ?', (most,)).fetchall()[::-1]
    except (OSError, sqlite3.Error):
        log.warning('Procurar nas conversas', exc_info=True)
        return []
    return [f'{datetime.fromtimestamp(float(when)):%d/%m %H:%M} {"Pessoa" if who == "user" else "Você"}: {text[:500]}' for _, who, when, text in found]
