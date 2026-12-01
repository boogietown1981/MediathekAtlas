"""0.6.185 – Kinderecke baut alle 3 min neu (Mac 0.6.182, K3; gleicher Code in 0.6.183/0.6.184).

* Solange der gemeinsame Index nach einem fertigen Download (weiches invalidate) erneuert, gilt die bisherige fertige
  Liste; nach RENEW_RETRY wird erneut geprüft (Aufschub statt Neuaufbau).
* Genres nach Inhalt statt MAX(rowid): die Erkennung schreibt Genres neu, ohne dass sich etwas ändert.
* Lokaler Bestand nach dem, was die Kinderecke daraus zeigt (_local_stamp, 0.6.187), statt Zeitpunkt des Einlesens.
* 0.6.187 (Mac 0.6.186): Werke/Angebote/Genres des ganzen Katalogs zählen nicht; Hintergrund-Änderungen gebündelt
  (REBUILD_MIN); Finder-Dialog im Hintergrund (fs_browse.native_start/native_result).
* Download-Markierung (local_titles) prüft eine Datei höchstens alle RESTAT Sekunden, nicht nach jedem Download alle.
* kids_shelf_refreshed nennt die geänderten Teile (changed) und die Aufschübe (postponed_before)."""
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kids_catalog as kc  # noqa: E402
import local_titles  # noqa: E402
import lokal  # noqa: E402
import unified_index  # noqa: E402


class FakeLokal:
    """Lokales Archiv wie am Mac (0.6.186): Einlesen ändert nur den Zeitpunkt, das TMDB-Nachladen schreibt Cover und
    FSK auch zu Titeln, die nie in die Kinderecke kommen."""

    def __init__(self):
        self.attempt = 1000.0
        self.items = {'movies': [
            {'id': 'f' + '1' * 20, 'kind': 'movie', 'title': 'Bolt', 'genre': 'Animation', 'categories': ['Animation'],
             'fsk': 6, 'playable': 1, 'poster': '', 'local_poster': ''},
            {'id': 'f' + '2' * 20, 'kind': 'movie', 'title': 'Lockout', 'genre': 'Action', 'categories': ['Action'],
             'fsk': None, 'playable': 1, 'poster': '', 'local_poster': ''}], 'series': []}

    def state(self, root):
        return {'last_attempt': self.attempt}

    def listing(self, root, view='movies', limit=60, **kw):
        return {'items': [dict(i) for i in self.items['series' if view == 'series' else 'movies']]}

    def enrich_unrelated(self, n):
        """lokal_auto_enrich_batch: Cover/FSK für einen Titel ohne Kinderbezug."""
        self.items['movies'][1].update(fsk=16, poster='https://image.tmdb.org/t/p/w500/%d.jpg' % n)


