"""0.6.391 (Verbund Stufe 3): Hauptstand – das Leitgerät schreibt den Endstand je Werk, neue oder lange stille Systeme spielen ihn
über dieselben Wege wie Ereignisse ein und lesen danach ab seinen Cursorn. Nichts wird gelöscht (Aufräumen erst nach Björns Ja)."""
import gzip
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import catalog
import catalog_service
import meshjournal
from tests.test_v0656_mesh_share import Node, ServiceTests, event_data


class SnapshotFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.addCleanup(meshjournal.set_secrets, [])
        self.root = Path(tmp.name); meshjournal.check_folder(self.root, create=True)

    def test_roundtrip_plain_and_sealed(self):
        key = meshjournal.new_secret()
        for secret, at in ((None, 1000000000), (key, 1000000100)):
            path, n, size = meshjournal.write_snapshot(self.root, 'a' * 32, {'cursors': {'b' * 32: [3, 7]}}, ({'x': i} for i in range(5)), secret, at)
            self.assertEqual(n, 5); self.assertEqual(path.name, 'a' * 32 + '-%010d.jsonl.gz' % at)
        self.assertEqual([t for t, _, _ in meshjournal.snapshots(self.root)], [1000000100, 1000000000])
        self.assertEqual(list((self.root / 'hauptstand').glob('*.partial')), [])
        newest = meshjournal.snapshots(self.root)[0][2]
        with self.assertRaises(meshjournal.Locked): meshjournal.read_snapshot(newest)
        meshjournal.set_secrets([key])
        head, rows = meshjournal.read_snapshot(newest)
        self.assertEqual(head['cursors'], {'b' * 32: [3, 7]}); self.assertEqual([json.loads(r)['x'] for r in rows], [0, 1, 2, 3, 4])
        (self.root / 'hauptstand' / ('c' * 32 + '-1000000200.jsonl.gz')).write_bytes(gzip.compress(b'{"format":"anders"}\n'))
        with self.assertRaises(ValueError): meshjournal.read_snapshot(meshjournal.snapshots(self.root)[0][2])

    def test_older_readers_ignore_the_folder(self):
        a = meshjournal.Journal(self.root, 'a' * 32); a.append('match.result', event_data('01')); a.flush(force=True); a.heartbeat({})
        before = (a.usage(), sorted(a.nodes()))
        meshjournal.write_snapshot(self.root, 'a' * 32, {'cursors': {}}, iter([{'x': 1}] * 100))
        self.assertEqual((a.usage(), sorted(a.nodes())), before)
        events, _, invalid = meshjournal.Journal(self.root, 'b' * 32).read({})
        self.assertEqual((len(events), invalid), (1, 0))


def film(url, title='Spielfilm'):
    return {'title': title, 'channel': 'ARD', 'topic': title, 'description': 'Spielfilm Deutschland, lange Beschreibung', 'duration': 5400, 'url_video': url}


