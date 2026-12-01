"""0.6.184 – Lokale Medien mit Cover und FSK, Reihenfilme in Nebenschreibweisen, Mehrteiler als Miniserie, Magazin-Genres.

* Björn 29.11.2026: „ein paar ohne Cover … dann wäre eine Erwartung, dass ein Cover online nachgeladen wird“ und
  „Die Unglaublichen, Die Schlümpfe, Die Eiskönigin … keine FSK“: NFO-Altersfelder (mpaa, certification, fsk) in allen
  gängigen Schreibweisen; http-Bilder bekannter Dienste als https; Nachladen über TMDB (Plakat, Freigabe DE) und
  Wikidata-FSK über die IMDb-Nummer; nichts in die Archivordner. Kinderecke: Familie/Animation mit FSK bis zur Grenze
  von selbst.
* Diagnose Pro 0.6.181: R2 (Reihe: Titel, Tippfehler, „Mankells“, „, Kripo Gotland“), M1 („Kronprinz Rudolf (1/2)“ =
  Folge 1 der IMDb-Miniserie), G2 (SRF „Einstein“, DW „Shift“)."""
import contextlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import kids_catalog  # noqa: E402
import kids_rules  # noqa: E402
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import test_v06177  # noqa: E402

T = 1.8e9


class NfoAge(unittest.TestCase):
    def test_spellings(self):
        cases = {'Germany:12 / USA:PG-13': (12, 'NFO (FSK)'), 'FSK 6': (6, 'NFO (FSK)'), 'de/16': (16, 'NFO (FSK)'),
                 'DE:0': (0, 'NFO (FSK)'), 'Ohne Altersbeschränkung': (0, 'NFO (FSK)'), 'FSK ab 12': (12, 'NFO (FSK)'),
                 'Freigegeben ab 6 Jahren': (6, 'NFO (FSK)'), 'Rated PG': (6, 'NFO (US-Freigabe)'), 'PG-13': (12, 'NFO (US-Freigabe)'),
                 'US:G': (0, 'NFO (US-Freigabe)'), 'TV-MA': (16, 'NFO (US-Freigabe)')}
        for value, want in cases.items():
            self.assertEqual(lokal.nfo_age([value]), want, value)
        self.assertIsNone(lokal.nfo_age(['NR']))
        self.assertIsNone(lokal.nfo_age(['', None]))
        self.assertEqual(lokal.nfo_age(['Rated PG', 'Germany:0']), (0, 'NFO (FSK)'))     # deutsche Angabe zuerst

    def test_https_images(self):
        self.assertEqual(lokal.https_image('http://image.tmdb.org/t/p/original/a.jpg'), 'https://image.tmdb.org/t/p/original/a.jpg')
        self.assertEqual(lokal.https_image('https://x.example/a.jpg'), 'https://x.example/a.jpg')
        for bad in ('http://example.com/a.jpg', '/Volumes/Movie/poster.jpg', 'poster.jpg', 'https://x/a b.jpg', ''):
            self.assertEqual(lokal.https_image(bad), '', bad)

    def test_read_nfo(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.nfo'
            p.write_text('<movie><title>Die Unglaublichen</title><mpaa>FSK 6</mpaa>'
                         '<thumb aspect="poster">http://image.tmdb.org/t/p/original/u.jpg</thumb></movie>', encoding='utf-8')
            out = lokal.read_nfo(p)
            self.assertEqual((out['age'], out['age_source'], out['poster']), (6, 'NFO (FSK)', 'https://image.tmdb.org/t/p/original/u.jpg'))
            p.write_text('<movie><title>X</title><certification>Germany:12 / USA:PG-13</certification>'
                         '<art><poster>https://image.tmdb.org/t/p/w500/x.jpg</poster></art></movie>', encoding='utf-8')
            out = lokal.read_nfo(p)
            self.assertEqual((out['age'], out['age_source'], out['poster']), (12, 'NFO (FSK)', 'https://image.tmdb.org/t/p/w500/x.jpg'))


class Scan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'share';self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4);patch.start();self.addCleanup(patch.stop)
        lokal.set_dirs(str(self.root), str(self.share))

    def put(self, rel, data):
        p = self.share / rel;p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding='utf-8') if isinstance(data, str) else p.write_bytes(data)
        return p

    def test_age_read_and_old_rows_read_again_once(self):
        self.put('Die Schlümpfe (2011).mkv', b'video')
        self.put('Die Schlümpfe (2011).nfo', '<movie><title>Die Schlümpfe</title><year>2011</year><mpaa>Rated PG</mpaa></movie>')
        lokal.scan(str(self.root), now=100.0)
        item = lokal.listing(str(self.root), 'movies')['items'][0]
        # 0.6.185: US-Freigabe ist keine FSK (us_age, Warteliste)
        self.assertEqual((item['fsk'], item['us_age'], item['age_source']), (None, 6, 'NFO (US-Freigabe)'))
        # Bestand aus 0.6.183: Altersfeld nie gelesen – das nächste Einlesen liest die (unveränderte) NFO einmal neu
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_items SET age=NULL, age_source=''")
            lokal._set(db, 'describe_version', '')
            db.execute("DELETE FROM lokal_state WHERE name LIKE 'describe_version:%'")   # 0.6.187: Stand je Ordner
        db.close()
        self.assertIsNone(lokal.listing(str(self.root), 'movies')['items'][0]['fsk'])
        summary = lokal.scan(str(self.root), now=200.0)
        self.assertEqual(summary[0]['changed'], 1)
        self.assertEqual(lokal.listing(str(self.root), 'movies')['items'][0]['us_age'], 6)
        self.assertEqual(lokal.scan(str(self.root), now=300.0)[0]['changed'], 0)        # danach wieder inkrementell

    def online(self, item_id, **values):
        db = lokal._connect(str(self.root))
        with db:
            for k, v in values.items():
                db.execute('UPDATE lokal_items SET %s=? WHERE id=?' % k, (v, item_id))
        db.close()

    def test_priority_poster_and_categories(self):
        self.put('Die Unglaublichen (2004).mkv', b'video')
        self.put('Die Unglaublichen (2004).nfo', '<movie><title>Die Unglaublichen</title><year>2004</year><mpaa>PG</mpaa>'
                 '<uniqueid type="imdb">tt0317705</uniqueid><genre>Animation</genre><genre>Familie</genre></movie>')
        lokal.scan(str(self.root), now=100.0)
        item = lokal.listing(str(self.root), 'movies')['items'][0]
        self.assertEqual((item['fsk'], item['us_age'], item['poster']), (None, 6, ''))   # 0.6.185: US ≠ FSK
        self.online(item['id'], wiki_age=12)
        self.assertEqual(lokal.listing(str(self.root), 'movies')['items'][0]['age_source'], 'Wikidata (FSK)')
        self.online(item['id'], online_age=6, online_age_source='TMDB (FSK)', online_poster='https://image.tmdb.org/t/p/w500/i.jpg')
        item = lokal.listing(str(self.root), 'movies')['items'][0]
        self.assertEqual((item['fsk'], item['age_source'], item['poster']), (6, 'TMDB (FSK)', 'https://image.tmdb.org/t/p/w500/i.jpg'))
        for key in ('online_poster', 'wiki_age', 'online_checked'):
            self.assertNotIn(key, item)
        page = lokal.item(str(self.root), item['id'])['item']
        self.assertEqual((page['fsk'], page['poster']), (6, 'https://image.tmdb.org/t/p/w500/i.jpg'))
        import portal_title
        model = portal_title.model(str(self.root), 'lokal', item['id'])
        self.assertEqual(model['age_rating'], 'FSK 6 · laut TMDB (FSK)')   # 0.6.187: mit Quelle
        self.assertIn(['Altersfreigabe laut', 'TMDB (FSK)'], model['provider_facts'])

    def test_poster_from_the_reference_report(self):
        self.put('Ostwind (2013).mkv', b'video')
        lokal.scan(str(self.root), now=100.0)
        item_id = lokal.listing(str(self.root), 'movies')['items'][0]['id']
        with mock.patch.object(lokal_enrichment, 'all_cached', return_value={item_id: {'metadata': {'poster': 'https://image.tmdb.org/t/p/w500/o.jpg'}}}):
            self.assertEqual(lokal.listing(str(self.root), 'movies')['items'][0]['poster'], 'https://image.tmdb.org/t/p/w500/o.jpg')

    def test_artwork_via_imdb_number(self):
        self.put('Bibi & Tina (2014).mkv', b'video')
        self.put('Bibi & Tina (2014).nfo', '<movie><title>Bibi &amp; Tina</title><year>2014</year><uniqueid type="imdb">tt3123456</uniqueid></movie>')
        lokal.scan(str(self.root), now=100.0)
        item_id = lokal.listing(str(self.root), 'movies')['items'][0]['id']
        self.assertIn(item_id, lokal_enrichment.artwork_pending(str(self.root), now=T))
        calls = []

        def fetch(path, key, params=None):
            calls.append(path)
            if path.startswith('find/'):
                return {'movie_results': [{'id': 241}]}
            return {'poster_path': '/b.jpg', 'release_dates': {'results': [
                {'iso_3166_1': 'US', 'release_dates': [{'certification': 'PG'}]},
                {'iso_3166_1': 'DE', 'release_dates': [{'certification': ''}, {'certification': '0'}]}]}}
        out = lokal_enrichment.artwork(str(self.root), item_id, {'tmdb': 'k' * 32}, fetch=fetch, now=T, report={'status': 'unchecked'})
        self.assertEqual(out, {'status': 'ok', 'poster': True, 'age': 0})
        self.assertEqual(calls, ['find/tt3123456', 'movie/241'])
        item = lokal.listing(str(self.root), 'movies')['items'][0]
        self.assertEqual((item['fsk'], item['age_source'], item['poster']), (0, 'TMDB (FSK)', 'https://image.tmdb.org/t/p/w500/b.jpg'))
        self.assertNotIn(item_id, lokal_enrichment.artwork_pending(str(self.root), now=T + 100))     # 30 Tage Ruhe
        # ohne TMDB-Schlüssel: nichts geholt, trotzdem gemerkt (kein Dauerversuch)
        self.put('Ohne (2010).mkv', b'video')
        lokal.scan(str(self.root), now=400.0)
        other = [i['id'] for i in lokal.listing(str(self.root), 'movies')['items'] if i['title'] == 'Ohne'][0]
        self.assertEqual(lokal_enrichment.artwork(str(self.root), other, {}, now=T, report={})['status'], 'no_key')
        self.assertNotIn(other, lokal_enrichment.artwork_pending(str(self.root), now=T + 100))

    def test_artwork_error_retries_next_day(self):
        self.put('Film (2010).nfo', '<movie><title>Film</title><uniqueid type="tmdb">55</uniqueid></movie>')
        self.put('Film (2010).mkv', b'video')
        lokal.scan(str(self.root), now=100.0)
        item_id = lokal.listing(str(self.root), 'movies')['items'][0]['id']

        def broken(*a, **k):
            raise ValueError('Dienst antwortet mit HTTP 503')
        self.assertEqual(lokal_enrichment.artwork(str(self.root), item_id, {'tmdb': 'k' * 32}, fetch=broken, now=T, report={})['status'], 'error')
        self.assertNotIn(item_id, lokal_enrichment.artwork_pending(str(self.root), now=T + 3600))
        self.assertIn(item_id, lokal_enrichment.artwork_pending(str(self.root), now=T + 86400 + 1))

    def test_wikidata_round_includes_local_numbers(self):
        self.put('Die Eiskönigin (2013).mkv', b'video')
        self.put('Die Eiskönigin (2013).nfo', '<movie><title>Die Eiskönigin</title><uniqueid type="imdb">tt2294629</uniqueid></movie>')
        lokal.scan(str(self.root), now=100.0)
        self.assertEqual(lokal_enrichment.wiki_refs(str(self.root)), ['tt2294629'])
        path = Path(self.root) / 'catalog.sqlite3'

        @contextlib.contextmanager
        def db():
            c = sqlite3.connect(path);c.row_factory = sqlite3.Row
            try:
                yield c
                c.commit()
            finally:
                c.close()
        with db() as c:
            catalog.initialize(c)
        asked = []

        def query(refs, version=''):
            asked.extend(refs)
            return {'tt2294629': 0, 'tt2294629#label': 'FSK 0'}
        stored = []
        sources = [(lambda all_refs=False: lokal_enrichment.wiki_refs(str(self.root), all_refs=all_refs),
                    lambda ages: stored.append(dict(ages)) or lokal_enrichment.store_wiki_ages(str(self.root), ages))]
        with mock.patch.object(kids_rules, 'EXTRA_SOURCES', sources):
            kids_rules.fetch_round(db, query=query, gap=0)
        self.assertEqual(asked[:1], ['tt2294629'])
        self.assertEqual(stored[-1], {'tt2294629': 0})
        item = lokal.listing(str(self.root), 'movies')['items'][0]
        self.assertEqual((item['fsk'], item['age_source']), (0, 'Wikidata (FSK)'))
        with mock.patch.object(kids_rules, 'EXTRA_SOURCES', sources):
            asked.clear();kids_rules.fetch_round(db, query=query, gap=0)
        self.assertNotIn('tt2294629', asked)                                    # 60 Tage Ruhe