class ManyRuns(unittest.TestCase):
    def setUp(self):
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._BUILDING.clear)
        self.addCleanup(kc.POSTPONED.clear)
        self.addCleanup(kc.DEFERRED.clear)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'catalog.sqlite3'
        with self.db() as c:
            c.executescript("CREATE TABLE works(id TEXT PRIMARY KEY,title TEXT); CREATE TABLE offers(id TEXT,active INTEGER);"
                            "CREATE TABLE work_genres(work_id TEXT,genre TEXT,PRIMARY KEY(work_id,genre));"
                            "CREATE TABLE kids_choices(key TEXT PRIMARY KEY, choice TEXT, ts REAL);")
            c.executemany('INSERT INTO works VALUES(?,?)', [('w%d' % i, 'T%d' % i) for i in range(20)])
            c.executemany('INSERT INTO work_genres VALUES(?,?)', [('w%d' % i, 'Kinder' if i < 10 else 'Krimi') for i in range(20)])
        self.lokal = FakeLokal()
        self.modules = {'lokal': self.lokal}
        self.content = ['index-1']
        self.renew = [False]
        self.page = lambda root, db, **kw: {'content': self.content[0] + kw['kind'], 'pending': []}

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path)
        try:
            with c:
                yield c
        finally:
            c.close()

    def run_refresh(self):
        value = {'movies': [], 'series': [], 'pending': False}
        events = []
        real_store = kc._build_store

        def store(*a, **k):        # was kids_shelf_refreshed meldet (dort erst ab 2 s Aufbauzeit)
            events.append({'changed': kc._CHANGED.get('/r'), 'postponed_before': kc.POSTPONED.get('/r', 0),
                           'deferred_before': kc.DEFERRED.get('/r', 0)})
            return real_store(*a, **k)
        with mock.patch.object(kc, 'build', return_value=value) as build, mock.patch.object(kc, '_build_store', side_effect=store), \
                mock.patch('diagnostics.event'), \
                mock.patch.object(kc, '_postpone') as postpone, \
                mock.patch.object(kc, '_local_choices', return_value={}), \
                mock.patch.object(kc, '_current_limit', return_value=12), \
                mock.patch.object(unified_index, 'renewing', side_effect=lambda *a: self.renew[0]):
            kc._refresh('/r', self.db, self.modules, True, self.page)
        if '/r' in kc._CACHE:
            kc._CACHE['/r'] = (time.monotonic() - 500, kc._CACHE['/r'][1])      # TTL abgelaufen wie nach 2 min
        return build.call_count, postpone.call_count, events

    def later(self, seconds):
        """Zeit seit dem letzten Aufbau vorstellen."""
        stamp, at = kc._INPUTS['/r']
        kc._INPUTS['/r'] = (stamp, at - seconds)

    def recognition_round(self, n):
        """Laufende Erkennung: Genres neu geschrieben, neue Werke (andere Kennung), Krimi-Etiketten hinzu."""
        with self.db() as c:
            for i in range(20):
                c.execute('DELETE FROM work_genres WHERE work_id=?', ('w%d' % i,))
                c.execute('INSERT INTO work_genres VALUES(?,?)', ('w%d' % i, 'Kinder' if i < 10 else 'Krimi'))
            c.execute('INSERT INTO works VALUES(?,?)', ('n%d' % n, 'Neu'))
            c.execute('INSERT INTO work_genres VALUES(?,?)', ('n%d' % n, 'Krimi'))

    def test_mac_scenario_16_minutes(self):
        """Mac-Prüfung 0.6.186: 16 min offen, Erkennung läuft, TMDB-Nachladen alle 2,5 min, keine Downloads, kein neuer
        Kindertitel → kein weiterer Aufbau (vorher alle 2:10 min mit changed works/genres/lokal)."""
        builds = self.run_refresh()[0]
        for run in range(8):                     # 8 × 2 min
            self.lokal.attempt += 120
            self.lokal.enrich_unrelated(run)
            self.recognition_round(run)
            self.renew[0] = run in (2, 5)        # zwei weiche invalidate (z. B. Lokal-Lauf) dazwischen
            builds += self.run_refresh()[0]
            self.later(120)
        self.assertEqual(builds, 1, 'ohne Änderung an der Kinderliste kein weiterer Aufbau')
        self.assertGreaterEqual(kc.KEPT.get('/r', 0), 6)

    def test_many_runs_with_local_inventory_build_once(self):
        builds = 0
        b, _, _ = self.run_refresh()
        builds += b
        self.assertEqual(builds, 1)
        for run in range(12):
            self.lokal.attempt += 180            # lokales Einlesen ohne Änderung
            self.recognition_round(run)
            self.renew[0] = run % 3 == 0         # nach fertigen Downloads erneuert der Index gerade
            b, p, _ = self.run_refresh()
            builds += b
            if self.renew[0]:
                self.assertEqual(p, 1, 'während der Erneuerung aufgeschoben')
        self.assertEqual(builds, 1, 'ohne echte Änderung kein weiterer Aufbau')
        self.assertGreaterEqual(kc.KEPT.get('/r', 0), 8)
        self.assertGreaterEqual(kc.POSTPONED.get('/r', 0), 4)

    def test_background_changes_are_bundled(self):
        """Index-Inhalt ändert sich (Erkennung stuft einen Kinderfilm um): innerhalb REBUILD_MIN gebündelt, danach ein
        Aufbau, der alle Teile nennt."""
        self.run_refresh()
        self.content[0] = 'index-2'
        self.assertEqual(self.run_refresh()[0], 0)
        self.lokal.items['movies'][0]['poster'] = 'https://image.tmdb.org/t/p/w500/bolt.jpg'   # Cover eines Kindertitels
        self.assertEqual(self.run_refresh()[0], 0)
        self.assertEqual(kc.DEFERRED['/r'], 2)
        self.later(kc.REBUILD_MIN)
        b, _, events = self.run_refresh()
        self.assertEqual(b, 1)
        self.assertEqual(sorted(events[0]['changed']), ['index_movies', 'index_series', 'lokal'])
        self.assertEqual(events[0]['deferred_before'], 2)

    def test_user_actions_rebuild_at_once(self):
        self.run_refresh()
        self.content[0] = 'index-2'
        kc.invalidate(widen=True)                 # Freigabe/Sperre/neu eingelesen gehen über invalidate()
        self.assertEqual(self.run_refresh()[0], 1)

    def test_kids_local_title_change_counts(self):
        self.run_refresh()
        self.lokal.items['movies'].append({'id': 'f' + '3' * 20, 'kind': 'movie', 'title': 'Ostwind', 'genre': 'Familie',
                                           'categories': ['Familie'], 'fsk': 0, 'playable': 1, 'poster': ''})
        self.later(kc.REBUILD_MIN)
        b, _, events = self.run_refresh()
        self.assertEqual(b, 1)
        self.assertEqual(events[0]['changed'], ['lokal'])

    def test_unrelated_local_enrichment_keeps(self):
        self.run_refresh()
        self.lokal.enrich_unrelated(1)
        self.later(kc.REBUILD_MIN)
        self.assertEqual(self.run_refresh()[0], 0)

    def test_index_content_change_after_renewal_rebuilds(self):
        self.run_refresh()
        self.renew[0] = True
        asked = []
        page = self.page
        self.page = lambda root, db, **kw: asked.append(kw['kind']) or page(root, db, **kw)
        self.assertEqual(self.run_refresh()[:2], (0, 1))
        self.assertEqual(sorted(asked), ['movies', 'series'])       # Abfrage stößt die Erneuerung des Index an
        self.renew[0] = False
        self.content[0] = 'index-2'               # nach der Erneuerung wirklich neuer Inhalt (geladener Film vorn)
        self.later(kc.REBUILD_MIN)
        b, _, events = self.run_refresh()
        self.assertEqual(b, 1)
        self.assertEqual(sorted(events[0]['changed']), ['index_movies', 'index_series'])
        self.assertEqual(events[0]['postponed_before'], 1)

    def test_renewing_without_finished_list_builds(self):
        self.renew[0] = True
        self.assertEqual(self.run_refresh()[:2], (1, 0))

    def test_postpone_is_capped_by_keep_max(self):
        self.run_refresh()
        stamp, _ = kc._INPUTS['/r']
        kc._INPUTS['/r'] = (stamp, time.monotonic() - kc.KEEP_MAX - 1)
        self.renew[0] = True
        self.assertEqual(self.run_refresh()[0], 1)

    def test_postponed_run_checks_again(self):
        with mock.patch.object(kc, '_refresh') as refresh:
            kc._postponed_run(kc._GEN[0], '/r', None, None, True, None)
            self.assertEqual(refresh.call_count, 1)
            kc._BUILDING.add('/r')
            kc._postponed_run(kc._GEN[0] - 1, '/r', None, None, True, None)    # nach invalidate: nichts
            self.assertEqual(refresh.call_count, 1)
            self.assertNotIn('/r', kc._BUILDING)


