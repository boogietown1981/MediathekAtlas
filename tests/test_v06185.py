"""0.6.185 – Kinderecke baut alle 3 min neu (Mac 0.6.182, K3; gleicher Code in 0.6.183/0.6.184).

* Solange der gemeinsame Index nach einem fertigen Download (weiches invalidate) erneuert, gilt die bisherige fertige
  Liste; nach RENEW_RETRY wird erneut geprüft (Aufschub statt Neuaufbau).
* Genres nach Inhalt statt MAX(rowid): die Erkennung schreibt Genres neu, ohne dass sich etwas ändert.
* Lokaler Bestand nach Inhalt (lokal.kids_stamp) statt Zeitpunkt des letzten Einlesens.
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
    """Lokales Archiv, dessen Einlesen nur den Zeitpunkt ändert (wie Björns Rhythmus ohne neue Dateien)."""

    def __init__(self):
        self.attempt = 1000.0
        self.content = 'bestand-a'

    def state(self, root):
        return {'last_attempt': self.attempt}

    def kids_stamp(self, root):
        return self.content


class ManyRuns(unittest.TestCase):
    def setUp(self):
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.addCleanup(kc._BUILDING.clear)
        self.addCleanup(kc.POSTPONED.clear)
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
            events.append({'changed': kc._CHANGED.get('/r'), 'postponed_before': kc.POSTPONED.get('/r', 0)})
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

    def rewrite_genres(self):
        """Wie ein Erkennungsergebnis: DELETE + INSERT derselben Genres (neue rowid)."""
        with self.db() as c:
            for i in range(20):
                c.execute('DELETE FROM work_genres WHERE work_id=?', ('w%d' % i,))
                c.execute('INSERT INTO work_genres VALUES(?,?)', ('w%d' % i, 'Kinder' if i < 10 else 'Krimi'))

    def test_many_runs_with_local_inventory_build_once(self):
        builds = 0
        b, _, _ = self.run_refresh()
        builds += b
        self.assertEqual(builds, 1)
        for run in range(12):                    # 12 × 2 min ≈ 24 min Laufzeit, aber unter KEEP_MAX je Aufbau geprüft
            self.lokal.attempt += 180            # lokales Einlesen ohne Änderung
            self.rewrite_genres()                # Erkennung schreibt dieselben Genres neu
            self.renew[0] = run % 3 == 0         # nach fertigen Downloads erneuert der Index gerade
            b, p, _ = self.run_refresh()
            builds += b
            if self.renew[0]:
                self.assertEqual(p, 1, 'während der Erneuerung aufgeschoben')
            if run == 5:                          # KEEP_MAX nicht auslösen: Stempelalter zurücksetzen wie ein Aufbau
                stamp, _ = kc._INPUTS['/r']
                kc._INPUTS['/r'] = (stamp, time.monotonic())
        self.assertEqual(builds, 1, 'ohne echte Änderung kein weiterer Aufbau')
        self.assertGreaterEqual(kc.KEPT.get('/r', 0), 8)
        self.assertGreaterEqual(kc.POSTPONED.get('/r', 0), 4)

    def test_real_local_change_rebuilds_and_names_the_part(self):
        self.run_refresh()
        self.lokal.content = 'bestand-b'          # neuer Film im Archiv
        b, _, events = self.run_refresh()
        self.assertEqual(b, 1)
        self.assertEqual(events[0]['changed'], ['lokal'])

    def test_real_genre_change_rebuilds(self):
        self.run_refresh()
        with self.db() as c:
            c.execute("INSERT INTO work_genres VALUES('w15','Kinder')")
        b, _, events = self.run_refresh()
        self.assertEqual(b, 1)
        self.assertEqual(events[0]['changed'], ['genres'])

    def test_unrelated_genre_change_keeps(self):
        self.run_refresh()
        with self.db() as c:
            c.execute("INSERT INTO work_genres VALUES('w3','Dokumentation')")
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


class LokalKidsStamp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        db = lokal._connect(self.root)
        with db:
            db.execute("INSERT INTO lokal_items(id,kind,title,year,genre,state,path) VALUES('m1','movie','Die Schlümpfe',2011,'Animation','ok','/x/a.mkv')")
            db.execute("INSERT INTO lokal_items(id,kind,title,state) VALUES('s1','series','Bluey','ok')")
            db.execute("INSERT INTO lokal_items(id,kind,title,series_id,state) VALUES('e1','episode','Folge 1','s1','ok')")
        db.close()

    def stamp(self):
        return lokal.kids_stamp(self.root)

    def test_scan_time_alone_is_no_change(self):
        first = self.stamp()
        db = lokal._connect(self.root)
        with db:
            lokal._set(db, 'last_attempt', time.time())
            db.execute("UPDATE lokal_items SET seen=?, mtime=?", (time.time(), 5.0))
        db.close()
        self.assertEqual(self.stamp(), first)

    def test_content_changes_count(self):
        first = self.stamp()
        for sql in ("UPDATE lokal_items SET online_age=6 WHERE id='m1'",
                    "INSERT INTO lokal_items(id,kind,title,series_id,state) VALUES('e2','episode','Folge 2','s1','ok')",
                    "UPDATE lokal_items SET state='offline' WHERE id='m1'",
                    "INSERT INTO lokal_items(id,kind,title,state) VALUES('m2','movie','Ostwind','ok')"):
            db = lokal._connect(self.root)
            with db:
                db.execute(sql)
            db.close()
            now = self.stamp()
            self.assertNotEqual(now, first, sql)
            first = now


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
        self.assertNotIn('MAX(rowid) FROM work_genres', body)
        self.assertIn('kids_stamp', body)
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

    def test_kids_stamp_sees_a_new_poster_file(self):
        self.put('Bolt (2008).mkv', b'video')
        lokal.scan(str(self.root), now=100.0)
        before = lokal.kids_stamp(str(self.root))
        self.put('Bolt (2008)-poster.jpg', self.JPEG)
        db = lokal._connect(str(self.root))
        with db:
            lokal._set(db, 'describe_version', '')         # Bild allein ändert die Videodatei nicht
        db.close()
        lokal.scan(str(self.root), now=200.0)
        self.assertNotEqual(lokal.kids_stamp(str(self.root)), before)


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


if __name__ == '__main__':
    unittest.main()
