"""0.6.300 – Björn 8.12. (Foto M4: „Ab in den Knast“ ×3) und BEFUND-06299-lokal-doppel: Mehrfachkacheln lokaler Filme.
* Ab in den Knast: ganze .mp4 + „cd1“/„cd2“ (.avi) in drei Ordnern, eine Kennung → eine Kachel, die geteilte Fassung als zweite Fassung.
* Mad Max: „Mad Max 1“ neben „Mad Max“, gleiche Größe/Laufzeit/Kennung → eine Kachel (Endnummer nur auf einer Seite).
* Ewoks: ohne Kennung, Jahr nur bei einer Datei, gleiche Größe/Laufzeit → eine Kachel.
* BEFUND-06299: Netzfreigaben-Pause – Text nennt „Jetzt einlesen“, kein Protokoll in der Pause (tests/test_v06298.py)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import lokal  # noqa: E402
from test_v06261 import row  # noqa: E402


def knast(i, path, gb, minutes=84):
    return row(i, path, ref='tt0454987', ref_title='Ab in den Knast', ref_year=2006, minutes=minutes, gb=gb)


def unkeyed(i, path, year, gb=3.0, minutes=97):
    r = row(i, path, ref_title='Star Wars Vintage: Ewoks – Schlacht von Endor', gb=gb, minutes=minutes)
    r.update(reference=None, year=year)
    return r


class AbInDenKnast(unittest.TestCase):
    def files(self):
        return [knast(1, '/Volumes/Movie/A/Ab in den Knast (2006).mp4', 1.77),
                knast(2, '/Volumes/Movie/B/Ab in den Knast (2006) cd1.avi', 0.73),
                knast(3, '/Volumes/Movie/C/Ab in den Knast (2006) cd2.avi', 0.73)]

    def test_one_tile_two_versions(self):
        out = lokal.group_versions(self.files())
        self.assertEqual(len(out), 1)
        tile = out[0]
        self.assertEqual(tile['id'], 'f%020d' % 1)                       # ganze Datei führt
        self.assertEqual(len(tile['versions']), 2)
        split = tile['versions'][1]
        self.assertEqual([p['number'] for p in split['parts']], [1, 2])
        self.assertEqual(split['label'], '2 Teile (AVI)')
        self.assertFalse(tile.get('parts'))

    def test_parts_alone_across_folders_stay_apart(self):
        # ohne ganze Datei wie seit 0.6.261 (test_v06261): Teile aus verschiedenen Ordnern bleiben eigene Kacheln
        self.assertEqual(len(lokal.group_versions(self.files()[1:])), 2)

    def test_split_duration_not_doubled(self):
        split = lokal.group_versions(self.files())[0]['versions'][1]
        self.assertEqual(split['duration'], 84 * 60)                       # Laufzeit der Kennung, nicht verdoppelt

    def test_not_parts_when_unclear(self):
        whole = self.files()[0]
        files = self.files()[1:]
        for f in (lambda: [files[0], knast(4, '/Volumes/Movie/C/Ab in den Knast (2006) cd3.avi', 0.73)],   # Lücke 1,3
                  lambda: [files[0], knast(5, '/Volumes/Movie/C/Ab in den Knast (2006) cd2.mkv', 0.73)],   # andere Endung
                  lambda: [files[0], knast(6, '/Volumes/Movie/C/Ab in den Knast (2006) cd2.avi', 1.4)]):   # andere Größe
            self.assertEqual(len(lokal.group_versions([whole] + f())), 3)


class TitlePage(unittest.TestCase):
    """0.6.301 (BEFUND-06300 H1): die Titelseite verlor die Teile der geteilten Fassung – es spielte nur CD1."""
    def test_split_version_keeps_parts(self):
        from unittest import mock
        import portal_title
        tile = lokal.group_versions(AbInDenKnast().files())[0]
        tile.update(kind='movie', poster='')
        with mock.patch.object(lokal, 'item', return_value={'item': tile}):
            m = portal_title.model('/r', 'lokal', tile['id'])
        self.assertEqual(len(m['versions']), 2)
        self.assertEqual(m['versions'][0]['parts'], [])
        self.assertEqual([(p['number'], p['id']) for p in m['versions'][1]['parts']], [(1, 'f%020d' % 2), (2, 'f%020d' % 3)])
        js = (Path(__file__).resolve().parents[1] / 'web' / 'portal_title.js').read_text(encoding='utf-8')
        self.assertIn('window.playLokalParts(v.parts, 0', js)
        self.assertIn('(v.parts || []).length), 0) +', js)                 # Dateien zählen die Teile


class MadMax(unittest.TestCase):
    def mad(self, i, name, gb=1.61, seconds=5591):
        r = row(i, '/Volumes/Movie/Mad Max/' + name, ref='tt0079501', ref_title='Mad Max', ref_year=1979, gb=gb)
        r['duration'] = seconds
        return r

    def test_copy_with_end_number_joins(self):
        out = lokal.group_versions([self.mad(1, 'Mad Max (1979).mkv'), self.mad(2, 'Mad Max 1 (1979).mkv', seconds=5580)])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]['versions']), 2)

    def test_end_numbers_still_separate(self):
        out = lokal.group_versions([self.mad(1, 'Mad Max 1 (1979).mkv'), self.mad(2, 'Mad Max 2 (1979).mkv')])
        self.assertFalse(any(len(t.get('versions') or []) > 1 for t in out))   # 1 und 2 sind Teile (wie bisher), keine Fassungen
        # andere Größe: keine Kopie
        self.assertEqual(len(lokal.group_versions([self.mad(1, 'Mad Max (1979).mkv'), self.mad(2, 'Mad Max 1 (1979).mkv', gb=0.7)])), 2)


class Ewoks(unittest.TestCase):
    def test_yearless_joins_unkeyed_with_year(self):
        out = lokal.group_versions([unkeyed(1, '/Volumes/Movie/A/Star Wars Vintage Ewoks Schlacht von Endor (1985).mkv', 1985),
                                    unkeyed(2, '/Volumes/Movie/B/Star Wars Vintage Ewoks Schlacht von Endor.mkv', None)])
        self.assertEqual(len(out), 1)

    def test_two_years_stay_apart(self):
        out = lokal.group_versions([unkeyed(1, '/m/A/Star Wars Vintage Ewoks Schlacht von Endor (1985).mkv', 1985),
                                    unkeyed(2, '/m/B/Star Wars Vintage Ewoks Schlacht von Endor (2005).mkv', 2005),
                                    unkeyed(3, '/m/C/Star Wars Vintage Ewoks Schlacht von Endor.mkv', None)])
        self.assertEqual(len(out), 3)                                    # mehrdeutig: nichts zusammenlegen


if __name__ == '__main__':
    unittest.main()