class RealSoftInvalidate(unittest.TestCase):
    """Mit dem echten Speicher des gemeinsamen Index: fertiger Download → weiches invalidate → Aufschub, die Abfrage
    stößt die Erneuerung an, danach gleicher Inhalt → Liste bleibt (kein zweiter Aufbau)."""

    def setUp(self):
        unified_index.invalidate()
        kc.invalidate()
        self.addCleanup(unified_index.invalidate)
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._BUILDING.clear)
        self.builds = []

    def page(self, root, db, kind='movies', genre='', **kw):
        key = (str(root), kind, '', str(genre).casefold(), 'title')

        def builder():
            self.builds.append(kind)
            return {'entries': [{'title': 'Bluey', 'year': 2018, 'offers': [{'source': 'mediatheken', 'id': 'w1'}]}],
                    'pending': []}
        return unified_index._cached(key, builder)

    def refresh(self):
        with mock.patch.object(kc, 'build', return_value={'movies': [], 'series': [], 'pending': False}) as build, \
                mock.patch('diagnostics.event'), mock.patch.object(kc, '_postpone') as postpone:
            kc._refresh('/r', None, None, True, self.page)
        kc._CACHE['/r'] = (time.monotonic() - 500, kc._CACHE['/r'][1])
        return build.call_count, postpone.call_count

    def test_download_done_then_same_content(self):
        self.assertEqual(self.refresh(), (1, 0))
        unified_index.invalidate(soft=True)                 # server.py nach fertigem Auftrag
        self.assertEqual(self.refresh(), (0, 1))            # aufgeschoben, Erneuerung angestoßen
        for _ in range(100):
            if not any(unified_index.renewing('/r', v, kc.CATEGORY) for v in ('movies', 'series')):
                break
            time.sleep(0.02)
        self.assertGreaterEqual(len(self.builds), 4)        # beide Listen neu gebaut
        self.assertEqual(self.refresh(), (0, 0))            # gleicher Inhalt: beibehalten
        self.assertEqual(kc.KEPT.get('/r'), 1)


