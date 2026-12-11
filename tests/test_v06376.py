"""0.6.376. Björn 10.12.2026 18:52 „Ja, zurücknehmen“: REV (DW), Starting Point (KiKA) und Découverte (ARTE) kamen am Air über
eine weitere Kennung derselben fremden Reihe zurück – Runde 3 (Merker foreign_round_v06376, Regel foreign_v06376), eigene
Rücknahme (part='round3'). Nur diese drei Namen, nur beim Sender des Eintrags."""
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
# Kürzel: (Titel, Sender, Art, Anbieter, Kennung, Zustand)
CASES = {
    'rev_tvdb': ('REV', 'DW', 'series', 'TVDB', '172361', 'identified'),
    'rev_tmdb': ('REV', 'DW', 'series', 'TMDB', '32539', 'matched'),
    'sp_tvdb': ('Starting Point', 'KiKA', 'series', 'TVDB', '376291', 'identified'),
    'dec_tvdb': ('Découverte', 'ARTE.FR', 'series', 'TVDB', '266730', 'identified'),
    'rev_bbc': ('Rev.', 'BBC', 'series', 'TVDB', '172361', 'identified'),             # anderer Sender: bleibt
    'dec_hand': ('Découverte', 'ARTE.DE', 'series', 'TVDB', '266730', 'manual'),        # von Hand: bleibt
    'woelfe': ('Wölfe', 'KiKA', 'series', 'TMDB', '521163', 'identified'),              # nur Sperre, nicht Teil der Karte
    'rev_film': ('REV', 'DW', 'movie', 'TMDB', '32539', 'matched'),                     # Film-Nummer: bleibt
    'andere': ('REV', 'DW', 'series', 'TVDB', '1723610', 'identified'),                 # andere Kennung: bleibt
}
RETRACTED = ('rev_tvdb', 'rev_tmdb', 'sp_tvdb', 'dec_tvdb')


def fill(c):
    ids = {}
    for n, (name, (title, channel, kind, provider, ref, state)) in enumerate(CASES.items()):
        url = 'https://example.org/r376-%s.mp4' % name
        catalog.ingest(c, [{'title': '%s %s' % (title, name), 'topic': title, 'duration': 1500, 'channel': channel,
                            'description': 'w' * 70 + name, 'url_video': url, 'timestamp': STAMP + 900 + n}])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        m = {'title': title, 'kind': kind, 'provider': provider, 'reference_id': ref, 'genres': ['Drama']}
        c.execute('UPDATE works SET title=?,kind=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?', (title, kind, json.dumps(m), state, wid))
        ids[name] = wid
    return ids


class Round3(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)
            c.execute("INSERT OR REPLACE INTO series_templates VALUES('rev','TVDB','172361',?)", (json.dumps({'title': 'Rev.', 'kind': 'series'}),))
            c.execute("INSERT OR REPLACE INTO series_templates VALUES('anderes','TVDB','99',?)", (json.dumps({'title': 'Anderes', 'kind': 'series'}),))

    def ref(self, c, name):
        meta, state = c.execute('SELECT meta,state FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(meta).get('reference_id'), state

    def test_only_the_three_names_at_their_sender_once_with_own_undo(self):
        events = []
        with self.db() as c:
            before = {k: self.ref(c, k) for k in CASES}
            self.assertEqual(catalog.retract_foreign_round(c, lambda *a, **k: events.append(k), round=catalog.FOREIGN_ROUND3), 4)
            for k in CASES:
                self.assertEqual(self.ref(c, k), (None, 'pending') if k in RETRACTED else before[k], k)
            self.assertEqual(events[0]['by_name'], {'REV': 2, 'Starting Point': 1, 'Découverte': 1})
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND3), 0)
            self.assertEqual([r[0] for r in c.execute('SELECT topic FROM series_templates')], ['anderes'])
            self.assertEqual({r for (r,) in c.execute('SELECT rule FROM identity_retractions')}, {'foreign_v06376'})
            over = catalog.foreign_identities_overview(c) if catalog.get_state(c, 'foreign_identities_v06338', None) else None
            # die anderen Rücknahmen berühren diesen Lauf nicht
            for part in ('series', 'films', 'round', 'round2'):
                self.assertEqual(catalog.undo_foreign_identities(c, part=part), 0, part)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round3'), 4)
            for k in CASES:
                self.assertEqual(self.ref(c, k), before[k], k)
            self.assertEqual(sorted(r[0] for r in c.execute('SELECT topic FROM series_templates')), ['anderes', 'rev'])
            self.assertEqual(catalog.get_state(c, 'foreign_round_v06376')['undone'], 4)
            self.assertIsNone(over)

    def test_overview_and_lock_after_the_run(self):
        with self.db() as c:
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0})
            catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND3)
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['round3']['retracted'], over['round3']['restorable']), (4, 4))
            # die Kennung wird für den Sender nicht wieder gespeichert
            wid = self.ids['rev_tvdb']
            catalog.save_metadata(c, wid, {'title': 'Rev.', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '172361'}, 'identified')
            self.assertEqual(self.ref(c, 'rev_tvdb'), (None, 'pending'))

    def test_other_rounds_do_not_take_these_works(self):
        with self.db() as c:
            for rnd in (None, catalog.FOREIGN_ROUND, catalog.FOREIGN_ROUND2):
                self.assertEqual(catalog.foreign_identity_plan(c, rnd), [], rnd)

    def test_wiring(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn('bool(retract_foreign_round(c,event,round=FOREIGN_ROUND3))', (root / 'catalog.py').read_text(encoding='utf-8'))
        for f in ('catalog_service.py', 'server.py'):
            self.assertIn("part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'", (root / f).read_text(encoding='utf-8'))
        self.assertIn('id="foreign-round3-undo"', (root / 'web' / 'index.html').read_text(encoding='utf-8'))
        self.assertIn("foreignUndoButton('foreign-round3-undo','round3'", (root / 'web' / 'app.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
