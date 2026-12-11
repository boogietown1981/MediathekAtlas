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
import matching  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06181_runtime import film, run  # noqa: E402

DOC = ['Documentary']


def doc(title, year, minutes, own, **kw):
    return film(title, year, minutes, own * 60, imdb_genres=kw.pop('genres', DOC), **kw)


class DocumentaryCut(unittest.TestCase):
    def test_shortened_documentaries_are_the_same_film(self):
        for title, own, year, minutes in (('Mein Körper, mein Kunstwerk', 53, 2019, 92), ('Tatort Matterhorn', 50, 2015, 90),
                                          ('Das innere Leuchten', 60, 2019, 95), ('Moria Six', 59, 2024, 82),
                                          ('Wie die Liebe geht', 90, 2024, 153), ('Mit wehenden Haaren gegen die Mullahs', 57, 2021, 94)):
            _, rows, chosen = run(title, own, [doc(title, year, minutes, own)])
            self.assertIsNotNone(chosen, title)
            self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt1', 'doku_fassung'), title)

    def test_genre_counts_only_from_the_imdb_entry(self):
        # 0.6.335 (PROBE-06334): „Dokumentation“ aus Senderangaben ist kein Beleg – Geparden ≠ Disney „Cheetah“
        for genres in (['Dokumentation'], ['Documentary']):
            row = film('Geparden', 1989, 84, 59 * 60, genres=genres, genre_source='Sender (abgeleitet)')
            self.assertIsNone(run('Geparden', 59, [row])[2], genres)
        self.assertIsNone(run('Moria Six', 59, [doc('Moria Six', 2024, 82, 59, genres=['Dokumentation'])])[2])

    def test_feature_films_without_year_stay_open(self):
        for title, own, year, minutes, genres in (('Der Medicus', 91, 2013, 155, ['Adventure', 'Drama', 'History']),
                                                  ('Angriff aus der Tiefe', 84, 1977, 102, ['Action', 'Adventure']),
                                                  ('Das Glück am anderen Ende der Welt', 87, 2007, 180, ['Drama']),
                                                  ('Zum goldenen Ochsen', 96, 1958, 110, ['Comedy']), ('Ohne Genre', 60, 2019, 95, [])):
            _, rows, chosen = run(title, own, [doc(title, year, minutes, own, genres=genres)])
            self.assertIsNone(chosen, title)
            self.assertTrue(rows[0]['runtime_mismatch'], title)

    def test_ratio_limits(self):
        for own, minutes in ((44, 90), (41, 98), (72, 52), (91, 53), (120, 90), (47, 100)):  # unter 0,5 und über 1,25
            self.assertIsNone(run('Halbe Hütte', own, [doc('Halbe Hütte', 2022, minutes, own)])[2], (own, minutes))

    def test_long_version_of_a_documentary(self):
        # 0.6.335: ARTE zeigt 52 min, IMDb führt 43–44 (22 von 22 mit Documentary derselbe Film)
        # 0.6.346 (BEFUND-06345 H2): nur mit Sendedatum und einem Film der letzten zehn Jahre davor
        def aired(title, own, cands, year):
            import calendar
            meta = catalog.match_meta({'kind': 'movie', 'title': title}, {'title': title})
            source = {'title': title, 'duration': own * 60, 'timestamp': calendar.timegm((year, 6, 1, 0, 0, 0)) if year else None}
            return matching.choose(meta, catalog.runtime_explained(meta, source, cands))
        chosen = aired('Die Küste der Wale', 52, [doc('Die Küste der Wale', 2021, 44, 52)], 2026)
        self.assertEqual(chosen['runtime_explained'], 'doku_langfassung')
        self.assertIsNone(aired('Die Küste der Wale', 52, [doc('Die Küste der Wale', 2021, 44, 52)], None))        # ohne Sendedatum
        self.assertIsNone(aired('Elizabeth Taylor', 51, [doc('Elizabeth Taylor', 1996, 43, 51)], 2026))            # alte gleichnamige Doku
        self.assertIsNotNone(aired('Elizabeth Taylor', 51, [doc('Elizabeth Taylor', 2016, 43, 51)], 2026))
        self.assertIsNotNone(aired('Vorab', 51, [doc('Vorab', 2027, 43, 51)], 2026))                               # IMDb-Jahr = Folgejahr
        self.assertIsNone(aired('Vorab', 51, [doc('Vorab', 2029, 43, 51)], 2026))
        # die gekürzte Fassung braucht kein Sendedatum (unverändert)
        self.assertIsNotNone(aired('Moria Six', 59, [doc('Moria Six', 2024, 82, 59)], None))
        self.assertIsNone(run('Befreiung', 52, [doc('Befreiung', 2019, 44, 52, genres=['Drama'])])[2])
        self.assertIsNone(run('Apocalypse Now - Final Cut', 170, [doc('Apocalypse Now - Final Cut', 1979, 147, 170, genres=['Drama', 'War'])])[2])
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

    def test_unknown_works_with_imdb_documentary(self):
        # 0.6.335 (PROBE-06334-LAUFZEIT-UNBEKANNT: 37 von 37 derselbe Film); ohne IMDb-Documentary bleibt es offen
        def unknown(title, own, row):
            meta = {'kind': 'unknown', 'title': title}
            rows = catalog.runtime_explained(meta, {'title': title, 'duration': own * 60}, [row])
            return rows[0], matching.choose(meta, rows)
        row, chosen = unknown('Wildes Österreich: Vom Bergbach zur Donau', 44, doc('Wildes Österreich: Vom Bergbach zur Donau', 2018, 86, 44))
        self.assertEqual((row.get('runtime_explained'), chosen and chosen['reference_id']), ('doku_fassung', 'tt1'))
        for title, own, year, minutes, genres in (('Geparden', 43, 1989, 84, ['Adventure', 'Family']), ('Turbulencia', 60, 1997, 100, ['Action']),
                                                  ('Großstadtspatzen', 43, 1926, 60, ['Drama']), ('Die Reise', 45, 1986, 84, [])):
            row, chosen = unknown(title, own, doc(title, year, minutes, own, genres=genres))
            self.assertTrue(row['runtime_mismatch'], title)
            self.assertIsNone(chosen, title)
        row, chosen = unknown('Die Wiese', 43, doc('Die Wiese', 2019, 93, 43))               # unter 0,5: nie
        self.assertIsNone(chosen)

    def test_year_of_the_work_must_not_contradict(self):
        self.assertIsNone(run('Moria Six', 59, [doc('Moria Six', 2024, 82, 59)], year=2019)[2])


