"""0.6.213 (Björn 1.12.2026, „ARD, ZDF & Co. → Filme“): doppelte Filme („3 1/2 Stunden“, „12 heißt: Ich liebe dich“),
Folgen als Filme („22. Rikkis Geheimnis“), Filme ohne Cover. Fälle aus der Probe vom M4 (probe_06213_filme.json)."""
import base64
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import catalog_service  # noqa: E402

N = [0]


def offer(title, channel, duration, topic='Fernsehfilm', desc=None, website=''):
    N[0] += 1
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration,
            'description': desc or 'Fernsehfilm, Deutschland. Beschreibung Nummer %d mit genug Text für eine eigene Kennung.' % N[0],
            'url_video': 'https://example.org/v%d.mp4' % N[0], 'url_website': website}


class Twins(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row
        catalog.initialize(self.c)

    def tearDown(self):
        self.c.close()

    def work(self, title, offers, state='matched', provider='', ref=None, year=None, imdb=None):
        """Ein Werk mit genau diesen Angeboten und diesem Zustand (wie es auf dem Mac in der Datenbank lag)."""
        before = {r[0] for r in self.c.execute('SELECT id FROM works')}
        catalog.ingest(self.c, offers)
        new = [r[0] for r in self.c.execute('SELECT id FROM works') if r[0] not in before]
        wid = new[0]
        for other in new[1:]:      # alle Angebote in dieses eine Werk
            self.c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (wid, other))
            self.c.execute('DELETE FROM works WHERE id=?', (other,))
        m = {'title': title, 'kind': 'movie', 'year': year, 'provider': provider or 'MediathekViewWeb',
             'reference_id': ref, 'genres': [], 'poster': 'https://image.tmdb.org/t/p/w500/x.jpg' if provider == 'TMDB' else ''}
        if imdb:m['imdb_id'] = imdb
        self.c.execute('UPDATE works SET title=?,kind=?,year=?,state=?,meta=? WHERE id=?',
                       (title, 'movie', year, state, json.dumps(m), wid))
        return wid

    def films(self):
        return self.c.execute("SELECT COUNT(*) FROM works WHERE kind='movie'").fetchone()[0]

    def merge(self):
        return catalog.merge_movie_twins(self.c)[0]

    def test_fraction_spelling_same_film(self):
        a = self.work('3 ½ Stunden', [offer('3 1/2 Stunden', '3Sat', 5327), offer('3 1/2 Stunden (Audiodeskription)', 'ZDF', 5327)],
                      provider='TMDB', ref='847208', year=2021)
        self.work('3 1/2 Stunden', [offer('3 1/2 Stunden', 'ARD', 5327, 'Film')], provider='IMDb Offline', ref='tt13475394', year=2021)
        self.assertEqual(self.merge(), 1)
        self.assertEqual(self.films(), 1)
        self.assertEqual(self.c.execute('SELECT COUNT(DISTINCT work_id) FROM offers').fetchone()[0], 1)
        self.assertEqual(self.c.execute('SELECT id FROM works').fetchone()[0], a)   # mit Poster behalten

    def test_year_apart_same_runtime(self):
        self.work('12 heißt: Ich liebe dich', [offer('12 heißt: Ich liebe dich', 'MDR', 5251)], provider='IMDb Offline', ref='tt1177067', year=2007)
        self.work('12 heißt: Ich liebe Dich', [offer('12 heißt: Ich liebe dich', '3Sat', 5248)], provider='TMDB', ref='146395', year=2008)
        self.assertEqual(self.merge(), 1)

    def test_year_apart_needs_seconds(self):
        self.work('Zwei im falschen Film', [offer('Zwei im falschen Film', '3Sat', 5998)], provider='IMDb Offline', ref='tt6296924', year=2017)
        self.work('Zwei im falschen Film', [offer('Zwei im falschen Film', 'ARD', 6094)], provider='TMDB', ref='434007', year=2018)
        self.work('Aschenputtel', [offer('Aschenputtel', 'WDR', 3509)], provider='IMDb Offline', ref='tt2129885', year=2011)
        self.work('Aschenputtel', [offer('Aschenputtel', '3Sat', 5319)], provider='IMDb Offline', ref='tt1787655', year=2010)
        self.assertEqual(self.merge(), 0)
        self.assertEqual(self.films(), 4)

    def test_open_twin_joins_recognised_film(self):
        keep = self.work('Seitensprung', [offer('Seitensprung', 'ARD', 5325, 'Filme in der ARD')], provider='TMDB', ref='289013', year=2014)
        self.work('Seitensprung', [offer('Seitensprung', '3Sat', 5321)], state='review')
        self.assertEqual(self.merge(), 1)
        w = self.c.execute('SELECT * FROM works').fetchone()
        self.assertEqual((w['id'], w['state']), (keep, 'matched'))

    def test_two_open_twins_and_short_videos(self):
        self.work('Alles Schwindel', [offer('Alles Schwindel', 'ZDF', 5312)], state='review')
        self.work('Alles Schwindel', [offer('Alles Schwindel', '3Sat', 5312)], state='review')
        for d in (1692, 1567, 1501):
            self.work('Schlips zeigt', [offer('Schlips zeigt', 'SRF', d, 'Schlips')], state='review')
        self.work('Tatort Matterhorn', [offer('Tatort Matterhorn', '3Sat', 2974)], state='review')
        self.work('Tatort Matterhorn', [offer('Tatort Matterhorn', 'SRF', 5403)], provider='IMDb Offline', ref='tt4622324', year=2015)
        self.assertEqual(self.merge(), 1)
        self.assertEqual(self.films(), 6)

    def test_open_twin_with_other_year_or_runtime_stays(self):
        self.work('Der Medicus', [offer('Der Medicus', 'ARD', 8611)], provider='IMDb Offline', ref='tt2101473', year=2013)
        self.work('Der Medicus', [offer('Der Medicus', 'ARD', 5452)], state='review', year=2013)
        self.work('Todesengel', [offer('Todesengel', 'ARD', 5243)], provider='TMDB', ref='655756', year=2019)
        self.work('Todesengel', [offer('Todesengel', '3Sat', 5239)], state='review', year=2017)
        self.assertEqual(self.merge(), 0)

    def test_same_reference_without_year(self):
        self.work('Deep thought - Das große Gespräch mit Lea Ypi', [offer('Deep Thought (Originalversion)', 'ARTE.DE', 3907)],
                  state='identified', provider='TMDB', ref='1668189')
        self.work('Deep thought - Das große Gespräch mit Lea Ypi', [offer('Deep Thought (Originalversion mit Untertitel)', 'ARTE.DE', 3907)],
                  state='identified', provider='TMDB', ref='1668189')
        # dieselbe falsche Kennung für zwei verschiedene Videos: getrennt lassen
        self.work('Politik', [offer('Politik', 'SRF', 987, 'Youngbulanz')], state='identified', provider='TMDB', ref='1311049')
        self.work('Politik', [offer('Politik', 'PHOENIX', 2601, 'Dokumentationen')], state='identified', provider='TMDB', ref='1311049')
        self.assertEqual(self.merge(), 1)
        self.assertEqual(self.films(), 3)

    def test_ard_version_crid(self):
        crid = 'crid://wdr.de/Beitrag-sophora-1b8a1dc3-cc9c-438b-b6a8-468d581fe581'
        enc = lambda s: base64.urlsafe_b64encode(s.encode()).decode().rstrip('=')
        self.assertEqual(catalog.twin_reference('ARD Mediathek', enc(crid + '/audiodeskription')), crid)
        self.assertEqual(catalog.twin_reference('ARD Mediathek', enc(crid)), crid)
        self.assertEqual(catalog.twin_reference('TMDB', '12'), '12')
        self.work('Das Weihnachtsschnitzel | Komödie', [offer('Das Weihnachtsschnitzel | Komödie - Audiodeskription', 'ARD', 5262)],
                  provider='ARD Mediathek', ref=enc(crid + '/audiodeskription'))
        self.work('Das Weihnachtsschnitzel | Komödie', [offer('Das Weihnachtsschnitzel | Komödie', 'WDR', 5262)],
                  provider='ARD Mediathek', ref=enc(crid))
        self.assertEqual(self.merge(), 1)

    def test_audio_version_of_same_broadcast(self):
        topic = 'H2O - Plötzlich Meerjungfrau'
        self.work('22. Rikkis Geheimnis', [offer('22. Rikkis Geheimnis (Hörfassung)', 'KiKA', 1393, topic)], state='review')
        self.work('22. Rikkis Geheimnis', [offer('22. Rikkis Geheimnis', 'KiKA', 1393, topic)], state='review')
        self.assertEqual(self.merge(), 1)

    def test_never_two_imdb_numbers_or_two_entries(self):
        self.work('Familie', [offer('Familie', 'SRF', 4347)], provider='IMDb Offline', ref='tt15261108', year=2021)
        self.work('Familie', [offer('Familie', 'SRF', 4347)], provider='IMDb Offline', ref='tt99', year=2021)
        self.work('Insel', [offer('Insel', 'SWR', 5275)], provider='TMDB', ref='1', year=2008, imdb='tt1')
        self.work('Insel', [offer('Insel', 'ARD', 5275)], provider='IMDb Offline', ref='tt2', year=2008)
        self.assertEqual(self.merge(), 0)

    def test_manual_pair_stays(self):
        self.work('Polt', [offer('Polt.', 'ORF', 5522)], state='manual', provider='IMDb Offline', ref='tt3430498', year=2013)
        self.work('Polt.', [offer('Polt', '3Sat', 5525)], state='manual', provider='TMDB', ref='243536', year=2013)
        self.assertEqual(self.merge(), 0)

    def test_recognition_merges_at_once(self):
        """Beim Erkennen (save_metadata → reconcile_movie_duplicates) gleich zusammen, nicht erst nach dem Import."""
        self.work('3 ½ Stunden', [offer('3 1/2 Stunden', '3Sat', 5327)], provider='TMDB', ref='847208', year=2021)
        other = self.work('3 1/2 Stunden', [offer('3 1/2 Stunden', 'ARD', 5327, 'Film')], state='review')
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (other,)).fetchone()[0])
        m.update(provider='IMDb Offline', reference_id='tt13475394', year=2021)
        catalog.save_metadata(self.c, other, m, 'matched')
        self.assertEqual(self.films(), 1)
        self.assertEqual(self.c.execute('SELECT COUNT(DISTINCT work_id) FROM offers').fetchone()[0], 1)

    def test_listing_shows_one_tile(self):
        self.work('3 ½ Stunden', [offer('3 1/2 Stunden', '3Sat', 5327)], provider='TMDB', ref='847208', year=2021)
        self.work('3 1/2 Stunden', [offer('3 1/2 Stunden', 'ARD', 5327, 'Film')], provider='IMDb Offline', ref='tt13475394', year=2021)
        before = catalog.listing(self.c, kind='movie')['total']
        self.merge()
        self.assertEqual((before, catalog.listing(self.c, kind='movie')['total']), (2, 1))


