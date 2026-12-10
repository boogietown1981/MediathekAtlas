"""0.6.379. Air-Diagnose 0.6.375: A1 mehrere Teile unter einem Folgetitel bekamen dieselbe IMDb-Folge; T2 Klammerrest der
Senderzählung im Folgetitel; Y4 dieselbe Budget-Meldung alle 20 min. Air-Diagnose 0.6.366 T1: der Titel eines Reihenfilms nannte die Teile der Reihe doppelt („Mord im Revier – Ein
Ruhrpott-Krimi – Mord im Revier – Das Horrorhaus von Hünxe – Ein Ruhrpott-Krimi“)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06282  # noqa: E402
import test_v06340  # noqa: E402
import youtube_abos as ab  # noqa: E402
from test_v0607_youtube_abos import Fixture, NOW as YNOW  # noqa: E402

ROWS = {'basics': ['tt9466696\ttvSeries\tAbenteuer Alpen\tAbenteuer Alpen\t0\t2018\t\\N\t45\tDocumentary',
                   'tt9466700\ttvEpisode\tDie Skitour des Lebens\tDie Skitour des Lebens\t0\t2018\t\\N\t45\tDocumentary',
                   'tt9466701\ttvEpisode\tÜber den Grat\tÜber den Grat\t0\t2018\t\\N\t45\tDocumentary'],
        'ratings': ['tt9466696\t6.0\t10'], 'episode': ['tt9466700\ttt9466696\t1\t1', 'tt9466701\ttt9466696\t1\t2'],
        'akas': ['tt9466696\t1\tAbenteuer Alpen\tDE\t\\N\t\\N\t\\N\t0'], 'crew': ['tt9466696\tnm1\t\\N'],
        'principals': ['tt9466700\t1\tnm1\tactor\t\\N\t["X"]'], 'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt9466696']}


class PartTwins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with mock.patch.object(test_v06340, 'ROWS', ROWS):
            (Path(cls.tmp.name) / 'a').mkdir()
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name) / 'a')

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def setUp(self):
        self.path = Path(self.tmp.name) / (self.id().rsplit('.', 1)[-1] + '.db')
        with test_v06282._db(self.path) as c:
            catalog.initialize(c)
            for wid, show, offer in (('a1', 'dok', 'Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 1)'),
                                     ('a2', 'dok', 'Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 2)'),
                                     ('a3', 'dok', 'Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 3)'),
                                     ('b1', 'dok', 'Abenteuer Alpen – Über den Grat (Staffel 2018, Folge 4)'),
                                     ('b2', 'dok', 'Abenteuer Alpen – Über den Grat (Staffel 2018, Folge 4) (Audiodeskription)'),
                                     ('c1', 'anders', 'Abenteuer Alpen – Über den Grat (Staffel 2018, Folge 9)'),
                                     ('d1', 'dok', 'Abenteuer Alpen – Ohne Zählung')):
                c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,?,?)",
                          (wid, 'DOK', 'series', None, show, json.dumps({'title': 'DOK', 'kind': 'series'}), 'review', 'DOK'))
                c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(
                    {'title': offer, 'channel': 'SRF', 'timestamp': 1700000000, 'duration': 2700, 'topic': 'DOK'}), None, 1, 0))

    def twins(self, wid):
        with test_v06282._db(self.path) as c:
            title = json.loads(c.execute('SELECT payload FROM offers WHERE work_id=?', (wid,)).fetchone()[0])['title']
            return catalog.reihe_part_twins(c, wid, title)

    def test_same_title_with_other_part_number_proves_nothing(self):
        self.assertEqual([self.twins(w) for w in ('a1', 'a2', 'a3')], [True, True, True])

    def test_counter_examples(self):
        # eigene Folge mit Fassung daneben (gleiche Nummer), dieselbe Folge in einer anderen Sendung, Titel ohne Zählung
        self.assertEqual([self.twins(w) for w in ('b1', 'b2', 'c1', 'd1')], [False, False, False, False])

    def test_shown_title_without_the_broadcasters_count(self):
        source = {'title': 'Abenteuer Alpen – Über den Grat (Staffel 2018, Folge 4)', 'topic': 'DOK', 'duration': 2700, 'channel': 'SRF'}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            meta, cand = catalog.reihe_episode({'kind': 'series', 'title': 'DOK'}, source, strict=True)
        self.assertEqual((cand['reference_id'], cand['season'], cand['episode']), ('tt9466696', 1, 2))
        self.assertEqual((meta['episode_title'], cand['episode_title']), ('Über den Grat', 'Über den Grat'))
        for raw, want in (('Das Heli-Business (, Folge', 'Das Heli-Business'), ('Wegbereiterinnen (Folge', 'Wegbereiterinnen'),
                          ('Die Skitour des Lebens (Staffel 2018, Folge)', 'Die Skitour des Lebens'), ("Villa d'Este (Italie)", "Villa d'Este (Italie)"),
                          ('Unvergänglich (1/2)', 'Unvergänglich (1/2)'), ('Folge', 'Folge')):
            self.assertEqual(catalog.REIHE_COUNT_TAIL.sub('', raw).strip() or raw, want, raw)

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('catalog.reihe_part_twins(c,wid,'), 2)


class BudgetSkipOnce(Fixture):
    def test_same_skip_is_reported_once(self):
        def est(v, q='720'):
            return (1500 if int(v.get('duration') or 0) == 457 else 300) * 1000 ** 2
        mock.patch.object(ab, 'estimate', est).start()
        events = []
        mock.patch.object(ab, '_notify', lambda name, **f: events.append((name, f))).start()
        mock.patch.dict(ab._BUDGET_SKIP_SEEN, {}, clear=True).start()
        abo = ab.add(self.root, {'url': '@Kinderkanal', 'mode': 'new', 'start_count': 5, 'budget_gb': 1}, now=YNOW)
        for i in range(3):
            ab.check(self.root, abo, now=YNOW + i * 1200, request=self.api)
        self.assertEqual(len([1 for n, f in events if n == 'youtube_abo_budget_skip']), 1)


class SeriesFilmName(unittest.TestCase):
    def test_pieces_of_the_reihe_are_named_once(self):
        reihe = 'Mord im Revier – Ein Ruhrpott-Krimi'
        for film in ('Mord im Revier – Das Horrorhaus von Hünxe – Ein Ruhrpott-Krimi', 'Das Horrorhaus von Hünxe – Ein Ruhrpott-Krimi',
                     'Mord im Revier - Das Horrorhaus von Hünxe', 'Das Horrorhaus von Hünxe'):
            self.assertEqual(catalog.series_film_name(reihe, film), 'Mord im Revier – Ein Ruhrpott-Krimi – Das Horrorhaus von Hünxe', film)

    def test_unchanged_cases(self):
        for reihe, film, want in (('Mord im Revier – Ein Ruhrpott-Krimi', 'Mord im Revier – Ein Ruhrpott-Krimi', 'Mord im Revier – Ein Ruhrpott-Krimi'),
                                  ('Brokenwood - Mord in Neuseeland', 'Mord in Neuseeland: Die Vogelscheuche', 'Brokenwood - Mord in Neuseeland – Die Vogelscheuche'),
                                  ('Tatort', 'Kinderlieb – Ein Fall für Schimanski', 'Tatort – Kinderlieb – Ein Fall für Schimanski'),   # einteilige Reihe
                                  ('Erde – Wasser', 'Feuer – Luft', 'Erde – Wasser – Feuer – Luft')):                                   # kein gemeinsamer Teil
            self.assertEqual(catalog.series_film_name(reihe, film), want, (reihe, film))


if __name__ == '__main__':
    unittest.main()
