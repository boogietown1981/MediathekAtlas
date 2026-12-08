"""0.6.318 – Björn 8.12.2026 21:46: „kommen wir wirklich auch mal an eine 99,9 % Erkennungsrate für bekannte Dateien“.
Erkennungsquote nur für zuordenbare Titel: lokal, Mediatheken gesamt und je Sender, Regeln offengelegt, Arbeitsliste."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import portal_enrichment as engine  # noqa: E402
from test_v06316 import Base, report  # noqa: E402


def cat():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    catalog.initialize(c)
    return c


def work(c, wid, kind, state, genres=(), channel='ARD', title=None, show='', active=1):
    c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state) VALUES(?,?,?,?,?,?,?)',
              (wid, title or wid, kind, 2020, show, '{}', state))
    c.execute('INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,?)',
              ('o' + wid, wid, json.dumps({'channel': channel}), '', 1, time.time(), active))
    for g in genres:
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, g))


class CatalogQuota(unittest.TestCase):
    def setUp(self):
        c = self.c = cat()
        work(c, 'f1', 'movie', 'matched', ['Krimi'])
        work(c, 'f2', 'movie', 'identified', ['Drama'], channel='ZDF')        # Film: Werk erkannt = erkannt
        work(c, 'f3', 'movie', 'review', [], title='Offener Film')            # Film ohne Genre zählt
        work(c, 'f4', 'movie', 'pending', ['Dokumentation'])                   # nur Sachgenre: nicht gezählt
        work(c, 'f5', 'movie', 'matched', ['Krimi'], active=0)                 # abgelaufen: nicht gezählt
        for i in range(3):
            work(c, 's%d' % i, 'series', 'pending', ['Krimi'], title='Offene Serie', show='offene serie')
        work(c, 's3', 'series', 'identified', ['Komödie', 'Talk'], title='Halbe Serie', show='halbe serie', channel='ZDF')
        work(c, 's4', 'series', 'matched', ['Seifenoper'], title='Ganze Serie', show='ganze serie', channel='ZDF')
        work(c, 'n1', 'series', 'format', ['Nachrichten'], title='Tagesschau', show='tagesschau')
        work(c, 'n2', 'series', 'pending', [], title='Ohne Genre', show='ohne genre')
        work(c, 'u1', 'unknown', 'pending', ['Krimi'])
        work(c, 'x1', 'other', 'format', [])
        self.q = catalog.assignable_quota(c)

    def test_totals_and_rules(self):
        q = self.q
        self.assertEqual(q['kinds']['movie'], {'assignable': 3, 'full': 2, 'partial': 0, 'review': 1, 'open': 0})
        self.assertEqual(q['kinds']['series'], {'assignable': 5, 'full': 1, 'partial': 1, 'review': 0, 'open': 3})
        self.assertEqual(q['total'], {'assignable': 8, 'full': 3, 'partial': 1, 'review': 1, 'open': 3})
        self.assertEqual(q['excluded'], {'nonfiction': 2, 'series_without_genre': 1})
        self.assertIn('Nachrichten', q['rules'])
        self.assertIn('Folge offen', q['rules'])

    def test_channels(self):
        rows = {r['channel']: r for r in self.q['channels']}
        self.assertEqual((rows['ARD']['assignable'], rows['ARD']['full'], rows['ARD']['open']), (5, 1, 3))
        self.assertEqual((rows['ZDF']['assignable'], rows['ZDF']['full'], rows['ZDF']['series']['partial']), (3, 2, 1))

    def test_worklist(self):
        w = self.q['worklist']
        self.assertEqual(w['series_open'], [{'title': 'Offene Serie', 'works': 3, 'review': 0}])
        self.assertEqual(w['episode_open'], [{'title': 'Halbe Serie', 'works': 1}])
        self.assertEqual(w['movies_open'], [{'title': 'Offener Film', 'year': 2020, 'state': 'review'}])

    def test_no_temp_tables_left_and_repeatable(self):
        again = catalog.assignable_quota(self.c)
        self.assertEqual(again['total'], self.q['total'])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM sqlite_temp_master WHERE name LIKE 'q_%'").fetchone()[0], 0)


class LokalQuota(Base):
    def test_quota(self):
        a = self.film('Heat (1995).mkv'); b = self.film('Alien (1979).mkv'); p = self.film('IMG_0001.mov'); o = self.film('Offen (2001).mkv')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        rep = report('Alien', 1979, 'tt0078748'); rep['status'] = 'review'; self.match(b, rep)
        self.match(p, {'status': lokal_enrichment.UNASSIGNED, 'reason': 'Kameraname'})
        q = lokal_enrichment.quota(str(self.root))
        self.assertEqual(q['movie'], {'listed': 4, 'not_assignable': 1, 'assignable': 3, 'recognised': 1, 'review': 1, 'open': 1})
        self.assertIn('Nicht zugeordnet', q['rules'])
        self.assertNotIn('Heat', json.dumps(q))                # nur Zahlen, keine Titel
        # ein Abgleich zu einem früheren Titel der Zeile zählt nicht
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_reference_checks SET identity='x' WHERE item_id=?", (lokal._hash('f', str(a)),))
        db.close()
        self.assertEqual(lokal_enrichment.quota(str(self.root))['movie']['recognised'], 0)


class Wiring(unittest.TestCase):
    def test_server_and_ui(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for needle in ("quota['catalog']=catalog.assignable_quota(c)", "quota['lokal']=lokal_enrichment.quota(ROOT)",
                       "'quota':_RECOGNITION['quota']", "'quota':quota_summary()}"):
            self.assertIn(needle, server)
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        for needle in ('function renderQuota(q)', 'renderQuota(d.quota||{})', 'Erkennungsquote (zuordenbare Titel): ',
                       'Nach welchen Regeln zählt „zuordenbar“?', 'Arbeitsliste: häufigste nicht zugeordnete, aber zuordenbare Titel'):
            self.assertIn(needle, app)


if __name__ == '__main__':
    unittest.main()
