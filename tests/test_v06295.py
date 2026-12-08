"""0.6.295 – Air-Diagnose 8.12. FS1: Seitenname = unser Sendungsname + „ – Untertitel“ gilt als gleicher Name (Sender und Jahre
weiter geprüft); nur in dieser Richtung."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import fernsehserien as fs  # noqa: E402
from test_v06265 import series_html  # noqa: E402


class SubtitleName(unittest.TestCase):
    def test_pairs(self):
        self.assertTrue(fs.subtitle_name('NANO – Die Welt von morgen', 'nano'))
        self.assertTrue(fs.subtitle_name('euromaxx - Leben und Kultur in Europa', 'Euromaxx'))
        self.assertFalse(fs.subtitle_name('Flohmarkt live', 'Flohmarkt'))
        self.assertFalse(fs.subtitle_name('Nano', 'Nano – Spezial'))          # andere Richtung nicht
        self.assertFalse(fs.subtitle_name('X-Men – Erste Entscheidung', 'X'))  # Bindestrich im Wort trennt nicht
        self.assertFalse(fs.subtitle_name('Nano – ', 'Nano'))

    def test_judge(self):
        info = fs.parse_series(series_html('NANO – Die Welt von morgen', ['Wissenschaftsmagazin'], 1999, '3sat'))
        self.assertTrue(fs.judge(info, 'nano', ['3sat'], [2025], need_genre=False)[0])
        ok, why = fs.judge(info, 'nano', ['SWR'], [2025], need_genre=False)
        self.assertFalse(ok)
        self.assertIn('Sender', why)                                           # Sender bleibt Pflicht
        self.assertFalse(fs.judge(info, 'nano', ['3sat'], [1990], need_genre=False)[0])   # Jahre bleiben Pflicht
        self.assertFalse(fs.judge(info, 'Nano Spezial', ['3sat'], [2025], need_genre=False)[0])


if __name__ == '__main__':
    unittest.main()