class SnapshotServiceTests(ServiceTests):
    def _results(self, n):
        ids = []
        for i in range(n):
            src = film('https://example.org/h%d.mp4' % i, 'Film %d' % i)
            with self.a.db() as c:
                catalog.ingest(c, [src])
                wid = c.execute("SELECT o.work_id FROM offers o WHERE json_extract(o.payload,'$.url_video')=?", (src['url_video'],)).fetchone()[0]
                meta = {'title': 'Film %d' % i, 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': str(100 + i), 'state': 'auto_matched'}
                dest = catalog.save_metadata(c, wid, meta, 'matched') or wid
                self.a.service.mesh_publish(c, 'match.result', wid, dest, 'matched', meta, ['TMDB'])
            self.a.service.mesh.flush(force=True)   # je Ergebnis ein Segment: viel Rückstand für ein neues System
            ids.append((src, dest))
        return ids

    def test_new_system_loads_snapshot_and_continues_after_its_cursors(self):
        self.join()
        made = self._results(12)
        # ein zurückgenommenes Ergebnis kommt nicht in den Hauptstand
        with self.a.db() as c:
            c.execute("UPDATE works SET meta=json_set(meta,'$.reference_id','999') WHERE id=?", (made[0][1],))
        path, count, size = catalog_service.mesh_snapshot_write(self.a.service)
        self.assertEqual(count, 11); self.assertEqual(self.a.service.mesh_snapshot_stats['skipped'], 1)
        c3 = Node(self.base / 'c', self.shared)
        with c3.db() as c:catalog.ingest(c, [src for src, _ in made])
        seen = []
        real = meshjournal.Journal.read
        def spy(journal, cursors, *a, **k):
            seen.append({n: list(v) for n, v in (cursors or {}).items()}); return real(journal, cursors, *a, **k)
        with patch.object(catalog_service, 'SNAPSHOT_BEHIND', 5), patch.object(meshjournal.Journal, 'read', spy):
            c3.sync()
        # die Ereignisse werden erst ab den Cursorn des Hauptstands gelesen
        self.assertTrue(seen); self.assertEqual(seen[0][self.a.service.mesh.node][0], 12)
        self.assertEqual(c3.service.mesh_imported, 0)
        status = c3.service.mesh_status['hauptstand']
        self.assertEqual(status.get('loaded'), path.name); self.assertEqual(status['applied'], 11)
        with c3.db() as c:
            refs = {json.loads(r[0]).get('reference_id') for r in c.execute("SELECT meta FROM works WHERE state='matched'")}
            cursors = catalog.get_state(c, 'mesh_cursors', {})
        self.assertEqual(refs, {str(100 + i) for i in range(1, 12)})
        self.assertEqual(cursors[self.a.service.mesh.node][0], 12)
        # danach normal weiter mit den Ereignissen (nur Neues)
        made2 = self._results(1)
        c3.sync()
        with c3.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE state='matched'").fetchone()[0], 11)   # neues Werk gibt es auf C nicht
        self.assertEqual(c3.service.mesh_status['hauptstand'].get('loaded'), path.name)

    def test_system_not_behind_reads_events_as_before(self):
        self.join()
        self._results(2)
        catalog_service.mesh_snapshot_write(self.a.service)
        self.b.sync()
        self.assertEqual(self.b.service.mesh_status['hauptstand'], {})
        with self.b.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM works").fetchone()[0], 0)
            self.assertEqual(len(catalog.get_state(c, 'mesh_snapshot_seen', [])), 1)

    def test_only_the_leader_writes_and_at_most_weekly(self):
        self.b.config['mesh_role'] = 'follow'
        self.join(); self.a.sync()
        self.assertEqual(meshjournal.snapshots(self.shared), [])          # nichts im Verbund: kein Hauptstand
        self._results(1); self.b.sync()
        self.assertFalse(self.b.service.mesh_snapshot_due(self.b.service.mesh))
        self.assertFalse(self.a.service.mesh_snapshot_due(self.a.service.mesh))  # zu wenige Segmente: kein Hauptstand
        with patch.object(catalog_service, 'SNAPSHOT_BEHIND', 1):
            self.assertTrue(self.a.service.mesh_snapshot_due(self.a.service.mesh))
        for _ in range(100):
            if meshjournal.snapshots(self.shared) and not self.a.service.mesh_snapshot_running.locked(): break
            time.sleep(.05)
        self.assertEqual([n for _, n, _ in meshjournal.snapshots(self.shared)], [self.a.service.mesh.node])
        self.assertFalse(self.a.service.mesh_snapshot_due(self.a.service.mesh))


LONG = 'Eine ausreichend lange Beschreibung desselben Beitrags, damit beide Angebote eine Herkunft haben.'


class SeparatedWorksTests(ServiceTests):
    """0.6.392 (BEFUND-06391 B1): Ursprungs-Werk, das ein System getrennt führt (Trennlauf), legt auf anderen Systemen nichts zusammen."""
    def _split(self, node):
        srcs = [dict(film('https://example.org/s%d.mp4' % i, 'Homöopathie im Eigenbau'), description=LONG, duration=1500 + 600 * i) for i in (1, 2)]
        with node.db() as c:
            catalog.ingest(c, srcs)
            (wid,) = {r[0] for r in c.execute('SELECT work_id FROM offers')}
            cols = [r[1] for r in c.execute('PRAGMA table_info(works)')]
            c.execute('INSERT INTO works(%s) SELECT %s FROM works WHERE id=?' % (','.join(cols), ','.join("'split-1'" if k == 'id' else k for k in cols)), (wid,))
            c.execute("UPDATE offers SET work_id='split-1' WHERE json_extract(payload,'$.url_video')=?", (srcs[1]['url_video'],))
        return wid

    def _match(self, node, wid, ref, title):
        with node.db() as c:
            meta = {'title': title, 'kind': 'movie', 'year': 2017, 'provider': 'TMDB', 'reference_id': ref, 'state': 'auto_matched'}
            return catalog.save_metadata(c, wid, meta, 'matched') or wid

    def _count(self, node):
        with node.db() as c: return c.execute('SELECT COUNT(*) FROM works').fetchone()[0]

    def _prepare(self):
        wid = self._split(self.a); self.assertEqual(self._split(self.b), wid)
        self._match(self.a, wid, '500', 'Homöopathie im Eigenbau')
        self._match(self.a, 'split-1', '600', 'Homöopathie im Eigenbau 2')
        self.assertEqual(self._count(self.a), 2)
        return wid

    def test_backfill_does_not_merge_on_the_other_system(self):
        wid = self._prepare()
        with self.a.db() as c:
            origins = {d: catalog.origin_ids(c, d) for (d,) in c.execute('SELECT id FROM works')}
        self.assertEqual(sorted(origins.values()), [[wid], [wid]])         # beide Werke haben dieselbe Herkunft
        self.join(); self.a.sync(); self.b.sync(); self.b.sync()
        self.assertEqual(self._count(self.b), self._count(self.a))
        with self.b.db() as c:
            refs = sorted(json.loads(m).get('reference_id') or '' for (m,) in c.execute('SELECT meta FROM works'))
        self.assertIn('500', refs); self.assertNotIn('600', refs)

    def test_snapshot_leaves_out_separated_origins(self):
        wid = self._prepare()
        self.join()
        with self.a.db() as c:   # Altbestand: ein früherer Backfill hatte die Herkunft beider Werke geteilt
            target = c.execute('SELECT new_id FROM work_aliases WHERE old_id=?', (wid,)).fetchone()[0]
            other = c.execute('SELECT id FROM works WHERE id!=?', (target,)).fetchone()[0]
            for d in (target, other):
                meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (d,)).fetchone()[0])
                self.a.service.mesh_publish(c, 'match.result', wid, d, 'matched', meta, ['TMDB'])
            self.assertTrue(catalog_service.mesh_origin_separate(c, wid, other))
            self.assertFalse(catalog_service.mesh_origin_separate(c, wid, target))
            c.execute('UPDATE mesh_results SET payload=? WHERE work_id=?', (json.dumps({'type': 'match.result', 'node': 'n', 'hlc': 1,
                      'data': {'work': wid, 'dest': other, 'outcome': 'matched', 'meta': json.loads(c.execute('SELECT meta FROM works WHERE id=?', (other,)).fetchone()[0])}}), wid))
        rows = [r for r in catalog_service.mesh_snapshot_rows(self.a.service, time.time()) if r['type'] == 'match.result']
        self.assertEqual([r for r in rows if r['data']['work'] == wid], [])
        self.assertGreaterEqual(self.a.service.mesh_snapshot_stats['skipped'], 1)

    def test_week_counts_from_the_newest_snapshot_of_any_node(self):
        self.b.config['mesh_role'] = 'follow'
        self.join(); self.a.sync()
        meshjournal.write_snapshot(self.shared, 'f' * 32, {'cursors': {}}, iter([{'x': 1}]), None, int(time.time()) - 3600)
        with self.a.db() as c: c.execute("INSERT INTO mesh_results VALUES('x',1,'[]',1,'n','{}')")
        with patch.object(catalog_service, 'SNAPSHOT_BEHIND', 0):
            self.assertFalse(self.a.service.mesh_snapshot_due(self.a.service.mesh))   # ein anderer schrieb vor 1 h
            with patch.object(catalog_service, 'SNAPSHOT_EVERY', 600):
                self.assertTrue(self.a.service.mesh_snapshot_due(self.a.service.mesh))
        for _ in range(100):
            if not self.a.service.mesh_snapshot_running.locked(): break
            time.sleep(.05)

if __name__ == '__main__':
    unittest.main()
