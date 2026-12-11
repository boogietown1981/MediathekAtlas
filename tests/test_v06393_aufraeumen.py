"""0.6.393 (Björn 11.12.2026 „Ja, nach 30 Tagen aufräumen“): eigene Verbund-Segmente löschen, die ein mindestens 30 Tage alter
Hauptstand abdeckt und alle aktiven Knoten gelesen haben. Fehlende Angaben zählen nie als Zustimmung."""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import catalog
import catalog_service
import meshjournal
from tests.test_v0656_mesh_share import Node, ServiceTests
from tests.test_v06391_hauptstand import film

A, B, C = 'a' * 32, 'b' * 32, 'c' * 32
DAY = 86400


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.addCleanup(meshjournal.set_secrets, [])
        self.root = Path(tmp.name); meshjournal.check_folder(self.root, create=True)
        self.now = 2_000_000_000
        self.own = self.root / 'nodes' / A; self.own.mkdir(parents=True)
        for n in range(1, 21): (self.own / ('events-%06d.jsonl' % n)).write_text('x\n')
        (self.own / 'events-000021.jsonl.partial').write_text('x\n'); (self.own / 'node.json').write_text('{}')
        (self.root / 'nodes' / B).mkdir()
        for n in range(1, 4): (self.root / 'nodes' / B / ('events-%06d.jsonl' % n)).write_text('x\n')
        self.nodes = {B: {'time': self.now - 60, 'read': {A: 18}}}

    def snap(self, node, age, cursor, secret=None):
        return meshjournal.write_snapshot(self.root, node, {'cursors': {A: [cursor, 1]}}, iter([{'x': 1}]), secret, self.now - age)[0]

    def plan(self, **k):
        return meshjournal.prune_plan(self.root, A, self.nodes, self._head, self.now, **k)

    def _head(self, path):
        try: return meshjournal.read_snapshot(path)[0]
        except (meshjournal.Locked, ValueError): return None

    def numbers(self, plan): return [int(p.name[7:13]) for p in plan['segments']]

    def test_needs_a_snapshot_older_than_30_days(self):
        self.snap(A, 29 * DAY, 20)
        self.assertEqual(self.plan()['blocked'], 'no_snapshot')
        self.snap(A, 31 * DAY, 12)
        plan = self.plan()
        self.assertEqual(self.numbers(plan), list(range(1, 12)))      # alles unter dem Cursor des älteren, nicht 20
        self.assertTrue(all(p.parent == self.own for p in plan['segments']))

    def test_every_newer_snapshot_must_cover(self):
        self.snap(A, 31 * DAY, 15); self.snap(B, 10 * DAY, 9)          # ein jüngerer Hauptstand eines anderen deckt weniger ab
        self.assertEqual(self.numbers(self.plan()), list(range(1, 9)))

    def test_missing_cursor_or_unreadable_node_blocks(self):
        self.snap(A, 31 * DAY, 15)
        self.nodes = {B: {'time': self.now - 60}}                        # ältere Version ohne Lese-Cursor
        self.assertEqual(self.plan(), {'segments': [], 'snapshots': [], 'bytes': 0, 'blocked': 'no_cursor:' + B})
        self.nodes = {}                                                  # node.json fehlt oder unlesbar
        self.assertEqual(self.plan()['blocked'], 'no_cursor:' + B)
        self.nodes = {B: {'time': self.now - 31 * DAY}}                  # seit 30 Tagen still: zählt nicht
        self.assertEqual(self.numbers(self.plan()), list(range(1, 15)))

    def test_slowest_reader_and_newest_own_segment(self):
        self.snap(A, 31 * DAY, 25)
        self.nodes = {B: {'time': self.now, 'read': {A: 5}}}
        plan = self.plan()
        self.assertEqual(self.numbers(plan), [1, 2, 3, 4]); self.assertIsNone(plan['blocked'])
        self.nodes = {B: {'time': self.now, 'read': {A: 99}}}
        self.assertEqual(self.numbers(self.plan())[-1], 19)            # das jüngste eigene Segment (20) bleibt
        self.nodes = {B: {'time': self.now, 'read': {A: 1}}}
        self.assertEqual(self.plan()['blocked'], 'unread:' + B)

    def test_locked_snapshot_does_not_count(self):
        key = meshjournal.new_secret(); meshjournal.set_secrets([key])
        self.snap(A, 31 * DAY, 15, key)
        meshjournal.set_secrets([])
        self.assertEqual(self.plan()['blocked'], 'no_snapshot')

    def test_only_own_exact_segment_files(self):
        self.snap(A, 31 * DAY, 15)
        target = self.root / 'outside.txt'; target.write_text('nicht löschen')
        (self.own / 'events-000003.jsonl').unlink(); os.symlink(target, self.own / 'events-000003.jsonl')
        (self.own / 'events-000004.jsonl.gz.bak').write_text('x')
        plan = self.plan()
        self.assertNotIn(3, self.numbers(plan))
        files, size, error = meshjournal.prune(plan)
        self.assertIsNone(error); self.assertEqual(files, 13)
        self.assertTrue(target.exists() and (self.own / 'events-000003.jsonl').is_symlink())
        left = sorted(os.listdir(self.own))
        self.assertIn('events-000021.jsonl.partial', left); self.assertIn('node.json', left); self.assertIn('events-000004.jsonl.gz.bak', left)
        self.assertEqual(sorted(os.listdir(self.root / 'nodes' / B)), ['events-000001.jsonl', 'events-000002.jsonl', 'events-000003.jsonl'])

    def test_limit_and_error_stop_the_round(self):
        self.snap(A, 31 * DAY, 15)
        self.assertEqual(len(self.plan(limit=3)['segments']), 3)
        plan = self.plan(); real = Path.unlink; calls = []
        def unlink(path, *a, **k):
            calls.append(path)
            if len(calls) == 2: raise PermissionError('gesperrt')
            return real(path, *a, **k)
        with patch.object(Path, 'unlink', unlink):
            files, size, error = meshjournal.prune(plan)
        self.assertEqual((files, len(calls)), (1, 2)); self.assertIsInstance(error, PermissionError)

    def test_old_own_snapshots_keep_two_newest_and_reference(self):
        old = [self.snap(A, d * DAY, 10) for d in (60, 50, 40)]
        foreign = self.snap(B, 45 * DAY, 10)
        ref = self.snap(A, 31 * DAY, 12); newer = [self.snap(A, d * DAY, 14) for d in (14, 7)]
        plan = self.plan()
        self.assertEqual(sorted(plan['snapshots']), sorted(old))         # nur eigene, älter als der Bezug
        self.assertNotIn(foreign, plan['snapshots']); self.assertNotIn(ref, plan['snapshots'])
        meshjournal.prune(plan)
        self.assertEqual({p for _, _, p in meshjournal.snapshots(self.root)}, {foreign, ref, *newer})


