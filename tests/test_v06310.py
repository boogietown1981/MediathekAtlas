"""0.6.310 – BEFUND-06299-lokal-doppel (M4, „2012“): zwei lokale Kacheln gleichen Titels und gleicher Laufzeit mit verschiedenen
Kennungen – Hinweis „vielleicht derselbe Film mit falscher NFO-Kennung“ an der Kachel ohne IMDb-gestützte Kennung. Nur Anzeige."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lokal  # noqa: E402


def tile(i, title, minutes, **ids):
    return dict({'id': i, 'title': title, 'duration': int(minutes * 60), '_facts': {}}, **ids)


class TwinTiles(unittest.TestCase):
    REF = {'tt1190080': 158, 'tt0070511': 151, 'tt5093026': 133, 'tt0000001': 100, 'tt0000002': 100}

    def hints(self, rows):
        return {r['id']: bool(r.get('twin_hint')) for r in lokal.twin_tile_hints(rows, minutes=self.REF)}

    def test_2012_wrong_nfo_marked(self):
        rows = [tile('a', '2012', 158, tmdb_id='124082'), tile('b', '2012', 158.4, imdb_id='tt1190080')]
        self.assertEqual(self.hints(rows), {'a': True, 'b': False})
        self.assertIn('158 min', rows[0]['runtime_hint'])
        self.assertTrue(rows[0]['runtime_reference_off'])     # erscheint unter „NFO prüfen“

    def test_remakes_with_other_runtime_untouched(self):
        rows = [tile('c', 'Papillon', 150, imdb_id='tt0070511'), tile('d', 'Papillon', 133, imdb_id='tt5093026')]
        self.assertEqual(self.hints(rows), {'c': False, 'd': False})

    def test_both_backed_no_hint(self):
        rows = [tile('e', 'Gleich', 100, imdb_id='tt0000001'), tile('f', 'Gleich', 100, imdb_id='tt0000002')]
        self.assertEqual(self.hints(rows), {'e': False, 'f': False})

    def test_same_key_parts_and_short_ignored(self):
        rows = [tile('g', 'X', 100, imdb_id='tt0000001'), tile('h', 'X', 100, imdb_id='tt0000001'),
                tile('i', 'Kurz', 10, tmdb_id='1'), tile('j', 'Kurz', 10, tmdb_id='2')]
        self.assertFalse(any(self.hints(rows).values()))

    def test_existing_hint_kept(self):
        rows = [tile('a', '2012', 158, tmdb_id='124082', runtime_hint='schon da'), tile('b', '2012', 158, imdb_id='tt1190080')]
        lokal.twin_tile_hints(rows, minutes=self.REF)
        self.assertEqual(rows[0]['runtime_hint'], 'schon da')


if __name__ == '__main__':
    unittest.main()
