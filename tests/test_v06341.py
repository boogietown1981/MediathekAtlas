"""0.6.341 (BEFUND-06340, Mac): H1 – „Film von <Name>“ und eine gleichnamige Serie ohne bestätigte Folge (PHOENIX „Sydney“
→ US-Sitcom): das Einzelwerk bleibt offen. H2 – die Regie stimmt, das Jahr des Senders weicht ab (Hirschfeld, Der
Wettbewerb): die Regie erklärt das Jahr. H3 – die einmalige Neu-Suche nimmt nur Werke mit aktivem Angebot.
Gegenproben: „Regie:“ ohne „Film von“, Sendung des Senders (Thema = Serienname), Film des Senderjahres ohne Widerspruch."""
import json
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402
import test_v06340  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

ROWS = {
    'basics': [
        'tt600\ttvSeries\tSydney\tSydney\t0\t1990\t1990\t30\tComedy',
        'tt601\ttvEpisode\tPilot\tPilot\t0\t1990\t\\N\t30\tComedy',
        'tt610\tmovie\tSydney\tSydney\t0\t1996\t\\N\t102\tDrama',
        'tt700\tmovie\tDer Wettbewerb\tDer Wettbewerb\t0\t2011\t\\N\t88\tDocumentary',
        'tt710\tmovie\tHirschfeld\tHirschfeld\t0\t2019\t\\N\t90\tDocumentary',
        'tt720\tmovie\tZwei Jahre\tZwei Jahre\t0\t2011\t\\N\t90\tDrama',
        'tt721\tmovie\tZwei Jahre\tZwei Jahre\t0\t2015\t\\N\t90\tDrama',
        'tt800\ttvSeries\tPumas\tPumas\t0\t2021\t\\N\t30\tComedy',
        'tt801\tmovie\tPumas\tPumas\t0\t\\N\t\\N\t\\N\tComedy,Romance',
        'tt810\ttvMovie\tOhne Dauer\tOhne Dauer\t0\t2011\t\\N\t\\N\tDrama',
        'tt820\tmovie\tLeerer Film\tLeerer Film\t0\t\\N\t\\N\t\\N\tDrama',
        'tt840\tmovie\tHelden der Meere\tHeroes of the Sea\t0\t2022\t\\N\t73\tDocumentary',
        'tt830\tmovie\tGegner\tGegner\t0\t1950\t\\N\t90\tDrama',
        'tt831\tmovie\tGegner\tGegner\t0\t2001\t\\N\t\\N\tDocumentary',
    ],
    'ratings': ['tt600\t6.0\t10'],
    'episode': ['tt601\ttt600\t1\t1'],
    'akas': ['tt600\t1\tSydney\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt610\tnm1\t\\N', 'tt700\tnm2\t\\N', 'tt710\tnm3\t\\N', 'tt720\tnm2\t\\N', 'tt721\t\\N\t\\N', 'tt810\tnm2\t\\N', 'tt830\tnm1\t\\N', 'tt840\tnm2\tnm3'],
    'principals': ['tt601\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tPaul Thomas Anderson\t\\N\t\\N\tdirector\ttt610', 'nm2\tMarkus Imhoof\t\\N\t\\N\tdirector\ttt700',
               'nm3\tStina Werenfels\t\\N\t\\N\tdirector\ttt710'],
}


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with unittest.mock.patch.object(test_v06340, 'ROWS', ROWS):
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def run_once(self, title, minutes, description, kind='unknown', topic='Dokumentation', name=None):
        row = {'title': title, 'topic': topic, 'duration': minutes * 60, 'description': description, 'channel': 'PHOENIX'}
        meta = {'kind': kind, 'title': name or metadata.query_title(title)}
        year = metadata.film_suffix_year(title)
        if year:meta['year'] = year
        rows = self.archive.candidates(row, meta)
        judged = catalog.match_meta(meta, row)
        rows = catalog.runtime_explained(judged, row, rows)
        rows = catalog.director_explained(judged, row, rows)
        rows = catalog.film_named_series(judged, row, rows)
        return judged, rows, catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)

    # H1
    def test_film_von_is_not_the_series_of_the_same_name(self):
        judged, rows, chosen = self.run_once('Sydney', 43, 'Die Metropole am Pazifik. Film von Cameron Bennett')
        series = next(r for r in rows if r['reference_id'] == 'tt600')
        self.assertIn(matching.FILM_NOT_SERIES_ISSUE, matching.issues(judged, series))
        self.assertIn(matching.FILM_NOT_SERIES_ISSUE, matching.issues(judged, series, work_only=True))
        self.assertIsNone(chosen)

    def test_without_film_von_the_series_is_judged_as_before(self):
        for text in ('Die Metropole am Pazifik.', 'Regie: Cameron Bennett'):
            judged, rows, chosen = self.run_once('Sydney', 43, text)
            series = next(r for r in rows if r['reference_id'] == 'tt600')
            self.assertNotIn('film_director_named', series, text)
            self.assertNotIn(matching.FILM_NOT_SERIES_ISSUE, matching.issues(judged, series))

    def test_the_broadcasters_own_programme_keeps_its_series(self):
        # Thema = Serienname, Videotitel die Folge: „Film von …“ steht dort bei jeder Folge
        judged, rows, chosen = self.run_once('Hafenrundfahrt', 43, 'Film von Cameron Bennett', topic='Sydney', name='Sydney')
        self.assertTrue(all('film_director_named' not in r for r in rows))
        # Werk ist schon Serie: unberührt
        row = {'title': 'Sydney', 'topic': 'Doku', 'description': 'Film von Cameron Bennett', 'duration': 2580}
        rows = catalog.film_named_series({'kind': 'series', 'title': 'Sydney'}, row, [{'kind': 'series', 'title': 'Sydney'}])
        self.assertNotIn('film_director_named', rows[0])
        # bestätigte Folge: unberührt
        rows = catalog.film_named_series({'kind': 'unknown', 'title': 'Sydney'}, row, [{'kind': 'series', 'title': 'Sydney', 'episode_verified': True}])
        self.assertNotIn('film_director_named', rows[0])

    # H2
    def test_agreeing_director_explains_the_year(self):
        judged, rows, chosen = self.run_once('Der Wettbewerb - Dokumentarfilm, Schweiz 2014', 88, 'Film von Markus Imhoof', kind='movie')
        self.assertEqual((chosen['reference_id'], chosen.get('year_explained')), ('tt700', 'regie'))
        judged, rows, chosen = self.run_once('Hirschfeld - Dokumentarfilm, Deutschland 2023', 51, 'Film von Stina Werenfels', kind='movie')
        self.assertEqual((chosen['reference_id'], chosen.get('year_explained'), chosen.get('runtime_explained')), ('tt710', 'regie', 'regie'))

    def test_year_stays_a_contradiction_without_the_director(self):
        for text in ('Ein Dokumentarfilm.', 'Film von Erika Mustermann'):
            judged, rows, chosen = self.run_once('Der Wettbewerb - Dokumentarfilm, Schweiz 2014', 88, text, kind='movie')
            self.assertIsNone(chosen, text)
        judged, rows, chosen = self.run_once('Der Wettbewerb - Dokumentarfilm, Schweiz 2014', 12, 'Film von Markus Imhoof', kind='movie')
        self.assertIsNone(chosen)                                                       # Beitrag, kein Film

    def test_a_film_of_the_broadcasters_year_without_contradiction_wins_the_doubt(self):
        # tt720 (2011, Regie stimmt) und tt721 (2015, IMDb ohne Regie): der Sender nennt 2015 – offen lassen
        judged, rows, chosen = self.run_once('Zwei Jahre - Spielfilm, Schweiz 2015', 90, 'Film von Markus Imhoof', kind='movie')
        self.assertNotIn('year_explained', next(r for r in rows if r['reference_id'] == 'tt720'))
        self.assertTrue(chosen is None or chosen['reference_id'] == 'tt721')

    # 0.6.342 (BEFUND-06341)
    def test_empty_film_does_not_win_when_the_series_falls_away(self):
        judged, rows, chosen = self.run_once('Pumas', 42, 'Film von René Araneda und Justin Lubke, ZDF/arte 2020')
        film = next(r for r in rows if r['reference_id'] == 'tt801')
        self.assertIn(matching.FILM_UNPROVEN_ISSUE, matching.issues(judged, film, work_only=True))
        self.assertIsNone(chosen)
        judged, rows, chosen = self.run_once('Leerer Film', 42, 'Film von René Araneda')          # auch ohne Gegner
        self.assertIsNone(chosen)
        judged, rows, chosen = self.run_once('Leerer Film', 42, 'Eine Dokumentation.')            # ohne „Film von“: wie bisher
        self.assertNotIn('film_unproven', rows[0])

    def test_film_left_after_a_director_contradiction_needs_proof(self):
        # tt830 (1950) fällt über die Regie weg; tt831 (2001, ohne Laufzeit und Regie) bleibt nicht allein Sieger
        judged, rows, chosen = self.run_once('Gegner', 45, 'Film von Erika Mustermann')
        self.assertIsNone(chosen)
        # mit dem Jahr des Senders ist tt831 belegt
        judged, rows, chosen = self.run_once('Gegner - Dokumentarfilm, Deutschland 2001', 45, 'Film von Erika Mustermann', kind='movie')
        self.assertNotIn('film_unproven', next(r for r in rows if r['reference_id'] == 'tt831'))

    def test_series_and_episode_in_the_title_keeps_the_series(self):
        judged, rows, chosen = self.run_once('Sydney – Hafenrundfahrt', 43, 'Film von Cameron Bennett', name='Sydney')
        self.assertTrue(all('film_director_named' not in r for r in rows))

    def test_director_and_one_year_suffice_without_imdb_runtime(self):
        judged, rows, chosen = self.run_once('Ohne Dauer - Fernsehfilm, Österreich 2012', 88, 'Regie: Markus Imhoof', kind='movie')
        self.assertEqual((chosen['reference_id'], chosen.get('year_explained')), ('tt810', 'regie'))
        judged, rows, chosen = self.run_once('Ohne Dauer - Fernsehfilm, Österreich 2014', 88, 'Regie: Markus Imhoof', kind='movie')
        self.assertIsNone(chosen)

    # 0.6.343 (BEFUND-06342 H1)
    def test_author_named_as_film_von_is_no_contradiction(self):
        self.assertEqual(self.archive.writers('tt840'), ['Stina Werenfels'])
        judged, rows, chosen = self.run_once('Helden der Meere', 72, 'Film von Stina Werenfels')      # bei IMDb das Buch
        self.assertNotIn('director_agrees', rows[0])
        self.assertEqual(chosen['reference_id'], 'tt840')
        judged, rows, chosen = self.run_once('Helden der Meere', 72, 'Film von Erika Mustermann')     # weder Regie noch Buch
        self.assertIs(rows[0]['director_agrees'], False)
        self.assertIsNone(chosen)

    # H3
    def test_requeue_needs_an_active_offer(self):
        sug = [{'provider': 'IMDb Offline', 'kind': 'movie', 'reference_id': 'tt100'}]
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, active in (('a', 1), ('b', 0)):
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, 'Film', 'movie', json.dumps({'title': 'Film', 'kind': 'movie', 'suggestions': sug}), 'review', wid))
                    c.execute('INSERT INTO offers(id,work_id,payload,rank,seen,active) VALUES(?,?,?,1,0,?)',
                              ('o' + wid, wid, json.dumps({'title': 'Film', 'description': 'Film von Wim Wenders', 'duration': 3000}), active))
                self.assertEqual(catalog.director_works(c), ['a'])

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.director_explained(judged', src)
        self.assertIn('catalog.film_named_series(judged', src)
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06342')


if __name__ == '__main__':
    import unittest.mock
    unittest.main()
