"""0.6.372. Björn 10.12.2026 11:49 „Ja, die 47 zurücknehmen“: KiKA-Werke „Starting Point“ mit TMDB 58266 (dieselbe fremde
US-Serie wie tt2164979) – eigener Lauf (Merker foreign_round_v06372, Regel foreign_v06372), eigene Rücknahme (part='round2'),
Sperre für KiKA. Die früheren Läufe und ihre Rücknahmen bleiben unberührt."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import test_v06368  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

STAMP = 1782086400
# Kürzel: (Sender, Art, Anbieter, Kennung, imdb_id, Zustand)
CASES = {
    'sp_tmdb': (['KiKA'], 'series', 'TMDB', '58266', '', 'identified'),
    'sp_tmdb_imdb': (['KiKA'], 'series', 'TMDB', '58266', 'tt2164979', 'matched'),      # imdb_id nur als Beigabe: gehört dazu
    'sp_zdf': (['ZDF'], 'series', 'TMDB', '58266', '', 'identified'),                    # anderer Sender: bleibt
    'sp_hand': (['KiKA'], 'series', 'TMDB', '58266', '', 'manual'),                      # von Hand: bleibt
    'sp_film': (['KiKA'], 'movie', 'TMDB', '58266', '', 'matched'),                      # Film-Nummer, keine Serie: bleibt
    'sp_other': (['KiKA'], 'series', 'TMDB', '158266', '', 'identified'),                # andere Kennung: bleibt
}


def fill(c):
    ids = {}
    for n, (name, (channels, kind, provider, ref, imdb, state)) in enumerate(CASES.items()):
        url = 'https://example.org/r372-%s.mp4' % name
        catalog.ingest(c, [{'title': 'Starting Point %s' % name, 'topic': 'Starting Point', 'duration': 600, 'channel': channels[0],
                            'description': 'z' * 70 + name, 'url_video': url, 'timestamp': STAMP + 500 + n}])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        m = {'title': 'Starting Point', 'kind': kind, 'provider': provider, 'reference_id': ref, 'genres': ['Drama']}
        if imdb:m['imdb_id'] = imdb
        c.execute('UPDATE works SET title=?,kind=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?', ('Starting Point', kind, json.dumps(m), state, wid))
        ids[name] = wid
    return ids


class Round2(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.old = test_v06368.fill(c)
            self.ids = fill(c)
            # Bestandsgerät: der erste Lauf (0.6.338) und der Lauf der sechs (0.6.368) sind durch
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0})
            self.assertEqual(catalog.retract_foreign_round(c), 7)
            c.execute("INSERT OR REPLACE INTO series_templates VALUES('starting point','TMDB','58266',?)", (json.dumps({'title': 'Starting Point', 'kind': 'series'}),))

    def ref(self, c, name):
        meta, state = c.execute('SELECT meta,state FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(meta).get('reference_id'), state

    def test_only_the_kika_works_once_with_own_undo(self):
        with self.db() as c:
            before = {k: self.ref(c, k) for k in CASES}
            self.assertEqual(sorted(n for _, n in catalog.foreign_identity_plan(c, catalog.FOREIGN_ROUND2)), ['Starting Point'] * 2)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND2), 2)
            for k in ('sp_tmdb', 'sp_tmdb_imdb'):
                self.assertEqual(self.ref(c, k), (None, 'pending'), k)
            for k in ('sp_zdf', 'sp_hand', 'sp_film', 'sp_other'):
                self.assertEqual(self.ref(c, k), before[k], k)
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND2), 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM series_templates').fetchone()[0], 0)
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['round2']['retracted'], over['round2']['restorable'], over['round']['restorable']), (2, 2, 7))
            reason = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (self.ids['sp_tmdb'],)).fetchone()[0])['reason']
            self.assertIn('0.6.372', reason)
            # die anderen Rücknahmen berühren diesen Lauf nicht – und umgekehrt
            self.assertEqual(catalog.undo_foreign_identities(c, part='series'), 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM identity_retractions WHERE rule='foreign_v06372'").fetchone()[0], 2)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round2'), 2)
            for k in CASES:
                self.assertEqual(self.ref(c, k), before[k], k)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM series_templates').fetchone()[0], 1)
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['round2']['undone'], over['round2']['restorable'], over['round']['restorable']), (2, 0, 7))
            self.assertNotIn('undone', over['round'])
            self.assertEqual(catalog.undo_foreign_identities(c, part='round'), 7)

    def test_lock_only_for_kika(self):
        m = {'kind': 'series', 'provider': 'TMDB', 'reference_id': '58266'}
        self.assertEqual(catalog.foreign_identity(m, 'kika')['name'], 'Starting Point')
        self.assertIsNone(catalog.foreign_identity(m, 'zdf'))
        self.assertIsNone(catalog.foreign_identity(dict(m, kind='movie'), 'kika'))

    def test_older_rounds_do_not_take_the_new_entry(self):
        with self.db() as c:
            self.assertEqual([n for _, n in catalog.foreign_identity_plan(c, catalog.FOREIGN_ROUND) if n == 'Starting Point'], [])

    def test_wiring(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn('bool(retract_foreign_round(c,event,round=FOREIGN_ROUND2)) |', (root / 'catalog.py').read_text(encoding='utf-8'))
        for f in ('catalog_service.py', 'server.py'):
            self.assertIn("part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'", (root / f).read_text(encoding='utf-8'))
        self.assertIn('id="foreign-round2-undo"', (root / 'web' / 'index.html').read_text(encoding='utf-8'))
        self.assertIn("foreignUndoButton('foreign-round2-undo','round2'", (root / 'web' / 'app.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
