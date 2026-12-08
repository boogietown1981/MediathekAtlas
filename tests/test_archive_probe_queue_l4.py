"""L4 (Bestandsaufnahme Archive Media): Spurprüfung von Archive.org-Uploads im Hintergrund mit Tagesbudget.

Standard aus; nur Teilabruf über probe_archive_variant (höchstens 8 MB je Upload); Trailer/Clips übersprungen;
Fehlschläge ruhen 7 Tage; Budget je Kalendertag.
"""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import archive_probe_queue as q  # noqa: E402
import catalog  # noqa: E402
import portal_control  # noqa: E402
import portal_sources  # noqa: E402

MB = 1048576


def detail(ident, sizes):
    return {'source': 'internet_archive', 'external_id': ident,
            'video_variants': [{'filename': 'f%d.mp4' % n, 'size_bytes': size, 'technical_probe_available': True}
                               for n, size in enumerate(sizes)]}


class ProbeQueue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.c = sqlite3.connect(str(Path(tmp.name) / 'catalog.db'))
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        catalog.initialize(self.c)
        portal_sources.initialize(self.c)
        portal_control.initialize(self.c)
        q.initialize(self.c)
        rows = [portal_sources.entry('internet_archive', i, 'Film ' + i, 'https://archive.org/details/' + i) for i in ('aa', 'bb', 'cc')]
        portal_sources.save(self.c, rows)
        self.ids = {r['external_id']: r['id'] for r in rows}
        self.fetched, self.probed = [], []

    def fetch(self, ident):
        self.fetched.append(ident)
        if ident == 'cc':
            raise ValueError('Internet Archive: Details derzeit nicht erreichbar')
        return detail(ident, [700 * MB, 120 * MB] if ident == 'aa' else [3 * MB])

    def probe(self, c, item_id, filename, acknowledged=False):
        self.assertIs(acknowledged, True)
        self.probed.append(filename)
        return {'state': 'verified', 'bytes_sampled': 8 * MB, 'audio_languages_from_tracks': ['de'], 'subtitle_languages_from_tracks': []}

    def test_off_by_default_and_nothing_fetched(self):
        st = q.status(self.c)
        self.assertFalse(st['enabled'])
        self.assertEqual(st['daily_mb'], 512)
        self.assertEqual(q.check(self.c, self.ids['aa'], fetch_detail=self.fetch, probe=self.probe)['state'], 'off')
        self.assertEqual(self.fetched, [])

    def test_largest_file_is_probed_small_and_unreachable_are_noted(self):
        q.configure(self.c, enabled=True)
        r = q.check(self.c, self.ids['aa'], now=1000, fetch_detail=self.fetch, probe=self.probe)
        self.assertEqual((r['state'], r['filename'], r['audio']), ('done', 'f0.mp4', ['de']))
        self.assertEqual(q.check(self.c, self.ids['bb'], now=1000, fetch_detail=self.fetch, probe=self.probe)['state'], 'skipped')
        self.assertEqual(q.check(self.c, self.ids['cc'], now=1000, fetch_detail=self.fetch, probe=self.probe)['state'], 'error')
        self.assertEqual(self.probed, ['f0.mp4'])
        st = q.status(self.c, now=1000)
        self.assertEqual((st['checked'], st['skipped'], st['failed'], st['used_mb']), (1, 1, 1, 8.0))
        # done and resting uploads are not offered again; after 7 days the failed one comes back
        self.assertEqual(q.candidates(self.c, now=1000), [])
        self.assertEqual(q.candidates(self.c, now=1000 + q.REST + 1), [self.ids['cc']])

    def test_saved_manifest_is_reused(self):
        q.configure(self.c, enabled=True)
        portal_sources.save_archive_detail(self.c, self.ids['aa'], detail('aa', [900 * MB]))
        q.check(self.c, self.ids['aa'], fetch_detail=self.fetch, probe=self.probe)
        self.assertEqual(self.fetched, [])

    def test_daily_budget(self):
        q.configure(self.c, enabled=True, daily_mb=16)
        day = 86400 * 20000
        self.assertEqual(q.check(self.c, self.ids['aa'], now=day, fetch_detail=self.fetch, probe=self.probe)['state'], 'done')
        st = q.status(self.c, now=day)
        self.assertTrue(st['budget_left'])          # 8 of 16 MB used
        portal_sources.save_archive_detail(self.c, self.ids['bb'], detail('bb', [900 * MB]))
        q.check(self.c, self.ids['bb'], now=day, fetch_detail=self.fetch, probe=self.probe)
        self.assertEqual(q.check(self.c, self.ids['cc'], now=day, fetch_detail=self.fetch, probe=self.probe)['state'], 'budget')
        self.assertTrue(q.status(self.c, now=day + 86400)['budget_left'])   # a new day
        with self.assertRaisesRegex(ValueError, 'Tagesbudget'):
            q.configure(self.c, daily_mb=5)

    def test_background_skips_sorted_out_and_respects_switch(self):
        class Ctx:
            def __init__(self, c):
                self.c = c

            def __enter__(self):
                return self.c

            def __exit__(self, *a):
                return False
        pending, _enrich = q.background(lambda: Ctx(self.c), lambda root: {self.ids['bb']})
        self.assertEqual(pending('root'), [])
        q.configure(self.c, enabled=True)
        self.assertEqual(sorted(pending('root')), sorted([self.ids['aa'], self.ids['cc']]))


class Wiring(unittest.TestCase):
    def test_routes_planner_ui_and_bundle(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("@ROUTES.get('/api/archive-probe-auto')", server)
        self.assertIn("@ROUTES.post('/api/archive-probe-auto')", server)
        self.assertIn("planner.EnrichJob('archive_probe',*archive_probe_queue.background(db,archive_recognition.sorted_out_ids)", server)
        self.assertIn('archive_probe_queue.initialize(c)', server)
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('id="archive-probe-auto-enabled" type="checkbox">', html)
        self.assertNotIn('id="archive-probe-auto-enabled" type="checkbox" checked', html)
        self.assertIn("'archive_probe_queue.py'", (ROOT / 'build_macos.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
