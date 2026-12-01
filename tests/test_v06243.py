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


class SenderImageHardening(unittest.TestCase):
    """BEFUND-06242 S1/S2."""
    def test_port_only_443(self):
        import sender_images
        self.assertTrue(sender_images.allowed('https://img.ardmediathek.de/x.jpg'))
        self.assertTrue(sender_images.allowed('https://img.ardmediathek.de:443/x.jpg'))
        for bad in ('https://img.ardmediathek.de:8443/x.jpg', 'https://www.zdf.de:80/x', 'https://www.zdf.de:abc/x', 'https://www.zdf.de:0/x'):
            self.assertFalse(sender_images.allowed(bad), bad)

    def test_redirects_only_to_sender_hosts(self):
        import urllib.request
        import sender_images
        h = sender_images._Redirect()
        req = urllib.request.Request('https://www.zdf.de/a.jpg')
        for bad in ('https://evil.example/x.jpg', 'https://img.ardmediathek.de:8443/x', 'http://www.zdf.de/x.jpg'):
            with self.assertRaises(ValueError, msg=bad):
                h.redirect_request(req, None, 302, 'Found', {}, bad)
        with mock.patch('core.public_url', side_effect=lambda u: u):
            new = h.redirect_request(req, None, 302, 'Found', {}, 'https://epg-image.zdf.de/b.jpg')
        self.assertEqual(new.full_url, 'https://epg-image.zdf.de/b.jpg')

    def test_default_opener_is_restricted(self):
        import sender_images
        with mock.patch.object(sender_images, '_open', side_effect=ValueError('Umleitung zu fremder Adresse')) as o, \
                tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(sender_images.fetch(Path(tmp), 'https://www.zdf.de/a.jpg'))
        o.assert_called_once_with('https://www.zdf.de/a.jpg')


if __name__ == '__main__':
    unittest.main()
