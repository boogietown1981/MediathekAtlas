"""0.6.288 – Probe 06288: hält ein Werk die Nummer schon mit derselben Folge in anderer Schreibweise (Fassung „(Gebärdensprache“,
„32. Titel“), ist das kein Konflikt; andere Titel/Sprache bleiben Konflikt."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402

E1 = {'season': 3, 'episode': 1, 'title': 'Eins'}


class SameTitle(unittest.TestCase):
    def test_variants(self):
        key = 'eins'
        import fernsehserien as fs
        key = fs.episode_key('Eins')
        for held in ('Eins', 'Eins (Gebärdensprache', 'Eins (Audiodeskription)', '1. Eins'):
            self.assertTrue(catalog._same_episode_title(held, key, E1), held)
        for held in ('Zwei', 'One', '7. Eins', 'Eins und mehr', ''):
            self.assertFalse(catalog._same_episode_title(held, key, E1), held)


class HolderVariant(DbEpisodes):
    def hold(self, title):
        with self.db() as c:
            self.work(c, 'b1', 'Die Serie', title, 'TVDB', '4711')
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='b1'").fetchone()[0])
            catalog.save_metadata(c, 'b1', dict(meta, season=3, episode=1, episode_verified=True, episode_title=title,
                                                state='auto_matched'), 'matched')

    def test_sign_language_version_is_same_episode(self):
        self.hold('Eins (Gebärdensprache')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertIsNone(out.get('andere Folge unter dieser Nummer'))
        st, m = self.state('o-a1')
        self.assertEqual((st, m.get('season'), m.get('episode')), ('matched', 3, 1))

    def test_other_language_stays_conflict(self):
        self.hold('One')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out.get('andere Folge unter dieser Nummer'), 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')


if __name__ == '__main__':
    unittest.main()
