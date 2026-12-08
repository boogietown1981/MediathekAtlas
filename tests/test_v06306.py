"""0.6.306 – Björn 8.12. („für die 8 ja bitte bauen“): einmalige Trennung der als „trennbar“ eingestuften gemischten Folgen-Werke
(Regel der Vorschau probe_06302, Mac BEFUND-06304: 8 von 138, alle richtig); „unklar“ bleibt unverändert."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_v06265 import _db  # noqa: E402


class Split(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'catalog.db'
        with _db(self.path) as c:
            catalog.initialize(c)
            # trennbar: eine Gruppe passt zum Folgentitel des Werks
            self.work(c, 'mona', 'Mona mittendrin', 1, 5, 'Bei Süchtigen', ['Bei Süchtigen', 'Bei Süchtigen (Audiodeskription)', 'Auf dem Friedhof'])
            # unklar: Teil 1/2 unter derselben Sendernummer passen beide
            self.work(c, 'berg', 'Der Bergdoktor', 16, 4, 'Wer wir sind', ['Wer wir sind (1) (S16/E04)', 'Wer wir sind (2) (S16/E04)',
                                                                           'Getrennte Welten – Teil 2'])
            # unklar: keine Gruppe passt
            self.work(c, 'terra', 'Terra X', 1, 7, 'Die Alpen', ['Der Rhein', 'Die Donau'])
            # einheitlich: nichts zu tun
            self.work(c, 'conni', 'Meine Freundin Conni', 2, 15, 'Conni wird Clown', ['Conni wird Clown', 'Conni wird Clown (Audiodeskription)'])

    def work(self, c, wid, show, season, episode, title, offers):
        meta = {'title': show, 'kind': 'series', 'provider': 'TVDB', 'reference_id': '77' + str(len(show)), 'season': season, 'episode': episode,
                'episode_verified': True, 'state': 'auto_matched', 'episode_title': title, 'genres': ['Kinder']}
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'matched',?)",
                  (wid, show, 'series', None, show.lower(), json.dumps(meta), show))
        for i, t in enumerate(offers):
            c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('%s-%d' % (wid, i), wid, json.dumps(
                {'title': t, 'channel': 'ZDF', 'timestamp': 1700000000 + i, 'duration': 1500, 'topic': show}), None, 1, 0))

    def offers(self, c, wid):
        return sorted(r[0] for r in c.execute('SELECT id FROM offers WHERE work_id=?', (wid,)))

    def test_plan(self):
        with _db(self.path) as c:
            plan = {p['work_id']: p['verdict'] for p in catalog.mixed_work_split_plan(c)}
        self.assertEqual(plan, {'mona': 'trennbar', 'berg': 'unklar', 'terra': 'unklar'})

    def test_split_once_and_undo(self):
        with _db(self.path) as c:
            self.assertEqual(catalog.split_mixed_works_v06306(c, now=1000.0), 1)
            self.assertEqual(self.offers(c, 'mona'), ['mona-0', 'mona-1'])
            new = c.execute("SELECT work_id FROM offers WHERE id='mona-2'").fetchone()[0]
            self.assertNotEqual(new, 'mona')
            state, meta = c.execute('SELECT state,meta FROM works WHERE id=?', (new,)).fetchone()
            meta = json.loads(meta)
            self.assertEqual(state, 'identified')
            self.assertFalse(meta['episode_verified'])
            self.assertNotIn('season', meta)
            self.assertEqual((meta['title'], meta['reference_id'], meta['episode_title'], meta['split_from']),
                             ('Mona mittendrin', '7715', 'Auf dem Friedhof', 'mona'))
            self.assertTrue(c.execute('SELECT 1 FROM episode_queue WHERE work_id=?', (new,)).fetchone())
            self.assertEqual(c.execute("SELECT genre FROM work_genres WHERE work_id=?", (new,)).fetchall()[0][0], 'Kinder')
            # unklar und einheitlich bleiben unverändert, Werk behält Bestätigung
            self.assertEqual(len(self.offers(c, 'berg')), 3)
            self.assertEqual(len(self.offers(c, 'terra')), 2)
            self.assertTrue(json.loads(c.execute("SELECT meta FROM works WHERE id='mona'").fetchone()[0])['episode_verified'])
            # einmalig
            self.assertEqual(catalog.split_mixed_works_v06306(c), 0)
            self.assertEqual(catalog.split_mixed_works_undo(c), 1)
            self.assertEqual(self.offers(c, 'mona'), ['mona-0', 'mona-1', 'mona-2'])
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (new,)).fetchone())

    def test_too_many_skipped(self):
        with _db(self.path) as c:
            old = catalog.SPLIT_MAX_WORKS
            catalog.SPLIT_MAX_WORKS = 0
            try:
                self.assertEqual(catalog.split_mixed_works_v06306(c), 0)
            finally:
                catalog.SPLIT_MAX_WORKS = old
            self.assertEqual(len(self.offers(c, 'mona')), 3)
            self.assertEqual(catalog.get_state(c, 'split_mixed_v06306_done')['skipped'], 1)

    def test_guard_keeps_split_apart(self):
        # die abgetrennte Folge kommt über save_metadata nicht unter dieselbe Nummer zurück (Sperre 0.6.298)
        with _db(self.path) as c:
            catalog.split_mixed_works_v06306(c)
            new = c.execute("SELECT work_id FROM offers WHERE id='mona-2'").fetchone()[0]
            m = json.loads(c.execute("SELECT meta FROM works WHERE id='mona'").fetchone()[0])
            self.assertTrue(catalog.episode_holder_conflict(c, new, 'mona', m))

    def test_runs_in_deferred_maintenance(self):
        events = []
        catalog.build_deferred_indexes(lambda: _db(self.path), event=lambda name, *a, **k: events.append((name, k)))
        with _db(self.path) as c:
            self.assertEqual(self.offers(c, 'mona'), ['mona-0', 'mona-1'])
        self.assertIn('catalog_split_mixed', [e[0] for e in events])


if __name__ == '__main__':
    unittest.main()