class KidsAuto(unittest.TestCase):
    def item(self, **kw):
        base = {'id': 'f' + '1' * 20, 'kind': 'movie', 'title': 'Die Unglaublichen', 'year': 2004, 'playable': 1, 'offline_share': False,
                'categories': ['Familie', 'Animation', 'Action'], 'genre': 'Animation, Familie', 'local': True, 'fsk': 6}
        return dict(base, **kw)

    def test_rule(self):
        self.assertTrue(kids_catalog.local_auto(self.item(), 12))
        self.assertTrue(kids_catalog.local_auto(self.item(fsk=12), 12))
        self.assertFalse(kids_catalog.local_auto(self.item(fsk=12), 6))
        self.assertFalse(kids_catalog.local_auto(self.item(fsk=None), 12))            # ohne FSK: Warteliste
        self.assertFalse(kids_catalog.local_auto(self.item(categories=['Horror', 'Animation']), 12))
        self.assertFalse(kids_catalog.local_auto(self.item(categories=['Drama'], genre='Drama'), 12))
        self.assertFalse(kids_catalog.local_auto(self.item(fsk=16), 18))

    def test_in_without_release_and_not_waiting(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'c.sqlite3'

        @contextlib.contextmanager
        def db():
            c = sqlite3.connect(path)
            try:
                yield c
                c.commit()
            finally:
                c.close()
        items = [self.item(), self.item(id='f' + '2' * 20, title='Ohne FSK', fsk=None)]

        class Mod:
            @staticmethod
            def listing(root, view, limit=None):
                return {'items': [] if view == 'series' else items}
        mods = {'lokal': Mod}
        added = kids_catalog._allowed_local('/r', db, 'movies', set(), mods, 12)
        self.assertEqual([(t['title'], t['freigabe'], t['fsk']) for t in added], [('Die Unglaublichen', False, 6)])
        with db() as c:
            self.assertEqual([w['title'] for w in kids_catalog.local_waiting('/r', c, mods)], ['Ohne FSK'])
            kids_rules.choose(c, 'tile', 'lokal:' + 'f' + '1' * 20, 'block', 'Die Unglaublichen')
        self.assertEqual(kids_catalog._allowed_local('/r', db, 'movies', set(), mods, 12), [])       # Sperre gilt


EXTRA_ROWS = {
    'basics': [
        'tt60\ttvSeries\tDaheim in den Bergen\tDaheim in den Bergen\t0\t2018\t\\N\t89\tDrama',
        'tt61\ttvEpisode\tAlte Pfade – Neue Wege\tAlte Pfade – Neue Wege\t0\t2024\t\\N\t89\tDrama',
        'tt62\ttvSeries\tWallander\tWallander\t0\t2005\t\\N\t90\tCrime',
        'tt63\ttvEpisode\tOffene Rechnungen\tOffene Rechnungen\t0\t2013\t\\N\t89\tCrime',
        'tt64\ttvSeries\tMaria Wern\tMaria Wern\t0\t2008\t\\N\t90\tCrime',
        'tt65\ttvEpisode\tEine andere Welt\tEine andere Welt\t0\t2016\t\\N\t89\tCrime',
        'tt66\ttvSeries\tDonna Leon\tDonna Leon\t0\t2000\t\\N\t90\tCrime',
        'tt67\ttvEpisode\tVenezianische Scharade\tVenezianische Scharade\t0\t2014\t\\N\t89\tCrime',
        'tt70\ttvMiniSeries\tKronprinz Rudolf\tKronprinz Rudolf\t0\t2006\t2006\t90\tDrama',
        'tt71\ttvEpisode\tTeil 1\tTeil 1\t0\t2006\t\\N\t92\tDrama',
        'tt72\ttvEpisode\tTeil 2\tTeil 2\t0\t2006\t\\N\t93\tDrama',
        'tt73\ttvMiniSeries\tUnschuldig\tUnschuldig\t0\t2018\t2018\t90\tDrama',
        'tt74\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2018\t\\N\t88\tDrama',
        'tt75\ttvEpisode\tEpisode #1.2\tEpisode #1.2\t0\t2018\t\\N\t88\tDrama',
        'tt76\ttvEpisode\tEpisode #1.3\tEpisode #1.3\t0\t2018\t\\N\t88\tDrama',
    ],
    'episode': ['tt61\ttt60\t6\t2', 'tt63\ttt62\t3\t4', 'tt65\ttt64\t4\t1', 'tt67\ttt66\t1\t24',
                'tt71\ttt70\t1\t1', 'tt72\ttt70\t1\t2', 'tt74\ttt73\t1\t1', 'tt75\ttt73\t1\t2', 'tt76\ttt73\t1\t3'],
}


class Recognition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in EXTRA_ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hit(self, title, fn=None, year=None):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            return (fn or catalog.reihe_episode)({'kind': 'movie', 'title': title, 'year': year},
                                                 {'title': title, 'topic': 'Filme im Ersten', 'duration': 5340, 'timestamp': 1795100000})

    def test_r2_spellings(self):
        for title, ref, ep in (('Daheim in den Bergen: Alte Pfade – Neue Wege', 'tt60', 2),
                               ('Offene Rechnungen – Mankells Wallander', 'tt62', 4),
                               ('Maria Wern, Kripo Gotland - Eine andere Welt', 'tt64', 1),
                               ('Donna Leon 82) – Venezianische Scharade', 'tt66', 24)):
            got = self.hit(title)
            self.assertIsNotNone(got, title)
            self.assertEqual((got[1]['reference_id'], got[1]['episode'], got[1]['series_film']), (ref, ep, 1), title)
        self.assertEqual(self.hit('Bretonisches Gold – Kommissar Dupin')[1]['reference_id'], 'tt1')     # bisherige Form bleibt
        self.assertIsNone(self.hit('Gleicher Name – Doppelt'))                                           # mehrdeutig bleibt offen

    def test_pairs_keep_articles(self):
        self.assertNotIn(('Familiengeheimnis', 'Utta Danella'), catalog.reihe_pairs('Das Familiengeheimnis (2) – Utta Danella'))

    def test_m1_miniseries_part(self):
        meta, cand = self.hit('Kronprinz Rudolf (1/2)', catalog.miniseries_part)
        self.assertEqual((cand['kind'], cand['reference_id'], cand['season'], cand['episode'], cand['episode_reference_id']),
                         ('series', 'tt70', 1, 1, 'tt71'))
        self.assertTrue(cand['episode_verified'] and cand['reihe_episode'])
        self.assertEqual((cand['series_film_title'], cand['film_part'], cand['film_parts']), ('Kronprinz Rudolf (1/2)', 1, 2))
        self.assertEqual(self.hit('Kronprinz Rudolf (2/2)', catalog.miniseries_part)[1]['episode_reference_id'], 'tt72')
        self.assertIsNone(self.hit('Unschuldig (2/2)', catalog.miniseries_part))             # IMDb: 3 Folgen, nicht 2
        self.assertEqual(self.hit('Unschuldig (2/3)', catalog.miniseries_part)[1]['episode'], 2)
        self.assertIsNone(self.hit('Kronprinz Rudolf (1/2)', catalog.miniseries_part, year=2015))   # Jahr passt nicht
        self.assertIsNone(self.hit('Kronprinz Rudolf', catalog.miniseries_part))

    def test_requeue_list_and_wiring(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row
        catalog.initialize(c)
        for wid, title in (('w1', 'Daheim in den Bergen: Alte Pfade – Neue Wege'), ('w2', 'Kronprinz Rudolf (1/2)'),
                           ('w3', 'Bretonisches Gold – Kommissar Dupin'), ('w4', 'Einfacher Film')):
            c.execute("INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)", (wid, title, 'movie', json.dumps({'title': title}), 'retry'))
        self.assertEqual(sorted(catalog.reihe_v06184_works(c)), ['w1', 'w2'])
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("hit=catalog.miniseries_part(m,entry['source']) or hit", src)   # 0.6.191: Mehrteiler vor bloßer Reihe
        self.assertIn("'reihen_v06184'", src)


class MagazineGenres(unittest.TestCase):
    def test_names_and_channels(self):
        self.assertEqual(broadcaster.magazine_genres('Einstein', 'SRF'), ['Wissenschaft'])
        self.assertEqual(broadcaster.magazine_genres('Shift', 'DW'), ['Technik'])
        self.assertEqual(broadcaster.magazine_genres('Einstein', 'ZDF'), [])
        self.assertEqual(broadcaster.magazine_genres('Einstein und Co', 'SRF'), [])

    def test_heal(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row
        catalog.initialize(c)
        for wid, topic, channel, genres in (('w1', 'Einstein', 'SRF', ['Nachrichten']), ('w2', 'Shift', 'DW', ['Kultur']),
                                             ('w3', 'Einstein', 'ZDF', ['Kultur'])):
            c.execute("INSERT INTO works(id,title,kind,meta,state,topic) VALUES(?,?,?,?,?,?)",
                      (wid, topic, 'series', json.dumps({'title': topic, 'genres': genres, 'genre_source': catalog.BACKFILL_SOURCE}), 'format', topic))
            c.execute('INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,?,1)', ('o' + wid, wid, json.dumps({'channel': channel})))
            for g in genres:
                c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
        n, samples, last = catalog.magazine_backfill_heal(c)
        self.assertEqual((n, last), (2, 'w3'))
        got = {r[0]: r[1] for r in c.execute('SELECT work_id,genre FROM work_genres')}
        self.assertEqual(got, {'w1': 'Wissenschaft', 'w2': 'Technik', 'w3': 'Kultur'})
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("'derived_genres_v06184'", src)


class UndoBlockRestores(unittest.TestCase):
    """Mac-Prüfung 0.6.183 (a): Zurücknehmen direkt nach der Sperre – Heidi kam erst nach 2:23 min zurück."""
    def setUp(self):
        kids_catalog.invalidate(); kids_catalog._LAST.clear(); kids_catalog._REMOVED.clear()
        self.addCleanup(kids_catalog.invalidate); self.addCleanup(kids_catalog._LAST.clear)
        self.addCleanup(kids_catalog._BUILDING.clear); self.addCleanup(kids_catalog._REMOVED.clear)

    def shelf(self, value):
        with mock.patch.object(kids_catalog, 'build', return_value=value), mock.patch.object(kids_catalog, '_follow_up'), \
                mock.patch('diagnostics.event'):
            out = kids_catalog.shelf('/r', None, page=lambda *a, **k: {})
            # 0.6.188: eine veraltete Liste stößt den Neuaufbau im Hintergrund an – er muss noch mit dem Ersatz-build
            # laufen (CI Python 3.9: der Faden lief nach dem Ende des Patches mit dem echten build und ersetzte _LAST)
            for t in threading.enumerate():
                if t.name == 'kids_shelf_refresh':
                    t.join(5)
            return out

    def test_undo_brings_the_tile_back_at_once(self):
        import test_v06183
        full, pending = test_v06183.FULL, test_v06183.PENDING
        self.shelf(full)
        before = [t['id'] for t in full['series']]
        kids_catalog.invalidate(narrow=[{'kind': 'show', 'id': 'k7'}])
        self.assertNotIn('mediatheken:s7', [t['id'] for t in self.shelf(pending)['series']])
        kids_catalog._CACHE.clear()
        kids_catalog.invalidate(widen=True, restore=[{'kind': 'show', 'id': 'k7'}])
        out = self.shelf(pending)
        self.assertFalse(out['pending'])
        self.assertEqual([t['id'] for t in out['series']], before)            # an alter Stelle zurück
        kids_catalog._CACHE.clear()
        self.shelf(full)                                                         # fertige Liste: Merker leer
        self.assertEqual(kids_catalog._REMOVED, {})

    def test_server_restores_on_undo(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('kids_catalog.invalidate(widen=widen,narrow=narrow,restore=restore,', src)


class OrdinalPart(unittest.TestCase):
    """Mac-Prüfung 0.6.183 (b): „Das Konto, 2. Teil“ (2003) als dritte Karte neben „Das Konto (1)/(2)“."""
    def test_runtime_explains_the_ordinal_part(self):
        film = {'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt9', 'title': 'Das Konto', 'year': 2004,
                'similarity': 1.0, 'runtime_mismatch': True, 'imdb_runtime_seconds': 180 * 60}
        out = catalog.runtime_explained({'kind': 'movie', 'title': 'Das Konto, 2. Teil', 'year': 2003},
                                        {'title': 'Das Konto, 2. Teil', 'duration': 89 * 60}, [film])
        self.assertEqual((out[0]['runtime_explained'], out[0]['title'], out[0]['film_part']), ('mehrteiler', 'Das Konto (2/2)', 2))

    def test_search_title_and_requeue(self):
        import metadata
        self.assertEqual(metadata.query_title('Das Konto, 2. Teil'), 'Das Konto')
        self.assertEqual(metadata.query_title('Der Teil'), 'Der Teil')
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row
        catalog.initialize(c)
        for wid, title in (('w1', 'Das Konto, 2. Teil'),
                           ('w2', 'Die Giacomettis – Eine außergewöhnliche Künstlerfamilie – Dokumentarfilm von Susanna Fanzun, Schweiz 2023')):
            c.execute("INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)", (wid, title, 'movie', json.dumps({'title': title}), 'review'))
        self.assertEqual(sorted(catalog.reihe_v06184_works(c)), ['w1', 'w2'])
        self.assertEqual(broadcaster.magazine_genres('ttt - titel, thesen, temperamente', 'ARD'), ['Kultur'])


class Wiring(unittest.TestCase):
    def test_server_and_ui(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('kids_rules.EXTRA_SOURCES[:]=', src)
        js = (ROOT / 'web' / 'unified_catalog.js').read_text(encoding='utf-8')
        self.assertIn("'FSK '+aged.fsk", js)
        kids = (ROOT / 'kids_catalog.py').read_text(encoding='utf-8')
        self.assertIn('_local_stamp(root, db, modules, limit)', kids)   # 0.6.187: Kacheln mit FSK und Bild


if __name__ == '__main__':
    unittest.main()
