"""0.6.281 (Björn 7.12. „ja ich stimme zu“): Testlauf der Folgenbestätigung über fernsehserien.de ist standardmäßig an,
abschaltbar; der Zugewinn wird gemessen (catalog_state „fs_episode_trial“, Anzeige nur Zahlen) und der Testlauf lässt sich
vollständig zurücknehmen (vorheriger Stand fs_before, Folgensuche ruht wieder als „Folgen passen nicht“)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06279_fs import Flow  # noqa: E402


class Trial(Flow):
    def test_on_by_default(self):
        self.settings = {}
        out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertEqual(out['confirmed'], 1)

    def test_master_switch_still_wins(self):
        self.settings = {'fernsehserien': False}
        opener = self.opener()
        self.assertIsNone(self.svc.fs_episodes_hourly(force=True, opener=opener))
        self.assertEqual(opener.calls, [])

    def test_trial_counts(self):
        with self.db() as c:
            self.assertIsNone(catalog.fs_episode_trial(c))
        self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        with self.db() as c:
            t = catalog.fs_episode_trial(c)
        self.assertEqual((t['shows'], t['checked'], t['confirmed'], t['first'], t['repeat']), (1, 5, 1, 1, 0))
        self.assertEqual(t['mismatch_start'], 15)          # alle Testwerke ruhten als „Folgen passen nicht“
        self.assertEqual(t['works_now'], 1)
        self.assertEqual(t['mismatch_now'], 14)
        self.assertEqual(t['reasons'].get('Datum weicht ab (Wiederholung?)'), 1)
        self.assertEqual(list(t['days'].values()), [{'shows': 1, 'confirmed': 1}])
        # keine Titel in der Messung
        self.assertNotIn('Unfall', json.dumps(t))
        self.assertNotIn('Freundschaft', json.dumps(t))

    def test_trial_counts_show_without_guide(self):
        from test_v06265 import Opener, series_html
        opener = Opener({'/in-aller-freundschaft': series_html('In aller Freundschaft', ['Arztserie'], 1998, 'Das Erste')})
        self.svc.fs_episodes_hourly(force=True, opener=opener)
        with self.db() as c:
            t = catalog.fs_episode_trial(c)
        self.assertEqual((t['shows'], t['confirmed']), (1, 0))
        self.assertEqual(sum(v for k, v in t['reasons'].items() if k.startswith('Sendung: ')), 1, t['reasons'])

    def test_before_kept_and_undo(self):
        with self.db() as c:
            before = {r[0]: r[1] for r in c.execute("SELECT o.id,w.meta FROM offers o JOIN works w ON w.id=o.work_id")}
        self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        with self.db() as c:
            wid, meta = c.execute("SELECT w.id,w.meta FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id='o-iaf1'").fetchone()
        m = json.loads(meta)
        self.assertEqual(m['fs_before'], {'episode_verified': False})
        self.assertEqual(self.svc.fs_episodes_undo(), 1)
        with self.db() as c:
            st, meta = c.execute("SELECT w.state,w.meta FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id='o-iaf1'").fetchone()
            m = json.loads(meta)
            q = c.execute("SELECT q.last_outcome,q.next_try FROM episode_queue q JOIN offers o ON o.work_id=q.work_id WHERE o.id='o-iaf1'").fetchone()
            t = catalog.fs_episode_trial(c)
            checked = catalog.get_state(c, 'fs_episode_checked', {})
        self.assertEqual(st, 'identified')
        self.assertFalse(m['episode_verified'])
        for k in ('season', 'episode', 'episode_match', 'fs_before', 'fs_path', 'fs_episode'):
            self.assertNotIn(k, m)
        self.assertEqual(m['reason'], json.loads(before['o-iaf1']).get('reason')) if 'reason' in json.loads(before['o-iaf1']) else None
        self.assertEqual(q[0], 'episodes_mismatch')
        self.assertGreater(q[1], __import__('time').time() + 80 * 86400)
        self.assertEqual((t['works_now'], t['undone']), (0, 1))
        self.assertIn('in aller freundschaft', checked)                # kein erneuter Abruf nach der Rücknahme
        # zweiter Lauf am selben Tag: nichts Neues abgerufen
        opener = self.opener()
        self.assertIsNone(self.svc.fs_episodes_hourly(force=True, opener=opener))
        self.assertEqual(opener.calls, [])


class Settings(unittest.TestCase):
    def test_server_default_and_ui(self):
        root = Path(__file__).resolve().parents[1]
        src = (root / 'server.py').read_text()
        self.assertIn("'fs_episodes':True", src)
        self.assertIn("'fernsehserien','fs_episodes'", src)
        self.assertIn("/api/fs-episodes-undo", src)
        html = (root / 'web' / 'index.html').read_text()
        self.assertIn('id="fs_episodes" checked', html)
        self.assertIn('id="fs-trial-undo"', html)
        js = (root / 'web' / 'app.js').read_text()
        self.assertIn("fs_episodes:$('fs_episodes').checked", js)
        self.assertIn("api('fs-episodes-undo'", js)


if __name__ == '__main__':
    unittest.main()