class LocalTitlesCheap(unittest.TestCase):
    def setUp(self):
        local_titles.forget_files()
        local_titles.invalidate()
        self.addCleanup(local_titles.forget_files)
        self.addCleanup(local_titles.invalidate)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.c = sqlite3.connect(':memory:')
        self.c.executescript('CREATE TABLE downloaded_items(identity TEXT, path TEXT); CREATE TABLE works(id TEXT, show_key TEXT);')
        for i in range(5):
            p = Path(self.tmp.name) / ('f%d.mp4' % i)
            p.write_bytes(b'x')
            self.c.execute('INSERT INTO downloaded_items VALUES(?,?)', ('w%d' % i, str(p)))
            self.c.execute('INSERT INTO works VALUES(?,?)', ('w%d' % i, 'show:a' if i < 2 else None))
        self.c.execute("INSERT INTO works VALUES('w9','show:a')")

    def test_download_done_checks_only_the_new_file(self):
        real = Path.is_file
        calls = []
        with mock.patch.object(Path, 'is_file', autospec=True, side_effect=lambda p: calls.append(p) or real(p)):
            self.assertEqual(len(local_titles.present_downloads(self.c)), 5)
            self.assertEqual(len(calls), 5)
            new = Path(self.tmp.name) / 'neu.mp4'
            new.write_bytes(b'x')
            self.c.execute('INSERT INTO downloaded_items VALUES(?,?)', ('w5', str(new)))
            local_titles.invalidate()                                  # fertiger Download
            self.assertEqual(len(local_titles.present_downloads(self.c)), 6)
            self.assertEqual(len(calls), 6)                            # nur die neue Datei geprüft

    def test_files_are_checked_again_after_restat(self):
        local_titles.present_downloads(self.c)
        (Path(self.tmp.name) / 'f0.mp4').unlink()
        local_titles.invalidate()
        self.assertIn('w0', local_titles.present_downloads(self.c))   # innerhalb RESTAT noch gemerkt
        for key, (t, found) in list(local_titles._STAT.items()):
            local_titles._STAT[key] = (t - local_titles.RESTAT - 1, found)
        local_titles.invalidate()
        self.assertNotIn('w0', local_titles.present_downloads(self.c))

    def test_series_works_memo(self):
        self.assertIn('w9', local_titles.local_works(self.c, series=True))
        sql = []
        self.c.set_trace_callback(sql.append)
        local_titles.invalidate()                                      # fertiger Download ohne neue Datei
        self.assertIn('w9', local_titles.local_works(self.c, series=True))
        self.c.set_trace_callback(None)
        self.assertFalse([q for q in sql if 'show_key' in q])          # Reihen nicht erneut gesucht


class Wiring(unittest.TestCase):
    def test_event_names_changed_parts(self):
        kc._CHANGED['/r'] = ['lokal']
        kc.POSTPONED['/r'] = 2
        self.addCleanup(kc.invalidate)
        slow = lambda *a: (time.sleep(2.05), {'movies': [], 'series': [], 'pending': False})[1]  # noqa: E731
        with mock.patch.object(kc, 'build', side_effect=slow), mock.patch('diagnostics.event') as ev:
            kc._build_store('/r', None, None, True, None)
        kw = [k for a, k in ev.call_args_list if a[0] == 'kids_shelf_refreshed'][0]
        self.assertEqual((kw['changed'], kw['postponed_before']), (['lokal'], 2))

    def test_inputs_use_content_stamps(self):
        src = Path(kc.__file__).read_text(encoding='utf-8')
        body = src[src.index('def _inputs('):src.index('def _changed_parts(')]
        self.assertNotIn('work_genres', body)
        self.assertNotIn('FROM works', body)
        self.assertIn('_local_stamp', body)
        self.assertNotIn('age_stamp', body)
        self.assertIn('RENEWING', body)


