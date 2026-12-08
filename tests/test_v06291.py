"""0.6.291 – Probe 06291: reine Nummer = fortlaufende Position in der Liste, aber nur für eine Reihe, bei der schon ≥ 3 bestätigte
Nummern-Werke genau an ihrer Position stehen und keines abweicht; abgesetzte Staffeln (51) zählen nicht."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402

# Staffel 1: 10 Folgen, Staffel 2: 10 Folgen (Position 11–20), Staffel 0 und 51 abseits
LIST = [{'season': s, 'episode': n, 'title': 'Tierpark %d-%d' % (s, n), 'runtime': 45, 'date': ''} for s in (1, 2) for n in range(1, 11)]
LIST += [{'season': 0, 'episode': 1, 'title': 'Spezial', 'runtime': 45}, {'season': 51, 'episode': 1, 'title': 'Anhang', 'runtime': 45}]


class Position(unittest.TestCase):
    def test_entry(self):
        self.assertEqual((fs.position_entry(LIST, 13)['season'], fs.position_entry(LIST, 13)['episode']), (2, 3))
        self.assertIsNone(fs.position_entry(LIST, 21))        # Staffel 51 hinten: zählt nicht
        self.assertIsNone(fs.position_entry(LIST, 0))
        self.assertIsNone(fs.position_entry(LIST, 99))


class PositionDb(DbEpisodes):
    def setup_show(self, confirmed):
        with self.db() as c:
            for n, (s, e) in confirmed:
                wid = 'p%d' % n
                self.work(c, wid, 'Panda', 'Panda (%d)' % n, 'TVDB', '777')
                meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
                catalog.save_metadata(c, wid, dict(meta, season=s, episode=e, episode_verified=True, episode_match='tvdb',
                                                   state='auto_matched'), 'matched')
            for n, dur in ((13, 2900), (15, 1700), (21, 2700)):
                self.work(c, 'q%d' % n, 'Panda', 'Panda (%d)' % n, 'TVDB', '777', duration=dur)

    def fetch2(self, provider, ref):
        return (LIST, True) if str(ref) == '777' else self.fetch(provider, ref)

    def test_confirms_by_position(self):
        self.setup_show([(2, (1, 2)), (5, (1, 5)), (12, (2, 2))])
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        st, m = self.state('o-q13')
        self.assertEqual((st, m.get('season'), m.get('episode')), ('matched', 2, 3))
        self.assertEqual(self.state('o-q15')[0], 'identified')       # Laufzeit 28 statt 45 min
        self.assertEqual(self.state('o-q21')[0], 'identified')       # nur Staffel 51 dort

    def test_needs_three_matching(self):
        self.setup_show([(2, (1, 2)), (5, (1, 5))])
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        self.assertEqual(self.state('o-q13')[0], 'identified')

    def test_one_deviation_blocks(self):
        self.setup_show([(2, (1, 2)), (5, (1, 5)), (12, (2, 2)), (14, (2, 9))])
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        self.assertEqual(self.state('o-q13')[0], 'identified')


if __name__ == '__main__':
    unittest.main()
