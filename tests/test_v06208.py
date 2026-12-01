"""0.6.208 – Probe 06207 nach 0.6.207 (539 Doppelkacheln wie die Oberfläche, ~375 davon eine Kachel nur aus Sendungsausgaben neben der
Kachel der Datenbank-Reihe: Landesschau Baden-Württemberg, NDR Info, Hamburg Journal, Kulturzeit, WDR aktuell, Sportschau …)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
from test_v06205 import SizeHost  # noqa: E402


class EditionTiles(SizeHost):
    def test_left_apart(self):   # geerbte Gegenprobe aus 0.6.205 hier nicht erneut
        pass

    def put(self, c, prefix, meta, count, topic, state='format', title=None, channel='ARD'):
        ids = []
        for i in range(count):
            wid = '%s%03d' % (prefix, i)
            m = dict(meta, episode_title='Ausgabe %d' % i)
            c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                      (wid, title or m['title'], 'series', m.get('year'), json.dumps(m), state, catalog.showkey(m), topic))
            c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)", ('o' + wid, wid, json.dumps({'channel': channel}), '', 1, 1.0))
            ids.append(wid)
        return ids

    def sendung(self, title):
        return {'kind': 'series', 'title': title, 'provider': 'Sendung'}

    def ard(self, title, ref='ard-1'):
        return {'kind': 'series', 'title': title, 'provider': 'ARD Mediathek', 'reference_id': ref}

    def run_all(self, c):
        return catalog.apply_topic_tiles(c, catalog.edition_tile_moves(c))

    def test_editions_join_database_tile(self):
        name = 'Landesschau Baden-Württemberg'
        imdb = self.ident('IMDb Offline', 'tt700', name, 2020)
        with self.db() as c:
            host = self.put(c, 'h', imdb, 30, name, 'identified') + self.put(c, 'g', imdb, 20, name)
            guests = self.put(c, 's', self.sendung(name), 6, name) + self.put(c, 'a', self.ard(name), 4, name, 'review')
            self.assertEqual(catalog.ui_double_tiles(c), {catalog.key(name): 2})
            self.assertEqual(self.run_all(c), 10)
            self.assertEqual(self.shows(c, host + guests), {catalog.showkey(imdb)})
            self.assertEqual(catalog.ui_double_tiles(c), {})
            self.assertEqual(json.loads(c.execute("SELECT meta FROM works WHERE id='a000'").fetchone()[0])['provider'], 'ARD Mediathek')
            self.assertEqual(catalog.edition_tile_moves(c), [])                       # zweiter Lauf still
            catalog.propagate_series(c, catalog.showkey(imdb), dict(imdb, poster='x'))
            self.assertEqual(json.loads(c.execute("SELECT meta FROM works WHERE id='s000'").fetchone()[0])['provider'], 'Sendung')

    def test_small_database_tile_of_editions_hosts_too(self):
        """WDR aktuell: „Sendung“ 2.348 Einträge, IMDb-Kachel 76 Einträge."""
        name = 'WDR aktuell'
        tvdb = self.ident('TVDB', '9001', name, 2003)
        with self.db() as c:
            host = self.put(c, 'h', tvdb, 6, name)
            guests = self.put(c, 's', self.sendung(name), 40, name)
            self.run_all(c)
            self.assertEqual(self.shows(c, host + guests), {catalog.showkey(tvdb)})

    def test_left_alone(self):
        with self.db() as c:
            # Senderreihe mit erkannten/bestätigten Folgen (phoenix runde, Volle Kanne)
            self.put(c, 'p', self.ident('TMDB', '96498', 'phoenix runde', 1997), 10, 'phoenix runde', 'identified')
            self.put(c, 'q', self.ard('phoenix runde'), 30, 'phoenix runde', 'identified')
            self.put(c, 'v', self.ident('TVDB', '1', 'Volle Kanne', 1999), 6, 'Volle Kanne')
            self.put(c, 'w', self.ident('ZDF Mediathek', 'vk', 'Volle Kanne'), 20, 'Volle Kanne') + \
                self.put(c, 'x', self.ident('ZDF Mediathek', 'vk', 'Volle Kanne'), 5, 'Volle Kanne', 'matched')
            # anderes Thema (Nordmagazin – Land und Leute)
            self.put(c, 'n', self.ident('TVDB', '444043', 'Nordmagazin', 1990), 6, 'Nordmagazin - Land und Leute', 'identified')
            self.put(c, 'm', self.ard('Nordmagazin', 'ndr-30'), 50, 'Nordmagazin')
            # Gastgeber unter 5 Werken
            self.put(c, 'k', self.ident('TVDB', '2', 'Klein', 2000), 4, 'Klein', 'identified')
            self.put(c, 'l', self.sendung('Klein'), 10, 'Klein')
            # IMDb-Reihe seit über 5 Jahren beendet (Heureka) bzw. unbekannt
            self.put(c, 'e', self.ident('IMDb Offline', 'tt701', 'Heureka', 1986), 10, 'Heureka', 'identified')
            self.put(c, 'f', self.sendung('Heureka'), 5, 'Heureka')
            self.put(c, 'u', self.ident('IMDb Offline', 'tt99999', 'Unbekannt', 2000), 10, 'Unbekannt', 'identified')
            self.put(c, 'y', self.sendung('Unbekannt'), 5, 'Unbekannt')
            # Eintragskachel mit zwei Themen
            self.put(c, 'b', self.ident('TVDB', '3', 'Gemischt', 2000), 10, 'Gemischt', 'identified')
            self.put(c, 'c', self.sendung('Gemischt'), 3, 'Gemischt') + self.put(c, 'd', self.sendung('Gemischt'), 2, 'Anderes')
            self.assertEqual(catalog.edition_tile_moves(c), [])

    def test_largest_database_tile_hosts(self):
        """Extra 3: Einträge der ARD-Kachel zur größten Datenbank-Kachel (TMDB 2004), TVDB 2006 bleibt eigene Kachel."""
        name = 'extra 3'
        tmdb, tvdb = self.ident('TMDB', '62102', name, 2004), self.ident('TVDB', '255986', name, 2006)
        with self.db() as c:
            self.put(c, 't', tmdb, 30, name, 'identified')
            self.put(c, 'v', tvdb, 12, name, 'identified')
            guests = self.put(c, 's', self.ard(name, 'ndr-9'), 40, name)
            self.run_all(c)
            self.assertEqual(self.shows(c, guests), {catalog.showkey(tmdb)})


class TileNamesForGivenIds(unittest.TestCase):
    def test_only_given_ids(self):
        import test_v06205
        t = test_v06205.AllNamesOfATile('test_tile_names')
        t.setUp()
        try:
            with t.db() as c:
                names = catalog.tile_names(c, ['a0', 'c0', 'fehlt'])
                self.assertEqual(sorted(names), ['a0'])
                self.assertEqual(sorted(names['a0']), ['Robin Hood', 'Robin Hood – Schlitzohr von Sherwood'])
                self.assertIn('b1', catalog.tile_names(c))           # ohne ids wie bisher alle Werke
        finally:
            t.tearDown()


if __name__ == '__main__':
    unittest.main()
