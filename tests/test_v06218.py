"""0.6.218 – Nachbesserung nach BEFUND-06217 (Mac-Prüfung 1.12.2026): ZDF-Bilder in der Fassung ~768x432 (271 → 65 KB);
ein Ausschnitt unter 10 min wird kein Film-Werk (ZDF „Jurassic Park“ 168 s als Film identified)."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import matching  # noqa: E402


class ZdfSmallPictures(unittest.TestCase):
    def test_rewrite(self):
        self.assertEqual(broadcaster.zdf_small('https://www.zdf.de/assets/jp-100~1920x1080?cb=1'), 'https://www.zdf.de/assets/jp-100~768x432?cb=1')
        for same in ('https://www.zdf.de/assets/x~768x432', 'https://www.zdf.de/assets/x~384x216',
                     'https://www.zdf.de/assets/x~1280x1600', 'https://api.ardmediathek.de/image~1920x1080'):
            self.assertEqual(broadcaster.zdf_small(same), same)
        self.assertEqual(broadcaster.page_image_from_html('<meta property="og:image" content="https://www.zdf.de/assets/a~1920x1080">'),
                         'https://www.zdf.de/assets/a~768x432')

    def test_api_picks_768(self):
        d = {'data': {'videoByCanonical': {'teaser': {'image': {'list': {
            'original': 'https://www.zdf.de/a~o', '1920x1080': 'https://www.zdf.de/a~1920x1080',
            '1280x720': 'https://www.zdf.de/a~1280x720', '768x432': 'https://www.zdf.de/a~768x432', '276x155': 'https://www.zdf.de/a~276x155'}}}}}}
        self.assertEqual(broadcaster.parse_zdf(d)['image'], 'https://www.zdf.de/a~768x432')
        d['data']['videoByCanonical']['teaser']['image']['list'] = {'276x155': 'https://www.zdf.de/a~276x155'}
        self.assertEqual(broadcaster.parse_zdf(d)['image'], 'https://www.zdf.de/a~276x155')

    def test_stored_pictures_once(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        for wid, url, src in (('a', 'https://www.zdf.de/assets/a~1920x1080', 'Sender'), ('b', 'https://img.ardmediathek.de/b~1920x1080', 'Sender'),
                              ('c', 'https://www.zdf.de/assets/c~1920x1080', '')):
            m = {'title': wid, 'kind': 'movie', 'poster': url, 'poster_source': src}
            c.execute("INSERT INTO works(id,title,kind,meta,state,updated) VALUES(?,?,?,?,?,0)", (wid, wid, 'movie', json.dumps(m), 'review'))
        self.assertEqual(artwork.shrink_zdf_pictures(c), 1)
        self.assertEqual(artwork.shrink_zdf_pictures(c), 0)
        posters = {r[0]: json.loads(r[1])['poster'] for r in c.execute('SELECT id,meta FROM works')}
        self.assertEqual(posters['a'], 'https://www.zdf.de/assets/a~768x432')
        self.assertTrue(posters['b'].endswith('1920x1080') and posters['c'].endswith('1920x1080'))


class ClipIsNoFilm(unittest.TestCase):
    def cand(self, **kw):
        c = {'kind': 'movie', 'provider': 'TMDB', 'reference_id': '329', 'title': 'Jurassic Park', 'year': 1993,
             'similarity': 1.0, 'confidence': 'high', 'source_duration_seconds': 168}
        c.update(kw)
        return c

    def test_clip_without_runtime_is_refused(self):
        meta = {'title': 'Jurassic Park', 'kind': 'unknown'}
        self.assertIn('Kurzer Ausschnitt, kein vollständiger Film', matching.issues(meta, self.cand(), work_only=True))
        self.assertIsNone(matching.choose(meta, [self.cand()], work_only=True))
        self.assertIsNone(matching.choose(meta, [self.cand(reference_runtime_seconds=7620)], work_only=True))

    def test_real_short_and_feature_stay(self):
        meta = {'title': 'Jurassic Park', 'kind': 'unknown'}
        self.assertEqual(matching.issues(meta, self.cand(imdb_runtime_seconds=480)), [])            # Kurzfilm 8 min
        self.assertEqual(matching.issues(meta, self.cand(source_duration_seconds=7500)), [])        # ganzer Film
        self.assertEqual(matching.issues(meta, self.cand(source_duration_seconds=0)), [])           # Laufzeit unbekannt: wie bisher
        self.assertFalse(matching.clip_as_film(self.cand(kind='series')))

    def db(self, duration, meta=None, state='identified', title='Jurassic Park', desc='Ausschnitt'):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        row = {'channel': 'ZDF', 'topic': 'Spielfilme', 'title': title, 'duration': duration, 'description': desc,
               'url_video': 'https://x.zdf.de/a.mp4', 'url_website': 'https://www.zdf.de/filme/spielfilme/jurassic-park-100.html', 'timestamp': 1}
        catalog.ingest(c, [row])
        wid = c.execute('SELECT id FROM works').fetchone()[0]
        m = {'title': title, 'kind': 'movie', 'year': 1993, 'provider': 'TMDB', 'reference_id': '329', **(meta or {})}
        c.execute("UPDATE works SET kind='movie',state=?,meta=? WHERE id=?", (state, json.dumps(m), wid))
        return c, wid

    def state(self, c, wid):
        r = c.execute('SELECT kind,state,meta FROM works WHERE id=?', (wid,)).fetchone()
        return r['kind'], r['state'], json.loads(r['meta']).get('reference_id')

    def test_heal_reseeds_clip_film(self):
        c, wid = self.db(168)
        n, samples, _ = catalog.reseed_clip_films(c)
        self.assertEqual((n, samples), (1, ['Jurassic Park (168 s)']))
        kind, state, ref = self.state(c, wid)
        self.assertEqual((state, ref), ('pending', None))
        self.assertNotEqual(kind, 'movie')

    def test_heal_keeps(self):
        for args in ((7500, None, 'identified'),                       # ganzer Film
                     (168, {'imdb_runtime_seconds': 480}, 'identified'),   # echter Kurzfilm
                     (168, None, 'matched'),                           # bestätigt
                     (168, None, 'manual')):                           # Nutzerentscheidung
            c, wid = self.db(*args)
            self.assertEqual(catalog.reseed_clip_films(c)[0], 0, args)
            self.assertEqual(self.state(c, wid)[2], '329', args)
        c, wid = self.db(300, desc='Preisgekrönter Kurzfilm über Dinosaurier')
        self.assertEqual(catalog.reseed_clip_films(c)[0], 0)

    def test_heal_runs_once_in_chain(self):
        import inspect
        import catalog_service
        src = inspect.getsource(catalog_service.Service)
        self.assertIn("self.reseed_clip_films();", src)
        self.assertIn("'clip_films_v06218'", src)


if __name__ == '__main__':
    unittest.main()
