"""0.6.381. Björn 11.12.2026 8:08 „Ja, alle acht lösen“ (PROBE-06380-SERIE-ALS-FILM, BEFUND-06380): acht Film-Einträge trugen
die Folgen einer Serie oder zwei verschiedene Filme unter einer Film-Kennung. Der Lauf löst sie (jedes Angebot bekommt das Werk,
das es beim Einlesen bekäme), eigener Merker merged_films_v06381, eigene Rücknahme (part='merged')."""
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
# Kürzel: (Sender, Anbieter, Kennung, Zustand, Angebotstitel)
CASES = {
    'mum': ('ARTE.FR', 'TMDB', '1594876', 'matched', ('Mum - Saison 1 (1/6)', 'Mum - Saison 1 (2/6)', 'Mum - Saison 2 (1/6)')),
    'team': ('ORF', 'IMDb Offline', 'tt5074648', 'matched', ('The Team (1/4)', 'The Team (2/4)')),
    'familie': ('ARD', 'IMDb Offline', 'tt5201714', 'matched', ('Neu in unserer Familie (1) - Zwei Eltern zu viel', 'Neu in unserer Familie – Ein Baby für alle')),
    'mum_film': ('ARTE.DE', 'TMDB', '528946', 'matched', ("Everything's Gonna Be Okay",)),             # echter Film ohne Teilzählung: bleibt
    'trig_zdf': ('ZDF', 'IMDb Offline', 'tt14584606', 'matched', ('Trigonometry (1/8)', 'Trigonometry (2/8)')),   # anderer Sender: bleibt
    'hungry_hand': ('ARTE.IT', 'TMDB', '1242855', 'manual', ('Hungry - Stagione 2 (2/6)', 'Hungry - Stagione 2 (4/6)')),   # von Hand: bleibt
    'canis_dl': ('ARTE.IT', 'TMDB', '537594', 'matched', ('Canis familiaris (1/6)', 'Canis familiaris (2/6)')),   # Download hängt daran: bleibt
    'anderer': ('ARTE.DE', 'TMDB', '15948760', 'matched', ('Anderer Film (1/6)', 'Anderer Film (2/6)')),         # andere Kennung: bleibt
}
DISSOLVED = ('mum', 'team', 'familie')


def fill(c):
    """Legt je Fall die Angebote an und legt sie dann – wie save_metadata es tat – unter einem Film-Werk zusammen.
    Returns {Kürzel: (Film-Werk, {Angebot: frisches Werk})}."""
    out = {}
    for n, (name, (channel, provider, ref, state, titles)) in enumerate(CASES.items()):
        fresh = {}
        for i, title in enumerate(titles):
            url = 'https://example.org/m381-%s-%d.mp4' % (name, i)
            catalog.ingest(c, [{'title': title, 'topic': title.split(' (')[0].split(' - ')[0], 'duration': 1500 + i, 'channel': channel,
                                'description': 'm' * 70 + name + str(i), 'url_video': url, 'timestamp': STAMP + n * 10 + i}])
            oid, wid = c.execute("SELECT id,work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()
            fresh[oid] = wid
        m = {'title': titles[0].split(' (')[0].split(' - ')[0], 'kind': 'movie', 'provider': provider, 'reference_id': ref, 'year': 2015,
             'state': 'auto_matched', 'genres': ['Drama']}
        film = catalog.canonical(m)
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,attempts,next_try,topic) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (film, m['title'], 'movie', 2015, '', json.dumps(m), state, STAMP, 2, 9e9, m['title']))
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (film, 'Drama'))
        for oid, wid in fresh.items():
            c.execute('UPDATE offers SET work_id=? WHERE id=?', (film, oid))
            c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,));c.execute('DELETE FROM film_hints WHERE work_id=?', (wid,))
            c.execute('DELETE FROM works WHERE id=?', (wid,))
            c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)', (wid, film))
        out[name] = (film, fresh)
    c.execute("INSERT OR REPLACE INTO downloaded_items VALUES(?,?,?)", (out['canis_dl'][0], '/x/canis.mp4', STAMP))
    return out


def dump(c):
    return {t: [tuple(r) for r in c.execute('SELECT * FROM %s ORDER BY 1,2' % t)]
            for t in ('works', 'offers', 'work_genres', 'work_aliases', 'film_hints', 'downloaded_items')}