class Requeue(unittest.TestCase):
    def test_open_films_with_only_the_runtime_objection_are_searched_once(self):
        def sug(issues, provider='IMDb Offline', kind='movie'):
            return {'provider': provider, 'kind': kind, 'reference_id': 'tt9', 'title': 'X', 'plausibility_issues': issues}
        cases = (('a', 'review', [sug(['Laufzeit widersprüchlich'])]), ('b', 'retry', [sug(['Laufzeit widersprüchlich'])]),
                 ('c', 'review', [sug(['Laufzeit widersprüchlich', 'Erscheinungsjahr widersprüchlich'])]),
                 ('d', 'review', [sug(['Laufzeit widersprüchlich'], provider='TMDB')]),
                 ('e', 'matched', [sug(['Laufzeit widersprüchlich'])]), ('f', 'review', []), ('u', 'review', [sug(['Laufzeit widersprüchlich'])]))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, state, suggestions in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, 'Film ' + wid, 'unknown' if wid == 'u' else 'movie', json.dumps({'title': 'Film ' + wid, 'kind': 'movie', 'suggestions': suggestions}), state, wid))
                    # 0.6.348 (BEFUND-06347 H2): Neu-Suchen reihen nur Werke mit aktivem Angebot ein
                    c.execute("INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,'{}',1)", ('o' + wid, wid))
                self.assertEqual(sorted(catalog.runtime_doc_works(c)), ['a', 'b'])
                self.assertEqual(sorted(catalog.runtime_doc_works(c, ('movie', 'unknown'))), ['a', 'b', 'u'])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 0)   # ohne Archiv wartet der Lauf
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 3)
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 0)
            with db() as c:
                states = dict(c.execute('SELECT id,state FROM works'))
                self.assertEqual(catalog.get_state(c, 'runtime_doc_v06333')['requeued'], 3)
                self.assertEqual(catalog.get_state(c, 'runtime_doc_v06335')['requeued'], 3)
        self.assertEqual(states, {'a': 'pending', 'b': 'pending', 'c': 'review', 'd': 'review', 'e': 'matched', 'f': 'review', 'u': 'pending'})

    def test_device_after_06334_runs_once_more(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES('u','X','unknown',?,'review','u',5,9e9)",
                          (json.dumps({'title': 'X', 'kind': 'unknown', 'suggestions': [{'provider': 'IMDb Offline', 'kind': 'movie',
                                       'plausibility_issues': ['Laufzeit widersprüchlich']}]}),))
                c.execute("INSERT INTO offers(id,work_id,payload,active) VALUES('ou','u','{}',1)")   # 0.6.348: nur mit aktivem Angebot
                catalog.set_state(c, 'runtime_doc_v06333', {'requeued': 47, 'at': 1})
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 1)
                self.assertEqual(catalog_service.Service.requeue_runtime_doc(svc), 0)
            with db() as c:
                self.assertEqual(catalog.get_state(c, 'runtime_doc_v06333')['requeued'], 47)   # alter Merker bleibt

    def test_run_is_wired_next_to_the_other_runtime_runs(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_runtime_short();self.requeue_runtime_doc();'), 2)


if __name__ == '__main__':
    unittest.main()
