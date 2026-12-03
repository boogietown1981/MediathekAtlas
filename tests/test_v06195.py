"""0.6.195 – Björn 30.11.2026 17:02: lokale Filme doppelt („101 Dalmatiner“ (1996) ×2, „Ab in den Knast“ (2006) ×3, „2 Fast 2
Furious“, „Absolute Power“) – Fassungen sollen unter EINEM Film stehen; Kinderecke: Reihen mit 100 Titeln nur noch Scrollen.
Mac-Prüfung 0.6.194: ERROR „Lokales Archiv-Titel nicht im Katalog“ beim Neu-Einlesen."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402


def row(i, file, title, year, ref='', minutes=None, gb=2.0):
    return {'id': 'f%020d' % i, 'title': title, 'year': year, 'duration': minutes * 60 if minutes else None, 'size': int(gb * 1e9),
            'state': 'ok', 'playable': 1, 'offline_share': False, 'imdb_id': '', 'tmdb_id': '',
            'reference': {'provider': 'IMDb Offline', 'id': ref, 'title': title, 'year': year} if ref else {},
            '_facts': lokal._file_facts('/Volumes/Dropbox/' + file)}


def tiles(rows):
    return sorted((r['title'], len(r.get('versions') or [])) for r in lokal.group_versions(rows))


class DuplicatesWithoutReference(unittest.TestCase):
    def test_same_title_and_year_without_reference(self):
        out = tiles([row(1, 'Movie-1/101 Dalmatiner (1996).mp4', '101 Dalmatiner', 1996),
                     row(2, 'Movie-3/101 Dalmatiner (1996) 1080p.mkv', '101 Dalmatiner', 1996, gb=8)])
        self.assertEqual(out, [('101 Dalmatiner', 2)])

    def test_loose_files_join_the_one_reference(self):
        out = tiles([row(1, 'Movie-1/Ab in den Knast (2006).mp4', 'Ab in den Knast', 2006, ref='tt0456554', minutes=92),
                     row(2, 'Movie-2/Ab in den Knast (2006) 720p.mkv', 'Ab in den Knast', 2006),
                     row(3, 'Movie-4/Ab.in.den.Knast.2006.German.1080p.mkv', 'Ab in den Knast', 2006, gb=9)])
        self.assertEqual(out, [('Ab in den Knast', 3)])

    def test_apart_stays_apart(self):
        # andere Jahre (Neuverfilmung), zwei verschiedene Kennungen, Fortsetzung mit Zusatz
        self.assertEqual(len(tiles([row(1, 'Ben Hur (1959).mkv', 'Ben Hur', 1959), row(2, 'Ben Hur (2016).mkv', 'Ben Hur', 2016)])), 2)
        self.assertEqual(len(tiles([row(1, 'Absolute Power (1997).mkv', 'Absolute Power', 1997, ref='tt0118548'),
                                    row(2, 'Absolute Power (1997) b.mkv', 'Absolute Power', 1997, ref='tt9999999'),
                                    row(3, 'Absolute Power (1997) c.mkv', 'Absolute Power', 1997)])), 3)
        self.assertEqual(len(tiles([row(1, '101 Dalmatiner (1996).mp4', '101 Dalmatiner', 1996),
                                    row(2, '101 Dalmatiner - Teil 2 (2003).mp4', '101 Dalmatiner - Teil 2', 2003)])), 2)
        self.assertEqual(len(tiles([row(1, 'Film ohne Jahr.mp4', 'Film ohne Jahr', None),
                                    row(2, 'Film ohne Jahr.mkv', 'Film ohne Jahr', None)])), 2)   # ohne Jahr nicht sicher

    def test_cuts_are_versions_of_one_film(self):
        out = lokal.group_versions([row(1, 'Avatar (2009) Extended.mkv', 'Avatar', 2009, ref='tt0499549', minutes=178),
                                    row(2, 'Avatar (2009).mkv', 'Avatar', 2009, ref='tt0499549', minutes=162)])
        self.assertEqual(len(out), 1)
        labels = [v['label'] for v in out[0]['versions']]
        self.assertTrue(any('Extended' in x and '178 min' in x for x in labels), labels)


class GoneTitles(unittest.TestCase):
    def test_title_replaced_by_rescan_is_skipped_quietly(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = lokal_enrichment.enrich(tmp, 'f' + '0' * 20, {})
        self.assertEqual(out, {'status': 'gone', 'offline_only': True})


class KidsRows(unittest.TestCase):
    def test_twenty_per_row_and_back(self):
        js = (ROOT / 'web/kids.js').read_text(encoding='utf-8')
        self.assertIn('const STRIP = 20;', js)
        self.assertIn("state.back = state.filter; state.filter = more.filter;", js)      # 0.6.267: Knopf „Alle anzeigen“ statt Kachel
        self.assertIn("filter: 'new', name: 'Videos'", js)


if __name__ == '__main__':
    unittest.main()
