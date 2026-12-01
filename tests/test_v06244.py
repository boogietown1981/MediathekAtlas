"""0.6.244 – BEFUND-06243: Kachel-Lauf 69–79 s, davon „stale“ 42–48 s auch ohne Zug (Gastgeber-Abfragen liefen über work_type
und durchsuchten alle Serienwerke) und die gemeinsame Kachel-Lesung 8,5 s. Dazu: „Die langen großen Ferien“ als neue
Doppelkachel – ein neues Werk mit Jahr bekommt eine eigene Kachel, die Regeln führen es wieder zusammen."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
import test_v06226 as v226  # noqa: E402


class StaleSpeed(base.Base):
    def trace(self, fn):
        seen = []
        self.c.set_trace_callback(seen.append)
        try:
            return fn(), seen
        finally:
            self.c.set_trace_callback(None)

    def test_host_queries_use_show_index(self):
        show = self.row(self.put('w', self.sendung('Helix'), 30, 'Helix', 'format', channel='WDR')[0])['show_key']
        g = self.put('g', {'title': 'Helix', 'provider': 'IMDb Offline', 'reference_id': 'tt2758950', 'year': 2014, '_show': show},
                     1, 'Helix', channel='WDR', guest=True)
        with mock.patch('imdb_archive.ACTIVE', v226.Archive(2015)):
            out, sql = self.trace(lambda: catalog.stale_guest_identity_moves(self.c, now=base.NOW))
        self.assertEqual([w for w, *_ in out], g)                           # Ergebnis wie 0.6.227
        hosts = [s for s in sql if 'show_key=' in s and 'GROUP BY title' in s]
        self.assertTrue(hosts)
        for s in hosts:
            plan = ' '.join(r[3] for r in self.c.execute('EXPLAIN QUERY PLAN ' + s))
            self.assertIn('work_listing', plan)
            self.assertNotIn('work_type', plan)

    def test_no_count_scan_without_candidate(self):
        """Gast in einer Kachel mit Datenbank-Kennung: kein Kandidat → keine teure Zählung über alle IMDb-Werke."""
        self.put('i', {'title': 'Zur Nacht', 'provider': 'IMDb Offline', 'reference_id': 'tt5319942', 'year': 1967}, 5, 'Zur Nacht')
        show = self.row(self.put('s', self.sendung('Zur Nacht'), 4, 'Zur Nacht', 'format')[0])['show_key']
        self.put('g', {'title': 'Zur Nacht', 'provider': 'IMDb Offline', 'reference_id': 'tt0000001', 'year': 1990, '_show': show},
                 1, 'Zur Nacht', guest=True)
        with mock.patch('imdb_archive.ACTIVE', v226.Archive(2015)):
            out, sql = self.trace(lambda: catalog.stale_guest_identity_moves(self.c, now=base.NOW))
        self.assertEqual(out, [])
        self.assertFalse([s for s in sql if 'GROUP BY 1' in s])


class TileIndex(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)
        rows = []
        for i in range(300):
            m = {'title': 'Sendung %d' % (i % 17), 'kind': 'series'}
            if i % 3 == 0:
                m.update(provider=('IMDb Offline', 'TVDB', 'Wikidata', 'ZDF Mediathek')[i % 4], reference_id='r%d' % (i % 5))
            meta = json.dumps(m) if i % 29 or i % 3 != 1 else 'kaputt'                # kaputt nur bei 'format'
            rows.append(('w%d' % i, m['title'], 'series', catalog.showkey(m) if i % 31 else '', meta,
                         ('identified', 'format', 'matched')[i % 3], 'Thema %d' % (i % 7)))
        self.c.executemany('INSERT INTO works(id,title,kind,show_key,meta,state,updated,topic) VALUES(?,?,?,?,?,?,0,?)', rows)

    def tearDown(self):
        self.c.close()

    def test_same_tiles_with_and_without_index(self):
        before = catalog._series_tiles(self.c)
        self.c.execute(catalog.TILE_INDEX_SQL)
        sql = []
        self.c.set_trace_callback(sql.append)
        after = catalog._series_tiles(self.c)
        self.c.set_trace_callback(None)
        self.assertEqual(before, after)
        read = [s for s in sql if 'GROUP BY show_key,topic,title,state' in s][0]
        self.assertIn('INDEXED BY work_tile', read)
        plan = ' '.join(r[3] for r in self.c.execute('EXPLAIN QUERY PLAN ' + read))
        self.assertIn('work_tile', plan)
        self.assertNotIn('TEMP B-TREE', plan)
        self.c.execute("INSERT INTO works(id,title,kind,show_key,meta,state,updated) VALUES('x','X','series','k','kaputt','format',0)")
        self.c.execute("UPDATE works SET meta='auch kaputt' WHERE id='x'")    # der Index darf kein Schreiben abbrechen

    def test_built_after_server_start(self):
        src = (ROOT / 'catalog.py').read_text(encoding='utf-8')
        body = src[src.index('def build_deferred_indexes('):]
        self.assertIn('c.execute(TILE_INDEX_SQL)', body[:body.index('index_ready(c)')])
        self.assertNotIn('work_tile', catalog.SCHEMA)                       # nie vor dem Webserver


class FerienDoubleTile(unittest.TestCase):
    """Mac 0.6.243: „Die langen großen Ferien“ 29 + 1 – das neue Werk trägt das Jahr 2015 (eigener show_key), die Kachel der Sendung
    keins. Gast-Geschwister (sibling_tile_moves, 20 min) und eine Kachel je Kennung (identity_tile_moves, 6 h) holen es zurück."""
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)
        self.n = 0
        for _ in range(9):
            self.host = self.work(state='format', ident=False)
        for _ in range(20):
            self.work(show=self.host, guest=True, year=2015)

    def work(self, show=None, state='identified', guest=False, ident=True, year=None):
        self.n += 1
        m = {'title': 'Die langen großen Ferien', 'kind': 'series', 'season': 1, 'episode': self.n}
        if ident:
            m.update(provider='IMDb Offline', reference_id='tt4641870')
        if year:
            m['year'] = year
        if guest:
            m['tile_guest'] = 1
        own = catalog.showkey(m)
        self.c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,topic) VALUES(?,?,?,?,?,?,?,0,?)',
                       ('w%d' % self.n, m['title'], 'series', year, show or own, json.dumps(m), state, m['title']))
        return show or own

    def tearDown(self):
        self.c.close()

    def test_new_work_rejoins(self):
        self.work(year=2015)
        self.assertEqual(catalog.sibling_tile_moves(self.c), [('w30', self.host)])
        self.assertEqual(catalog.identity_tile_moves(self.c), [('w30', self.host)])
        catalog.apply_topic_tiles(self.c, catalog.sibling_tile_moves(self.c))
        self.assertEqual({r[0] for r in self.c.execute('SELECT DISTINCT show_key FROM works')}, {self.host})


if __name__ == '__main__':
    unittest.main()
