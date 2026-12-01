"""0.6.222 – restliche Serien-Doppelkacheln nach probe_06221_rest (275 nach 0.6.221): winzige Datenbank-Kachel in die große
Ausgaben-Kachel (heute plus, Brandenburg aktuell …), Themen ohne Schreibweise/Gebärdensprache (NANO/nano), kleine Datenbank-Reihe
nimmt gleich viele Ausgaben auf (Heli Retter); sibling_tiles nur bei geänderten Eingaben (BEFUND-06221)."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402


class Tiles(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)

    def tearDown(self):
        self.c.close()

    def put(self, prefix, meta, count, topic, state='format', channel='ARD', title=None):
        ids = []
        for i in range(count):
            wid = '%s%03d' % (prefix, i)
            m = dict(meta, kind='series', episode_title='Ausgabe %d' % i)
            self.c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                           (wid, title or m['title'], 'series', m.get('year'), json.dumps(m), state, catalog.showkey(m), topic))
            self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                           ('o' + wid, wid, json.dumps({'channel': channel}), '', 1, 1.0))
            ids.append(wid)
        return ids

    def shows(self, ids):
        return {r[0] for r in self.c.execute('SELECT DISTINCT show_key FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    @staticmethod
    def sendung(title):
        return {'title': title, 'provider': 'Sendung'}

    @staticmethod
    def imdb(title, ref='tt2048305', year=2011):
        return {'title': title, 'provider': 'IMDb Offline', 'reference_id': ref, 'year': year}


class TinyDatabaseTile(Tiles):
    def test_tiny_joins_big_editions(self):
        big = self.put('s', self.sendung('heute plus'), 40, 'heute plus', channel='ZDF')
        tiny = self.put('t', self.imdb('heute plus'), 1, 'heute plus', 'identified', channel='ZDF')
        self.assertEqual(catalog.ui_double_tiles(self.c), {'heute plus': 2})
        self.assertEqual(catalog.edition_tile_moves(self.c), [])                 # Datenbank-Kachel zu klein als Gastgeber
        moves = catalog.small_db_tile_moves(self.c)
        self.assertEqual(moves, [(tiny[0], catalog.showkey(dict(self.sendung('heute plus'), kind='series')))])
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(self.shows(big + tiny), {catalog.showkey(dict(self.sendung('heute plus'), kind='series'))})
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        m = json.loads(self.c.execute("SELECT meta FROM works WHERE id=?", (tiny[0],)).fetchone()[0])
        self.assertEqual((m['provider'], m['reference_id'], m['tile_guest']), ('IMDb Offline', 'tt2048305', 1))   # Kennung bleibt
        # stabil: keine Regel zieht zurück oder weiter
        for fn in (catalog.small_db_tile_moves, catalog.edition_tile_moves, catalog.identity_tile_moves, catalog.sibling_tile_moves):
            self.assertEqual(fn(self.c), [], fn.__name__)
        self.assertEqual(catalog.orphan_guests(self.c), [])

    def test_left_apart(self):
        self.put('s', self.sendung('Nordmagazin'), 30, 'Nordmagazin')
        self.put('a', self.imdb('Nordmagazin', 'tt1'), 1, 'Nordmagazin - Land und Leute', 'identified')     # anderes Thema
        self.put('b', self.sendung('Blickpunkt'), 30, 'Blickpunkt')
        self.put('c', self.imdb('Blickpunkt', 'tt2'), 5, 'Blickpunkt', 'identified')                       # nicht winzig
        self.put('d', self.sendung('Rundschau'), 30, 'Rundschau', channel='SRF')
        self.put('e', self.imdb('Rundschau', 'tt3'), 2, 'Rundschau', 'identified', channel='BR')           # familienfremd
        self.put('f', self.sendung('Gesundheit'), 30, 'Gesundheit')
        self.put('g', self.imdb('Gesundheit', 'tt4'), 1, 'Gesundheit', 'manual')                           # manuell bestätigt
        self.put('h', self.sendung('Kesslers Expedition'), 1, 'Kesslers Expedition')
        self.put('i', self.imdb('Kesslers Expedition', 'tt5'), 1, 'Kesslers Expedition', 'identified')     # nicht größer
        self.assertEqual(catalog.small_db_tile_moves(self.c), [])

    def test_confirmed_episodes_join_too(self):
        """Blow up: 318 Ausgaben, 3 TVDB-Folgen automatisch bestätigt (matched) – Kennung bleibt, nur die Kachel."""
        self.put('s', self.sendung('Blow up'), 30, 'Kino - Rund um den Film')
        tiny = self.put('t', {'title': 'Blow up', 'provider': 'TVDB', 'reference_id': '391275', 'year': 2014}, 3, 'Kino - Rund um den Film', 'matched')
        self.assertEqual(sorted(w for w, _ in catalog.small_db_tile_moves(self.c)), tiny)


class EditionTopicSpelling(Tiles):
    def test_topic_case_and_sign_language(self):
        host = self.put('h', self.imdb('nano', 'tt0220251', 1994), 30, 'nano', 'identified')
        eds = self.put('a', self.sendung('NANO'), 7, 'NANO') + self.put('b', self.sendung('nano'), 3, 'nano')
        g_host = self.put('k', self.imdb('Gesichter & Geschichten', 'tt23626090', 2005), 20, 'Gesichter & Geschichten', 'identified', channel='SRF')
        g_eds = self.put('l', self.sendung('Gesichter & Geschichten'), 7, 'Gesichter & Geschichten', channel='SRF') + \
            self.put('m', self.sendung('Gesichter & Geschichten'), 2, 'Gesichter & Geschichten in Gebärdensprache', channel='SRF')
        import imdb_archive
        from unittest import mock

        class Archive:
            updated = 1

            def _lookup(self, sql, args, cache):
                return [{'startYear': 1994, 'endYear': None}]
        with mock.patch.object(imdb_archive, 'ACTIVE', Archive()):
            moves = catalog.edition_tile_moves(self.c)
        self.assertEqual(sorted(w for w, _ in moves), sorted(eds + g_eds))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(len(self.shows(host + eds)), 1)
        self.assertEqual(len(self.shows(g_host + g_eds)), 1)
        self.assertEqual(catalog.topic_key('Reporter in Gebärdensprache'), 'reporter')
        self.assertEqual(catalog.topic_key('Das schaffst du nie!'), catalog.topic_key('das schaffst du nie'))

    def test_small_series_takes_equal_editions(self):
        tvdb = {'title': 'Heli Retter', 'provider': 'TVDB', 'reference_id': '999', 'year': 2020}
        host = self.put('h', tvdb, 2, 'Heli Retter', 'identified')
        eds = self.put('s', self.sendung('Heli Retter'), 2, 'Heli Retter')
        moves = catalog.edition_tile_moves(self.c)
        self.assertEqual(sorted(w for w, _ in moves), eds)
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(len(self.shows(host + eds)), 1)
        self.assertEqual(catalog.small_db_tile_moves(self.c), [])

    def test_small_series_not_for_more_editions(self):
        tvdb = {'title': 'Tempel', 'provider': 'TVDB', 'reference_id': '998', 'year': 2020}
        self.put('h', tvdb, 2, 'Tempel', 'identified')
        eds = self.put('s', self.sendung('Tempel'), 3, 'Tempel')
        self.assertEqual(catalog.edition_tile_moves(self.c), [])
        # dafür die winzige Kachel in die (größere) Ausgaben-Kachel
        self.assertEqual({h for _, h in catalog.small_db_tile_moves(self.c)}, self.shows(eds))


class SiblingThrottle(unittest.TestCase):
    def test_signature_gate(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if sig==getattr(self,'_sibling_sig',None):return 0", src)
        self.assertIn('catalog.small_db_tile_moves(c)', src)


if __name__ == '__main__':
    unittest.main()
