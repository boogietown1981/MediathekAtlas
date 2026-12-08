"""0.6.312 – Probe 06313 (fernsehserien.de-Sendungen am M4): ältere Schweizer Sendernamen „SF 1“, „SF zwei“, „SF DRS“ auf der Seite
gelten als SRF. Andere Sender bleiben streng."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fernsehserien as fs  # noqa: E402


def page(text):
    return {'name': 'Der Bestatter', 'channels_text': text, 'start': 2013, 'genres': ['Krimi']}


class SwissNames(unittest.TestCase):
    def test_old_names_count_as_srf(self):
        for text in ('Sendung im SF 1, 2013–2019', 'SF zwei', 'SF DRS'):
            self.assertTrue(fs.judge(page(text), 'Der Bestatter', ['SRF'], [2019], need_genre=False)[0], text)

    def test_other_text_still_rejected(self):
        for text in ('Das Erste, ORF', 'SFX', 'SF 10'):
            ok, why = fs.judge(page(text), 'Der Bestatter', ['SRF'], [2019], need_genre=False)
            self.assertFalse(ok, text)
            self.assertIn('Sender nicht auf der Seite', why)

    def test_sf_only_for_srf(self):
        self.assertFalse(fs.judge(page('SF 1'), 'Der Bestatter', ['ZDF'], [2019], need_genre=False)[0])


if __name__ == '__main__':
    unittest.main()
