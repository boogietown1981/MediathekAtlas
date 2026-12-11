"""0.6.330 (Björns Nachtauftrag 8.12.; Stichprobe PROBE-06320-OFFENE-TITEL): weitere sichere Beschreibungs-Zusätze im
Film-Suchtitel und das einmalige Neu-Suchen. Gegenproben: echte Titel mit Strich, Jahr oder Klammer bleiben."""
import sqlite3
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

import catalog
import catalog_service
import metadata


class Tails(unittest.TestCase):
    CASES = {
        'Blindspot - Psychothriller, Deutschland 2024': ('Blindspot', 2024),
        'Engel unter Wasser - Ein Nordseekrimi, Deutschland 2014': ('Engel unter Wasser', 2014),
        'Steirerangst - Fernsehfilm Deutschland/Österreich 2023': ('Steirerangst', 2023),
        'Heinrich Vogeler – Maler, Genosse, Märtyrer - Dokudrama, 2022': ('Heinrich Vogeler – Maler, Genosse, Märtyrer', 2022),
        'Schritte in die Freiheit - Der irische Tanz - Dokumentarfillm von Ruán Magan, Großbritannien 2022': ('Schritte in die Freiheit - Der irische Tanz', 2022),
        'JD Vance - Der Mann nach Trump - Dokumentarfilm von Damien Pasinetti, Thomas Snégaroff,': ('JD Vance - Der Mann nach Trump', None),
        'Nachspiel - Abschied vom Fußball - und was dann? Dokumentarfilm von Christoph Hübner und Gabriele Voss': ('Nachspiel - Abschied vom Fußball - und was dann?', None),
        'Mordshunger - Verbrechen und andere Delikatessen: Der Heiler (2/4) (S2016/E05)': ('Mordshunger - Verbrechen und andere Delikatessen: Der Heiler', None),
        'Entführt (1/2) - Zweiteiliger Thriller - hochklassig besetzt': ('Entführt', None),
        "Pakt der Wölfe - Director's Cut": ('Pakt der Wölfe', None),
    }

    def test_descriptions_leave_the_search_title(self):
        for raw, (query, year) in self.CASES.items():
            self.assertEqual(metadata.query_title(raw), query, raw)
            self.assertTrue(metadata.query_noise_v06330(raw), raw)
            if year:
                self.assertEqual(metadata.film_suffix_year(raw), year, raw)

    def test_real_titles_stay(self):
        for raw in ('Thriller - Drama', 'Der Spitzel und die Chaoten – Die Zürcher Jugendbewegung 1980', 'Berlin - Ecke Schönhauser',
                    'Titel - (Teil 2)', 'Kommissar X - Drei gelbe Katzen', 'Deutschland 83', 'Sommer 1943 - Das Ende der Unschuld',
                    'Olympia 1936 - Der verratene Traum', 'Mein Film 2020', 'Die Misswahl (Missbehaviour)', 'DOM (Zuhause auf Russisch)',
                    'Maria Wern, Kripo Gotland - Sommerrausch', 'Ein starkes Team | Tödliche Seilschaften',
                    'Geschäft mit dem Tod | Der Bremerhaven-Krimi'):       # Reihe hinter dem Strich bleibt (0.6.322)
            self.assertEqual(metadata.query_title(raw), raw, raw)
            self.assertFalse(metadata.query_noise_v06330(raw), raw)
            self.assertIsNone(metadata.film_suffix_year(raw), raw)

    def test_arte_original_title_stays_for_the_double_title_rule(self):
        raw = "Bez tchu - (Hors d'haleine) (Originalversion mit Untertitel)"
        self.assertTrue(metadata.double_title_shape(raw))                       # 0.6.323 prüft beide Teile gegeneinander
        self.assertFalse(metadata.query_noise_v06330(raw))

    def test_titles_searched_without_the_tail_before_are_not_searched_again(self):
        for raw in ('Auf eigenes Risiko - Spielfilm, USA 2014', 'Das blaue Wunder - Komödie, Deutschland 2003',
                    'Die schwarze Spinne – (Audiodeskription)', 'Erde - Dokumentarfilm von Nikolaus Geyrhalter,'):
            self.assertFalse(metadata.query_noise_v06330(raw), raw)

    def test_search_revision(self):
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06330')   # 0.6.340: v06340 (Regie-Abgleich am Kandidaten)


class Requeue(unittest.TestCase):
    def test_open_films_are_searched_again_once(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)

        @contextmanager
        def db():
            c = sqlite3.connect(root / 'catalog.db');c.row_factory = sqlite3.Row
            try:
                with c:yield c
            finally:c.close()
        titles = ('Blindspot - Psychothriller, Deutschland 2024', 'Ein ganz normaler Film', 'Zero - Fernsehfilm, Deutschland 2020')
        with db() as c:
            catalog.initialize(c)
            catalog.ingest(c, [{'title': t, 'topic': 'Fernsehfilm', 'description': 'x', 'duration': 5340, 'channel': '3Sat',
                                'url_video': 'https://example.org/%d.mp4' % i} for i, t in enumerate(titles)])
            c.execute("UPDATE works SET kind='movie',state='review',attempts=5,next_try=9e9")
            c.execute("UPDATE works SET state='matched' WHERE title LIKE 'Zero%'")           # Zugeordnetes bleibt unberührt
            for key in ('query_noise_v06322', 'query_noise_v06323', 'duplicate_provider_v06326'):
                catalog.set_state(c, key, True)
        svc = catalog_service.Service(db, lambda: {}, threading.Event(), root)
        self.assertEqual(svc.requeue_query_noise_v06322(), 1)                                 # Kette endet im neuen Lauf
        self.assertEqual(svc.requeue_query_noise_v06322(), 0)
        with db() as c:
            states = {r['title']: (r['state'], r['attempts']) for r in c.execute('SELECT title,state,attempts FROM works')}
            self.assertEqual(catalog.get_state(c, 'query_noise_v06330')['requeued'], 1)
        self.assertEqual(states[titles[0]], ('pending', 0))
        self.assertEqual(states[titles[1]], ('review', 5))
        self.assertEqual(states[titles[2]][0], 'matched')


class NetzkinoColumnRace(unittest.TestCase):
    def test_existing_column_is_no_error(self):
        import netzkino
        source = Path(netzkino.__file__).read_text(encoding='utf-8')
        block = source[source.index("db.execute('ALTER TABLE netzkino_catalog ADD COLUMN '+column+' '+spec)") - 120:][:420]
        self.assertIn('try:', block)
        self.assertIn("if 'duplicate column' not in str(e).lower():", block)


if __name__ == '__main__':
    unittest.main()
