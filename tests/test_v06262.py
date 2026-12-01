"""0.6.262 – Genre-Rückfall aus offenen Quellen (Björn 1.12.2026: „Billy Kuckuck … der Rückfall auf Wiki bringt schon
deutlich mehr Daten und auch Genre“; „Anna im Land der tausend Seen … gibt es direkt bei ARD“).

Mac-Probe 0.6.262: Wikidata kennt nur wenige der Kennungen ohne Genre, die ARD-Seite nennt kein Genre, aber
isChildContent, Zielgruppe und FSK. Geprüft wird: nur bekannte Genres, nur Werke ohne Genre, eine Kennung mit zwei
Wikidata-Objekten bleibt unangetastet, gescheiterte Abfragen werden nicht gemerkt, das ARD-Kinderkennzeichen gibt
„Kinder“ mit eigener Quelle, die für die Kinderecke wie ein abgeleitetes Genre zählt."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import broadcaster  # noqa: E402
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import genre_sources  # noqa: E402
import kids_rules  # noqa: E402


@contextmanager
def _db(path):
    c = sqlite3.connect(path, timeout=10);c.row_factory = sqlite3.Row
    try:
        yield c;c.commit()
    finally:
        c.close()


def offer(title, topic, channel, n, duration=5400, url=''):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'description': '',
            'url_video': 'https://example.org/%d.mp4' % n, 'url_website': url}


def binding(ref, item, genres='', directors='', writers='', series='', article=''):
    b = {'id': {'value': ref}, 'item': {'value': 'http://www.wikidata.org/entity/' + item}}
    for k, v in (('genres', genres), ('directors', directors), ('writers', writers), ('series', series), ('article', article)):
        if v:
            b[k] = {'value': v}
    return b


class Mapping(unittest.TestCase):
    def test_only_known_genres(self):
        self.assertEqual(genre_sources.genres(['drama film', 'comedy film']), ['Drama', 'Komödie'])
        self.assertEqual(genre_sources.genre("children's film"), ['Kinder'])
        self.assertEqual(genre_sources.genre('crime television series'), ['Krimi'])
        self.assertEqual(genre_sources.genre('psychological thriller'), ['Thriller'])
        self.assertEqual(genre_sources.genre('family drama'), ['Drama'])          # kein Familienfilm
        for unknown in ('teen film', 'LGBT-related film', 'coming-of-age story', 'superhero film', 'road movie',
                        'television series', 'Christmas film', 'neo-noir'):
            self.assertEqual(genre_sources.genre(unknown), [], unknown)

    def test_parse_skips_ambiguous_ids(self):
        rows = [binding('749341', 'Q1', 'comedy film|drama film', 'Thomas Freundner', 'Q99|Anna Muster', 'Billy Kuckuck',
                        'https://de.wikipedia.org/wiki/Billy_Kuckuck_%E2%80%93_Aber_bitte_mit_Sahne!'),
                binding('42', 'Q2', 'drama film'), binding('42', 'Q3', 'comedy film')]
        found = genre_sources.parse(rows)
        self.assertEqual(set(found), {'749341'})
        hit = found['749341']
        self.assertEqual(hit['genres'], ['Drama', 'Komödie'])
        self.assertEqual(hit['directors'], ['Thomas Freundner'])
        self.assertEqual(hit['writers'], ['Anna Muster'])                         # bloße Q-Nummer fällt weg
        self.assertEqual(hit['series'], 'Billy Kuckuck')
        self.assertTrue(hit['dewiki'].startswith('https://de.wikipedia.org/'))

    def test_query_shape(self):
        q = genre_sources.sparql_query('P4947', ['749341', '1"2'])
        self.assertIn('wdt:P4947', q)
        self.assertIn('"749341"', q)
        self.assertNotIn('1"2', q)
        self.assertIn('wd:Q42', genre_sources.sparql_query('item', ['Q42']))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'catalog.db'
        self.tmp = Path(tmp.name)
        with _db(self.path) as c:
            catalog.initialize(c)

    def add(self, c, title, kind, provider, ref, genres=(), url='', topic='Filme', n=1, state='identified'):
        catalog.ingest(c, [offer(title, topic, 'ARD', n, url=url)])
        wid = c.execute("SELECT o.work_id FROM offers o WHERE json_extract(o.payload,'$.title')=?", (title,)).fetchone()[0]
        m = {'title': title, 'kind': kind, 'provider': provider, 'reference_id': ref, 'genres': list(genres),
             'genre_source': provider if genres else 'Unbekannt'}
        show = catalog.showkey({**m, 'title': topic}) if kind == 'series' else None
        c.execute('UPDATE works SET kind=?,title=?,meta=?,state=?,show_key=? WHERE id=?',
                  (kind, topic if kind == 'series' else title, json.dumps(m), state, show, wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,))
        for g in genres:
            c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
        return wid

    def meta(self, c, wid):
        return json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])

    def genres_of(self, c, wid):
        return {g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))}


class Wikidata(Base):
    def test_candidates_and_apply(self):
        with _db(self.path) as c:
            billy = self.add(c, 'Billy Kuckuck – Aber bitte mit Sahne!', 'movie', 'TMDB', '749341')
            known = self.add(c, 'Hat Genre', 'movie', 'TMDB', '111', ['Krimi'], n=2)
            imdb = self.add(c, 'IMDb-Film', 'movie', 'IMDb Offline', 'tt0000123', n=3)
            odd = self.add(c, 'Ohne Nummer', 'movie', 'TMDB', 'abc', n=4)
            manual = self.add(c, 'Eigene Wahl', 'movie', 'TMDB', '222', n=5, state='manual')
            todo = genre_sources.candidates(c)
        self.assertEqual(set(todo), {('P4947', '749341'), ('P345', 'tt0000123')})
        answers = genre_sources.parse([binding('749341', 'Q1', 'comedy film|drama film', 'Thomas Freundner', '', 'Billy Kuckuck',
                                               'https://de.wikipedia.org/wiki/Billy')])
        with _db(self.path) as c:
            n, touched, samples = genre_sources.apply(c, todo, answers)
            self.assertEqual((n, touched), (1, 1))
            self.assertEqual(self.genres_of(c, billy), {'Drama', 'Komödie'})
            m = self.meta(c, billy)
            self.assertEqual(m['genre_source'], genre_sources.WIKIDATA_SOURCE)
            self.assertEqual(m['directors'], ['Thomas Freundner'])
            self.assertEqual(m['film_series'], 'Billy Kuckuck')
            self.assertEqual(m['wikidata_qid'], 'Q1')
            self.assertEqual(self.genres_of(c, known), {'Krimi'})
            self.assertEqual(self.genres_of(c, imdb), set())
            self.assertEqual(self.genres_of(c, odd), set())
            self.assertEqual(self.genres_of(c, manual), set())
            # beide gefragten Kennungen ruhen 30 Tage, auch die ohne Treffer
            self.assertEqual(genre_sources.candidates(c), {})

    def test_existing_credits_stay(self):
        with _db(self.path) as c:
            wid = self.add(c, 'Film', 'movie', 'TMDB', '5')
            m = self.meta(c, wid);m['directors'] = ['Echte Regie']
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
            todo = genre_sources.candidates(c)
            genre_sources.apply(c, todo, genre_sources.parse([binding('5', 'Q5', 'teen film', 'Andere Regie')]))
            m = self.meta(c, wid)
            self.assertEqual(m['directors'], ['Echte Regie'])
            self.assertEqual(self.genres_of(c, wid), set())                       # unbekanntes Genre: keins
            self.assertNotEqual(m.get('genre_source'), genre_sources.WIKIDATA_SOURCE)

    def test_service_failed_batch_not_remembered(self):
        with _db(self.path) as c:
            wid = self.add(c, 'Film', 'movie', 'TMDB', '7')
        service = catalog_service.Service(lambda: _db(self.path), lambda: {}, threading.Event(), self.tmp)

        def broken(prop, ids):
            raise OSError('HTTP 403')
        self.assertEqual(service.backfill_wikidata_genres(fetch=broken, pause=0), 0)
        with _db(self.path) as c:
            self.assertEqual(set(genre_sources.candidates(c)), {('P4947', '7')})   # nächster Lauf fragt wieder
        service.wikidata_pause_until = 0
        calls = []

        def ok(prop, ids):
            calls.append((prop, list(ids)))
            return [binding('7', 'Q7', 'documentary film')]
        self.assertEqual(service.backfill_wikidata_genres(fetch=ok, pause=0), 1)
        self.assertEqual(calls, [('P4947', ['7'])])
        with _db(self.path) as c:
            self.assertEqual(self.genres_of(c, wid), {'Dokumentation'})


class SeriesIdentity(Base):
    """Björn 1.12. 23:10: „wenn eine Serie eindeutig identifiziert ist …, gehören auch alle Folgen zu diesem Genre“."""
    def test_episode_takes_series_genre(self):
        with _db(self.path) as c:
            ep = self.add(c, 'Folge 1', 'series', 'IMDb Offline', 'tt7000001', topic='Black SHEroes', n=1)
            clip = self.add(c, 'Ausschnitt', 'series', 'IMDb Offline', 'tt7000001', topic='Black SHEroes', n=2)
            krimi = self.add(c, 'Fall 1', 'series', 'IMDb Offline', 'tt7000002', topic='Krimireihe', n=3)
            short = self.add(c, 'Trailer', 'series', 'IMDb Offline', 'tt7000002', topic='Krimireihe', n=4)
            for wid, epref, minutes in ((ep, 'tt7000101', 45), (clip, '', 45), (krimi, 'tt7000201', 88), (short, '', 3)):
                m = self.meta(c, wid)
                if epref:
                    m['episode_reference_id'] = epref
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
                c.execute("UPDATE offers SET payload=json_set(payload,'$.duration',?) WHERE work_id=?", (minutes * 60, wid))
            archive = {'tt7000001': ['Documentary'], 'tt7000002': ['Crime', 'Drama']}
            stats = {}
            catalog.backfill_genres(c, lambda ref: archive.get(ref, []), stats=stats)
            self.assertEqual(self.genres_of(c, ep), {'Dokumentation'})
            self.assertEqual(self.genres_of(c, clip), {'Dokumentation'})
            self.assertEqual(self.genres_of(c, krimi), {'Krimi', 'Drama'})
            self.assertEqual(self.genres_of(c, short), set())                     # 3-min-Beitrag ohne Folgenkennung
            self.assertEqual(self.meta(c, ep)['genre_source'], catalog.SERIES_REF_SOURCE)
            self.assertEqual(stats.get('reihenkennung'), 3)


ARD_URL = 'https://www.ardmediathek.de/video/anna-im-land-der-tausend-seen/der-film/br/Y3JpZDovL2JyLmRlL3ZpZGVvLzEyMzQ1'


def ard_page(child=True, lo='5', hi='13', fsk='NONE'):
    return {'isChildContent': child, 'targetAudienceAgeMin': lo, 'targetAudienceAgeMax': hi, 'fskRating': fsk,
            'widgets': [{'type': 'player_ondemand', 'isChildContent': child, 'show': {'isChildContent': child, 'title': 'Anna'},
                         'mediaCollection': {'embedded': {'meta': {'title': 'Der Film'}}}}]}


class Ard(Base):
    def test_audience_fields(self):
        a = genre_sources.ard_audience(ard_page())
        self.assertEqual(a, {'child': True, 'show_child': True, 'age_min': 5, 'age_max': 13, 'fsk': ''})
        self.assertEqual(genre_sources.audience_text(a), '5–13 Jahre · Kinderinhalt (ARD)')
        b = genre_sources.ard_audience(ard_page(False, None, None, 'FSK12'))
        self.assertEqual(genre_sources.audience_text(b), 'FSK 12 (ARD)')
        # isFamilyFriendly allein (Bardentreffen 16–99) ist kein Kinderinhalt
        c = genre_sources.ard_audience({'isFamilyFriendly': True, 'targetAudienceAgeMin': '16', 'targetAudienceAgeMax': '99'})
        self.assertFalse(c['child'])
        self.assertEqual(genre_sources.audience_text(c), 'ab 16 Jahren (ARD)')
        self.assertEqual(broadcaster.parse_ard(ard_page())['audience']['child'], True)

    def test_series_gets_kids_once_and_kids_rule_source(self):
        with _db(self.path) as c:
            eps = [self.add(c, 'Folge %d' % i, 'series', 'ARD Mediathek', 'x%d' % i, url=ARD_URL + str(i),
                            topic='Anna im Land der tausend Seen', n=i) for i in range(1, 4)]
            other = self.add(c, 'Magazin', 'movie', 'MediathekViewWeb', '', url=ARD_URL + '99', n=9)
            todo = genre_sources.ard_candidates(c)
        self.assertEqual(len(todo), 2)                                            # eine Abfrage je Reihe bzw. Film
        service = catalog_service.Service(lambda: _db(self.path), lambda: {}, threading.Event(), self.tmp)
        pages = {}

        def lookup(row):
            pages[row['url_website']] = 1
            child = 'anna' in row['url_website'] and not row['url_website'].endswith('99')
            return {'audience': genre_sources.ard_audience(ard_page(child, '5' if child else None, '13' if child else None))}
        self.assertEqual(service.backfill_ard_kids(lookup=lookup), 3)
        with _db(self.path) as c:
            for wid in eps:
                self.assertEqual(self.genres_of(c, wid), {'Kinder'})
                m = self.meta(c, wid)
                self.assertEqual(m['genre_source'], genre_sources.ARD_SOURCE)
                # 0.6.264: Alter/FSK nur an der gefragten Folge, die übrigen tragen das Kennzeichen der Sendung
                self.assertIn(m['sender_audience'], ('5–13 Jahre · Kinderinhalt (ARD)', 'Kinderinhalt (ARD-Sendung)'))
            self.assertEqual(self.meta(c, eps[0])['sender_audience'], '5–13 Jahre · Kinderinhalt (ARD)')
            self.assertEqual(self.genres_of(c, other), set())
            self.assertEqual(genre_sources.ard_candidates(c), [])                  # gemerkt
            show = catalog.show_detail(c, catalog.showkey({'title': 'Anna im Land der tausend Seen', 'kind': 'series'}))['show']
            self.assertEqual(show['sender_audience'], '5–13 Jahre · Kinderinhalt (ARD)')
        self.assertIn(genre_sources.ARD_SOURCE, kids_rules.DERIVED_SOURCES)

    def test_budget_stops_without_marking(self):
        with _db(self.path) as c:
            self.add(c, 'Film', 'movie', 'MediathekViewWeb', '', url=ARD_URL + '1')
        service = catalog_service.Service(lambda: _db(self.path), lambda: {}, threading.Event(), self.tmp)

        def busy(row):
            raise broadcaster.BudgetExhausted('ARD Mediathek: Stundenlimit')
        self.assertEqual(service.backfill_ard_kids(lookup=busy), 0)
        with _db(self.path) as c:
            self.assertEqual(len(genre_sources.ard_candidates(c)), 1)


if __name__ == '__main__':
    unittest.main()
