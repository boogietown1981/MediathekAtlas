"""0.6.290 – BEFUND-06289 H1: mehrere Fassungszusätze nacheinander („(Hörfassung) (Audiodeskription)“) gelten als Fassung derselben Folge."""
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

L = [{'season': 2022, 'episode': 36, 'title': 'Tief im Fels – Überleben am Untersberg'}]


class TwoSuffixes(unittest.TestCase):
    def test_hit(self):
        for t in ('Tief im Fels – Überleben am Untersberg (Hörfassung) (Audiodeskription)',
                  'Tief im Fels – Überleben am Untersberg (Gebärdensprache) (Untertitel)'):
            e, why = fs.title_hit(L, t, 'Unter unserem Himmel')
            self.assertEqual((e or {}).get('episode'), 36, t)

    def test_only_suffix_stays_open(self):
        self.assertIsNone(fs.title_hit(L, '(Hörfassung) (Audiodeskription)', 'Unter unserem Himmel')[0])


class MixedWithTwoSuffixes(DbEpisodes):
    def test_versions_do_not_block(self):
        with self.db() as c:
            c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-a1h', 'a1', json.dumps(
                {'title': 'Eins (Hörfassung) (Audiodeskription)', 'channel': 'BR', 'timestamp': 1700000000, 'duration': 2700}), None, 0, 0))
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertIsNone(out.get(catalog.MIXED_OFFERS_REASON))
        self.assertEqual(self.state('o-a1')[0], 'matched')


if __name__ == '__main__':
    unittest.main()
