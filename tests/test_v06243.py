"""0.6.243 – Laufzeit des Kachel-Laufs je Abschnitt (Ereignis catalog_tile_pass_seconds)."""
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
from test_v06207 import fill, database  # noqa: E402


class PhaseSeconds(unittest.TestCase):
    def test_event_with_every_phase(self):
        import catalog_service, diagnostics
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: True)
        events = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive), \
                mock.patch.object(diagnostics, 'event', lambda name, **kw: events.append((name, kw))):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                fill(c, shows=3, per=4)
            svc = catalog_service.Service(db, lambda: {}, threading.Event(), Path(tmp))
            svc._topic_majority_pass('test')
        found = [kw for name, kw in events if name == 'catalog_tile_pass_seconds']
        self.assertEqual(len(found), 1)
        self.assertEqual(set(found[0]['seconds']), {'majority_read', 'majority_write', 'foreign', 'orphans', 'topic_tiles_read',
                                                    'topic_tiles_write', 'identity', 'rules', 'stale'})
        self.assertGreaterEqual(found[0]['total'], 0)


class NetshareDialog(unittest.TestCase):
    def test_switch_clears_message(self):
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertIn("const mode=()=>{status('');", js)


if __name__ == '__main__':
    unittest.main()
