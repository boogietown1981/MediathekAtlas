"""0.6.242 – Senderbilder lokal zwischenspeichern (sender_images.py, /api/sender-image, window.atlasArtUrl); NFS-Einleitungstext."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import http.client
import io
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import sender_images  # noqa: E402

JPEG = b'\xff\xd8\xff\xe0' + b'x' * 100
URL = 'https://www.zdf.de/assets/film-100~768x432?cb=1'


class Resp(io.BytesIO):
    def __enter__(self):return self
    def __exit__(self, *a):return False


class Cache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root = Path(tmp.name)
        self.asked = []

    def opener(self, data=JPEG):
        def open_(url):
            self.asked.append(url);return Resp(data)
        return open_

    def test_allowed_hosts_only(self):
        self.assertTrue(sender_images.allowed(URL))
        self.assertTrue(sender_images.allowed('https://api.ardmediathek.de/image-service/images/urn:ard:image:1?w=448'))
        for bad in ('http://www.zdf.de/x.jpg', 'https://evil.example/x.jpg', 'https://www.zdf.de.evil.example/x',
                    'https://user:pw@www.zdf.de/x', 'https://www.zdf.de/x y', 'file:///etc/passwd', None, 'https://127.0.0.1/x'):
            self.assertFalse(sender_images.allowed(bad), bad)

    def test_fetch_once_then_cached(self):
        self.assertEqual(sender_images.fetch(self.root, URL, self.opener()), (JPEG, 'image/jpeg'))
        self.assertEqual(sender_images.fetch(self.root, URL, self.opener()), (JPEG, 'image/jpeg'))
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(sender_images.cached(self.root, URL), (JPEG, 'image/jpeg'))

    def test_not_an_image_or_too_big(self):
        self.assertIsNone(sender_images.fetch(self.root, URL, self.opener(b'<html>')))
        with mock.patch.object(sender_images, 'MAX_BYTES', 50):
            self.assertIsNone(sender_images.fetch(self.root, URL, self.opener()))
        self.assertIsNone(sender_images.cached(self.root, URL))
        self.assertIsNone(sender_images.fetch(self.root, 'https://evil.example/x.jpg', self.opener()))
        self.assertEqual(self.asked, [URL, URL])

    def test_prune_oldest(self):
        import os, time
        for i in range(5):
            sender_images.fetch(self.root, URL + str(i), self.opener())
            p = sender_images.path_for(self.root, URL + str(i));os.utime(p, (time.time() - 100 + i, time.time() - 100 + i))
        gone = sender_images.prune(self.root, limit=3 * len(JPEG))
        self.assertEqual(gone, 3)
        self.assertFalse(sender_images.path_for(self.root, URL + '0').exists())
        self.assertTrue(sender_images.path_for(self.root, URL + '4').exists())

    def test_prefetch_missing_posters(self):
        c = sqlite3.connect(':memory:')
        c.execute('CREATE TABLE works(id TEXT, kind TEXT, meta TEXT, updated REAL)')
        rows = [('a', 'movie', {'poster': URL, 'poster_source': 'Sender'}, 2), ('b', 'movie', {'poster': 'https://image.tmdb.org/x.jpg', 'poster_source': 'TMDB'}, 3),
                ('c', 'movie', {'poster': 'https://evil.example/x', 'poster_source': 'Sender'}, 4), ('d', 'series', {'poster': URL + 'd', 'poster_source': 'Sender'}, 5)]
        for wid, k, m, u in rows:
            c.execute('INSERT INTO works VALUES(?,?,?,?)', (wid, k, json.dumps(m), u))
        urls = sender_images.missing_posters(c, self.root)
        self.assertEqual(urls, [URL])
        with mock.patch('time.sleep'):
            self.assertEqual(sender_images.prefetch(self.root, urls, opener=self.opener()), (1, 0))
            self.assertEqual(sender_images.prefetch(self.root, urls, opener=self.opener()), (0, 1))
        self.assertEqual(sender_images.missing_posters(c, self.root), [])


class Route(unittest.TestCase):
    def test_served_from_cache_or_redirected(self):
        import server
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);root = Path(tmp.name)
        p = mock.patch.object(server, 'ROOT', root);p.start();self.addCleanup(p.stop)
        sender_images.fetch(root, URL, lambda u: Resp(JPEG))
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start();self.addCleanup(httpd.shutdown)

        def get(u, tok=True):
            c = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=20)
            import urllib.parse
            c.request('GET', '/api/sender-image?u=' + urllib.parse.quote(u, safe='') + '&token=' + (server.TOKEN if tok else 'falsch'), headers={'Host': '127.0.0.1:%d' % httpd.server_address[1]})
            r = c.getresponse();return r.status, r.getheader('Content-Type'), r.getheader('Location'), r.read()
        status, ctype, _, body = get(URL)
        self.assertEqual((status, ctype, body), (200, 'image/jpeg', JPEG))
        other = 'https://www.zdf.de/assets/other-100~768x432'
        with mock.patch.object(sender_images, 'fetch', return_value=None):
            status, _, location, _ = get(other)
        self.assertEqual((status, location), (302, other))
        status, *_ = get('https://evil.example/x.jpg')
        self.assertEqual(status, 404)
        status, *_ = get(URL, tok=False)
        self.assertEqual(status, 403)


class Frontend(unittest.TestCase):
    def test_wired(self):
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertTrue(app.startswith('// 0.6.242: Senderbilder'))
        self.assertIn("'/api/sender-image?u='+encodeURIComponent(url)+'&token='", app)
        for name in ('titleview.js', 'unified_catalog.js', 'watchlist.js', 'watch_mode.js', 'portal_title.js'):
            self.assertIn('window.atlasArtUrl', (ROOT / 'web' / name).read_text(encoding='utf-8'), name)
        art = (ROOT / 'artwork.py').read_text(encoding='utf-8')
        self.assertIn('sender_images.prefetch(service.root,urls)', art)
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertIn('Netzlaufwerk (NFS, ohne Anmeldung', js)


if __name__ == '__main__':
    unittest.main()
