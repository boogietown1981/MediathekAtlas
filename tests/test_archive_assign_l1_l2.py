"""Archive.org-Erkennung (Nachtlauf 8./9.12.2026, Bestandsaufnahme Archive Media L1/L2).

Titel-Zerlegung aus der Probe mit 11.657 echten Archive.org-Titeln (werkzeuge/ia-probe), Einordnung von Trailern/Clips
(nicht nachschlagen: „Titel (1984) Trailer“ wäre sonst der Film), Zuordnung und Einordnung von Hand mit Vorschau,
Rücknahme und Vorrang vor jeder Neuberechnung.
"""
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import archive_recognition as ar  # noqa: E402
import portal_sources  # noqa: E402


def p(title, year=None):
    r = ar.parse(title, year)
    return r['title'], r['year'], r['kind'], r['season'], r['episode']


class ParseProbe(unittest.TestCase):
    def test_year_in_brackets_with_appendix(self):
        self.assertEqual(p('Fantasy Mission Force (1983) with ORIGINAL TRAILERS', 2026), ('Fantasy Mission Force', 1983, 'movie', None, None))
        self.assertEqual(p('Tiger Cage (1988) [Dubbed]', 2026), ('Tiger Cage', 1988, 'movie', None, None))
        self.assertEqual(p('Centennial (1978) (580p)'), ('Centennial', 1978, 'movie', None, None))
        self.assertEqual(p('Wingseed (1985) (Director\'s Cut)'), ('Wingseed', 1985, 'movie', None, None))
        self.assertEqual(p('BLOOD AND SAND ( 1922) Rudolph Valentino, Nita Naldi'), ('BLOOD AND SAND', 1922, 'movie', None, None))

    def test_year_in_front(self):
        self.assertEqual(p('1924 - Les Rapaces (Greed) - De Erich Von Stroheim'), ('Les Rapaces (Greed)', 1924, 'movie', None, None))
        self.assertEqual(p('1934 - Um das Menschenrecht (1h 22m, 640x464)'), ('Um das Menschenrecht', 1934, 'movie', None, None))
        self.assertEqual(p('1973. La isla misteriosa y el Capitán Nemo - Episodio 6 - El secreto'),
                         ('La isla misteriosa y el Capitán Nemo', 1973, 'series', 1, 6))

    def test_quoted_title_with_credits(self):
        self.assertEqual(p('"Go West" (1925) starring Buster Keaton'), ('Go West', 1925, 'movie', None, None))
        # a quoted series name followed by an episode title is not a film of that name
        self.assertNotEqual(p('"Mister Ed" - Ed the Beneficiary', 1962)[0], 'Mister Ed')

    def test_language_and_technique_tags(self):
        self.assertEqual(p('La Dolce Vita (1960) VOSE')[0], 'La Dolce Vita')
        self.assertEqual(p('Azumanga Daioh (Subbed & Dubbed)')[0], 'Azumanga Daioh')
        self.assertEqual(p('Walled In 2009 Dvdrip Xvid')[:2], ('Walled In', 2009))
        self.assertEqual(p('Witness For The Prosecution. 1957. Colorized. 720p')[:2], ('Witness For The Prosecution', 1957))
        self.assertEqual(p('Taxi Driver - English')[0], 'Taxi Driver')

    def test_whole_series_and_year_runs(self):
        self.assertEqual(p('Green Acres Complete Series')[:3], ('Green Acres', None, 'series'))
        self.assertEqual(p('UFO. (Complete Series)', 1969)[2], 'series')
        self.assertEqual(p('ON THE BUSES (1969-73) (Full Series)')[:3], ('ON THE BUSES', 1969, 'series'))
        self.assertEqual(p('Pathfinders (1972 Series)')[:3], ('Pathfinders', 1972, 'series'))
        self.assertEqual(p('Doctor Who S03 (1965-1966)')[:4], ('Doctor Who', 1965, 'series', 3))

    def test_titles_that_must_stay(self):
        for title in ('Death Race 2000', '2001: A Space Odyssey', 'Blade Runner 2049', '1984', "Ocean's 11", 'Our Enemy: The Japanese',
                      'Apollo 13', 'Teaserama', 'Seven Samurai Japanese'):
            self.assertEqual(p(title)[0], title, title)
        # an archive film over 128 years stays a film
        self.assertEqual(p('Lost Landscapes of San Francisco 20 (1897-2025)')[2], 'movie')


