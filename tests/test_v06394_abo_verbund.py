"""0.6.394 (Björn 11.12.2026 „Abo überspringen, Hinweis zeigen“): Abo-Downloads lassen Titel aus, die ein anderes Gerät des
Verbunds fertig geladen hat, ohne dass die Datei über einen geteilten Ordner kommt. Von Hand („Erneut“) lädt das Gerät trotzdem."""
import json
import unittest
from pathlib import Path

import catalog
from tests.test_v0656_mesh_share import ServiceTests


class AboSkipTests(ServiceTests):
    META = {'title': 'Abofilm', 'kind': 'movie', 'year': 2020}

    def done_elsewhere(self, path=None):
        self.join()
        key = catalog.download_identity(self.META)
        with self.b.db() as c:
            c.execute("INSERT INTO mesh_downloads VALUES(?,?,'Air','done',0,?,10,5,NULL,'[]')", (key, self.a.service.mesh.node, path))

    def job(self, **extra):
        j = {'id': 'j1', 'metadata': dict(self.META), 'state': 'queued', 'source': {}, **extra}
        with self.b.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT)')
            c.execute('INSERT INTO jobs(id,payload,state) VALUES(?,?,?)', ('j1', json.dumps(j), 'queued'))
        return j

    def skip(self, j):
        with self.b.db() as c:
            out = self.b.service.mesh_abo_skip(c, j)
            row = c.execute('SELECT state,payload FROM jobs WHERE id=?', ('j1',)).fetchone()
        return out, row['state'], json.loads(row['payload'])

    def test_subscription_job_is_skipped_with_device_name(self):
        self.done_elsewhere()
        out, state, payload = self.skip(self.job(subscription_id=3))
        self.assertTrue(out); self.assertEqual(state, 'remote')
        self.assertIn('„Air“', payload['note']); self.assertEqual(payload['mesh_skipped'], 'Air')

    def test_youtube_abo_jobs_load_per_device(self):
        # BEFUND-06394 H1: YouTube-Abos sind Portal-Aufträge (local_only) und laden bewusst auf jedem Gerät
        import netzkino_downloads
        self.assertTrue(netzkino_downloads.is_portal({'origin': 'youtube'}))
        self.done_elsewhere()
        self.assertFalse(self.skip(self.job(youtube_abo=7, origin='youtube'))[0])

    def test_manual_and_retried_jobs_still_load(self):
        self.done_elsewhere()
        self.assertEqual(self.skip(self.job())[:2], (False, 'queued'))                              # von Hand angestoßen
        with self.b.db() as c: c.execute('DELETE FROM jobs')
        self.assertEqual(self.skip(self.job(subscription_id=3, force_now=True))[:2], (False, 'queued'))   # „Erneut“

    def test_shared_folder_and_own_downloads_are_not_this_rule(self):
        self.done_elsewhere(path='Filme/Abofilm.mp4')     # geteilter Ordner: dafür gibt es die bestehende Sperre
        self.assertFalse(self.skip(self.job(subscription_id=3))[0])
        with self.b.db() as c:
            c.execute('UPDATE mesh_downloads SET path=NULL,node=?', (self.b.service.mesh.node,))
        self.assertFalse(self.skip({'id': 'j1', 'metadata': dict(self.META), 'subscription_id': 3})[0])

    def test_catalog_label(self):
        self.done_elsewhere()
        with self.b.db() as c:
            self.assertEqual(catalog.mesh_download(c, self.META)['state'], 'remote')


class WiringTests(unittest.TestCase):
    def test_download_queue_asks_before_starting(self):
        src = (Path(__file__).resolve().parent.parent / 'server.py').read_text(encoding='utf-8')
        block = src.index('blocked=None if local_only else SERVICE.mesh_download_block(c,j')
        skip = src.index('if not local_only and SERVICE.mesh_abo_skip(c,j,o and o[0]):continue')
        start = src.index("c.execute(\"UPDATE jobs SET state='downloading',payload=?")
        self.assertLess(block, skip); self.assertLess(skip, start)


if __name__ == '__main__':
    unittest.main()