class PruneServiceTests(ServiceTests):
    def results(self, n, start=0):
        for i in range(start, start + n):
            src = film('https://example.org/p%d.mp4' % i, 'Aufräumfilm %d' % i)
            with self.a.db() as c:
                catalog.ingest(c, [src])
                wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (src['url_video'],)).fetchone()[0]
                meta = {'title': 'Aufräumfilm %d' % i, 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': str(700 + i), 'state': 'auto_matched'}
                dest = catalog.save_metadata(c, wid, meta, 'matched') or wid
                self.a.service.mesh_publish(c, 'match.result', wid, dest, 'matched', meta, ['TMDB'])
            self.a.service.mesh.flush(force=True)
            for node in (self.b, getattr(self, 'c3', None)):
                if node is None: continue
                with node.db() as c: catalog.ingest(c, [src])

    def count_matched(self, node):
        with node.db() as c: return c.execute("SELECT COUNT(*) FROM works WHERE state='matched'").fetchone()[0]

    def test_prune_then_returning_and_new_device_continue_over_the_snapshot(self):
        self.join()
        self.results(14)
        self.b.sync(); self.b.sync()
        node_b = self.a.service.mesh.nodes()[self.b.service.mesh.node]
        self.assertGreaterEqual(node_b['read'][self.a.service.mesh.node], 14)      # B meldet, was es gelesen hat
        old = time.time() - 31 * DAY
        catalog_service.mesh_snapshot_write(self.a.service, now=old)
        self.a.service.mesh_prune_at = 0
        status = self.a.service.mesh_prune_due(self.a.service.mesh)
        self.assertGreaterEqual(status.get('files', 0), 10)
        own = meshjournal.own_segments(self.a.service.mesh.dir)
        self.assertGreater(own[0][0], 10)
        # ein Gerät kehrt mit altem Cursor zurück: lädt den Hauptstand statt an der Lücke zu warten
        with self.b.db() as c:
            catalog.set_state(c, "mesh_cursors", {self.a.service.mesh.node: [own[0][0] - 4, 1]})   # Rückstand unter SNAPSHOT_BEHIND, Segmente fehlen
        self.b.service.mesh_status = {}
        self.b.sync(); self.b.sync()
        self.assertTrue(self.b.service.mesh_status['hauptstand'].get('loaded'))
        self.results(1, 100); self.b.sync()
        self.assertEqual(self.b.service.mesh_status['waiting'], [])
        self.assertEqual(self.count_matched(self.b), 15)
        # ein neues Gerät ohne jeden Cursor ebenso
        self.c3 = Node(self.base / 'c', self.shared)
        with self.a.db() as c: srcs = [json.loads(p) for (p,) in c.execute('SELECT payload FROM offers')]
        with self.c3.db() as c: catalog.ingest(c, srcs)
        self.c3.sync(); self.c3.sync(); self.c3.sync()
        self.assertTrue(self.c3.service.mesh_status['hauptstand'].get('loaded'))
        self.assertEqual(self.c3.service.mesh_status['waiting'], [])
        self.assertEqual(self.count_matched(self.c3), 15)

    def test_finished_downloads_travel_in_the_snapshot(self):
        self.join()
        self.results(12)
        with self.a.db() as c:
            c.execute("INSERT INTO mesh_downloads VALUES('dl-key',?,'A','done',0,'Filme/x.mp4',1234,77,NULL,'[\"w1\"]')", (self.a.service.mesh.node,))
            c.execute("INSERT INTO mesh_downloads VALUES('dl-claim',?,'A','claim',?,NULL,NULL,78,NULL,'[]')", (self.a.service.mesh.node, int(time.time()) + 3600))
        catalog_service.mesh_snapshot_write(self.a.service)
        self.c3 = Node(self.base / 'c', self.shared)
        self.c3.sync(); self.c3.sync()
        self.assertTrue(self.c3.service.mesh_status['hauptstand'].get('loaded'))
        with self.c3.db() as c:
            self.assertEqual([tuple(r) for r in c.execute('SELECT key,state,path,size FROM mesh_downloads')], [('dl-key', 'done', 'Filme/x.mp4', 1234)])
            self.assertEqual(sorted(r[0] for r in c.execute('SELECT identity FROM downloaded_items')), ['dl-key', 'w1'])

    def test_switch_off_and_direct_connections_block(self):
        self.join()
        self.a.config['mesh_prune'] = False
        self.assertEqual(self.a.service.mesh_prune_due(self.a.service.mesh), {'blocked': 'off'})
        self.a.config['mesh_prune'] = True
        self.a.service.mesh_peers = {'x': {'name': 'NAS'}}
        self.assertEqual(self.a.service.mesh_prune_due(self.a.service.mesh), {'blocked': 'direct'})
        self.a.service.mesh_peers = {}; self.a.service.mesh_prune_at = 0
        self.assertEqual(self.a.service.mesh_prune_due(self.a.service.mesh)['blocked'], 'no_snapshot')
        self.assertEqual(self.a.service.mesh_status.get('prune', {}).get('blocked') in (None, 'no_snapshot', 'nothing'), True)


if __name__ == '__main__':
    unittest.main()