class NumberedEpisodes(unittest.TestCase):
    def shaped(self, title, topic, duration):
        r = offer(title, 'KiKA', duration, topic)
        return catalog.film_shaped(r, title, topic, r['description'])

    def test_numbered_title_under_a_show_is_an_episode(self):
        self.assertFalse(self.shaped('22. Rikkis Geheimnis', 'H2O - Plötzlich Meerjungfrau', 1393))

    def test_film_sections_and_feature_length_stay_films(self):
        self.assertTrue(self.shaped('1. Der Aufbruch', 'Filme', 3397))
        self.assertTrue(self.shaped('2. Die Reise', 'Filme in der ARD', 3493))
        self.assertTrue(self.shaped('3. Die Bewährung', 'Abenteuer im Norden', 3700))   # Spielfilmlänge
        self.assertTrue(self.shaped('9. November – Ein Tag in Berlin', 'Geschichte im Ersten', 2700))   # Datum, keine Folge
        self.assertTrue(self.shaped('Rikkis Geheimnis', 'H2O - Plötzlich Meerjungfrau', 1393))

    def test_existing_film_work_reseeded_once(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)

        @contextmanager
        def db():
            c = sqlite3.connect(root / 'catalog.db');c.row_factory = sqlite3.Row
            try:
                with c:yield c
            finally:c.close()
        rows = [offer('22. Rikkis Geheimnis', 'KiKA', 1393, 'H2O - Plötzlich Meerjungfrau', 'Spielfilm um Rikki.'),
                offer('1. Der Aufbruch', 'KiKA', 3397, 'Filme', 'Spielfilm in vier Teilen.')]
        with db() as c:
            catalog.initialize(c);catalog.ingest(c, rows)
            catalog.set_state(c, 'film_seed_v06132', {'works': 0})
            for w in c.execute('SELECT id,meta FROM works').fetchall():   # wie 0.6.212 sie als Film führte
                m = json.loads(w['meta']);m['kind'] = 'movie'
                c.execute("UPDATE works SET kind='movie',state='review',meta=? WHERE id=?", (json.dumps(m), w['id']))
        svc = catalog_service.Service(db, lambda: {}, threading.Event(), root)
        self.assertEqual(svc.reseed_numbered_episodes(), 1)
        with db() as c:
            kinds = {r['title']: r['kind'] for r in c.execute('SELECT title,kind FROM works')}
        self.assertEqual(kinds['1. Der Aufbruch'], 'movie')
        self.assertNotEqual([k for t, k in kinds.items() if 'Rikki' in t], ['movie'])
        self.assertIsNone(svc.reseed_numbered_episodes())