class LocalPosterAndUsAge(unittest.TestCase):
    """NFO-Probe Pro 29.11.2026: Archiv flach in einem Ordner, je Film „<Dateiname>-poster.jpg“; 9 Filme nur „PG“."""
    JPEG = b'\xff\xd8\xff\xe0' + b'0' * 40

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data'
        self.root.mkdir()
        self.share = Path(tmp.name) / 'share'
        self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4)
        patch.start()
        self.addCleanup(patch.stop)
        lokal.set_dirs(str(self.root), str(self.share))

    def put(self, rel, data):
        p = self.share / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data, encoding='utf-8') if isinstance(data, str) else p.write_bytes(data)
        return p

    def items(self):
        return {i['title']: i for i in lokal.listing(str(self.root), 'movies', limit='all')['items']}

    def test_flat_folder_takes_the_poster_by_file_stem(self):
        self.put('Bolt - Ein Hund für alle Fälle (2008).mkv', b'video')
        self.put('Bolt - Ein Hund für alle Fälle (2008)-poster.jpg', self.JPEG)
        self.put('Bolt - Ein Hund für alle Fälle (2008)-backdrop.jpg', self.JPEG)
        self.put('Men in Black - International - (2019) - 360p.mp4', b'video')
        self.put('Men in Black - International - (2019) - 360p.nfo',
                 '<movie><title>Men in Black: International</title><mpaa>FSK-12</mpaa><rating>6.6</rating></movie>')
        self.put('Ohne Bild (2001).mkv', b'video')
        self.put('poster.jpg', self.JPEG)                      # gehört bei mehreren Filmen im Ordner zu keinem
        lokal.scan(str(self.root), now=100.0)
        got = self.items()
        bolt, mib, plain = got['Bolt - Ein Hund für alle Fälle'], got['Men in Black: International'], got['Ohne Bild']
        self.assertEqual(bolt['local_poster'], '/api/kids-image?lokal=' + bolt['id'])
        self.assertEqual(bolt['poster'], '')                   # Karten nehmen die Datei (kein https-Bild)
        self.assertEqual(plain['local_poster'], '')
        self.assertEqual((mib['fsk'], mib['age_source']), (12, 'NFO (FSK)'))   # „FSK-12“; <rating> ist die Bewertung
        found = lokal.poster_file(str(self.root), bolt['id'])
        self.assertEqual(found.name, 'Bolt - Ein Hund für alle Fälle (2008)-poster.jpg')
        self.assertIsNone(lokal.poster_file(str(self.root), plain['id']))
        self.assertIsNone(lokal.poster_file(str(self.root), '../etc'))
        self.assertNotIn('path', bolt)

    def test_single_movie_folder_takes_poster_jpg(self):
        self.put('Ostwind/Ostwind (2013).mkv', b'video')
        self.put('Ostwind/poster.jpg', self.JPEG)
        lokal.scan(str(self.root), now=100.0)
        self.assertTrue(self.items()['Ostwind']['local_poster'])

    def test_poster_outside_the_archive_is_refused(self):
        self.put('Heidi (2015).mkv', b'video')
        self.put('Heidi (2015)-poster.jpg', self.JPEG)
        lokal.scan(str(self.root), now=100.0)
        item = self.items()['Heidi']
        db = lokal._connect(str(self.root))
        with db:
            db.execute('UPDATE lokal_items SET local_poster=? WHERE id=?', (str(self.root / 'x.jpg'), item['id']))
        db.close()
        (self.root / 'x.jpg').write_bytes(self.JPEG)
        self.assertIsNone(lokal.poster_file(str(self.root), item['id']))

    def test_us_rating_is_no_fsk(self):
        self.put('Die Schlümpfe (2011).mkv', b'video')
        self.put('Die Schlümpfe (2011).nfo', '<movie><title>Die Schlümpfe</title><genre>Animation</genre><mpaa>PG</mpaa></movie>')
        lokal.scan(str(self.root), now=100.0)
        item = self.items()['Die Schlümpfe']
        self.assertEqual((item['fsk'], item['us_age']), (None, 6))
        self.assertFalse(kc.local_auto(item, 12))             # Warteliste statt von selbst in die Kinderecke

    def test_kids_tile_and_title_page_use_the_file(self):
        self.put('Bolt (2008).mkv', b'video')
        self.put('Bolt (2008)-poster.jpg', self.JPEG)
        lokal.scan(str(self.root), now=100.0)
        item = self.items()['Bolt']
        tile = kc._from_offer({'source': 'lokal', 'item': item}, 'movies')
        self.assertEqual(tile['lokal_picture'], item['id'])
        import portal_title
        with mock.patch.object(lokal, 'item', return_value={'item': dict(item, kind='movie')}):
            m = portal_title.model(str(self.root), 'lokal', item['id'])
        self.assertEqual(m['local_poster'], item['local_poster'])
        self.assertIn(['Cover', 'Datei im Archivordner'], m['provider_facts'])

    def test_bare_fsk_number(self):
        self.put('Narnia (2005).mkv', b'video')
        self.put('Narnia (2005).nfo', '<movie><title>Narnia</title><fsk>12</fsk><rating>7.1</rating></movie>')
        lokal.scan(str(self.root), now=100.0)
        self.assertEqual((self.items()['Narnia']['fsk'], self.items()['Narnia']['age_source']), (12, 'NFO (FSK)'))

    def test_unreachable_share_does_not_reread_every_time(self):
        """Mac-Prüfung 0.6.184: eine nicht eingehängte Freigabe ließ jeden Lauf alle NFO neu lesen."""
        self.put('Bolt (2008).mkv', b'video')
        lokal.set_dirs(str(self.root), [str(self.share), str(self.root / 'nicht-da')])
        self.assertEqual(lokal.scan(str(self.root), now=100.0)[0]['new'], 1)
        self.assertEqual(lokal.scan(str(self.root), now=200.0)[0]['changed'], 0)
        self.assertEqual(lokal.scan(str(self.root), now=300.0)[0]['changed'], 0)

    def test_enrichment_skips_titles_with_a_poster_file_but_takes_offline(self):
        import lokal_enrichment
        self.put('Bolt (2008).mkv', b'video')
        self.put('Bolt (2008)-poster.jpg', self.JPEG)
        self.put('Ostwind (2013).mkv', b'video')
        lokal.scan(str(self.root), now=100.0)
        got = self.items()
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_items SET age=6, age_source='NFO (FSK)'")          # FSK bekannt: nur das Cover zählt
            db.execute("UPDATE lokal_items SET state='offline' WHERE id=?", (got['Ostwind']['id'],))
        db.close()
        pending = lokal_enrichment.artwork_pending(str(self.root), limit=10, now=1.8e9)
        self.assertEqual(pending, [got['Ostwind']['id']])

    def test_title_page_names_the_source(self):
        import portal_title
        self.put('Narnia (2005).mkv', b'video')
        self.put('Narnia (2005).nfo', '<movie><title>Narnia</title><mpaa>FSK-12</mpaa></movie>')
        lokal.scan(str(self.root), now=100.0)
        m = portal_title.model(str(self.root), 'lokal', self.items()['Narnia']['id'])
        self.assertEqual(m['age_rating'], 'FSK 12 · laut NFO (FSK)')