class Triage(unittest.TestCase):
    def test_trailers_and_spots_are_not_looked_up(self):
        for title in ('The Surrogate (1984) Trailer', 'Tommy (1975) TV Spot', 'Faces Places (2017) DEU DVDTrailer',
                      'Pokemon Movie 01 - Myuutsuu No Gyakushuu Trailer 2', 'The Sopranos - Season 1 (1999) HBO TV Trailer',
                      'Listen to Britain (Reel 2)'):
            self.assertEqual(ar.triage(title)[0], 'clip', title)

    def test_films_with_trailers_stay_films(self):
        for title in ('Fantasy Mission Force (1983) with ORIGINAL TRAILERS', 'Yuen Woo-Ping\'s Tiger Cage Trilogy [with Trailers]',
                      'Teaserama', 'Night of the Living Dead (1968)', 'Green Acres S6E19 The Spot Remover'):
            self.assertEqual(ar.triage(title)[0], 'main', title)


class Manual(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.c = sqlite3.connect(self.root / 'main.sqlite3')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        portal_sources.initialize(self.c)
        rows = [portal_sources.entry('internet_archive', ident, title, 'https://archive.org/details/' + ident)
                for ident, title in (('notld', 'Night of the Living Dead (1968)'), ('notld2', 'NOTLD 1968 full'),
                                     ('surrogate_tr', 'The Surrogate (1984) Trailer'), ('ep', 'Steptoe Folge mit Ton'))]
        portal_sources.save(self.c, rows)
        self.ids = {r['external_id']: r['id'] for r in rows}
        self.now = time.time()
        ar.sync(self.root, self.c, self.now)

    def items(self):
        return {x['external_id']: x for x in ar.annotate(self.root, portal_sources.listing(self.c, source='internet_archive')['items'])}

    def test_trailer_is_sorted_out_and_counted(self):
        items = self.items()
        self.assertNotIn('work', items['surrogate_tr'])
        self.assertEqual(items['surrogate_tr']['video_category']['category'], 'clip')
        self.assertEqual(ar.summary(self.root)['other_videos'], 1)
        self.assertNotIn(ar.work_id('movie', 'The Surrogate', 1984), ar.pending(self.root, limit=50, now=self.now))

    def test_preview_does_not_save(self):
        result = ar.assign(self.root, self.c, self.ids['notld2'], {'kind': 'movie', 'title': 'Night of the Living Dead', 'year': 1968})
        self.assertFalse(result['saved'])
        self.assertTrue(result['target']['exists'])
        self.assertEqual(result['target']['uploads'], 1)
        self.assertIsNone(ar.assignment(self.root, self.c, self.ids['notld2'])['manual'])

    def test_assign_joins_work_and_survives_rebuild(self):
        ar.assign(self.root, self.c, self.ids['notld2'], {'kind': 'movie', 'title': 'Night of the Living Dead', 'year': '1968'}, apply=True)
        items = self.items()
        self.assertEqual(items['notld2']['work']['group'], items['notld']['work']['group'])
        self.assertTrue(items['notld2']['work']['manual'])
        self.assertEqual(items['notld']['work']['uploads'], 2)
        # a new title rule (PARSE_VERSION) or new uploads recompute everything; the manual decision stays
        ar.resync(self.root, self.c, self.now)
        self.assertEqual(self.items()['notld2']['work']['group'], items['notld']['work']['group'])
        state = ar.undo(self.root, self.c, self.ids['notld2'])
        self.assertTrue(state['removed'])
        self.assertNotEqual(self.items()['notld2']['work']['group'], items['notld']['work']['group'])

    def test_series_episode_by_hand(self):
        ar.assign(self.root, self.c, self.ids['ep'], {'kind': 'series', 'title': 'Steptoe and Son', 'season': 1, 'episode': 3}, apply=True)
        work = self.items()['ep']['work']
        self.assertEqual((work['kind'], work['season'], work['episode']), ('series', 1, 3))

    def test_category_by_hand_and_back(self):
        state = ar.set_category(self.root, self.c, self.ids['surrogate_tr'], 'main')
        self.assertEqual(state['category']['category'], 'main')
        self.assertIn('work', self.items()['surrogate_tr'])
        state = ar.set_category(self.root, self.c, self.ids['notld'], 'clip')
        self.assertEqual((state['category']['category'], state['category']['origin']), ('clip', 'manual'))
        self.assertNotIn('work', self.items()['notld'])
        ar.set_category(self.root, self.c, self.ids['notld'], 'auto')
        ar.set_category(self.root, self.c, self.ids['surrogate_tr'], 'auto')
        items = self.items()
        self.assertIn('work', items['notld'])
        self.assertEqual(items['surrogate_tr']['video_category']['origin'], 'auto')
        self.assertEqual(ar.summary(self.root)['manual'], 0)

    def test_category_replaces_manual_work(self):
        ar.assign(self.root, self.c, self.ids['notld2'], {'kind': 'movie', 'title': 'Night of the Living Dead', 'year': 1968}, apply=True)
        state = ar.set_category(self.root, self.c, self.ids['notld2'], 'clip')
        self.assertIsNone(state['manual']['title'])
        self.assertNotIn('work', self.items()['notld2'])

    def test_wrong_input_is_refused(self):
        for payload, text in (({'kind': 'movie', 'title': ''}, 'aussagekräftigen'), ({'kind': 'x', 'title': 'Metropolis'}, 'Film oder Serie'),
                              ({'kind': 'series', 'title': 'Bonanza', 'season': 1}, 'beide'),
                              ({'kind': 'movie', 'title': 'Metropolis', 'year': 1700}, 'Jahr')):
            with self.assertRaisesRegex(ValueError, text):
                ar.assign(self.root, self.c, self.ids['notld'], payload)
        with self.assertRaisesRegex(ValueError, 'nicht gefunden'):
            ar.assign(self.root, self.c, 'fehlt', {'kind': 'movie', 'title': 'Metropolis'})
        with self.assertRaisesRegex(ValueError, 'Einordnung'):
            ar.set_category(self.root, self.c, self.ids['notld'], 'spam')


class Round2(unittest.TestCase):
    """Nachtlauf Runde 2: Sendungen nach Sendedatum, Teile eines Werks – beides nur mit zweitem Beleg im Bestand."""

    def rebuild(self, titles):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ar.rebuild(root, [{'id': 'i%d' % n, 'title': t} for n, t in enumerate(titles)], 0)
        db = sqlite3.connect(next(root.glob('archive_works*.sqlite3')))
        self.addCleanup(db.close)
        return sorted(db.execute('SELECT kind,title,year,uploads FROM archive_works').fetchall())

    def test_air_date(self):
        self.assertEqual(ar.air_date('You Asked For It - 26 July 1951'), ('You Asked For It', '1951-07-26'))
        self.assertEqual(ar.air_date("1960's TV: ''Ozzie and Harriet'' (Sitcom, 4 November 1964, ''The Ballerina'')"),
                         ('Ozzie and Harriet', '1964-11-04'))
        self.assertEqual(ar.air_date("''Ozzie and Harriet'' - David's Almost In-Laws (Aired 23 November 1960)")[0], 'Ozzie and Harriet')
        self.assertEqual(ar.air_date('Pearl Harbor - December 7, 1941'), ('Pearl Harbor', '1941-12-07'))
        for title in ('BBC Television received in New York - November 1938', 'Wednesday, 24th March 1915: Judge Dies',
                      '16 December 2002 Dv Drip X 264 AAC 3 Xenzks', 'Metropolis (1927)'):
            self.assertIsNone(ar.air_date(title), title)

    def test_dated_show_needs_two_dates(self):
        works = self.rebuild(['You Asked For It - 26 July 1951', 'You Asked For It - 8 February 1951', 'Pearl Harbor - December 7, 1941'])
        self.assertIn(('series', 'You Asked For It', None, 2), works)
        # one date alone is no show: „Pearl Harbor“ must not be looked up as a series
        self.assertFalse(any(w[0] == 'series' and w[1] == 'Pearl Harbor' for w in works))

    def test_parts(self):
        self.assertEqual(ar.parse('VICTORY AT SEA part 1 of 4')['title'], 'VICTORY AT SEA')
        self.assertEqual(ar.parse('The Odyssey - 1997 - Part 1 of 2 - AVI')['title'], 'The Odyssey')
        self.assertEqual(ar.parse('The Odyssey - 1997 - Part 1 of 2 - AVI')['year'], 1997)
        self.assertEqual(ar.parse('Metropolis - 1927')['year'], 1927)
        for title in ('Death Race 2000', 'Space: 1999', 'Blade Runner 2049'):
            self.assertIsNone(ar.parse(title)['year'], title)
        works = self.rebuild(['1979. Mathias Sandorf (Teil 1)', '1979. Mathias Sandorf (Teil 2)',
                              'Gangs of Wasseypur - Part 1 (2012)', 'Gangs of Wasseypur - Part 2 (2012)', 'Harry Potter (Part 2)'])
        self.assertIn(('movie', 'Mathias Sandorf', 1979, 2), works)
        # two films with a part number in the title stay two films; a single „(Part 2)“ keeps its title
        self.assertEqual(len([w for w in works if w[1].startswith('Gangs of Wasseypur')]), 2)
        self.assertIn(('movie', 'Harry Potter (Part 2)', None, 1), works)


class Round3(unittest.TestCase):
    """Nachtlauf Runde 3: Anhänge ohne Leerzeichen, „<Sprache> Movie“, Technik nach „ / “, Home Movies ohne Titel."""

    def test_cleanup(self):
        for raw, title in (('Driller Killer-Uncut', 'Driller Killer'), ('Last Man on Earth-hd', 'Last Man on Earth'),
                           ('Adı Vasfiye, Turkish Movie', 'Adı Vasfiye'),
                           ('The Ten Commandments / Blu-ray / x264 / MKV / 720p / Commentary', 'The Ten Commandments')):
            self.assertEqual(ar.parse(raw)['title'], title, raw)
        for title in ('Spider-Man', 'X-Men', 'Face/Off', 'AC/DC / Live', 'Hindi Movie', 'Zeitgeist - The Movie'):
            self.assertEqual(ar.parse(title)['title'], title, title)

    def test_home_movies_without_title(self):
        self.assertEqual(ar.triage('Home Movie: 003321')[0], 'clip')
        for title in ('Home Movie (2008)', 'Home Movies Cartoon Series', 'Home Movies 3-5 "Fours Company'):
            self.assertEqual(ar.triage(title)[0], 'main', title)


class AnimeScope(unittest.TestCase):
    """L3: Anime-Themensuche aus Archive Media als Scanquelle – pausiert angelegt, feste Abfrage, keine freie Suche."""

    def test_anime_scope(self):
        import catalog
        import portal_control as control
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        c = sqlite3.connect(str(Path(tmp.name) / 'x.sqlite'))
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        catalog.initialize(c)
        portal_sources.initialize(c)
        control.initialize(c)
        with c:
            ident = control.add_scope(c, 'anime', '')
        row = next(r for r in control.list_scopes(c) if r['id'] == ident)
        self.assertEqual((row['kind'], row['scope'], row['state'], row['priority']), ('anime', 'discovery', 'paused', 15))
        self.assertIn('subject:anime', control.archive_scope_query(row))
        self.assertTrue(control.archive_scope_query(row).startswith('mediatype:movies AND ('))
        with self.assertRaises(ValueError):
            control.normalize_scope('anime', 'mediatype:texts')
        # the collection „anime“ stays an ordinary collection (no second scan of the same uploads)
        self.assertEqual(control.normalize_scope('collection', 'anime'), 'anime')

    def test_ui_offers_anime_search(self):
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('<option value="anime">Anime-Themensuche', html)
        self.assertIn("anime:'Anime-Themensuche'", app)


class Wiring(unittest.TestCase):
    def test_routes_and_ui(self):
        s = (ROOT / 'server.py').read_text(encoding='utf-8')
        for route in ("'/api/archive-assign'", "'/api/archive-assign-undo'", "'/api/archive-category'"):
            self.assertIn(route, s)
        js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn('function archiveFixBox', js)
        self.assertIn("api('archive-assign',{...payload(),apply:true})", js)   # speichern nur auf Klick nach der Vorschau


if __name__ == '__main__':
    unittest.main()
