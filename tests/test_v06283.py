"""0.6.283 – BEFUND-06282: N1 Vorsatz = fortlaufende Folgennummer im Führer zählt („65. Lawinenhunde“ = S5E13), N2 mehrfach
vergebene Staffel/Nummer belegt nichts (PUR+ S9E35), Rücknahme der TVDB/TMDB-Bestätigungen (db_before)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06282 import DbEpisodes, LIST  # noqa: E402

GUIDE = [{'season': s, 'episode': n, 'title': 'T%d-%d' % (s, n)} for s in (1, 2, 3, 4, 5) for n in range(1, 14)]
GUIDE += [{'season': 0, 'episode': 1, 'title': 'Spezial'}]
GUIDE[64] = dict(GUIDE[64], title='Lawinenhunde')          # S5E13 = fortlaufend 65


class RunningNumber(unittest.TestCase):
    def test_running_number_accepted(self):
        e, why = fs.title_hit(GUIDE, '65. Lawinenhunde', 'Tiere bis unters Dach')
        self.assertEqual((e['season'], e['episode'], why), (5, 13, ''))
        self.assertEqual(fs.title_hit(GUIDE, '13. Lawinenhunde', 'X')[0]['episode'], 13)
        self.assertEqual(fs.title_hit(GUIDE, '64. Lawinenhunde', 'X'), (None, 'Nummer im Titel weicht ab'))
        self.assertEqual(fs.running_number(GUIDE, {'season': 0, 'episode': 1}), None)
        self.assertEqual(fs.running_number(GUIDE, {'season': 1, 'episode': 1}), 1)

    def test_duplicate_number(self):
        guide = [{'season': 9, 'episode': 35, 'title': 'Eins'}, {'season': 9, 'episode': 35, 'title': 'Zwei'},
                 {'season': 9, 'episode': 36, 'title': 'Drei'}]
        self.assertEqual(fs.title_hit(guide, 'Eins', 'PUR+'), (None, 'Nummer mehrfach vergeben'))
        self.assertEqual(fs.title_hit(guide, 'Drei', 'PUR+')[0]['episode'], 36)


class DbUndo(DbEpisodes):
    def test_duplicate_in_list(self):
        dup = list(LIST) + [{'season': 3, 'episode': 1, 'title': 'Noch eine', 'runtime': 45, 'date': ''}]
        out = self.svc.db_episodes_hourly(force=True, fetch=lambda p, r: (dup, True), find=lambda i: '')
        self.assertEqual(out.get('Nummer mehrfach vergeben'), 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')

    def test_undo(self):
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(self.svc.db_episodes_undo(), 5)
        for offer in ('o-a1', 'o-a2', 'o-i1'):
            st, m = self.state(offer)
            self.assertEqual(st, 'identified')
            self.assertFalse(m['episode_verified'])
            for k in ('season', 'episode', 'episode_match', 'db_before', 'episode_list_ref'):
                self.assertNotIn(k, m)
        with self.db() as c:
            q = c.execute("SELECT q.last_outcome FROM episode_queue q JOIN offers o ON o.work_id=q.work_id WHERE o.id='o-a1'").fetchone()
            stats = catalog.get_state(c, 'db_episode_stats')
        self.assertEqual((q[0], stats['undone']), ('episodes_mismatch', 5))
        self.calls.clear()
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))   # Frist bleibt
        self.assertEqual(self.calls, [])

    def test_undo_leaves_other_sources(self):
        with self.db() as c:
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='a5'").fetchone()[0])
            catalog.save_metadata(c, 'a5', dict(meta, season=3, episode=5, episode_verified=True, episode_match='tvdb',
                                                state='auto_matched'), 'matched')     # Erkennung, ohne db_before
        self.assertEqual(self.svc.db_episodes_undo(), 0)
        self.assertEqual(self.state('o-a5')[0], 'matched')


class Ui(unittest.TestCase):
    def test_strings(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn("/api/db-episodes-undo", (root / 'server.py').read_text())
        self.assertIn('id="db-episodes-undo"', (root / 'web' / 'index.html').read_text())
        self.assertIn("api('db-episodes-undo'", (root / 'web' / 'app.js').read_text())


if __name__ == '__main__':
    unittest.main()
