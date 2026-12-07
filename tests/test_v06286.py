"""0.6.286 – BEFUND-06284: nach der Rücknahme zeigt der Status sofort den neuen Stand (works_now), nicht den zwischengespeicherten."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_v06282 import DbEpisodes  # noqa: E402


class FreshAfterUndo(DbEpisodes):
    def test_works_now_fresh(self):
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.svc._count_episode_queue()
        self.assertEqual(self.svc.episode_queue_info['db_episodes']['works_now'], 5)
        self.assertEqual(self.svc.db_episodes_undo(), 5)
        self.assertEqual(self.svc.episode_queue_info['db_episodes']['works_now'], 0)

    def test_fs_undo_recounts(self):
        self.svc._count_episode_queue()
        before = self.svc.episode_last_count[0]
        self.svc.fs_episodes_undo()
        self.assertGreater(self.svc.episode_last_count[0], 0)
        self.assertGreaterEqual(self.svc.episode_last_count[0], before)


if __name__ == '__main__':
    unittest.main()
