"""0.6.333 (PROBE-06332-LAUFZEIT, am Mac von Hand eingeordnet): ein Dokumentarfilm in gekürzter Fernsehfassung ist
derselbe Film (Verhältnis 0,5–0,9, exakter Titel, genau ein gleichnamiger IMDb-Film, IMDb-Genre Documentary).
Gegenproben aus derselben Probe: Spielfilme ohne Jahr, Teile, Kurzfilme, Langfassungen und alles unter 0,5 bleiben offen."""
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
from test_diagnosis_fixes import database  # noqa: E402
from test_v06181_runtime import film, run  # noqa: E402

DOC = ['Documentary']


def doc(title, year, minutes, own, **kw):
    return film(title, year, minutes, own * 60, genres=kw.pop('genres', DOC), **kw)


class DocumentaryCut(unittest.TestCase):
    def test_shortened_documentaries_are_the_same_film(self):
        for title, own, year, minutes in (('Mein Körper, mein Kunstwerk', 53, 2019, 92), ('Tatort Matterhorn', 50, 2015, 90),
                                          ('Das innere Leuchten', 60, 2019, 95), ('Moria Six', 59, 2024, 82),
                                          ('Wie die Liebe geht', 90, 2024, 153), ('Mit wehenden Haaren gegen die Mullahs', 57, 2021, 94)):
            _, rows, chosen = run(title, own, [doc(title, year, minutes, own)])
            self.assertIsNotNone(chosen, title)
            self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt1', 'doku_fassung'), title)
        translated = run('Moria Six', 59, [doc('Moria Six', 2024, 82, 59, genres=['Dokumentation'])])[2]
        self.assertEqual(translated['runtime_explained'], 'doku_fassung')

    def test_feature_films_without_year_stay_open(self):
        for title, own, year, minutes, genres in (('Der Medicus', 91, 2013, 155, ['Adventure', 'Drama', 'History']),
                                                  ('Angriff aus der Tiefe', 84, 1977, 102, ['Action', 'Adventure']),
                                                  ('Das Glück am anderen Ende der Welt', 87, 2007, 180, ['Drama']),
                                                  ('Zum goldenen Ochsen', 96, 1958, 110, ['Comedy']), ('Ohne Genre', 60, 2019, 95, [])):
            _, rows, chosen = run(title, own, [doc(title, year, minutes, own, genres=genres)])
            self.assertIsNone(chosen, title)
            self.assertTrue(rows[0]['runtime_mismatch'], title)

    def test_ratio_limits(self):
        for own, minutes in ((44, 90), (41, 98), (72, 52), (91, 53), (170, 147)):          # unter 0,5 und Langfassungen
            self.assertIsNone(run('Halbe Hütte', own, [doc('Halbe Hütte', 2022, minutes, own)])[2], (own, minutes))
        self.assertIsNone(run('Höhenrausch', 29, [doc('Höhenrausch', 2023, 52, 29)])[2])   # unter 40 Minuten: nie

    def test_parts_short_films_and_title_parts_stay_open(self):
        for title in ('Outside - Kurzfilm', 'Die Nato – Teil 1', 'Die Nato (Kurzfassung)', 'Die Nato – Folge 2'):
            self.assertIsNone(run(title, 52, [doc('Die Nato', 2024, 90, 52)])[2], title)
        self.assertIsNone(run('Die Nato', 52, [doc('Die Nato', 2024, 90, 52, similarity=.9)])[2])
        self.assertIsNone(run('Die Nato', 52, [doc('Die Nato', 2024, 90, 52, title_part=True)])[2])

    def test_two_films_of_the_name_stay_open(self):
        rows = [doc('Return', 2025, 61, 50), doc('Return', 2011, 97, 50, ref='tt2', genres=['Drama'])]
        self.assertIsNone(run('Return', 50, rows)[2])
        both = [doc('Return', 2025, 61, 50), doc('Return', 2019, 70, 50, ref='tt2')]
        self.assertIsNone(run('Return', 50, both)[2])

    def test_only_works_already_filed_as_film(self):
        # 0.6.334: „unbekannt“ (Dokumentations-Rubrik, kein Filmhinweis) bleibt offen, bis eine eigene Probe vorliegt
        meta = {'kind': 'unknown', 'title': 'Geparden'}
        rows = catalog.runtime_explained(meta, {'title': 'Geparden', 'duration': 43 * 60}, [doc('Geparden', 1989, 60, 43)])
        self.assertTrue(rows[0]['runtime_mismatch'])
        self.assertNotIn('runtime_explained', rows[0])

    def test_year_of_the_work_must_not_contradict(self):
        self.assertIsNone(run('Moria Six', 59, [doc('Moria Six', 2024, 82, 59)], year=2019)[2])


class Requeue(unittest.TestCase):
    def test_open_films_with_only_the_runtime_objection_are_searched_once(self):
        def sug(issues, provider='IMDb Offline', kind='movie'):
            return {'provider': provider, 'kind': kind, 'reference_id': 'tt9', 'title': 'X', 'plausibility_issues': issues}
        cases = (('a', 'review', [sug(['Laufzeit widersprüchlich'])]), ('b', 'retry', [sug(['Laufzeit widersprüchlich'])]),
                 ('c', 'review', [sug(['Laufzeit widersprüchlich', 'Erscheinungsjahr widersprüchlich'])]),
                 ('d', 'review', [sug(['Laufzeit widersprüchlich'], provider='TMDB')]),
                 ('e', 'matched', [sug(['Laufzeit widersprüchlich'])]), ('f', 'review', []))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, state, suggestions in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, 'Film ' + wid, 'movie', json.dumps({'title': 'Film ' + wid, 'kind': 'movie', 'suggestions': suggestions}), state, wid))
                self.assertEqual(sorted(catalog.runtime_doc_works(c)), ['a', 'b'])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 0)   # ohne Archiv wartet der Lauf
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 2)
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 0)
            with db() as c:
                states = dict(c.execute('SELECT id,state FROM works'))
                self.assertEqual(catalog.get_state(c, 'runtime_doc_v06333')['requeued'], 2)
        self.assertEqual(states, {'a': 'pending', 'b': 'pending', 'c': 'review', 'd': 'review', 'e': 'matched', 'f': 'review'})

    def test_run_is_wired_next_to_the_other_runtime_runs(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_runtime_short();self.requeue_runtime_doc();'), 2)


if __name__ == '__main__':
    unittest.main()
