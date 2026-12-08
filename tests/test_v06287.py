"""0.6.287 – Probe 06286 b: Folgentitel nur Nummer („Schloss Einstein (1067)“) passt zu genau einem Listeneintrag „Folge 1067“."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import fernsehserien as fs  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402

L = [{'season': 27, 'episode': 15, 'title': 'Folge 1067', 'runtime': 25}, {'season': 27, 'episode': 16, 'title': 'Folge 1068', 'runtime': 25},
     {'season': 20, 'episode': 14, 'title': 'Episode 884', 'runtime': 25}, {'season': 1, 'episode': 1, 'title': 'Der Anfang', 'runtime': 25}]


class BareNumber(unittest.TestCase):
    def test_hit(self):
        e, why = fs.title_hit(L, 'Schloss Einstein (1067)', 'Schloss Einstein')
        self.assertEqual((e['season'], e['episode'], why), (27, 15, ''))
        self.assertEqual(fs.title_hit(L, 'Schloss Einstein (884)', 'Schloss Einstein')[0]['episode'], 14)

    def test_open(self):
        self.assertEqual(fs.title_hit(L, 'Schloss Einstein (999)', 'Schloss Einstein'), (None, 'kein eigener Folgentitel'))
        self.assertEqual(fs.title_hit(L, 'Schloss Einstein', 'Schloss Einstein'), (None, 'kein eigener Folgentitel'))
        twice = L + [{'season': 28, 'episode': 1, 'title': 'Folge 1067'}]
        self.assertEqual(fs.title_hit(twice, 'Schloss Einstein (1067)', 'Schloss Einstein'), (None, 'Titel mehrdeutig'))
        same_no = L + [{'season': 27, 'episode': 15, 'title': 'Anderes'}]
        self.assertEqual(fs.title_hit(same_no, 'Schloss Einstein (1067)', 'Schloss Einstein'), (None, 'Nummer mehrfach vergeben'))
        # „Folge 12“ im Angebot bleibt wie bisher ohne eigenen Titel (kein Rückschluss aus Staffelzählung)
        self.assertEqual(fs.title_hit(L + [{'season': 2, 'episode': 12, 'title': 'Folge 12'}], 'Folge 12', 'X')[1], 'kein eigener Folgentitel')


class BareNumberDb(DbEpisodes):
    def add(self):
        with self.db() as c:
            for wid, title, dur in (('s1', 'Schloss Einstein (1067)', 1560), ('s2', 'Schloss Einstein (1068)', 5400),
                                    ('s3', 'Schloss Einstein (1069)', 1500)):
                self.work(c, wid, 'Schloss Einstein', title, 'TVDB', '999', duration=dur)

    def fetch2(self, provider, ref):
        if str(ref) == '999':
            return [{'season': 27, 'episode': n - 1052, 'title': 'Folge %d' % n, 'runtime': 25, 'date': ''} for n in range(1053, 1069)], True
        return self.fetch(provider, ref)

    def test_bare_number_with_runtime(self):
        self.add()
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch2, find=self.find)
        st, m = self.state('o-s1')
        self.assertEqual((st, m.get('season'), m.get('episode')), ('matched', 27, 15))
        self.assertEqual(self.state('o-s2')[0], 'identified')        # Laufzeit 90 statt 25 min
        self.assertEqual(self.state('o-s3')[0], 'identified')        # 1069 nicht in der Liste


if __name__ == '__main__':
    unittest.main()
