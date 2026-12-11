"""0.6.338 (Björn 9.12.2026, Entscheidungskarte „Beides, wie in der Vorschau“): die Kennungen von vier gleichnamigen
fremden Reihen werden einmal zurückgenommen und nicht wieder angenommen; „Musical“ allein (TVDB) wird „Musik“.
Gegenproben: richtige Kennung derselben Sendung, fremde Kennung bei anderem Sender, von Hand bestätigte Werke,
Musical neben einem Erzählgenre; Rücknahme stellt alles wieder her."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

STAMP = 1782086400
NANO = {'provider': 'TMDB', 'reference_id': '205001', 'title': 'Nano', 'year': 1994, 'genres': ['Drama']}
NANO_OK = {'provider': 'TVDB', 'reference_id': '266936', 'title': 'nano', 'year': 1999, 'genres': ['Dokumentation']}
REV = {'provider': 'IMDb Offline', 'reference_id': 'tt1588221', 'title': 'Rev.', 'year': 2010, 'genres': ['Komödie']}
START = {'provider': 'TMDB', 'reference_id': '77', 'imdb_id': 'tt2164979', 'title': 'Starting Point', 'year': 2012, 'genres': ['Nachrichten']}
ROCK = {'provider': 'TVDB', 'reference_id': '261799', 'title': 'Rockpalast', 'year': 1974, 'genres': ['Musical'], 'genre_source': 'TVDB'}
CATS = {'provider': 'TVDB', 'reference_id': '5', 'title': 'Musicalstars', 'year': 2001, 'genres': ['Musical', 'Drama'], 'genre_source': 'TVDB'}

# (Kürzel, Sender, Thema, Kennung, Zustand)
CASES = (('nano1', '3Sat', 'nano', NANO, 'identified'), ('nano2', '3Sat', 'nano', NANO, 'identified'),
         ('nano3', '3Sat', 'nano', NANO_OK, 'identified'), ('rev1', 'DW', 'REV', REV, 'identified'),
         ('rev2', 'BBC', 'Rev.', REV, 'identified'), ('start1', 'KiKA', 'Starting Point', START, 'identified'),
         ('hand1', '3Sat', 'nano', NANO, 'manual'), ('rock1', 'WDR', 'Rockpalast', ROCK, 'identified'),
         ('rock2', 'WDR', 'Rockpalast', ROCK, 'matched'), ('cats1', 'ARD', 'Musicalstars', CATS, 'identified'))


def fill(c):
    """Kleiner Bestand mit den Fällen der Vorschau; gibt {Kürzel: Werk-ID} zurück."""
    ids = {}
    for i, (name, channel, topic, ident, state) in enumerate(CASES):
        url = 'https://example.org/%s.mp4' % name
        catalog.ingest(c, [{'title': 'Ausgabe %d vom Tage' % i, 'topic': topic, 'duration': 1700, 'channel': channel,
                            'description': 'Beitrag ' + 'x' * 60 + name, 'url_video': url, 'timestamp': STAMP + i * 86400}])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        m = dict(ident, kind='series', episode_title='Ausgabe %d vom Tage' % i, episode_verified=False)
        c.execute('UPDATE works SET title=?,kind=?,year=?,show_key=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?',
                  (m['title'], 'series', m['year'], catalog.showkey(m), json.dumps(m), state, wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,))
        c.executemany('INSERT OR IGNORE INTO work_genres VALUES(?,?)', [(wid, g) for g in m['genres']])
        ids[name] = wid
    c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)', (catalog.key('nano'), 'TMDB', '205001', json.dumps(dict(NANO, kind='series'))))
    c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)', (catalog.key('nano'), 'TVDB', '266936', json.dumps(dict(NANO_OK, kind='series'))))
    c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)', (catalog.key('Rockpalast'), 'TVDB', '261799', json.dumps(dict(ROCK, kind='series'))))
    return ids


def snapshot(c, ids):
    out = {}
    for name, wid in ids.items():
        row = c.execute('SELECT title,kind,year,show_key,meta,state FROM works WHERE id=?', (wid,)).fetchone()
        out[name] = (tuple(row), sorted(g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))))
    return out


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)

    def meta(self, c, name):
        row = c.execute('SELECT meta,state,kind FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(row[0]), row[1], row[2]


class Rule(unittest.TestCase):
    def test_foreign_identity_per_sender(self):
        series = lambda m: dict(m, kind='series')
        self.assertEqual(catalog.foreign_identity(series(NANO), '3Sat')['name'], 'Nano')
        self.assertEqual(catalog.foreign_identity(series(NANO), 'ZDF')['name'], 'Nano')            # Nano: alle Sender
        self.assertEqual(catalog.foreign_identity(series(REV), 'DW')['name'], 'REV')
        self.assertEqual(catalog.foreign_identity(series(START), 'KiKA')['name'], 'Starting Point')  # über imdb_id
        self.assertEqual(catalog.foreign_identity(series(dict(REV, reference_id='tt4651048')), 'ARTE.FR')['name'], 'Découverte')
        for m, channel in ((series(REV), 'BBC'), (series(REV), ''), (series(NANO_OK), '3Sat'), (dict(NANO, kind='movie'), '3Sat'),
                           (series(dict(NANO, provider='TVDB')), '3Sat'), (series(START), 'ARD'), (None, '3Sat')):
            self.assertIsNone(catalog.foreign_identity(m, channel), (m, channel))


class Run(Base):
    def test_preview_names_only_the_foreign_works(self):
        with self.db() as c:
            plan = dict(catalog.foreign_identity_plan(c))
            music = catalog.musical_genre_plan(c)
        self.assertEqual({n for n, w in self.ids.items() if w in plan}, {'nano1', 'nano2', 'rev1', 'start1'})
        self.assertEqual({n for n, w in self.ids.items() if w in music}, {'rock1', 'rock2'})

    def test_run_retracts_and_corrects_once(self):
        events = []
        with self.db() as c:
            before = snapshot(c, self.ids)
            self.assertEqual(catalog.retract_foreign_identities(c, lambda n, **k: events.append((n, k))), (4, 2))
            for name in ('nano1', 'nano2', 'rev1', 'start1'):
                m, state, _ = self.meta(c, name)
                self.assertEqual((state, m.get('reference_id'), m.get('reason')), ('pending', None, catalog.FOREIGN_REASON), name)
            after = snapshot(c, self.ids)
            for name in ('nano3', 'rev2', 'hand1', 'cats1'):
                self.assertEqual(after[name], before[name], name)
            for name in ('rock1', 'rock2'):
                m, state, _ = self.meta(c, name)
                self.assertEqual((m['genres'], after[name][1], state, m['reference_id']), (['Musik'], ['Musik'], before[name][0][5], '261799'), name)
            templates = {(p, r): json.loads(m) for _, p, r, m in c.execute('SELECT * FROM series_templates')}
            self.assertEqual(set(templates), {('TVDB', '266936'), ('TVDB', '261799')})
            self.assertEqual(templates[('TVDB', '261799')]['genres'], ['Musik'])
            self.assertEqual(catalog.retract_foreign_identities(c), (0, 0))                          # nur einmal
            over = catalog.foreign_identities_overview(c)
        self.assertEqual((over['done'], over['retracted'], over['musical'], over['restorable'], over['by_name']),
                         (True, 4, 2, 6, {'Nano': 2, 'REV': 1, 'Starting Point': 1}))
        self.assertEqual(events[0][0], 'catalog_foreign_identities_retracted')

    def test_undo_restores_everything(self):
        with self.db() as c:
            before = snapshot(c, self.ids)
            templates = sorted(map(tuple, c.execute('SELECT * FROM series_templates')))
            catalog.retract_foreign_identities(c)
            # ein zurückgenommenes Werk wurde inzwischen neu erkannt – die Rücknahme stellt trotzdem den Stand davor her
            c.execute("UPDATE works SET state='identified',title='nano' WHERE id=?", (self.ids['nano1'],))
            self.assertEqual(catalog.undo_foreign_identities(c), 6)
            self.assertEqual(snapshot(c, self.ids), before)
            self.assertEqual(sorted(map(tuple, c.execute('SELECT * FROM series_templates'))), templates)
            self.assertEqual(catalog.undo_foreign_identities(c), 0)
            self.assertEqual(catalog.retract_foreign_identities(c), (0, 0))                          # startet nicht von selbst neu
            over = catalog.foreign_identities_overview(c)
        self.assertEqual((over['undone'], over['restorable']), (6, 0))

    def test_work_without_active_offer_is_caught_by_the_follow_up(self):
        # 0.6.339 (BEFUND-06338 H2): ohne aktives Angebot hatte das Werk keinen Sender
        with self.db() as c:
            c.execute('UPDATE offers SET active=0 WHERE work_id=?', (self.ids['start1'],))
            self.assertEqual({n for n, w in self.ids.items() if w in dict(catalog.foreign_identity_plan(c))}, {'nano1', 'nano2', 'rev1', 'start1'})
            # Gerät mit dem Lauf von 0.6.338: Merker gesetzt, das Werk trägt die Kennung noch
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 3, 'by_name': {'Nano': 2, 'REV': 1}, 'musical': 2, 'templates': 0, 'at': 1})
            c.execute(catalog.RETRACTION_TABLE)
            for name in ('nano1', 'nano2', 'rev1'):
                c.execute("UPDATE works SET meta=json_remove(meta,'$.reference_id','$.imdb_id') WHERE id=?", (self.ids[name],))
            before = snapshot(c, self.ids)['start1']
            self.assertEqual(catalog.retract_foreign_identities(c), (1, 0))
            self.assertEqual(self.meta(c, 'start1')[1], 'pending')
            self.assertEqual(catalog.retract_foreign_identities(c), (0, 0))
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['retracted'], over['by_name']['Starting Point'], over['restorable']), (4, 1, 1))
            self.assertEqual(catalog.undo_foreign_identities(c), 1)
            self.assertEqual(snapshot(c, self.ids)['start1'], before)

    def test_no_follow_up_after_a_manual_undo(self):
        with self.db() as c:
            catalog.retract_foreign_identities(c)
            c.execute("DELETE FROM catalog_state WHERE key='foreign_identities_v06339'")
            catalog.undo_foreign_identities(c)
            self.assertEqual(catalog.retract_foreign_identities(c), (0, 0))
            self.assertEqual(self.meta(c, 'nano1')[1], 'identified')

    def test_overview_before_the_run(self):
        with self.db() as c:
            self.assertEqual(catalog.foreign_identities_overview(c), {'done': False, 'restorable': 0})


class Block(Base):
    def test_identity_is_not_saved_again(self):
        with self.db() as c:
            catalog.retract_foreign_identities(c)
            wid = self.ids['nano1']
            self.assertIsNone(catalog.save_metadata(c, wid, dict(NANO, kind='series', state='work_identified'), 'identified'))
            m, state, _ = self.meta(c, 'nano1')
            self.assertEqual((state, m.get('reference_id')), ('pending', None))
            # die richtige Kennung derselben Sendung und eine Wahl von Hand gehen durch
            catalog.save_metadata(c, wid, dict(NANO_OK, kind='series', state='work_identified'), 'identified')
            self.assertEqual(self.meta(c, 'nano1')[0]['reference_id'], '266936')
            catalog.save_metadata(c, self.ids['nano2'], dict(NANO, kind='series', state='user_confirmed'), 'manual')
            self.assertEqual(self.meta(c, 'nano2')[0]['reference_id'], '205001')
            # bei einem anderen Sender bleibt die Kennung erlaubt (Rev. bei der BBC)
            catalog.save_metadata(c, self.ids['rev2'], dict(REV, kind='series', state='work_identified', year=2011), 'identified')
            self.assertEqual(self.meta(c, 'rev2')[0]['year'], 2011)

    def test_search_and_template_paths_filter_the_identity(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("usable=[x for x in usable if not catalog.foreign_identity(x,entry['source'].get('channel'),entry['source'].get('title'))]", src)
        self.assertIn("if known and catalog.foreign_identity(known,entry['source'].get('channel'),entry['source'].get('title')):known=None", src)

    def test_run_is_wired_into_the_deferred_start(self):
        events = []
        catalog.build_deferred_indexes(self.db, lambda n, **k: events.append(n), lambda n, e, **k: events.append(('error', n, repr(e))))
        self.assertIn('catalog_foreign_identities_retracted', events, events)
        self.assertFalse([e for e in events if isinstance(e, tuple)], events)
        with self.db() as c:
            self.assertEqual(self.meta(c, 'nano1')[1], 'pending')


if __name__ == '__main__':
    unittest.main()
