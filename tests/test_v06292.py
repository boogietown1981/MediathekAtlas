"""0.6.292 – BEFUND-06291 H1: die Gegenprobe für reine Nummern läuft erst nach dem Titelgang. Werke, die im selben Durchgang über
„Folge N“ bestätigt werden, tragen die Gegenprobe; die übrigen reinen Nummern werden danach im zweiten Gang über die Position
bestätigt (Panda-Fall: Staffel 1 heißt „Folge N“, ab Staffel 2 echte Titel)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_v06282 import DbEpisodes  # noqa: E402

LIST = [{'season': 1, 'episode': n, 'title': 'Folge %d' % n, 'runtime': 45} for n in range(1, 6)]
LIST += [{'season': 2, 'episode': n, 'title': 'Tierpark %d' % n, 'runtime': 45} for n in range(1, 6)]


class FirstPass(DbEpisodes):
    def fetch2(self, provider, ref):
        return (LIST, True) if str(ref) == '777' else self.fetch(provider, ref)

    def add(self, numbers):
        with self.db() as c:
            for n in numbers:
                self.work(c, 'p%d' % n, 'Panda', 'Panda (%d)' % n, 'TVDB', '777')

    def test_one_pass_confirms_both(self):
        self.add([1, 2, 3, 7, 9])
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        for n, se in ((1, (1, 1)), (2, (1, 2)), (3, (1, 3)), (7, (2, 2)), (9, (2, 4))):
            st, m = self.state('o-p%d' % n)
            self.assertEqual((st, m.get('season'), m.get('episode')), ('matched',) + se, n)

    def test_two_title_hits_not_enough(self):
        self.add([1, 2, 7])
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        self.assertEqual(self.state('o-p1')[0], 'matched')
        self.assertEqual(self.state('o-p7')[0], 'identified')


if __name__ == '__main__':
    unittest.main()