class PosterWiring(unittest.TestCase):
    def test_route_and_frontends(self):
        repo = Path(kc.__file__).parent
        server = (repo / 'server.py').read_text(encoding='utf-8')
        self.assertIn("lokal.poster_file(ROOT,q['lokal'][0][:40])", server)
        self.assertIn("b'\\xff\\xd8\\xff'", server)
        self.assertIn("image('lokal', t.lokal_picture)", (repo / 'web/kids.js').read_text(encoding='utf-8'))
        self.assertIn('localArt(', (repo / 'web/unified_catalog.js').read_text(encoding='utf-8'))
        self.assertIn('localArt(m.local_poster)', (repo / 'web/portal_title.js').read_text(encoding='utf-8'))
        watch = (repo / 'web/watch_mode.js').read_text(encoding='utf-8')     # 0.6.187: Ansehen-Modus
        self.assertIn("local('lokal', id)", watch)
        self.assertIn('image: art(item)', watch)
        self.assertIn("local('lokal', e.ref.lokal)", watch)


class FinderDialogInBackground(unittest.TestCase):
    """Mac-Prüfung 0.6.186 (0.6.174 Punkt 4): Dialog offen → nach 60 s „Dienst antwortet nicht“, nach 600 s BrokenPipe."""

    def test_start_returns_at_once_and_result_is_polled(self):
        import threading
        import fs_browse
        gate = threading.Event()

        def runner(args, **kw):
            gate.wait(5)
            return mock.Mock(returncode=0, stdout='/Volumes/Filme/\n', stderr='')
        started = time.monotonic()
        first = fs_browse.native_start('dir', '', 'Ordner', runner=runner)
        self.assertLess(time.monotonic() - started, 0.5)                  # keine wartende Anfrage
        self.assertTrue(first['pending'])
        self.assertTrue(fs_browse.native_result(first['id'])['pending'])
        again = fs_browse.native_start('dir', runner=runner)              # zweiter Klick: derselbe Dialog
        self.assertEqual((again['id'], again.get('running')), (first['id'], True))
        gate.set()
        for _ in range(100):
            result = fs_browse.native_result(first['id'])
            if not result.get('pending'):
                break
            time.sleep(0.02)
        self.assertEqual((result['path'], result['cancelled']), ('/Volumes/Filme', False))
        self.assertTrue(fs_browse.native_result(first['id']).get('gone'))  # einmal abholbar

    def test_timeout_is_reported(self):
        import subprocess
        import fs_browse

        def runner(args, **kw):
            raise subprocess.TimeoutExpired(args, 600)
        with mock.patch.object(fs_browse, 'NATIVE_TIMEOUT', 0):
            job = fs_browse.native_start('file', runner=runner)['id']
            for _ in range(100):
                result = fs_browse.native_result(job)
                if not result.get('pending'):
                    break
                time.sleep(0.02)
        self.assertTrue(result['cancelled'] and result['timeout'])

    def test_wiring(self):
        repo = Path(kc.__file__).parent
        server = (repo / 'server.py').read_text(encoding='utf-8')
        self.assertIn("@ROUTES.get('/api/fs-native')", server)
        self.assertIn('fs_browse.native_start(', server)
        picker = (repo / 'web/folder_picker.js').read_text(encoding='utf-8')
        self.assertIn("api('fs-native?id='", picker)
        import kids_lock
        self.assertFalse(kids_lock.allowed('GET', '/api/fs-native'))


