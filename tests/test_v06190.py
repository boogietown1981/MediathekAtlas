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
        'tt90\ttvSeries\tMurder in Sweden\tMaria Wern\t0\t2008\t\\N\t90\tCrime',
        'tt91\ttvEpisode\tSkuggorna\tSkuggorna\t0\t2012\t\\N\t90\tCrime',
        'tt92\ttvSeries\tDer Prag-Krimi\tDer Prag-Krimi\t0\t2022\t\\N\t89\tCrime',
        'tt93\ttvEpisode\tDer Prag-Krimi - Wasserleiche\tDer Prag-Krimi - Wasserleiche\t0\t2024\t\\N\t89\tCrime',
        'tt94\ttvSeries\tMordach\tMordach\t0\t2022\t\\N\t89\tCrime',
        'tt95\ttvEpisode\tBlutiger Schnee - Teil 1\tBlutiger Schnee - Teil 1\t0\t2023\t\\N\t89\tCrime',
        'tt96\ttvEpisode\tBlutiger Schnee - Teil 2\tBlutiger Schnee - Teil 2\t0\t2023\t\\N\t89\tCrime',
        'tt97\ttvMiniSeries\tDie Piefke-Saga\tDie Piefke-Saga\t0\t1990\t1993\t96\tComedy',
        'tt98\ttvSeries\tThe Crown Prince\tKronprinz Rudolf\t0\t2006\t\\N\t105\tDrama',
        'tt99\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2006\t\\N\t\\N\tDrama',
        'tt100\ttvEpisode\tEpisode #1.2\tEpisode #1.2\t0\t2006\t\\N\t\\N\tDrama',
        'tt101\ttvEpisode\tDer Skandal\tDer Skandal\t0\t1990\t\\N\t96\tComedy',
        'tt102\ttvEpisode\tDie Animation\tDie Animation\t0\t1990\t\\N\t96\tComedy',
        'tt103\ttvEpisode\tDas Ende\tDas Ende\t0\t1991\t\\N\t96\tComedy',
        'tt104\ttvEpisode\tDie Rückkehr\tDie Rückkehr\t0\t1993\t\\N\t96\tComedy',
        'tt105\ttvSeries\tKurz\tKurz\t0\t2020\t\\N\t30\tComedy',
        'tt106\ttvEpisode\tA\tA\t0\t2020\t\\N\t30\tComedy',
    ],
    'episode': ['tt81\ttt80\t1\t1', 'tt82\ttt80\t1\t2', 'tt84\ttt83\t1\t1', 'tt85\ttt83\t1\t2',
                'tt91\ttt90\t3\t1', 'tt93\ttt92\t1\t5', 'tt95\ttt94\t1\t3', 'tt96\ttt94\t1\t4',
                'tt99\ttt98\t1\t1', 'tt100\ttt98\t1\t2', 'tt101\ttt97\t1\t1', 'tt102\ttt97\t1\t2',
                'tt103\ttt97\t1\t3', 'tt104\ttt97\t1\t4', 'tt106\ttt105\t1\t1', 'tt9101\ttt90\t3\t2'],
    'akas': ['tt90\t2\tMaria Wern, Kripo Gotland\tDE\tde\t\\N\t\\N\t0'],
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

    def reihe(self, title, duration=5340):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            return catalog.reihe_episode({'kind': 'movie', 'title': title, 'year': None},
                                         {'title': title, 'topic': 'Filme im Ersten', 'duration': duration, 'timestamp': 1795100000})

    def test_reihe_combined_and_part(self):
        _, cand = self.reihe('Der Prag-Krimi: Wasserleiche')
        self.assertEqual((cand['reference_id'], cand['episode'], cand['episode_verified']), ('tt92', 5, True))
        _, cand = self.reihe('Blutiger Schnee (2) – Mordach')
        self.assertEqual((cand['reference_id'], cand['episode_reference_id'], cand['episode_verified']), ('tt94', 'tt96', True))
        _, cand = self.reihe('Blutiger Schnee – Mordach')                  # ohne Teilnummer: nur die Reihe, Folge offen
        self.assertEqual((cand['reference_id'], cand['episode_verified'], cand['reihe_unverified']), ('tt94', False, True))

    def test_reihe_alone_unverified(self):
        meta, cand = self.reihe('Maria Wern, Kripo Gotland - Totenwache')
        self.assertEqual((cand['reference_id'], cand['episode_verified'], cand['reihe_unverified'], cand['series_film']),
                         ('tt90', False, True, 1))
        self.assertEqual(meta['title'], 'Maria Wern, Kripo Gotland')
        self.assertIsNone(self.reihe('Maria Wern, Kripo Gotland - Totenwache', duration=1800))   # kein Spielfilm
        self.assertIsNone(self.reihe('Etwas – Kurzweilig Kurz'))                                  # unbekannte Reihe
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if chosen.get('reihe_unverified'):chosen=None", src)

    def test_miniseries_head_and_tvseries(self):
        _, cand = self.hit('Die Piefke Saga (2/4): Die Animation', duration=5600)
        self.assertEqual((cand['reference_id'], cand['episode_reference_id'], cand['title']), ('tt97', 'tt102', 'Die Piefke Saga'))
        _, cand = self.hit('Kronprinz Rudolf (2/2)', duration=5500)
        self.assertEqual((cand['reference_id'], cand['episode_reference_id']), ('tt98', 'tt100'))

    def test_requeue_once(self):
        c = sqlite3.connect(':memory:')
        catalog.initialize(c)
        old = {'title': 'Hotel Europa', 'reason': 'Teil 1/2 = Folge 1 der IMDb-Miniserie (2 Folgen)'}
        new = {'title': 'Das weiße Haus am Rhein', 'reason': 'Teil 1/2 = Folge 1 der IMDb-Miniserie „Hotel Europa“ (2 Folgen)'}
        for wid, meta, state in (('w1', old, 'matched'), ('w2', new, 'matched'), ('w3', old, 'manual')):
            c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', (wid, 'x', 'series', json.dumps(meta), state))
        c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', ('w4', 'Totenwache – Maria Wern', 'movie', '{}', 'review'))
        c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', ('w5', 'Einfach', 'movie', '{}', 'review'))
        self.assertEqual(catalog.miniseries_v06190_works(c), ['w1', 'w4'])
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("'miniseries_v06190'", src)
        self.assertEqual(src.count('self.requeue_miniseries_v06190()'), 2)