class Dissolve(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)

    def test_plan_names_only_the_agreed_entries(self):
        with self.db() as c:
            plan, skipped = catalog.merged_film_plan(c)
        self.assertEqual(sorted(p['work_id'] for p in plan), sorted(self.ids[n][0] for n in DISSOLVED))
        self.assertEqual(skipped, 4)          # echter Film, anderer Sender, von Hand, Download – 'anderer' zählt gar nicht
        self.assertEqual(sum(len(p['offers']) for p in plan), 7)

    def test_offers_get_the_work_of_a_fresh_import_and_undo_restores_everything(self):
        events = []
        with self.db() as c:
            before = dump(c)
            n = catalog.dissolve_merged_films(c, lambda name, **kw: events.append((name, kw)), now=STAMP + 5000)
            self.assertEqual(n, 3)
            for name in DISSOLVED:
                film, fresh = self.ids[name]
                self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (film,)).fetchone(), name)
                self.assertIsNone(c.execute('SELECT 1 FROM work_aliases WHERE new_id=?', (film,)).fetchone(), name)
                for oid, wid in fresh.items():
                    self.assertEqual(c.execute('SELECT work_id FROM offers WHERE id=?', (oid,)).fetchone()[0], wid, name)
                    row = c.execute('SELECT state,meta FROM works WHERE id=?', (wid,)).fetchone()
                    self.assertIn(row['state'], ('pending', 'identified', 'format'), name)
                    self.assertNotIn(json.loads(row['meta']).get('reference_id'), ('1594876', 'tt5074648', 'tt5201714'))
            for name in CASES:
                if name in DISSOLVED:continue
                film, fresh = self.ids[name]
                self.assertEqual({r[0] for r in c.execute('SELECT work_id FROM offers WHERE id IN (%s)' % ','.join('?' * len(fresh)), list(fresh))}, {film}, name)
            self.assertEqual(events[0][0], 'catalog_merged_films_dissolved')
            self.assertEqual((events[0][1]['works'], events[0][1]['offers'], events[0][1]['skipped']), (3, 7, 4))
            over = catalog.foreign_identities_overview(c).get('merged') if catalog.get_state(c, 'foreign_identities_v06338', None) else None
            self.assertEqual(catalog.dissolve_merged_films(c), 0)         # Merker: kein zweiter Lauf
            # ein Angebot wurde inzwischen als Serienfolge erkannt und liegt in einem neuen Werk – die Rücknahme holt es zurück
            oid = next(iter(self.ids['mum'][1]))
            c.execute("INSERT INTO works(id,title,kind,meta,state,updated) VALUES('folge','Mum','series','{}','matched',0)")
            c.execute("UPDATE offers SET work_id='folge' WHERE id=?", (oid,))
            self.assertEqual(catalog.undo_merged_films(c, now=STAMP + 6000), 3)
            self.assertEqual(dump(c), before)
            self.assertEqual(catalog.dissolve_merged_films(c), 0)         # nach der Rücknahme startet der Lauf nicht von selbst neu
            self.assertEqual(catalog.undo_merged_films(c), 0)
            done = catalog.get_state(c, catalog.MERGED_FILMS_MARK)
            self.assertEqual((done['dissolved'], done['offers'], done['undone']), (3, 7, 3))
            self.assertIsNone(over)

    def test_overview_and_manual_work_keeps_its_offer_on_undo(self):
        with self.db() as c:
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0})
            catalog.dissolve_merged_films(c)
            over = catalog.foreign_identities_overview(c)['merged']
            self.assertEqual((over['done'], over['dissolved'], over['offers'], over['restorable']), (True, 3, 7, 3))
            oid, wid = next(iter(self.ids['team'][1].items()))
            c.execute("UPDATE works SET state='manual' WHERE id=?", (wid,))
            catalog.undo_merged_films(c)
            self.assertEqual(c.execute('SELECT work_id FROM offers WHERE id=?', (oid,)).fetchone()[0], wid)
            self.assertIsNotNone(c.execute('SELECT 1 FROM works WHERE id=?', (self.ids['team'][0],)).fetchone())
            self.assertEqual(catalog.foreign_identities_overview(c)['merged']['restorable'], 0)

    def test_safety_limit_dissolves_nothing(self):
        with self.db() as c:
            before = dump(c);old = catalog.MERGED_FILMS_MAX_OFFERS
            catalog.MERGED_FILMS_MAX_OFFERS = 3
            try:self.assertEqual(catalog.dissolve_merged_films(c), 0)
            finally:catalog.MERGED_FILMS_MAX_OFFERS = old
            self.assertEqual(dump(c), before)
            self.assertEqual(catalog.get_state(c, catalog.MERGED_FILMS_MARK)['too_many'], 7)

    def test_foreign_films_stay_locked_for_their_sender(self):
        blind = {'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt0091785'}
        self.assertTrue(catalog.foreign_identity(blind, 'NDR'))
        self.assertIsNone(catalog.foreign_identity(blind, 'ARTE.DE'))
        self.assertTrue(catalog.foreign_identity({'kind': 'movie', 'provider': 'TMDB', 'reference_id': '1', 'imdb_id': 'tt5074648'}, 'ORF'))
        # die neuen Einträge gehören keinem älteren Rücknahme-Lauf
        for rnd in (None, catalog.FOREIGN_ROUND, catalog.FOREIGN_ROUND2, catalog.FOREIGN_ROUND3):
            self.assertFalse([f for f in catalog.FOREIGN_FILM_IDENTITIES if f.get('round') == rnd and f['name'] in ('The Team', 'Im Schatten der Macht')])

    def test_wiring(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn('bool(dissolve_merged_films(c,event))', (root / 'catalog.py').read_text(encoding='utf-8'))
        self.assertIn("'merged'", (root / 'server.py').read_text(encoding='utf-8'))
        self.assertIn('catalog.undo_merged_films', (root / 'catalog_service.py').read_text(encoding='utf-8'))
        self.assertIn('id="merged-films-undo"', (root / 'web' / 'index.html').read_text(encoding='utf-8'))
        self.assertIn("foreignUndoButton('merged-films-undo','merged'", (root / 'web' / 'app.js').read_text(encoding='utf-8'))
        self.assertEqual(len(catalog.MERGED_FILMS), 8)


if __name__ == '__main__':
    unittest.main()