class Befund06186(unittest.TestCase):
    """Mac-Prüfung 0.6.186: Cover bei gesperrter Kinderecke, Kindertitel ohne Platz, Cover-Herkunft auf der Titelseite."""

    def setUp(self):
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._LAST.clear)
        self.kid = 'f' + 'a' * 20
        kc._LAST['/r'] = {'movies': [{'id': 'lokal:' + self.kid, 'title': 'Bolt', 'source': 'lokal'}], 'series': []}

    def test_locked_corner_only_shows_visible_covers(self):
        self.assertTrue(kc.local_visible('/r', self.kid))
        self.assertFalse(kc.local_visible('/r', 'f' + 'b' * 20))          # Men in Black (FSK 12), nicht in der Kinderecke
        self.assertFalse(kc.local_visible('/andere', self.kid))
        server = (Path(kc.__file__).parent / 'server.py').read_text(encoding='utf-8')
        self.assertIn("if self.kids_locked() and not kids_catalog.local_visible(ROOT,q['lokal'][0][:40])", server)

    def waiting(self, items):
        mod = mock.Mock()
        mod.listing.side_effect = lambda root, view, limit=None: {'items': items if view == 'movies' else []}
        c = sqlite3.connect(':memory:')
        with mock.patch('diagnostics.event') as event:
            out = kc.local_waiting('/r', c, {'lokal': mod})
        return out, event

    def test_kids_category_title_missing_from_the_list_waits(self):
        missing = {'id': 'f' + 'c' * 20, 'kind': 'movie', 'title': 'Nur PG Familienfilm', 'categories': ['Animation', 'Kinder', 'Familie'],
                   'genre': 'Familie, Animation', 'fsk': None, 'us_age': 6, 'playable': 1}
        shown = {'id': self.kid, 'kind': 'movie', 'title': 'Bolt', 'categories': ['Kinder', 'Animation'], 'fsk': None, 'playable': 1}
        out, event = self.waiting([missing, shown])
        self.assertEqual([e['title'] for e in out], ['Nur PG Familienfilm'])
        self.assertIn('nicht in der Kinderecke', out[0]['reason'])
        self.assertEqual(event.call_args[1]['titles'], ['Nur PG Familienfilm'])
        kc._LAST.clear()                                                    # noch keine fertige Liste: nichts melden
        self.assertEqual(self.waiting([missing])[0], [])

    def test_title_page_cover_note(self):
        import portal_title
        item = {'id': self.kid, 'kind': 'movie', 'title': 'Bolt', 'poster': '', 'local_poster': '/api/kids-image?lokal=' + self.kid}
        with mock.patch.object(lokal, 'item', return_value={'item': item}):
            m = portal_title.model('/r', 'lokal', self.kid)
        self.assertEqual(m['cover_note'], 'Datei im Archivordner')
        self.assertIn("['Cover', m.cover_note]", (Path(kc.__file__).parent / 'web/portal_title.js').read_text(encoding='utf-8'))


