"""0.6.344 (PROBE-06344-OFFENE-GRUENDE, am Mac von Hand): Kurzfilm mit Produktionsjahr des Senders, Datenbank nennt das
Folgejahr (9 von 12 derselbe Film). Gegenproben: anderes Jahr, kein „Kurzfilm“, Laufzeit passt nicht, Clip, langer Film,
zweiter Kandidat mit Senderjahr, zwei verschiedene Filme des Folgejahrs."""
import json
import sys
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import threading
from unittest import mock
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
import catalog_service  # noqa: E402
import matching  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_diagnosis_fixes import database  # noqa: E402


def cand(year, provider='TMDB', title='Affenmädchen', **extra):
    return dict({'kind': 'movie', 'provider': provider, 'reference_id': '%s-%s' % (provider, year), 'title': title, 'year': year,
                 'similarity': 1.0, 'confidence': 'high', 'runtime_agrees': True, 'runtime_mismatch': False, 'year_mismatch': True,
                 'source_duration_seconds': 1380}, **extra)


class ShortFilmYear(unittest.TestCase):
    SOURCE = {'title': 'Affenmädchen - Kurzfilm, Deutschland 2020', 'topic': 'Spielfilm', 'channel': '3Sat', 'duration': 1380}

    def run_once(self, rows, source=None, kind='movie'):
        source = source or self.SOURCE
        judged = catalog.match_meta({'kind': kind, 'title': 'Affenmädchen'}, source)
        rows = catalog.short_film_year(judged, source, rows)
        return judged, rows, catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)

    def test_following_year_is_the_same_short_film(self):
        judged, rows, chosen = self.run_once([cand(2021)])
        self.assertEqual(judged['year'], 2020)
        self.assertEqual((chosen['reference_id'], chosen['year_explained']), ('TMDB-2021', 'kurzfilm'))
        judged, rows, chosen = self.run_once([cand(2021)], kind='unknown')
        self.assertEqual(chosen['year_explained'], 'kurzfilm')
        # ohne die Regel bleibt er offen
        self.assertIn('Erscheinungsjahr widersprüchlich', matching.issues(judged, cand(2021)))

    def test_same_film_at_two_providers_counts_once(self):
        judged, rows, chosen = self.run_once([cand(2021), cand(2021, provider='IMDb Offline')])
        self.assertTrue(all(r.get('year_explained') == 'kurzfilm' for r in rows))
        self.assertIsNotNone(chosen)

    def test_counter_examples_stay_open(self):
        cases = {
            'Schabernack 1936': ([cand(1936)], None),
            'Vorjahr': ([cand(2019)], None),
            'zwei Jahre': ([cand(2022)], None),
            'Laufzeit passt nicht': ([cand(2021, runtime_agrees=False, runtime_mismatch=True)], None),
            'Laufzeit unbekannt': ([cand(2021, runtime_agrees=False)], None),
            'Titel nur ähnlich': ([cand(2021, similarity=.9)], None),
            'Titelteil': ([cand(2021, title_part=True)], None),
            'Regie widerspricht': ([cand(2021, director_agrees=False)], None),
            'zwei verschiedene Filme 2021': ([cand(2021), cand(2021, title='Affenmädchen 2', reference_id='x')], None),
            'zwei Einträge desselben Anbieters': ([cand(2021), cand(2021, reference_id='y')], None),
            'kein Kurzfilm genannt': ([cand(2021)], dict(self.SOURCE, title='Affenmädchen - Spielfilm, Deutschland 2020')),
            'Clip': ([cand(2021)], dict(self.SOURCE, duration=300)),
            'lang': ([cand(2021)], dict(self.SOURCE, duration=50 * 60)),
        }
        for name, (rows, source) in cases.items():
            judged, out, chosen = self.run_once(rows, source)
            self.assertTrue(all('year_explained' not in r for r in out), name)
            self.assertIsNone(chosen, name)

    def test_candidate_of_the_broadcasters_year_decides_as_before(self):
        judged, rows, chosen = self.run_once([cand(2021), cand(2020, provider='IMDb Offline', year_mismatch=False)])
        self.assertTrue(all('year_explained' not in r for r in rows))
        self.assertEqual(chosen['reference_id'], 'IMDb Offline-2020')

    def test_series_and_other_kinds_untouched(self):
        rows = [cand(2021)]
        self.assertIs(catalog.short_film_year({'kind': 'series', 'title': 'A', 'year': 2020}, self.SOURCE, rows), rows)

    def test_open_short_films_are_searched_once(self):
        title = 'Affenmädchen - Kurzfilm, Deutschland 2020'
        cases = (('a', 'review', [cand(2021)], title, 1, 1380), ('b', 'review', [cand(1936)], title, 1, 1380),
                 ('c', 'review', [cand(2021)], 'Affenmädchen - Spielfilm, Deutschland 2020', 1, 1380),
                 ('d', 'review', [cand(2021)], title, 0, 1380), ('e', 'matched', [cand(2021)], title, 1, 1380),
                 ('f', 'retry', [cand(2021)], title, 1, 1380))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, state, sug, text, active, seconds in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, 'Affenmädchen', 'movie', json.dumps({'title': 'Affenmädchen', 'kind': 'movie', 'suggestions': sug}), state, wid))
                    c.execute('INSERT INTO offers(id,work_id,payload,rank,seen,active) VALUES(?,?,?,1,0,?)',
                              ('o' + wid, wid, json.dumps({'title': text, 'channel': '3Sat', 'duration': seconds}), active))
                self.assertEqual(sorted(catalog.short_film_works(c)), ['a', 'f'])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            self.assertEqual(catalog_service.Service.requeue_short_film(svc), 2)
            self.assertEqual(catalog_service.Service.requeue_short_film(svc), 0)
            with db() as c:
                self.assertEqual(dict(c.execute('SELECT id,state FROM works')),
                                 {'a': 'pending', 'b': 'review', 'c': 'review', 'd': 'review', 'e': 'matched', 'f': 'pending'})

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.short_film_year(judged', src)
        self.assertEqual(src.count('self.requeue_director();self.requeue_short_film();self.requeue_director_part();'), 2)


ROWS = {
    'basics': [
        'tt900\tmovie\tBerlin Bouncer\tBerlin Bouncer\t0\t2019\t\\N\t87\tDocumentary',
        'tt910\tmovie\tDie Macht der Nacht\tDie Macht der Nacht\t0\t1960\t\\N\t90\tDrama',
        'tt920\tmovie\tZwei Treffer\tZwei Treffer\t0\t2019\t\\N\t87\tDocumentary',
        'tt921\tmovie\tZweiter Teil\tZweiter Teil\t0\t2018\t\\N\t87\tDocumentary',
        'tt930\ttvSeries\tEine Serie\tEine Serie\t0\t2010\t\\N\t45\tDrama',
        'tt931\ttvEpisode\tEine Folge\tEine Folge\t0\t2010\t\\N\t45\tDrama',
    ],
    'ratings': ['tt900\t6.0\t10'],
    'episode': ['tt931\ttt930\t1\t1'],
    'akas': ['tt900\t1\tBerlin Bouncer\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt900\tnm1\t\\N', 'tt910\tnm2\t\\N', 'tt920\tnm1\t\\N', 'tt921\tnm1\t\\N'],
    'principals': ['tt931\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tDavid Dietl\t\\N\t\\N\tdirector\ttt900', 'nm2\tErika Mustermann\t\\N\t\\N\tdirector\ttt910'],
}


class TitlePartWithDirector(unittest.TestCase):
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

    def run_once(self, title, minutes, description=''):
        row = {'title': title, 'topic': 'Dokumentarfilmzeit', 'channel': '3Sat', 'duration': minutes * 60, 'description': description}
        meta = {'kind': 'movie', 'title': metadata.query_title(title)}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            rows = metadata.film_part_director_candidates(row, meta)
        judged = catalog.match_meta(meta, row)
        rows = catalog.film_named_series(judged, row, catalog.director_explained(judged, row, catalog.runtime_explained(judged, row, rows)))
        return rows, catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)

    def test_title_part_and_director_find_the_film(self):
        rows, chosen = self.run_once('Berlin Bouncer - Die Macht der Nacht - Dokumentarfilm von David Dietl, Deutschland 2021', 85)
        self.assertEqual([r['reference_id'] for r in rows], ['tt900'])
        self.assertEqual((chosen['reference_id'], chosen['title_part'], chosen.get('year_explained')), ('tt900', 'Berlin Bouncer', 'regie'))
        # Fernsehfassung 52/87: Titelteil UND abweichende Länge – bleibt ein Vorschlag (bewusst vorsichtig)
        rows, chosen = self.run_once('Berlin Bouncer - Die Macht der Nacht - Dokumentarfilm von David Dietl, Deutschland 2021', 52)
        self.assertEqual(([r['reference_id'] for r in rows], rows[0]['confidence'], chosen), (['tt900'], 'possible', None))

    def test_a_part_alone_proves_nothing(self):
        for title, minutes, text in (('Berlin Bouncer - Die Macht der Nacht', 85, 'Ein Dokumentarfilm.'),                # keine Regie genannt
                                     ('Berlin Bouncer - Die Macht der Nacht - Dokumentarfilm von Hans Meier', 85, ''),   # andere Regie
                                     ('Berlin Bouncer - Die Macht der Nacht - Dokumentarfilm von David Dietl', 30, ''),  # Beitrag
                                     ('Zwei Treffer - Zweiter Teil - Dokumentarfilm von David Dietl', 85, '')):          # zwei Filme derselben Regie
            rows, chosen = self.run_once(title, minutes, text)
            self.assertEqual((rows, chosen), ([], None), title)

    def test_open_works_are_searched_once(self):
        title = 'Berlin Bouncer - Die Macht der Nacht - Dokumentarfilm von David Dietl, Deutschland 2021'
        imdb = [{'provider': 'IMDb Offline', 'kind': 'movie', 'reference_id': 'tt1'}]
        cases = (('a', 'review', [], title, 1, 5100), ('b', 'review', imdb, title, 1, 5100), ('c', 'review', [], 'Berlin Bouncer', 1, 5100),
                 ('d', 'review', [], title, 0, 5100), ('e', 'review', [], title, 1, 1200), ('f', 'matched', [], title, 1, 5100),
                 ('g', 'retry', [], 'Berlin Bouncer - Die Macht der Nacht', 1, 5100))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, state, sug, text, active, seconds in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, text, 'movie', json.dumps({'title': text, 'kind': 'movie', 'suggestions': sug}), state, wid))
                    c.execute('INSERT INTO offers(id,work_id,payload,rank,seen,active) VALUES(?,?,?,1,0,?)',
                              ('o' + wid, wid, json.dumps({'title': text, 'channel': '3Sat', 'duration': seconds}), active))
                self.assertEqual(catalog.director_part_works(c), ['a'])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_director_part(svc), 0)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_director_part(svc), 1)
                self.assertEqual(catalog_service.Service.requeue_director_part(svc), 0)

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'metadata.py').read_text(encoding='utf-8')
        self.assertIn('local.extend(film_part_director_candidates(row,meta))', src)
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06344')


if __name__ == '__main__':
    unittest.main()
