"""0.6.354 (PROBE-06354-REIHENFILME): Reihenfilm „Folge – Reihe“ – IMDb führt ihn als „Reihe - Folge“."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

ROWS = {
    'basics': [
        'tt700\ttvMovie\tDie Toten am Meer\tDie Toten am Meer\t0\t2020\t\\N\t89\tCrime',
        'tt701\ttvMovie\tDie Toten am Meer - Der Wikinger\tDie Toten am Meer - Der Wikinger\t0\t2022\t\\N\t88\tCrime',
        'tt710\ttvMovie\tNeu in unserer Familie\tNeu in unserer Familie\t0\t2016\t\\N\t89\tDrama',
        'tt720\ttvMovie\tDie Dienstagsfrauen\tDie Dienstagsfrauen\t0\t2011\t\\N\t90\tComedy',
        'tt721\ttvMovie\tDie Dienstagsfrauen: Zwischen Kraut und Rüben\tDie Dienstagsfrauen: Zwischen Kraut und Rüben\t0\t2015\t\\N\t\\N\tComedy',
        'tt730\tmovie\tMystery Street\tMystery Street\t0\t1950\t\\N\t93\tCrime',
        'tt740\ttvMovie\tAlte Reihe - Der Fall\tAlte Reihe - Der Fall\t0\t1990\t\\N\t88\tCrime',
        'tt750\ttvMovie\tLange Reihe - Der Fall\tLange Reihe - Der Fall\t0\t2022\t\\N\t140\tCrime',
        'tt760\ttvMovie\tZwei Reihe - Der Fall\tZwei Reihe - Der Fall\t0\t2022\t\\N\t88\tCrime',
        'tt761\ttvMovie\tZwei Reihe - Der Fall\tZwei Reihe - Der Fall\t0\t2023\t\\N\t89\tCrime',
        'tt770\ttvMovie\tRegie Reihe - Der Fall\tRegie Reihe - Der Fall\t0\t2022\t\\N\t88\tCrime',
        'tt930\ttvSeries\tEine Serie\tEine Serie\t0\t2010\t\\N\t45\tDrama',
        'tt931\ttvEpisode\tEine Folge\tEine Folge\t0\t2010\t\\N\t45\tDrama',
    ],
    'ratings': ['tt700\t6.0\t10'], 'episode': ['tt931\ttt930\t1\t1'],
    'akas': ['tt710\t1\tNeu in unserer Familie - Ein Baby für alle\tDE\tde\t\\N\t\\N\t0',
             'tt730\t1\tDie Tote in den Dünen\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt770\tnm1\t\\N'], 'principals': ['tt931\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt770'],
}


class ReiheTitle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_v06340
        cls.tmp = tempfile.TemporaryDirectory()
        with mock.patch.object(test_v06340, 'ROWS', ROWS):
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def run_once(self, title, minutes=88, year=None, description='', topic='Reihe'):
        row = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': minutes * 60, 'description': description}
        meta = {'kind': 'movie', 'title': metadata.query_title(title)}
        if year:meta['year'] = year
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            rows = metadata.film_reihe_title_candidates(row, meta)
        judged = catalog.match_meta(meta, row)
        return rows, catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)

    def test_film_in_imdb_order_is_found(self):
        for title in ('Der Wikinger – Die Toten am Meer', 'Der Wikinger – Die Toten am Meer (2)', 'Die Toten am Meer: Der Wikinger'):
            rows, chosen = self.run_once(title, 88, 2022)
            self.assertEqual([r['reference_id'] for r in rows], ['tt701'], title)
            self.assertEqual((chosen or {}).get('reference_id'), 'tt701', title)
            self.assertEqual(rows[0]['reihe_title'], 'Die Toten am Meer - Der Wikinger')
        rows, chosen = self.run_once('Der Wikinger – Die Toten am Meer', 88)      # Sender nennt kein Jahr: Laufzeit belegt
        self.assertEqual([r['reference_id'] for r in rows], ['tt701'])

    def test_what_stays_open(self):
        for title, minutes, year, text in (
                ('Ein Baby für alle | Neu in unserer Familie (2)', 89, 2016, ''),     # Film heißt nur wie die Reihe = erster Teil
                ('Der Dänemark-Krimi: Die Tote in den Dünen', 88, 2026, ''),          # nur der Folgetitel trifft (fremder Film 1950)
                ('Der Fall – Alte Reihe', 88, 2022, ''),                              # Jahr weit weg
                ('Der Fall – Lange Reihe', 88, 2022, ''),                             # Laufzeit widerspricht
                ('Der Fall – Zwei Reihe', 88, 2022, ''),                              # zwei Filme
                ('Der Fall – Regie Reihe', 88, 2022, 'Ein Film von Hans Meier.'),     # Regie widerspricht
                ('Der Wikinger – Die Toten am Meer', 30, 2022, ''),                   # Beitrag
                ('Zwischen Kraut und Rüben – Die Dienstagsfrauen', 89, None, '')):    # IMDb ohne Laufzeit, Sender ohne Jahr
            rows, chosen = self.run_once(title, minutes, year, text)
            self.assertEqual((rows, chosen), ([], None), title)

    def test_same_year_stands_in_for_a_missing_imdb_runtime(self):
        rows, _ = self.run_once('Zwischen Kraut und Rüben – Die Dienstagsfrauen', 89, 2015)
        self.assertEqual([r['reference_id'] for r in rows], ['tt721'])

    def test_open_works_are_searched_once_and_rule_is_wired(self):
        imdb = [{'provider': 'IMDb Offline', 'kind': 'movie', 'reference_id': 'tt1'}]
        cases = (('Der Wikinger – Die Toten am Meer', [], 5280, 'review'), ('Erste Liebe – Klara Sonntag', imdb, 5280, 'review'),
                 ('Ohne Reihe', [], 5280, 'review'), ('Kurz – Die Reihe', [], 1200, 'review'), ('Fertig – Die Reihe', [], 5280, 'matched'))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                ids = {}
                for n, (title, sug, seconds, state) in enumerate(cases):
                    url = 'https://example.org/r%d.mp4' % n
                    catalog.ingest(c, [{'title': title, 'topic': 'Filme', 'duration': seconds, 'channel': 'ARD', 'description': 'x' * 80 + str(n),
                                        'url_video': url, 'timestamp': 1782086400 + n}])
                    wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                    m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0]);m['suggestions'] = sug
                    c.execute("UPDATE works SET meta=?,state=?,kind='movie',attempts=4,next_try=9e9 WHERE id=?", (json.dumps(m), state, wid))
                    ids[title] = wid
                # 0.6.356: auch mit IMDb-Film als Vorschlag (ein fremder Folgetitel-Film stand im Weg)
                self.assertEqual(sorted(catalog.reihe_title_works(c)), sorted([ids['Der Wikinger – Die Toten am Meer'], ids['Erste Liebe – Klara Sonntag']]))
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_reihe_title(svc), 0)      # ohne Archiv wartet der Lauf
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_reihe_title(svc), 2)
                self.assertEqual(catalog_service.Service.requeue_reihe_title(svc), 0)
            with db() as c:
                states = dict(c.execute('SELECT title,state FROM works'))
                self.assertEqual((states['Der Wikinger – Die Toten am Meer'], states['Erste Liebe – Klara Sonntag'], states['Ohne Reihe']), ('pending', 'pending', 'review'))
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_spelling();self.requeue_reihe_title();'), 2)
        self.assertIn('local=reihe_title_first(row,meta,local)', (Path(__file__).resolve().parents[1] / 'metadata.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
