"""0.6.209 – Mac-Vorschau 0.6.208 (nicht bestanden): „Rundschau“ – 5 BR-/ARD-Ausgaben zogen in die TVDB-Kachel der SRF-Rundschau
(311 SRF-Werke), 8 BR-Folgen standen schon vorher unter der SRF-Kennung. Senderprüfung für alle Kachel- und Mehrheitsregeln."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
from test_v06208 import EditionTiles  # noqa: E402

SRF = {'kind': 'series', 'title': 'Rundschau', 'year': 2016, 'provider': 'TVDB', 'reference_id': '323197'}


class ChannelChecks(EditionTiles):
    def test_editions_join_database_tile(self):   # geerbte Fälle laufen in test_v06208
        pass

    test_small_database_tile_of_editions_hosts_too = test_left_alone = test_largest_database_tile_hosts = test_editions_join_database_tile

    def test_channel_fits(self):
        self.assertTrue(catalog.channel_fits({'ard': 5}, {'ard': 60, 'mdr': 40}))
        self.assertTrue(catalog.channel_fits({'mdr': 5}, {'ard': 60, 'mdr': 40}))       # In aller Freundschaft: ARD und MDR
        self.assertFalse(catalog.channel_fits({'ard': 5}, {'srf': 311, 'ard': 8}))     # Rundschau
        self.assertTrue(catalog.channel_fits({}, {'srf': 1}))                          # unbekannt → wie bisher

    def test_rundschau_editions_stay(self):
        with self.db() as c:
            self.put(c, 'h', SRF, 30, 'Rundschau', 'identified', channel='SRF')
            self.put(c, 'b', SRF, 1, 'Rundschau', 'identified', channel='ARD')         # schon vorher falsch zugeordnet
            self.put(c, 's', self.sendung('Rundschau'), 5, 'Rundschau', channel='ARD')
            self.assertEqual(catalog.edition_tile_moves(c), [])
            # Gegenprobe: SRF-Ausgaben ziehen
            c.execute("UPDATE offers SET payload=? WHERE work_id LIKE 's%'", (json.dumps({'channel': 'SRF'}),))
            self.assertEqual(len(catalog.edition_tile_moves(c)), 5)

    def test_majority_does_not_join_other_sender(self):
        ard = {'kind': 'series', 'title': 'Rundschau', 'provider': 'ARD Mediathek', 'reference_id': 'br-rundschau'}
        with self.db() as c:
            self.put(c, 'h', SRF, 30, 'Rundschau', 'identified', channel='SRF')
            self.put(c, 'm', SRF, 2, 'Rundschau', 'matched', channel='SRF')
            self.put(c, 'b', ard, 4, 'Rundschau', 'identified', channel='BR')
            moves = catalog.topic_majority_moves(c)
            self.assertEqual(moves, [])
            c.execute("UPDATE offers SET payload=? WHERE work_id LIKE 'b%'", (json.dumps({'channel': 'SRF'}),))
            self.assertEqual(len(catalog.topic_majority_moves(c)), 4)               # Gegenprobe: gleicher Sender tritt bei

    def test_live_path_checks_sender(self):
        with self.db() as c:
            self.put(c, 'h', SRF, 30, 'Rundschau', 'identified', channel='SRF')
            self.put(c, 'm', SRF, 2, 'Rundschau', 'matched', channel='SRF')
            rec = {'kind': 'series', 'title': 'Rundschau', 'provider': 'ARD Mediathek', 'reference_id': 'br-rundschau'}
            self.assertIsNone(catalog.prefer_topic_majority(c, rec, {'topic': 'Rundschau', 'channel': 'BR'}))
            self.assertEqual(catalog.prefer_topic_majority(c, rec, {'topic': 'Rundschau', 'channel': 'SRF'})['reference_id'], '323197')

    def test_size_host_checks_sender(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'heute journal update', 2020)
        zdf = self.ident('ZDF Mediathek', 'hju-104', 'heute journal update')
        with self.db() as c:
            self.put(c, 'h', imdb, 40, 'heute journal update', 'identified', channel='SRF')
            self.put(c, 'z', zdf, 9, 'heute journal update', 'matched', channel='ZDF')
            self.assertEqual(catalog.topic_tile_moves(c), [])
            c.execute("UPDATE offers SET payload=? WHERE work_id LIKE 'h%'", (json.dumps({'channel': 'ZDF'}),))
            self.assertEqual(len(catalog.topic_tile_moves(c)), 9)

    def test_sportschau_one_entry_under_other_topic(self):
        name = 'Sportschau'
        imdb = self.ident('TVDB', '286393', name, 1961)
        with self.db() as c:
            self.put(c, 'h', imdb, 16, name, 'identified')
            guests = self.put(c, 's', self.ard(name), 19, name) + self.put(c, 'o', self.ard(name), 1, 'Sportschau Olympia 2026')
            self.run_all(c)
            self.assertEqual(self.shows(c, guests), {catalog.showkey(imdb)})
            # Gegenprobe: zwei Themen ohne klare Führung bleiben
            mixed = self.put(c, 'x', self.ard('Mixed'), 6, 'Mixed') + self.put(c, 'y', self.ard('Mixed'), 4, 'Anders')
            self.put(c, 'z', self.ident('TVDB', '5', 'Mixed', 2000), 10, 'Mixed', 'identified')
            self.assertEqual(catalog.edition_tile_moves(c), [])

    def test_one_time_repair(self):
        with self.db() as c:
            self.put(c, 'h', SRF, 30, 'Rundschau', 'identified', channel='SRF')
            wrong = dict(SRF, topic_majority_v06198=True, reason='Sendung „Rundschau“ unter 323197 (30 Werke)')
            self.put(c, 'b', wrong, 3, 'Rundschau', 'identified', channel='BR')
            right = self.put(c, 'k', wrong, 2, 'Rundschau', 'identified', channel='SRF')
            # Gast einer Kachel mit anderem Sender
            host = self.put(c, 'g', self.ident('TVDB', '9', 'Abendschau', 2000), 20, 'Abendschau', 'identified', channel='BR')
            guest = self.put(c, 'q', self.ard('Abendschau', 'rbb'), 2, 'Abendschau', channel='RBB')
            ok = self.put(c, 'p', self.ard('Abendschau', 'br'), 2, 'Abendschau', channel='BR')
            show = catalog.showkey(self.ident('TVDB', '9', 'Abendschau', 2000))
            catalog.apply_topic_tiles(c, [(w, show) for w in guest + ok])
            for wid in ('b000', 'b001', 'b002'):    # Quelle für seed()
                c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,0)",
                          ('x' + wid, wid, json.dumps({'title': 'Söder verkündet Lockerungen', 'topic': 'Rundschau', 'channel': 'BR'}), '', 0, 0.0))
            redo, back = catalog.channel_outliers(c)
            self.assertEqual(sorted(redo), ['b000', 'b001', 'b002'])
            self.assertEqual(sorted(back), guest)
            catalog.apply_channel_outliers(c, redo, back)
            self.assertEqual({r[0] for r in c.execute("SELECT state FROM works WHERE id LIKE 'b%'")}, {'pending'})
            self.assertEqual({r[0] for r in c.execute("SELECT state FROM works WHERE id LIKE 'k%'")}, {'identified'})
            self.assertEqual(self.shows(c, ok + host), {show})
            self.assertNotIn(show, self.shows(c, guest))
            self.assertEqual(catalog.channel_outliers(c), ({}, []))


if __name__ == '__main__':
    unittest.main()
