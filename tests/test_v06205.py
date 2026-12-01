"""0.6.205 – Mac-Prüfung 0.6.204: „Robin Hood“ (495) und „Robin Hood – Schlitzohr von Sherwood“ (237) stehen nach der Regel „eine
Kennung – eine Kachel“ in einer Kachel mit dem kurzen Namen; TOGGO führt die Serie unter dem langen Namen → unter „Alle“ zwei
Kacheln. Alle Namen einer Kachel zählen fürs anbieterübergreifende Zusammenführen."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import unified_index  # noqa: E402
from test_v0555_dashboard_admin import Portal  # noqa: E402


class AllNamesOfATile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        path = Path(self.dir.name) / 'catalog.db'

        @contextmanager
        def db():
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            try:
                with c:
                    yield c
            finally:
                c.close()
        self.db = db
        imdb = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1', 'year': 2014}
        host = catalog.showkey(dict(imdb, title='Robin Hood'))
        with db() as c:
            catalog.initialize(c)
            rows = [('a%d' % i, 'Robin Hood', host) for i in range(3)] + [('b%d' % i, 'Robin Hood – Schlitzohr von Sherwood', host) for i in range(2)]
            rows += [('c0', 'Der Zauberer', catalog.showkey(dict(imdb, title='Der Zauberer')))]
            for i, (wid, title, show) in enumerate(rows):
                c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,?,?)",
                          (wid, title, 'series', 2014, show, json.dumps(dict(imdb, title=title)), 'matched', 1.0))
                c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                          ('o%d' % i, wid, json.dumps({'title': title, 'channel': 'ZDF', 'url_video': 'https://example.org/v.mp4'}), '', 1, 1.0))
        self.modules = {'toggo': Portal([{'id': 't1', 'kind': 'series', 'title': 'Robin Hood – Schlitzohr von Sherwood', 'year': 2014},
                                         {'id': 't2', 'kind': 'series', 'title': 'Der Zauberlehrling', 'year': 2014}])}
        unified_index.invalidate()
        # ohne Server-Zwischenspeicher (andere Tests im selben Lauf setzen LISTING_DB; dann käme der Katalog „pending“)
        from unittest import mock
        self.patch = mock.patch.object(catalog, 'LISTING_DB', None)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        unified_index.invalidate()
        self.dir.cleanup()

    def test_one_entry_under_all(self):
        page = unified_index.page(self.dir.name, self.db, kind='series', modules=self.modules)
        self.assertFalse(page.get('pending'), page.get('pending'))
        titles = sorted(i['title'] for i in page['items'])
        self.assertEqual(len(titles), 3, titles)                     # Robin Hood (beide Quellen), Der Zauberer, Der Zauberlehrling
        robin = [i for i in page['items'] if i['title'].startswith('Robin Hood')][0]
        self.assertEqual(sorted(o['source'] for o in robin['offers']), ['mediatheken', 'toggo'])

    def test_tile_names(self):
        with self.db() as c:
            names = catalog.tile_names(c)
        self.assertEqual(sorted(names['a0']), ['Robin Hood', 'Robin Hood – Schlitzohr von Sherwood'])
        self.assertNotIn('c0', names)                                  # Kachel mit einem Namen: nichts zusätzlich


if __name__ == '__main__':
    unittest.main()


class SizeHost(unittest.TestCase):
    """0.6.205 (Probe 06205 nach 0.6.204, 107 Doppelkacheln): führt keine Kennung (bestätigte Senderfolgen neben einer viel
    größeren Datenbank-Reihe), stehen alle Werke der kleineren Kennungen in der Kachel der größten; Kennungen bleiben."""

    @classmethod
    def setUpClass(cls):
        import test_v06177
        from unittest import mock
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        rows['basics'] += ['tt700\ttvSeries\theute journal update\theute journal update\t0\t2020\t\\N\t15\tNews',
                           'tt7001\ttvEpisode\tEpisode dated 1 May 2024\tEpisode dated 1 May 2024\t0\t2024\t\\N\t15\tNews',
                           'tt701\ttvSeries\tHeureka\tHeureka!\t0\t1986\t1991\t30\tFamily',
                           'tt7011\ttvEpisode\tDie Brücke\tDie Brücke\t0\t1986\t\\N\t30\tFamily']
        rows['episode'] = rows.get('episode', []) + ['tt7001\ttt700\t\\N\t\\N', 'tt7011\ttt701\t1\t1']
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        import test_v06198
        from unittest import mock
        from test_diagnosis_fixes import database
        import imdb_archive
        self.dir = tempfile.TemporaryDirectory()
        self.patch = mock.patch.object(imdb_archive, 'ACTIVE', self.archive)
        self.patch.start()
        self.db = database(self.dir.name)
        with self.db() as c:
            catalog.initialize(c)
        self.n = 0
        self.add = test_v06198.TopicMajority.add.__get__(self)
        self.ident = test_v06198.ident

    def tearDown(self):
        self.patch.stop()
        self.dir.cleanup()

    def run_pass(self, c):
        a = catalog.apply_topic_majority(c, catalog.topic_majority_moves(c))
        b = catalog.apply_topic_tiles(c, catalog.topic_tile_moves(c))
        d = catalog.apply_topic_tiles(c, catalog.identity_tile_moves(c))
        return a, b, d

    def shows(self, c, ids):
        return {r[0] for r in c.execute('SELECT show_key FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    def idents(self, c, ids):
        return {(json.loads(r[0])['provider'], json.loads(r[0])['reference_id'])
                for r in c.execute('SELECT meta FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    def test_heute_journal_update_and_wahre_verbrechen(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'heute journal update', 2020)
        zdf = self.ident('ZDF Mediathek', 'hju-104', 'heute journal update')
        tvdb = self.ident('TVDB', '457710', 'Wahre Verbrechen', 2024)
        zdf2 = self.ident('ZDF Mediathek', 'true-crime', 'Wahre Verbrechen')
        with self.db() as c:
            host = self.add(c, imdb, 40, 'heute journal update')
            guests = self.add(c, zdf, 9, 'heute journal update', state='matched', verified=True)
            host2 = self.add(c, tvdb, 40, 'Wahre Verbrechen')
            guests2 = self.add(c, zdf2, 12, 'Wahre Verbrechen', state='matched', verified=True)
            self.assertEqual(self.run_pass(c), (0, 21, 0))
            self.assertEqual(self.shows(c, host + guests), {catalog.showkey(imdb)})
            self.assertEqual(self.shows(c, host2 + guests2), {catalog.showkey(tvdb)})
            self.assertEqual(self.idents(c, guests), {('ZDF Mediathek', 'hju-104')})       # Kennung bleibt
            self.assertEqual(self.run_pass(c), (0, 0, 0))                                 # zweiter Lauf still

    def test_hallo_deutschland_unverified_sender_works_too(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'hallo deutschland', 2020)
        zdf = self.ident('ZDF Mediathek', 'hallo-104', 'hallo deutschland')
        with self.db() as c:
            self.add(c, imdb, 30, 'hallo deutschland')
            guests = self.add(c, zdf, 7, 'hallo deutschland', state='matched', verified=True) + self.add(c, zdf, 2, 'hallo deutschland')
            self.run_pass(c)
            self.assertEqual(self.shows(c, guests), {catalog.showkey(imdb)})
            self.assertEqual(self.idents(c, guests), {('ZDF Mediathek', 'hallo-104')})

    def test_left_apart(self):
        with self.db() as c:
            # Heureka: IMDb-Reihe seit über 5 Jahren beendet, Senderfolge aktuell
            self.add(c, self.ident('IMDb Offline', 'tt701', 'Heureka', 1986), 21, 'Heureka')
            self.add(c, self.ident('ZDF Mediathek', 'heureka-100', 'Heureka'), 1, 'Heureka', state='matched', verified=True)
            # keine klare Größe (SWR Sport ARD 138 / IMDb 124)
            self.add(c, self.ident('IMDb Offline', 'tt700', 'SWR Sport', 2020), 12, 'SWR Sport')
            self.add(c, self.ident('ARD Mediathek', 'swr-sport', 'SWR Sport'), 13, 'SWR Sport')
            # Datenbank-Reihen verschiedener Jahre (Extra 3 TMDB 2004 / TVDB 2006, nano TMDB 1994 / TVDB 1999)
            self.add(c, self.ident('TMDB', '62102', 'Extra 3', 2004), 30, 'Extra 3')
            self.add(c, self.ident('TVDB', '255986', 'Extra 3', 2006), 3, 'Extra 3')
            # größte Kennung ist eine Senderreihe (phoenix runde ARD 917 / TMDB 10)
            self.add(c, self.ident('ARD Mediathek', 'phoenix', 'phoenix runde'), 40, 'phoenix runde')
            self.add(c, self.ident('TMDB', '96498', 'phoenix runde', 1997), 3, 'phoenix runde')
            # anderes Thema (Reporter funk)
            self.add(c, self.ident('TMDB', '319412', 'Reporter', 2001), 40, 'Reporter')
            self.add(c, self.ident('ARD Mediathek', 'funk', 'Reporter'), 10, 'reporter')
            self.assertEqual(catalog.topic_tile_moves(c), [])


class GuestsKeepIdentityOnPropagate(SizeHost):
    def test_host_recognition_leaves_guests(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'hallo deutschland', 2020)
        zdf = self.ident('ZDF Mediathek', 'hallo-104', 'hallo deutschland')
        with self.db() as c:
            hosts = self.add(c, imdb, 30, 'hallo deutschland')
            guests = self.add(c, zdf, 7, 'hallo deutschland', state='matched', verified=True) + self.add(c, zdf, 2, 'hallo deutschland')
            pending = 'p1'
            c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                      (pending, 'hallo deutschland', 'series', json.dumps({'kind': 'series', 'title': 'hallo deutschland'}), 'pending',
                       catalog.showkey(imdb), 'hallo deutschland'))
            self.run_pass(c)
            catalog.propagate_series(c, catalog.showkey(imdb), dict(imdb, poster='x'))
            self.assertEqual(self.idents(c, guests), {('ZDF Mediathek', 'hallo-104')})
            self.assertEqual(self.idents(c, [pending]), {('IMDb Offline', 'tt700')})     # ohne Kennung: folgt wie bisher
