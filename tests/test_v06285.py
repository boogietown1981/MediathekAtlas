"""0.6.285 – Air-Diagnose 0.6.279 (7.12. abends): LD1b Teile, von denen nur einer eine Kennung hat (Firefox, Rookie), bleiben eine
Kachel; N2b Ruhegründe der Folgensuche auch bei wenigen fälligen Einträgen."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
import catalog  # noqa: E402
from test_v06261 import row  # noqa: E402
from test_v06279_lokal import loose  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402

D = '/share/Filme/Firefox (1982)/'


def keyed(i, path, minutes=0, ref='tt0083943', title='Firefox', year=1982):
    return row(i, path, ref=ref, ref_title=title, ref_year=year, minutes=minutes)


class OneKeyedPart(unittest.TestCase):
    def test_firefox_one_tile(self):
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982) CD2.avi'), loose(1, D + 'Firefox (1982) CD1.avi')])
        self.assertEqual(len(out), 1)
        self.assertEqual([p['number'] for p in out[0]['parts']], [1, 2])

    def test_keyed_first_part(self):
        out = lokal.group_versions([keyed(1, D + 'Firefox (1982) CD1.avi', minutes=60), loose(2, D + 'Firefox (1982) CD2.avi')])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]['parts']), 2)

    def test_doubtful_stays_apart(self):
        # anderes Jahr
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982) CD2.avi'), loose(1, D + 'Firefox (1990) CD1.avi', year=1990)])
        self.assertEqual(len(out), 2)
        # anderer Titel
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982) CD2.avi'), loose(1, D + 'Firewall (1982) CD1.avi', title='Firewall')])
        self.assertEqual(len(out), 2)
        # zweite Kennung im Ordner
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982) CD2.avi'), loose(1, D + 'Firefox (1982) CD1.avi'),
                                    keyed(3, D + 'Andere (1982).avi', ref='tt9', title='Andere')])
        self.assertEqual(sum(1 for r in out if r.get('parts')), 0)
        # anderer Ordner
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982) CD2.avi'), loose(1, '/share/B/Firefox (1982) CD1.avi')])
        self.assertEqual(len(out), 2)
        # Datei mit Kennung ohne Teilnummer
        out = lokal.group_versions([keyed(2, D + 'Firefox (1982).avi', minutes=120), loose(1, D + 'Firefox (1982) CD1.avi')])
        self.assertFalse(any(r.get('parts') for r in out))


class OverviewWithFewDue(DbEpisodes):
    def test_overview_with_one_due(self):
        with self.db() as c:
            n = c.execute('SELECT COUNT(*) FROM episode_queue').fetchone()[0]
            c.execute("UPDATE episode_queue SET next_try=?,last_outcome='unresolved'", (time.time() + 3600,))
            c.execute("UPDATE episode_queue SET next_try=0 WHERE work_id=(SELECT MIN(work_id) FROM episode_queue)")
        self.svc._count_episode_queue()
        info = self.svc.episode_queue_info
        self.assertEqual(sum(info['waiting'].values()), n - 1)
        self.assertIsNotNone(info['next_due'])


if __name__ == '__main__':
    unittest.main()
