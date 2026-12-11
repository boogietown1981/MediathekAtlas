"""0.6.383. Björn 11.12.2026 9:23 „Ja, beides“ (PROBE-06383-VIERZEHN): (1) Runde 4 – „Culture Pop“ und „Kino+“ als Kennung
beliebiger ARTE-Beiträge und drei fremde Filme bei ARTE werden zurückgenommen und gesperrt, eigene Rücknahme (part='round4');
(2) fünf Filme, die je als IMDb- und als TMDB-Eintrag doppelt lagen, werden zusammengelegt (part='pairs')."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

STAMP = 1782086400
# Kürzel: (Titel, Sender, Art, Anbieter, Kennung, Zustand, imdb_id)
CASES = {
    'tracks': ('Tracks', 'ARTE.FR', 'series', 'IMDb Offline', 'tt3168934', 'identified', ''),
    'sugar': ('Sugar man', 'ARTE.FR', 'series', 'IMDb Offline', 'tt3168934', 'identified', ''),
    'anna': ('Vier Nächte mit Anna', 'ARTE.DE', 'series', 'IMDb Offline', 'tt14622282', 'identified', ''),
    'reste': ('Ça reste entre nous', 'ARTE.FR', 'movie', 'IMDb Offline', 'tt0120564', 'matched', 'tt0120564'),
    'river': ('Red River', 'ARTE.EN', 'movie', 'IMDb Offline', 'tt1498568', 'matched', 'tt1498568'),
    'heart': ('Hungry Heart', 'ARTE.DE', 'movie', 'TMDB', '1701999', 'matched', 'tt3838758'),
    'kino_funk': ('Kino+', 'Funk.net', 'series', 'IMDb Offline', 'tt14622282', 'identified', ''),      # anderer Sender: bleibt
    'river_zdf': ('Red River', 'ZDF', 'movie', 'IMDb Offline', 'tt1498568', 'matched', 'tt1498568'),   # anderer Sender: bleibt
    'tracks_hand': ('Tracks', 'ARTE.DE', 'series', 'IMDb Offline', 'tt3168934', 'manual', ''),         # von Hand: bleibt
    'andere': ('Metropolis', 'ARTE.DE', 'series', 'IMDb Offline', 'tt31689340', 'identified', ''),     # andere Kennung: bleibt
}
RETRACTED = ('tracks', 'sugar', 'anna', 'reste', 'river', 'heart')
# Name: (IMDb-Nummer, TMDB-Kennung, Zustand IMDb-Werk, Zustand TMDB-Werk)
PAIRS = {'beatles': ('tt2531318', '391698', 'matched', 'matched'), 'grueffelo': ('tt1461418', '28118', 'matched', 'manual'),
         'kapitol': ('tt15520020', '879535', 'manual', 'manual'),          # beide von Hand: bleibt getrennt
         'fremd': ('tt9999999', '424242', 'matched', 'matched')}          # nicht in der Liste: bleibt getrennt


def offer(c, name, title, channel, n, minutes=25):
    url = 'https://example.org/r383-%s.mp4' % name
    catalog.ingest(c, [{'title': '%s %s' % (title, name), 'topic': title, 'duration': minutes * 60, 'channel': channel,
                        'description': 'w' * 70 + name, 'url_video': url, 'timestamp': STAMP + 900 + n}])
    return c.execute("SELECT id,work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()


def fill(c):
    ids = {}
    for n, (name, (title, channel, kind, provider, ref, state, imdb)) in enumerate(CASES.items()):
        _, wid = offer(c, name, title, channel, n)
        m = {'title': title, 'kind': kind, 'provider': provider, 'reference_id': ref, 'genres': ['Drama']}
        if imdb:m['imdb_id'] = imdb
        c.execute('UPDATE works SET title=?,kind=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?', (title, kind, json.dumps(m), state, wid))
        ids[name] = wid
    return ids


def fill_pairs(c):
    """Je Paar zwei Film-Werke unter ihrer Zielkennung (wie save_metadata), je ein Angebot, ein Alias. Returns {Name: (IMDb-Werk, TMDB-Werk)}."""
    out = {}
    for n, (name, (tt, tmdb, sa, sb)) in enumerate(PAIRS.items()):
        pair = []
        for side, (provider, ref, state, genres) in enumerate((('IMDb Offline', tt, sa, ['Dokumentation']), ('TMDB', tmdb, sb, ['Musik']))):
            oid, fresh = offer(c, 'p%s%d' % (name, side), 'Film ' + name, 'PHOENIX' if side else '3Sat', 50 + n * 2 + side, minutes=95)
            m = {'title': 'Film ' + name, 'kind': 'movie', 'year': 2016, 'provider': provider, 'reference_id': ref, 'imdb_id': tt,
                 'state': 'auto_matched', 'genres': genres}
            if side:m['poster'] = 'https://example.org/p.jpg'
            wid = catalog.canonical(m)
            c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (wid, m['title'], 'movie', 2016, '', json.dumps(m), state, STAMP, 1, 9e9, 'Film'))
            for g in genres:c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, g))
            c.execute('UPDATE offers SET work_id=? WHERE id=?', (wid, oid))
            for t in ('work_genres', 'film_hints'):c.execute('DELETE FROM ' + t + ' WHERE work_id=?', (fresh,))
            c.execute('DELETE FROM works WHERE id=?', (fresh,));c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)', (fresh, wid))
            pair.append(wid)
        out[name] = tuple(pair)
    c.execute('INSERT OR REPLACE INTO downloaded_items VALUES(?,?,?)', (out['grueffelo'][1], '/x/grueffelo.mkv', STAMP))
    return out


def dump(c):
    return {t: [tuple(r) for r in c.execute('SELECT * FROM %s ORDER BY 1,2' % t)] for t in ('works', 'offers', 'work_genres', 'work_aliases', 'downloaded_items')}


class Round4(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)
            c.execute("INSERT OR REPLACE INTO series_templates VALUES('culture et pop','IMDb Offline','tt3168934',?)", (json.dumps({'title': 'Culture Pop', 'kind': 'series'}),))
            c.execute("INSERT OR REPLACE INTO series_templates VALUES('anderes','TVDB','99',?)", (json.dumps({'title': 'Anderes', 'kind': 'series'}),))

    def ref(self, c, name):
        meta, state = c.execute('SELECT meta,state FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(meta).get('reference_id'), state

    def test_only_arte_once_with_own_undo(self):
        events = []
        with self.db() as c:
            before = dump(c)
            self.assertEqual(catalog.retract_foreign_round(c, lambda n, **kw: events.append((n, kw)), round=catalog.FOREIGN_ROUND4), 6)
            for name in CASES:
                ref, state = self.ref(c, name)
                if name in RETRACTED:self.assertEqual((ref, state), (None, 'pending'), name)
                else:self.assertEqual((ref, state), (CASES[name][4], CASES[name][5]), name)
            self.assertEqual(events[0][1]['round'], 'v06383')
            self.assertEqual(events[0][1]['by_name'], {'Culture Pop': 2, 'Kino+': 1, 'Ça reste entre nous': 1, 'Red River': 1, 'Hungry Heart': 1})
            self.assertEqual([r[0] for r in c.execute('SELECT topic FROM series_templates ORDER BY 1')], ['anderes'])
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4), 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM identity_retractions WHERE rule='foreign_v06383'").fetchone()[0], 6)
            # die anderen Läufe nehmen diese Einträge nicht mit
            for rnd in (None, catalog.FOREIGN_ROUND2, catalog.FOREIGN_ROUND3):
                self.assertFalse(catalog.foreign_film_plan(c, rnd)[0]);self.assertFalse(catalog.foreign_identity_plan(c, rnd))
            self.assertEqual(catalog.undo_foreign_identities(c, part='round3'), 0)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round4'), 6)
            after = dump(c)
            for t in ('offers', 'work_genres', 'work_aliases'):self.assertEqual(after[t], before[t], t)
            self.assertEqual([r[:9] for r in after['works']], [r[:9] for r in before['works']])
            self.assertEqual(len(c.execute('SELECT * FROM series_templates').fetchall()), 2)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4), 0)

    def test_lock(self):
        pop = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt3168934'}
        self.assertTrue(catalog.foreign_identity(pop, 'ARTE.FR'));self.assertIsNone(catalog.foreign_identity(pop, 'ZDF'))
        self.assertTrue(catalog.foreign_identity({'kind': 'series', 'provider': 'TVDB', 'reference_id': '1', 'imdb_id': 'tt14622282'}, 'ARTE.DE'))
        heart = {'kind': 'movie', 'provider': 'TMDB', 'reference_id': '1701999'}
        self.assertTrue(catalog.foreign_identity(heart, 'ARTE.IT'));self.assertIsNone(catalog.foreign_identity(heart, 'ZDF'))
        self.assertIn('1701999', catalog.FOREIGN_IDS)
        self.assertTrue(catalog.foreign_identity({'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt0120564'}, 'ARTE.FR'))
        self.assertTrue(catalog.foreign_identity({'kind': 'movie', 'provider': 'TMDB', 'reference_id': '7', 'imdb_id': 'tt1498568'}, 'ARTE.EN'))
        with self.db() as c:
            wid = self.ids['andere']
            catalog.save_metadata(c, wid, {'title': 'Culture Pop', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt3168934', 'genres': []}, 'identified')
            self.assertEqual(self.ref(c, 'andere')[0], 'tt31689340')

    def test_overview(self):
        with self.db() as c:
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0})
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND4)
            o = catalog.foreign_identities_overview(c)
            self.assertEqual((o['round4']['retracted'], o['round4']['restorable'], o['round3']['restorable']), (6, 6, 0))


class Pairs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill_pairs(c)

    def test_merge_keeps_the_manual_work_and_undo_restores(self):
        events = []
        with self.db() as c:
            before = dump(c)
            plan, skipped = catalog.film_pair_plan(c)
            self.assertEqual(sorted(p[0] for p in plan), ['Der Grüffelo', 'The Beatles: Eight Days a Week']);self.assertEqual(skipped, 1)
            self.assertEqual(catalog.merge_film_pairs(c, lambda n, **kw: events.append((n, kw)), now=STAMP + 9), 2)
            a, b = self.ids['grueffelo']
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (a,)).fetchone())         # der von Hand bestätigte TMDB-Eintrag bleibt
            row = c.execute('SELECT state,meta FROM works WHERE id=?', (b,)).fetchone()
            self.assertEqual((row['state'], json.loads(row['meta'])['reference_id']), ('manual', '28118'))
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (b,)).fetchone()[0], 2)
            self.assertEqual(c.execute('SELECT new_id FROM work_aliases WHERE old_id=?', (a,)).fetchone()[0], b)
            self.assertEqual(c.execute('SELECT path FROM downloaded_items WHERE identity=?', (b,)).fetchone()[0], '/x/grueffelo.mkv')
            a, b = self.ids['beatles']
            left = [r[0] for r in c.execute('SELECT id FROM works WHERE id IN (?,?)', (a, b))]
            self.assertEqual(len(left), 1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (left[0],)).fetchone()[0], 2)
            self.assertEqual({g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (left[0],))}, {'Dokumentation', 'Musik'})
            for name in ('kapitol', 'fremd'):
                self.assertEqual(c.execute('SELECT COUNT(*) FROM works WHERE id IN (?,?)', self.ids[name]).fetchone()[0], 2, name)
            # ein neues Angebot desselben Films, über die andere Kennung erkannt, kommt zum bleibenden Eintrag
            oid, fresh = offer(c, 'neu', 'Film grueffelo', 'KiKA', 99, minutes=27)
            dest = catalog.save_metadata(c, fresh, {'title': 'Film grueffelo', 'kind': 'movie', 'year': 2016, 'provider': 'IMDb Offline',
                                                    'reference_id': 'tt1461418', 'state': 'auto_matched', 'genres': []}, 'matched')
            self.assertEqual(dest, self.ids['grueffelo'][1])
            self.assertEqual(json.loads(c.execute('SELECT meta FROM works WHERE id=?', (dest,)).fetchone()[0])['reference_id'], '28118')
            c.execute('DELETE FROM offers WHERE id=?', (oid,));c.execute('DELETE FROM work_aliases WHERE old_id=?', (fresh,))
            self.assertEqual(events[0][1]['works'], 2)
            self.assertEqual(catalog.merge_film_pairs(c), 0)
            self.assertEqual(catalog.undo_film_pairs(c, now=STAMP + 10), 2)
            self.assertEqual(dump(c), before)
            self.assertEqual(catalog.merge_film_pairs(c), 0);self.assertEqual(catalog.undo_film_pairs(c), 0)
            done = catalog.get_state(c, catalog.FILM_PAIRS_MARK)
            self.assertEqual((done['merged'], done['skipped'], done['undone']), (2, 1, 2))

    def test_wiring(self):
        root = Path(__file__).resolve().parents[1]
        src = (root / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn('bool(retract_foreign_round(c,event,round=FOREIGN_ROUND4)) | bool(merge_film_pairs(c,event))', src)
        self.assertIn('catalog.undo_film_pairs', (root / 'catalog_service.py').read_text(encoding='utf-8'))
        html = (root / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('id="foreign-round4-undo"', html);self.assertIn('id="film-pairs-undo"', html)
        self.assertEqual(len(catalog.FILM_PAIRS), 5)


if __name__ == '__main__':
    unittest.main()
