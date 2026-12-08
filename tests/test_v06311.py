"""0.6.311 – BEFUND-06310 (Mac 8.12.): der Zwillings-Hinweis verglich nur die Laufzeit der Hauptfassung. Die richtige „2012“-Kachel
hat zwei Fassungen (151,4 und 158,0 min), Hauptfassung 151 → 4,4 % Abstand, kein Hinweis. Jetzt zählen alle Fassungen."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lokal  # noqa: E402


def tile(i, title, minutes, versions=(), **ids):
    r = dict({'id': i, 'title': title, 'duration': int(minutes * 60), '_facts': {}}, **ids)
    if versions:
        r['versions'] = [{'id': '%s%d' % (i, n), 'duration': int(m * 60)} for n, m in enumerate(versions)]
    return r


class AllVersions(unittest.TestCase):
    REF = {'tt1190080': 158, 'tt0070511': 151, 'tt5093026': 133}

    def hints(self, rows):
        return {r['id']: bool(r.get('twin_hint')) for r in lokal.twin_tile_hints(rows, minutes=self.REF)}

    def test_2012_second_version_matches(self):
        rows = [tile('a', '2012', 158, tmdb_id='124082'),
                tile('b', '2012', 151.4, versions=(151.4, 158.0), imdb_id='tt1190080')]
        self.assertEqual(self.hints(rows), {'a': True, 'b': False})
        self.assertIn('158 min', rows[0]['runtime_hint'])

    def test_versions_far_apart_stay_quiet(self):
        rows = [tile('c', 'Papillon', 150, versions=(150, 145), imdb_id='tt0070511'),
                tile('d', 'Papillon', 133, versions=(133, 128), imdb_id='tt5093026')]
        self.assertEqual(self.hints(rows), {'c': False, 'd': False})

    def test_backed_through_other_version(self):
        # Hauptfassung weit weg von IMDb, zweite Fassung passt: gilt als gestützt, bekommt keinen Hinweis
        rows = [tile('e', '2012', 100, versions=(100, 158), imdb_id='tt1190080'), tile('f', '2012', 158, tmdb_id='1')]
        self.assertEqual(self.hints(rows), {'e': False, 'f': True})


if __name__ == '__main__':
    unittest.main()
