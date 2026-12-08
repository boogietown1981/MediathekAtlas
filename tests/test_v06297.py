"""0.6.297 – BEFUND-06294 H-A: „Bären sammeln (S04/E02) - Audiodeskription“ ergab den eigenen Titel „Bären sammeln () -
Audiodeskription“; leere Klammern fallen weg, „ - Audiodeskription“ gilt als Fassungszusatz. Sonst meldete die Halter-Prüfung
(0.6.294) eine andere Folge (Tiere bis unters Dach −38, Pfefferkörner −5)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
import metadata  # noqa: E402

SHOW = 'Tiere bis unters Dach'
LIST = [{'season': 4, 'episode': 2, 'title': 'Bären sammeln', 'runtime': 50}, {'season': 4, 'episode': 3, 'title': 'Anderes', 'runtime': 50}]


class Title(unittest.TestCase):
    def test_empty_brackets(self):
        self.assertEqual(metadata.episode_title('Bären sammeln (S04/E02) - Audiodeskription', SHOW), 'Bären sammeln - Audiodeskription')
        self.assertEqual(metadata.episode_title('Die Heimkehr (S03/E10)', 'X'), 'Die Heimkehr')
        self.assertEqual(metadata.episode_title('Teil (2) und mehr', 'X'), 'Teil (2) und mehr')   # nicht leere Klammern bleiben

    def test_dash_version(self):
        self.assertIn(('Bären sammeln', None), fs.title_variants('Bären sammeln - Audiodeskription'))
        self.assertIn(('Das Spiel', None), fs.title_variants('Das Spiel – Hörfassung'))
        self.assertEqual(fs.title_variants('Live-Untertitel'), [])                 # Bindestrich im Wort ist kein Zusatz

    def test_holder_same(self):
        e = LIST[0]
        self.assertTrue(catalog._same_episode_title(metadata.episode_title('Bären sammeln (S04/E02) - Audiodeskription', SHOW),
                                                    fs.episode_key(e['title']), e))

    def test_title_hit(self):
        hit, why = fs.title_hit(LIST, 'Bären sammeln (S04/E02) - Audiodeskription', SHOW)
        self.assertEqual((hit or {}).get('episode'), 2, why)


if __name__ == '__main__':
    unittest.main()
