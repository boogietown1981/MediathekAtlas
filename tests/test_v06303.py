"""0.6.303 – BEFUND-06302 (Mac 8.12.): die Trennungs-Vorschau wertete ~45 von 116 „trennbar“ falsch, weil die Titelgleichheit
(dieselbe wie die Sperre in save_metadata) Nummern-Schreibweisen, Sendungsname als Titel, vertauschte Wortfolge und „1. Folge“ als
verschiedene Titel sah; H1 BesserEsser „(S2024/E22)“ = Jahres-Staffel; H2 Grund einer fernsehserien.de-Pause nicht sichtbar."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
import test_v06279_fs  # noqa: E402


class TitlesSame(unittest.TestCase):
    def test_same_episode_other_spelling(self):
        same = [('Sperma (12/12) - Staffel 2', 'Sperma - Staffel 2 (S02/E12)', 'BLOCKBUSTAZ'),
                ('(5/5): Schafe', 'Schafe', 'Sheep'),
                ('5/5): Schafe', 'Schafe', 'Sheep'),
                ('Spielabend (19)', 'Spielabend (20)', 'Canasta'),
                ('Stagione 1 (2/6) - Trigger (Originalversion mit Untertiteln)', 'Trigger', 'Hungry'),
                ('Dachboden (Audiodeskription)', 'Dachboden', 'Tiere bis unters Dach'),
                ('Lydia Lindner & Jakob Berger', 'Jakob Berger & Lydia Lindner', 'Dinner für Zwei'),
                ('Der Traumberuf (swe', 'Traumberuf', 'Die Serie')]
        for a, b, show in same:
            self.assertTrue(catalog._offer_titles_same(a, b, show), (a, b, show))

    def test_show_name_or_number_only_is_no_title(self):
        self.assertEqual(catalog._offer_title_keys('1. Folge', 'Die Serie'), set())
        self.assertEqual(catalog._offer_title_keys('Folge 12', 'Die Serie'), set())
        self.assertEqual(catalog._offer_title_keys('Canasta - Staffel 2', 'Canasta'), set())
        self.assertEqual(catalog._offer_title_keys('Audiodeskription', 'Die Serie'), set())

    def test_different_episodes_stay_apart(self):
        for a, b, show in [('Der Traumberuf', 'Das Feuer', 'Die Serie'), ('Die Heimkehr', 'Udos Konflikt', 'Die Serie'),
                           ('Brandt', 'Willy Brandt', 'Die Serie'), ('Sperma (12/12)', 'Hoden (11/12)', 'BLOCKBUSTAZ'),
                           ('Stagione 1 (2/6) - Trigger', 'Stagione 1 (3/6) - Hunger', 'Hungry')]:
            self.assertFalse(catalog._offer_titles_same(a, b, show), (a, b, show))


class YearSeason(test_v06279_fs.Flow):
    def test_year_season_does_not_block(self):
        with self.db() as c:
            c.execute("UPDATE offers SET payload=json_set(payload,'$.title',?) WHERE id='o-iaf1'", ('Der Unfall (S2024/E22)',))
        out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertEqual(out['confirmed'], 1)
        self.assertFalse(out.get(catalog.FS_SENDER_NUMBER_REASON))

    def test_pause_reason_visible(self):
        with mock.patch.object(fs, 'series_page', side_effect=fs.Paused('HTTP 429')):
            out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertIn('429', out['paused'])
        self.assertEqual(out['shows'], 0)


if __name__ == '__main__':
    unittest.main()