class SenderPicture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)

        @contextmanager
        def db():
            c = sqlite3.connect(root / 'catalog.db');c.row_factory = sqlite3.Row
            try:
                with c:yield c
            finally:c.close()
        self.db = db
        with db() as c:
            catalog.initialize(c)
            catalog.ingest(c, [offer('Seitensprung', 'ARD', 5325, 'Filme in der ARD',
                                     website='https://www.ardmediathek.de/video/seitensprung/Y3JpZDovL2Rhc2Vyc3RlLmRlL3NlaXRlbnNwcnVuZw'),
                               offer('Seitensprung', '3Sat', 5321, website='https://www.3sat.de/film/fernsehfilm/seitensprung-100.html')])
            ids = [r[0] for r in c.execute('SELECT id FROM works')]
            for other in ids[1:]:
                c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (ids[0], other));c.execute('DELETE FROM works WHERE id=?', (other,))
            m = {'title': 'Seitensprung', 'kind': 'movie', 'year': 2014, 'provider': 'IMDb Offline', 'reference_id': 'tt3', 'genres': []}
            c.execute("UPDATE works SET kind='movie',year=2014,state='matched',meta=? WHERE id=?", (json.dumps(m), ids[0]))
        self.wid = ids[0]
        self.service = mock.Mock(db=db, artwork_checked=0, settings=lambda: {'tmdb': 'x' * 32, 'auto_metadata': True})

    def meta(self):
        with self.db() as c:
            return json.loads(c.execute('SELECT meta FROM works WHERE id=?', (self.wid,)).fetchone()[0])

    def test_film_without_poster_takes_sender_picture(self):
        """0.6.215: eigener Durchgang (artwork.sender_pictures) statt in der allgemeinen Bildprüfung."""
        image = 'https://api.ardmediathek.de/image-service/images/urn:ard:image:abc?w=1280'
        asked = []

        def lookup(row, purpose='recognition'):
            asked.append((row['channel'], purpose));return {'image': image}
        with mock.patch.object(broadcaster, 'lookup_limited', side_effect=lookup):
            self.assertEqual(artwork.sender_pictures(self.service), (1, 1, False))
            self.assertEqual(artwork.sender_pictures(self.service), (0, 0, False))   # erledigt, nicht noch einmal
        m = self.meta()
        self.assertEqual((m['poster'], m['poster_source']), (image, 'Sender'))
        self.assertEqual(asked, [('ARD', 'pictures')])     # 3sat wird nicht gefragt

    def test_poster_from_database_wins_and_sender_not_asked(self):
        with self.db() as c:
            m = self.meta();m['poster'] = 'https://image.tmdb.org/t/p/w500/p.jpg'
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), self.wid))
        with mock.patch.object(broadcaster, 'lookup_limited') as sender:
            self.assertEqual(artwork.sender_pictures(self.service), (0, 0, False))
        sender.assert_not_called()

    def test_paused_sender_retries_later(self):
        with mock.patch.object(broadcaster, 'lookup_limited', side_effect=broadcaster.BudgetExhausted('ARD: Stundenlimit')):
            self.assertEqual(artwork.sender_pictures(self.service), (0, 0, True))
        self.assertFalse(self.meta().get('poster'))
        self.assertNotIn('sender_picture_at', self.meta())
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'image': ''}):
            self.assertEqual(artwork.sender_pictures(self.service), (0, 1, False))
        self.assertIn('sender_picture_at', self.meta())     # kein Bild: nach einer Woche wieder

    def test_open_film_gets_its_own_offer_picture(self):
        with self.db() as c:
            c.execute("UPDATE works SET state='review' WHERE id=?", (self.wid,))
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'image': 'https://img.ardmediathek.de/x.jpg'}):
            self.assertEqual(artwork.sender_pictures(self.service)[0], 1)

    def test_loop_runs_without_database_keys(self):
        import inspect
        src = inspect.getsource(catalog_service.Service.artwork_loop)
        self.assertIn('artwork.sender_pictures(self)', src)


if __name__ == '__main__':
    unittest.main()