class WikidataAges(unittest.TestCase):
    def test_contradicting_statements_give_no_age(self):
        import kids_rules
        got = kids_rules.judge({'tt10364034': {0, 6, 12, 16, 18}, 'tt1': {12, 16}, 'tt2': {6}})
        self.assertNotIn('tt10364034', got)
        self.assertEqual(got['tt10364034#uneinig'], '0/6/12/16/18')
        self.assertEqual((got['tt1'], got['tt2']), (16, 6))

    def test_recheck_once(self):
        import kids_rules
        c = sqlite3.connect(':memory:')
        catalog.initialize(c)
        kids_rules._RECHECKED[0] = False
        self.addCleanup(kids_rules._RECHECKED.__setitem__, 0, False)
        kids_rules.ensure(c)
        c.executemany('INSERT INTO reference_ages VALUES(?,?,?,?,?)', [('tt1', 18, 'FSK 18', 'Wikidata FSK', 5.0), ('tt2', 6, 'FSK 6', 'Wikidata FSK', 5.0)])
        c.execute("DELETE FROM catalog_state WHERE key='wikidata_ages_v06190'")
        kids_rules._RECHECKED[0] = False
        kids_rules.ensure(c)
        self.assertEqual(dict(c.execute('SELECT ref,checked FROM reference_ages')), {'tt1': 0, 'tt2': 5.0})


class Wiring(unittest.TestCase):
    def test_template_joins_database_series(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("joined=catalog.prefer_database_series(c,known,entry['source']) if known else None", src)
        self.assertIn("'sender_series_v06192'", src)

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