class Befund06187(unittest.TestCase):
    """Mac-Prüfung 0.6.187: Abruf wartete 32 s, Freigabe 39,7 s, Gründe „wartend/unbekannt/erster“, Finder id=undefined,
    Fassungs-Kachel ohne FSK, „Die Schule der magischen Tiere“ fehlte."""

    def setUp(self):
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._LAST.clear)
        self.addCleanup(kc._BUILDING.clear)
        self.full = {'movies': [{'id': 'lokal:' + 'f' + '1' * 20, 'title': 'Bolt', 'source': 'lokal'}], 'series': [], 'pending': False}

    def first(self):
        with mock.patch.object(kc, 'build', return_value=self.full), mock.patch('diagnostics.event'):
            kc.shelf('/r', None, page=lambda *a, **k: {})

    def test_release_answers_at_once_and_builds_in_background(self):
        self.first()
        kc.invalidate(widen=True)
        with mock.patch.object(kc, 'build') as build, mock.patch.object(kc, '_refresh') as refresh:
            out = kc.shelf('/r', None, page=lambda *a, **k: {})
        self.assertEqual(build.call_count, 0)                              # kein wartender Aufbau
        self.assertEqual(refresh.call_count, 1)
        self.assertEqual(out['movies'][0]['title'], 'Bolt')
        self.assertEqual(kc._REASON[0], 'freigabe')
        self.assertTrue(out['renewing'])                                    # kids.js fragt nach 3 s wieder
        self.assertIn("else if (cat.renewing) setTimeout(load, 3000);", (Path(kc.__file__).parent / 'web/kids.js').read_text(encoding='utf-8'))

    def test_reason_is_named(self):
        self.first()
        kc.invalidate(widen=True, reason='lokal_neu')
        seen = []
        real = kc._build_store
        with mock.patch.object(kc, 'build', return_value=self.full), mock.patch('diagnostics.event'), \
                mock.patch.object(kc, '_build_store', side_effect=lambda *a, **k: seen.append(list(kc._CHANGED.get('/r') or [])) or real(*a, **k)), \
                mock.patch.object(kc, '_inputs', return_value=(('index_movies', 'x'),)):
            kc._refresh('/r', None, None, True, None)
        self.assertEqual(seen, [['lokal_neu']])

    def test_hard_invalidate_still_waits(self):
        self.first()
        kc.invalidate()                                                    # Altersgrenze: nie die alte Liste
        self.assertNotIn('/r', kc._CACHE)

    def test_local_release_is_added_at_once(self):
        self.first()
        item = {'id': 'f' + '2' * 20, 'kind': 'movie', 'title': 'Die Schule der magischen Tiere', 'categories': ['Familie'],
                'genre': 'Familie', 'fsk': None, 'playable': 1, 'poster': ''}
        mod = mock.Mock()
        mod.listing.side_effect = lambda root, view, limit=None: {'items': [item] if view == 'movies' else []}
        kc.invalidate(widen=True)
        with mock.patch.object(kc, '_local_choices', return_value={'lokal:' + item['id']: 'allow'}), \
                mock.patch.object(kc, '_current_limit', return_value=12):
            self.assertTrue(kc.add_local('/r', None, {'lokal': mod}, item['id']))
        titles = [t['title'] for t in kc._CACHE['/r'][1]['movies']]
        self.assertIn('Die Schule der magischen Tiere', titles)
        self.assertEqual(kc._CACHE['/r'][0], float('-inf'))               # Neuaufbau folgt trotzdem

    def test_kids_category_title_missing_from_index_is_added(self):
        item = {'id': 'f' + '3' * 20, 'kind': 'movie', 'title': 'Die Schule der magischen Tiere 2', 'categories': ['Kinder', 'Familie'],
                'genre': 'Familie', 'fsk': 0, 'playable': 1, 'poster': ''}
        mod = mock.Mock()
        mod.listing.side_effect = lambda root, view, limit=None: {'items': [item] if view == 'movies' else []}
        with mock.patch.object(kc, '_local_choices', return_value={}):
            got = kc._allowed_local('/r', None, 'movies', set(), {'lokal': mod}, 12)
            self.assertEqual([t['title'] for t in got], ['Die Schule der magischen Tiere 2'])
            present = {'title:' + kc._title_key('Die Schule der magischen Tiere 2')}       # schon über den Index da
            self.assertEqual(kc._allowed_local('/r', None, 'movies', present, {'lokal': mod}, 12), [])
            item['fsk'] = 16
            self.assertEqual(kc._allowed_local('/r', None, 'movies', set(), {'lokal': mod}, 12), [])

    def test_version_tile_takes_the_age_of_another_version(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_v06182 import row
        a = dict(row(1, 'Narnia - (2005) - 2160p.mkv', ref_title='Narnia', ref_year=2005, gb=20), fsk=None, poster='', local_poster='')
        b = dict(row(2, 'Narnia - (2005) - 720p.mp4', ref_title='Narnia', ref_year=2005, gb=2), fsk=12, age_source='NFO (FSK)',
                 poster='', local_poster='/api/kids-image?lokal=f%020d' % 2)
        out = lokal.group_versions([a, b])
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]['fsk'], out[0]['age_source']), (12, 'NFO (FSK)'))
        self.assertEqual(out[0]['local_poster'], '/api/kids-image?lokal=f%020d' % 2)
        tile = kc._from_offer({'source': 'lokal', 'item': out[0]}, 'movies')
        self.assertEqual(tile['lokal_picture'], 'f%020d' % 2)

    def test_finder_poll_keeps_the_id(self):
        import fs_browse
        import threading
        gate = threading.Event()
        job = fs_browse.native_start('dir', runner=lambda args, **kw: gate.wait(5) and mock.Mock(returncode=0, stdout='/x\n', stderr=''))
        self.assertEqual(fs_browse.native_result(job['id'])['id'], job['id'])
        gate.set()
        for _ in range(250):                                              # Dialog-Faden abwarten, sonst übernimmt der nächste Test ihn
            if not fs_browse.native_result(job['id']).get('pending'):
                break
            time.sleep(0.02)
        picker = (Path(kc.__file__).parent / 'web/folder_picker.js').read_text(encoding='utf-8')
        self.assertIn("api('fs-native?id='+encodeURIComponent(job))", picker)

    def test_background_sources_do_not_invalidate(self):
        server = (Path(kc.__file__).parent / 'server.py').read_text(encoding='utf-8')
        body = server[server.index('def lokal_ages(ages):'):server.index('kids_rules.EXTRA_SOURCES[:]')]
        self.assertNotIn('kids_catalog.invalidate', body)
        self.assertIn("if not lokal_tile:catalog.invalidate_listings(drop=True);unified_index.invalidate()", server)
        src = Path(lokal.__file__).read_text(encoding='utf-8')
        self.assertIn("changed = changed or bool(summary and any(e.get('new') or e.get('gone') or e.get('offline') for e in summary))", src)


if __name__ == '__main__':
    unittest.main()
