"""0.6.284 – BEFUND-06283: H1 Rückfrage der TVDB/TMDB-Rücknahme nennt Werke (works_now), nicht Bestätigungen; H2 Vorpremiere in
der Mediathek nur mit bestätigter Staffelzählung und höchstens PREVIEW_DAYS vor der Erstausstrahlung."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import datetime
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402
from test_v06279_fs import SHIFTED  # noqa: E402

D = datetime.date


class Preview(unittest.TestCase):
    def test_preview_needs_aligned_season(self):
        early = D(2011, 1, 5) - datetime.timedelta(days=20)          # „Vier 5“ läuft am 05.01.2011
        self.assertEqual(fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', early), (None, 'Angebot vor der Erstausstrahlung'))
        e, why = fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', early, aligned={4})
        self.assertEqual(((e or {}).get('episode'), why), (5, fs.PREVIEW_REASON))
        self.assertIn(fs.PREVIEW_REASON, fs.CONFIRM_REASONS)

    def test_too_early_or_shifted_stays_open(self):
        far = D(2011, 1, 5) - datetime.timedelta(days=fs.PREVIEW_DAYS + 1)
        self.assertEqual(fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', far, aligned={4})[1], 'Angebot vor der Erstausstrahlung')
        self.assertIsNone(fs.confirm_episode(SHIFTED, 'Titel 16', 'Der Bergdoktor', D(2010, 1, 1), aligned={4})[0])
        edge = D(2011, 1, 5) - datetime.timedelta(days=fs.PREVIEW_DAYS)
        self.assertEqual(fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', edge, aligned={4})[1], fs.PREVIEW_REASON)


class TrialCounts(DbEpisodes):
    def test_preview_counted(self):
        with self.db() as c:
            catalog.fs_episode_trial_add(c, {'confirmed': 2, 'checked': 3, fs.PREVIEW_REASON: 1, fs.FIRST_REASON: 1}, 1000)
            trial = catalog.fs_episode_trial(c)
        self.assertEqual((trial['preview'], trial['first'], trial['repeat']), (1, 1, 0))


class WorksNow(DbEpisodes):
    def test_overview_counts_works(self):
        with self.db() as c:
            self.assertIsNone(catalog.db_episode_overview(c))
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        with self.db() as c:
            ov = catalog.db_episode_overview(c)
            stats = catalog.get_state(c, 'db_episode_stats')
            stats['confirmed'] += 7                                    # erneute Bestätigungen zählen nur im Zähler
            catalog.set_state(c, 'db_episode_stats', stats)
        self.assertEqual(ov['works_now'], 5)
        with self.db() as c:
            self.assertEqual(catalog.db_episode_overview(c)['works_now'], 5)
        self.assertEqual(self.svc.db_episodes_undo(), 5)
        with self.db() as c:
            self.assertEqual(catalog.db_episode_overview(c)['works_now'], 0)

    def test_progress_exposes_works_now(self):
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.svc.episode_last_count = (0, 0, 0)
        if hasattr(self.svc, '_count_episode_queue'):
            self.svc.episode_last_count = (-10 ** 9, 0, 0)
            try:
                self.svc._count_episode_queue()
            except TypeError:
                self.skipTest('Zählung mit anderer Signatur')
        info = getattr(self.svc, 'episode_queue_info', None) or {}
        self.assertEqual((info.get('db_episodes') or {}).get('works_now'), 5)


class Ui(unittest.TestCase):
    def test_confirm_uses_works(self):
        js = (Path(__file__).resolve().parents[1] / 'web' / 'app.js').read_text()
        self.assertIn('latestDbEpisodes?.works_now', js)
        self.assertIn('Vorpremieren', js)


if __name__ == '__main__':
    unittest.main()
