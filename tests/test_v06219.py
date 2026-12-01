"""0.6.219 – Z1/Z2 aus BEFUND-06218 (ZDF „~original“, Suchtreffer im Ansehen-Modus zuerst laden), Personenseite
(Björn 1.12.2026: „nach Vorbild Infuse/Jellyfin“) und NFO für heruntergeladene Filme."""
import contextlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import download_nfo  # noqa: E402
import imdb_archive  # noqa: E402
import people  # noqa: E402


class ZdfOriginal(unittest.TestCase):
    def test_original_becomes_small(self):
        self.assertEqual(broadcaster.zdf_small('https://www.zdf.de/assets/milady-100~original?cb=1'),
                         'https://www.zdf.de/assets/milady-100~768x432?cb=1')
        self.assertEqual(broadcaster.zdf_small('https://www.zdf.de/assets/milady-100~original'),
                         'https://www.zdf.de/assets/milady-100~768x432')
        # nur ZDF-Bildadressen unter /assets/, kein Wortteil
        for same in ('https://www.zdf.de/filme/x~original', 'https://www.zdf.de/assets/x~originalfassung'):
            self.assertEqual(broadcaster.zdf_small(same), same)

    def test_stored_original_shrunk_once(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        catalog.set_state(c, 'zdf_small_v06218', {'works': 3})       # Lauf von 0.6.218 schon geschehen
        m = {'title': 'Die drei Musketiere – Milady', 'kind': 'movie', 'poster': 'https://www.zdf.de/assets/m~original', 'poster_source': 'Sender'}
        c.execute("INSERT INTO works(id,title,kind,meta,state,updated) VALUES('m','x','movie',?,'matched',0)", (json.dumps(m),))
        self.assertEqual(artwork.shrink_zdf_pictures(c), 1)
        self.assertEqual(artwork.shrink_zdf_pictures(c), 0)
        self.assertEqual(json.loads(c.execute("SELECT meta FROM works").fetchone()[0])['poster'], 'https://www.zdf.de/assets/m~768x432')


class WatchSearchEager(unittest.TestCase):
    def test_search_hits_load_first(self):
        js = (ROOT / 'web' / 'watch_mode.js').read_text(encoding='utf-8')
        self.assertIn("o.eager ? 'eager' : 'lazy'", js)
        self.assertIn("fetchPriority = 'high'", js)
        self.assertIn('fromCatalog(row, i < 24)', js)


def make_archive(folder):
    path = Path(folder) / 'imdb' / 'imdb_archive.db'
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript(imdb_archive.SCHEMA)
    c.execute('INSERT INTO snapshot VALUES(1700000000,NULL)')
    c.executemany('INSERT INTO name_basics VALUES(?,?,?,?,?,?)', [
        ('nm0000001', 'Anna Beispiel', 1970, None, 'actress,producer', 'tt0000010,tt0000099'),
        ('nm0000002', 'Bert Regie', 1950, 2020, 'director,writer', 'tt0000010'),
        ('nm0000003', 'Anna Beispiel', 1990, None, 'actress', ''),          # Namensgleiche, anderer Titel
    ])
    c.executemany('INSERT INTO title_basics VALUES(?,?,?,?,?,?,?,?,?)', [
        ('tt0000010', 'movie', 'Der Testfilm', 'Der Testfilm', 0, 2001, None, 95, 'Drama'),
        ('tt0000011', 'tvSeries', 'Die Testserie', 'Die Testserie', 0, 2010, 2012, 45, 'Krimi'),
        ('tt0000012', 'movie', 'Lokaler Film', 'Lokaler Film', 0, 1999, None, 100, 'Komödie'),
        ('tt0000099', 'movie', 'Nicht hier', 'Nicht hier', 0, 1995, None, 90, 'Drama'),
    ])
    c.executemany('INSERT INTO title_principals VALUES(?,?,?,?,?,?)', [
        ('tt0000010', 1, 'nm0000001', 'actress', None, '["Marie"]'),
        ('tt0000010', 2, 'nm0000002', 'director', None, None),
        ('tt0000011', 1, 'nm0000001', 'actress', None, '["Kommissarin Lenz"]'),
        ('tt0000012', 1, 'nm0000001', 'actress', None, '["Gast"]'),
        ('tt0000099', 1, 'nm0000003', 'actress', None, '["Andere"]'),
    ])
    c.executemany('INSERT INTO title_crew VALUES(?,?,?)', [('tt0000010', 'nm0000002', 'nm0000002,nm0000001')])
    c.commit();c.close()
    return imdb_archive.Archive(folder, threading.Event())


class PersonPage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.root = Path(self.tmp.name)
        self.old = imdb_archive.ACTIVE
        imdb_archive.ACTIVE = make_archive(self.root)
        self.assertTrue(imdb_archive.ACTIVE.updated)
        self.cat = self.root / 'catalog.db'
        c = sqlite3.connect(self.cat);catalog.initialize(c)
        rows = [('w1', 'movie', 'matched', '', {'title': 'Der Testfilm', 'year': 2001, 'provider': 'IMDb Offline', 'reference_id': 'tt0000010',
                                                'poster': 'https://image.tmdb.org/t/p/w342/a.jpg'}),
                ('w2', 'movie', 'review', '', {'title': 'Ungeprüft', 'provider': 'IMDb Offline', 'reference_id': 'tt0000099'}),
                ('e1', 'series', 'identified', 'show:test', {'title': 'Die Testserie', 'provider': 'IMDb Offline', 'reference_id': 'tt0000011'}),
                ('e2', 'series', 'identified', 'show:test', {'title': 'Die Testserie', 'provider': 'IMDb Offline', 'reference_id': 'tt0000011'})]
        for wid, kind, state, show, m in rows:
            c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,?,0)',
                      (wid, m['title'], kind, m.get('year'), show, json.dumps(m), state))
        c.commit();c.close()
        # 0.6.253 (Code-Review F1): echte Datenbank der lokalen Medien (lokal._connect), nicht eine selbst angelegte Datei
        import lokal
        lk = lokal._connect(str(self.root))
        cols = {r[1] for r in lk.execute('PRAGMA table_info(lokal_items)')}
        self.assertIn('local_poster', cols)
        lk.execute("INSERT INTO lokal_items(id,kind,title,year,poster,imdb_id,local_poster) VALUES('f0123456789abcdef0123','movie','Lokaler Film',1999,'','tt0000012','x.jpg')")
        lk.commit();lk.close()

    def tearDown(self):
        imdb_archive.ACTIVE = self.old
        people.STATUS.update(indexed=0, titles=0, at=0.0, running=False, error='')
        self.tmp.cleanup()

    @contextlib.contextmanager
    def db(self):
        c = sqlite3.connect(self.cat);c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def test_index_and_person(self):
        self.assertEqual(people.build_index(self.root, self.db, pause=0), 3)      # Film, Serie, lokaler Film; nicht der ungeprüfte
        self.assertEqual(people.build_index(self.root, self.db, pause=0), 0)      # inkrementell
        calls = []

        def tmdb(path, params):
            calls.append((path, params.get('language')))
            if path.startswith('find/'):
                return {'person_results': [{'id': 77, 'profile_path': '/p.jpg'}]}
            if params.get('language') == 'de-DE':
                return {'biography': '', 'birthday': '1970-03-04', 'place_of_birth': 'Köln', 'profile_path': '/p.jpg'}
            return {'biography': 'An actress.'}
        d = people.person(self.root, self.db, 'nm0000001', 'Anna Beispiel', key='k', tmdb=tmdb)
        self.assertEqual(d['birth_year'], 1970)
        self.assertEqual(d['professions'], ['Schauspiel', 'Produktion'])
        self.assertEqual((d['biography'], d['biography_language'], d['birthday'], d['place_of_birth']), ('An actress.', 'en', '1970-03-04', 'Köln'))
        self.assertEqual(d['photo_file'], 'p.jpg')
        src = {(t['source'], t['id']): t for t in d['titles']}
        self.assertEqual(set(src), {('work', 'w1'), ('show', 'show:test'), ('lokal', 'f0123456789abcdef0123')})
        self.assertIn('Rolle: Marie', src[('work', 'w1')]['roles'])
        self.assertIn('Drehbuch', src[('work', 'w1')]['roles'])
        self.assertEqual(src[('lokal', 'f0123456789abcdef0123')]['poster'], '/api/kids-image?lokal=f0123456789abcdef0123')
        self.assertEqual([k['in_catalog'] for k in d['known_for']], [True, False])
        # zweiter Aufruf: TMDB aus dem Zwischenspeicher, das Foto ist als Besetzungsfoto freigegeben
        n = len(calls)
        people.person(self.root, self.db, 'nm0000001', key='k', tmdb=tmdb)
        self.assertEqual(len(calls), n)
        import cast_photos
        self.assertTrue(cast_photos._known(self.root, 'p.jpg'))
        # Werk nicht mehr erkannt → fällt aus der Liste, ohne neuen Indexlauf
        with self.db() as c:
            c.execute("UPDATE works SET state='review' WHERE id='w1'")
        d = people.person(self.root, self.db, 'nm0000001', key='')
        self.assertNotIn(('work', 'w1'), {(t['source'], t['id']) for t in d['titles']})

    def test_no_id_only_inside_title(self):
        people.build_index(self.root, self.db, pause=0)
        d = people.person(self.root, self.db, '', 'Anna Beispiel')
        self.assertEqual(d['imdb_id'], '')
        self.assertIn('keine IMDb-Kennung', d['note'])
        # im Titel tt0000010 gibt es genau eine „Anna Beispiel“ → eindeutig
        d = people.person(self.root, self.db, '', 'anna  beispiel', tconst='tt0000010')
        self.assertEqual(d['imdb_id'], 'nm0000001')
        # Regie nur über title_crew
        self.assertEqual(people.person(self.root, self.db, '', 'Bert Regie', tconst='tt0000010')['imdb_id'], 'nm0000002')
        # anderer Titel: die Namensgleiche, nicht die erste
        self.assertEqual(people.person(self.root, self.db, '', 'Anna Beispiel', tconst='tt0000099')['imdb_id'], 'nm0000003')
        self.assertEqual(people.person(self.root, self.db, '', 'Niemand', tconst='tt0000010')['imdb_id'], '')

    def test_without_archive(self):
        imdb_archive.ACTIVE = None
        self.assertEqual(people.build_index(self.root, self.db, pause=0), 0)
        d = people.person(self.root, self.db, 'nm0000001', 'Anna Beispiel')
        self.assertIn('IMDb-Archiv', d['note'])
        self.assertEqual(d['titles'], [])

    def test_tmdb_offline_not_cached(self):
        def broken(path, params):
            raise OSError('offline')
        d = people.tmdb_person(self.root, 'k', 'nm0000001', broken)
        self.assertEqual(d['error'], 'OSError')
        ok = people.tmdb_person(self.root, 'k', 'nm0000001', lambda p, q: {'person_results': []})
        self.assertEqual(ok, {})


