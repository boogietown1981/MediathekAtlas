"""0.6.190 – Diagnose Air 0.6.189 (E1 Mehrteiler unter englischem/fremdem Titel, D1 erfolgreiche Downloads im Protokoll) und
Mac-Prüfung 0.6.189 (erster Abruf nach Anheben der Altersgrenze wartete 4,8 s)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06177  # noqa: E402

ROWS = {
    'basics': [
        'tt80\ttvMiniSeries\tHotel Europa\tDas weiße Haus am Rhein\t0\t2022\t2022\t90\tDrama',
        'tt81\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2022\t\\N\t90\tDrama',
        'tt82\ttvEpisode\tEpisode #1.2\tEpisode #1.2\t0\t2022\t\\N\t89\tDrama',
        'tt83\ttvMiniSeries\tRivals Forever - The Sneaker Battle\tDie Dasslers\t0\t2016\t2016\t45\tDrama',
        'tt84\ttvEpisode\tPart 1\tPart 1\t0\t2016\t\\N\t45\tDrama',
        'tt85\ttvEpisode\tPart 2\tPart 2\t0\t2016\t\\N\t45\tDrama',
    ],
    'episode': ['tt81\ttt80\t1\t1', 'tt82\ttt80\t1\t2', 'tt84\ttt83\t1\t1', 'tt85\ttt83\t1\t2'],
}


class MiniseriesTitle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hit(self, title, duration=5400):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            return catalog.miniseries_part({'kind': 'movie', 'title': title, 'year': None},
                                           {'title': title, 'topic': 'Filme im Ersten', 'duration': duration, 'timestamp': 1795100000})

    def test_german_title_shown(self):
        meta, cand = self.hit('Das weiße Haus am Rhein (2/2)')
        self.assertEqual((cand['reference_id'], cand['episode'], cand['title'], cand['episode_title']),
                         ('tt80', 2, 'Das weiße Haus am Rhein', 'Teil 2'))
        self.assertEqual(cand['series_film_title'], 'Das weiße Haus am Rhein (2/2)')
        self.assertIn('„Hotel Europa“', cand['reason'])

    def test_runtime_must_fit(self):
        self.assertIsNone(self.hit('Die Dasslers (1/2)'))                  # IMDb-Folge 45 min, Teil 90 min
        self.assertEqual(self.hit('Die Dasslers (1/2)', duration=2700)[1]['reference_id'], 'tt83')
        self.assertIsNotNone(self.hit('Das weiße Haus am Rhein (1/2)', duration=0))   # ohne Dauer wie bisher

    def test_requeue_once(self):
        c = sqlite3.connect(':memory:')
        catalog.initialize(c)
        old = {'title': 'Hotel Europa', 'reason': 'Teil 1/2 = Folge 1 der IMDb-Miniserie (2 Folgen)'}
        new = {'title': 'Das weiße Haus am Rhein', 'reason': 'Teil 1/2 = Folge 1 der IMDb-Miniserie „Hotel Europa“ (2 Folgen)'}
        for wid, meta, state in (('w1', old, 'matched'), ('w2', new, 'matched'), ('w3', old, 'manual')):
            c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', (wid, 'x', 'series', json.dumps(meta), state))
        self.assertEqual(catalog.miniseries_v06190_works(c), ['w1'])
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("'miniseries_v06190'", src)
        self.assertEqual(src.count('self.requeue_miniseries_v06190()'), 2)


class Wiring(unittest.TestCase):
    def test_download_done_event(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("diagnostics.event('download_done',job_id=j['id']", src)

    def test_raised_age_widens(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        body = src.split("def post_kids_rules(self,path,d):", 1)[1].split('\n@ROUTES', 1)[0]
        self.assertIn("raised=result['max_age']>old_age", body)
        self.assertIn('if raised:widen=True', body)


if __name__ == '__main__':
    unittest.main()
