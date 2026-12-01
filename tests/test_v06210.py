"""0.6.209/0.6.210 – Mac-Vorschau 0.6.208: „Rundschau“ – 5 BR-/ARD-Ausgaben zogen in die TVDB-Kachel der SRF-Rundschau.
Mac-Vorschau 0.6.209: die allgemeine Senderprüfung trennte legitime Mischsender (Robin Hood ZDF-tivi/ORF/ZDF, MDR Garten ARD/MDR,
Schloss Einstein ARD/KiKA/MDR, Kurzstrecke 3sat/SWR/ARD). 0.6.210: Senderfamilien, Prüfung nur für Ausgaben-Kacheln, keine Reparatur."""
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
        self.assertTrue(catalog.channel_fits({'mdr': 5}, {'ard': 60, 'mdr': 40}))
        self.assertFalse(catalog.channel_fits({'ard': 5}, {'srf': 311, 'ard': 8}))     # Rundschau: ARD-Familie ≠ SRF
        self.assertTrue(catalog.channel_fits({}, {'srf': 1}))                          # unbekannt → wie bisher
        # Familien (Mac-Liste 0.6.209 „zu Unrecht gesperrt“)
        self.assertTrue(catalog.channel_fits({'ard': 512}, {'mdr': 294}))              # MDR Garten
        self.assertTrue(catalog.channel_fits({'ndr': 3}, {'kika': 9}))                 # Sesamstraße
        self.assertTrue(catalog.channel_fits({'ard': 3}, {'rbb': 9}))                  # rbb24
        self.assertTrue(catalog.channel_fits({'3sat': 3}, {'swr': 9}))                 # Kurzstrecke
        self.assertTrue(catalog.channel_fits({'zdf': 3}, {'funk.net': 9}))
        self.assertTrue(catalog.channel_fits({'dw': 3}, {'ard': 9}))
        self.assertTrue(catalog.channel_fits({'sat.1': 3}, {'srf': 9}))                # unbekannter Sender: keine Sperre
        self.assertFalse(catalog.channel_fits({'zdf': 3}, {'srf': 9}))

    def test_rundschau_editions_stay(self):
        with self.db() as c:
            self.put(c, 'h', SRF, 30, 'Rundschau', 'identified', channel='SRF')
            self.put(c, 'b', SRF, 1, 'Rundschau', 'identified', channel='ARD')         # schon vorher falsch zugeordnet
            self.put(c, 's', self.sendung('Rundschau'), 5, 'Rundschau', channel='ARD')
            self.assertEqual(catalog.edition_tile_moves(c), [])
            # Gegenprobe: SRF-Ausgaben ziehen
            c.execute("UPDATE offers SET payload=? WHERE work_id LIKE 's%'", (json.dumps({'channel': 'SRF'}),))
            self.assertEqual(len(catalog.edition_tile_moves(c)), 5)

    def test_rules_for_series_ignore_sender(self):
        """Robin Hood, Schloss Einstein, IAF: Mehrheit, bestätigte Gäste und Größte-Kennung bleiben ohne Senderprüfung (0.6.209 trennte sie)."""
        ard = {'kind': 'series', 'title': 'Schloss Einstein', 'provider': 'ARD Mediathek', 'reference_id': 'se'}
        tvdb = {'kind': 'series', 'title': 'Schloss Einstein', 'year': 1998, 'provider': 'TVDB', 'reference_id': '7'}
        with self.db() as c:
            self.put(c, 'h', tvdb, 30, 'Schloss Einstein', 'identified', channel='KiKA')
            self.put(c, 'm', tvdb, 2, 'Schloss Einstein', 'matched', channel='KiKA')
            self.put(c, 'b', ard, 4, 'Schloss Einstein', 'identified', channel='ORF')
            self.assertEqual(len(catalog.topic_majority_moves(c)), 4)
            rec = {'kind': 'series', 'title': 'Schloss Einstein', 'provider': 'ARD Mediathek', 'reference_id': 'se'}
            self.assertEqual(catalog.prefer_topic_majority(c, rec, {'topic': 'Schloss Einstein', 'channel': 'ORF'})['reference_id'], '7')
        imdb = self.ident('IMDb Offline', 'tt700', 'Robin Hood', 2020)
        zdf = self.ident('ZDF Mediathek', 'rh', 'Robin Hood')
        with self.db() as c:
            self.put(c, 'r', imdb, 40, 'Robin Hood', 'identified', channel='ZDF-tivi')
            self.put(c, 'o', zdf, 9, 'Robin Hood', 'matched', channel='ORF')
            self.assertEqual(len([w for w, _ in catalog.topic_tile_moves(c) if w.startswith('o')]), 9)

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

    def test_no_repair_step(self):
        import catalog_service
        self.assertFalse(hasattr(catalog, 'channel_outliers'))
        self.assertFalse(hasattr(catalog_service.Service, 'requeue_channel_v06209'))


if __name__ == '__main__':
    unittest.main()