class PersonRoutes(unittest.TestCase):
    def test_ui_wired(self):
        js = (ROOT / 'web' / 'titleview.js').read_text(encoding='utf-8')
        for needle in ("api('person?'", "api('work-item?'", "AtlasPortalTitle?.open('lokal'", 'row.dataset.tt=tt', 'c.dataset.nm=p.imdb_id'):
            self.assertIn(needle, js)
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for needle in ("@ROUTES.get('/api/person')", "@ROUTES.get('/api/work-item')", "@ROUTES.post('/api/download-nfo')",
                       'people.index_loop', 'download_nfo.loop'):
            self.assertIn(needle, server)
        build = (ROOT / 'build_macos.py').read_text(encoding='utf-8')
        self.assertIn("'people.py'", build);self.assertIn("'download_nfo.py'", build)


class DownloadNfo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory();self.dir = Path(self.tmp.name)
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)
        self.c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')

    def tearDown(self):
        self.c.close()
        self.tmp.cleanup()

    def add(self, name, *, work=None, state='matched', nfo=None, kind='movie', cat=None):
        video = self.dir / (name + '.mkv');video.write_bytes(b'x')
        if nfo is not None:
            video.with_suffix('.nfo').write_bytes(nfo)
        meta = {'kind': kind, 'title': name, 'year': 2001, 'provider': 'Pluto TV', 'reference_id': None, 'genres': []}
        job = {'id': name, 'source': {'_id': 'o-' + name}, 'metadata': meta, 'path': str(video), 'state': 'done'}
        self.c.execute("INSERT INTO jobs VALUES(?,?,'done')", (name, json.dumps(job)))
        if work:
            m = cat or {'title': name + ' (erkannt)', 'year': 2001, 'provider': 'IMDb Offline', 'reference_id': 'tt0000010',
                        'cast': [{'name': 'Anna Beispiel', 'role': 'Marie'}], 'directors': ['Bert Regie']}
            self.c.execute("INSERT INTO works(id,title,kind,meta,state,updated) VALUES(?,?,'movie',?,?,0)", (work, name, json.dumps(m), state))
            self.c.execute("INSERT INTO offers(id,work_id,payload,rank,seen) VALUES(?,?,'{}',0,0)", ('o-' + name, work))
        return video

    @staticmethod
    def ids(video):
        return {u.get('type'): u.text for u in ET.parse(video.with_suffix('.nfo')).getroot().iter('uniqueid')}

    def test_cases(self):
        plain = b'<?xml version="1.0"?><movie><title>alt</title><fileinfo><streamdetails><video><codec>h264</codec></video></streamdetails></fileinfo></movie>'
        missing = self.add('Fehlt', work='w1')
        noid = self.add('OhneKennung', work='w2', nfo=plain)
        other = self.add('Andere', work='w3', nfo=b'<movie><uniqueid type="imdb">tt0000099</uniqueid></movie>')
        same = self.add('Gleich', work='w4', nfo=b'<movie><uniqueid type="imdb">tt0000010</uniqueid></movie>')
        unknown = self.add('Unerkannt', work='w5', state='review', nfo=plain)
        broken = self.add('Kaputt', work='w6', nfo=b'<movie><title>')
        bare = self.add('OhneWerk')
        self.add('Folge', kind='series')
        gone = self.add('Weg', work='w7');gone.unlink()
        dry = download_nfo.check(self.c, [self.dir], apply=False)
        self.assertFalse(missing.with_suffix('.nfo').exists())
        self.assertEqual((dry['created'], dry['updated'], dry['conflicts'], dry['unreadable'], dry['missing_files']), (1, 1, 1, 1, 1))   # 0.6.260: ohne Kennung keine NFO
        r = download_nfo.check(self.c, [self.dir])
        self.assertEqual((r['created'], r['updated'], r['conflicts'], r['ok'], r['unrecognized']), (1, 1, 1, 1, 1))
        self.assertEqual(self.ids(missing), {'imdb': 'tt0000010'})
        root = ET.parse(missing.with_suffix('.nfo')).getroot()
        self.assertEqual(root.findtext('title'), 'Fehlt (erkannt)')
        self.assertEqual(root.findtext('director'), 'Bert Regie')
        self.assertEqual(self.ids(noid), {'imdb': 'tt0000010'})
        self.assertEqual(ET.parse(noid.with_suffix('.nfo')).getroot().findtext('fileinfo/streamdetails/video/codec'), 'h264')
        self.assertEqual(noid.with_suffix('.nfo.bak').read_bytes() if noid.with_suffix('.nfo.bak').exists()
                         else noid.with_name(noid.stem + '.nfo.bak').read_bytes(), plain)
        self.assertEqual(self.ids(other), {'imdb': 'tt0000099'})                   # abweichend: unverändert
        self.assertEqual(self.ids(same), {'imdb': 'tt0000010'})
        self.assertEqual(unknown.with_suffix('.nfo').read_bytes(), plain)
        self.assertEqual(broken.with_suffix('.nfo').read_bytes(), b'<movie><title>')
        self.assertFalse(bare.with_suffix('.nfo').exists())   # 0.6.260 (Björn 1.12. 22:18): ohne Erkennung keine NFO
        self.assertFalse((self.dir / 'Folge.nfo').exists())
        again = download_nfo.check(self.c, [self.dir])
        self.assertEqual((again['created'], again['updated']), (0, 0))
        self.assertFalse(list(self.dir.glob('*.partial')))

    def test_sidecar_streams(self):
        video = self.add('MitJson', work='w1')
        video.with_suffix('.metadata.json').write_text(json.dumps({'metadata': {'kind': 'movie', 'title': 'MitJson', 'year': 2001},
                                                                    'streams': [{'type': 'audio', 'language': 'deu'}], 'duration': 5400}))
        download_nfo.check(self.c, [self.dir])
        root = ET.parse(video.with_suffix('.nfo')).getroot()
        self.assertEqual(root.findtext('fileinfo/streamdetails/audio/language'), 'ger')   # 0.6.254: Kodi-Schreibweise (Code-Review F3)
        self.assertEqual(root.findtext('runtime'), '90')


if __name__ == '__main__':
    unittest.main()
