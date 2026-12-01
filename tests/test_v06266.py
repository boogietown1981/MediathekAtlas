"""0.6.266 – Startseite zwischenspeicherbar (Code-Review 0.6.252 L1): gzip, einmal zusammengesetzt, Dateien mit ETag/304."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import gzip
import http.client
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import page_scripts  # noqa: E402


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import server
        cls.server = server
        cls.tmp = tempfile.TemporaryDirectory()
        cls.p = mock.patch.object(server, 'ROOT', Path(cls.tmp.name));cls.p.start()
        cls.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown();cls.httpd.server_close();cls.p.stop();cls.tmp.cleanup()

    def get(self, path, **headers):
        c = http.client.HTTPConnection('127.0.0.1', self.httpd.server_address[1], timeout=30)
        c.request('GET', path, headers={'Host': '127.0.0.1:%d' % self.httpd.server_address[1], **headers})
        r = c.getresponse();body = r.read();c.close()
        return r, body

    def test_page_gzip_no_store_same_content(self):
        plain_r, plain = self.get('/')
        self.assertEqual(plain_r.status, 200)
        self.assertIsNone(plain_r.getheader('Content-Encoding'))
        r, packed = self.get('/', **{'Accept-Encoding': 'gzip, deflate, br'})
        self.assertEqual(r.getheader('Content-Encoding'), 'gzip')
        self.assertEqual(r.getheader('Cache-Control'), 'no-store')          # Sitzungszeichen in der Seite
        self.assertIsNone(r.getheader('ETag'))
        self.assertEqual(gzip.decompress(packed), plain)
        self.assertLess(len(packed), len(plain) * 0.45)
        self.assertIn(self.server.TOKEN.encode(), plain)
        self.assertIn(b'data-file="app.js"', plain)                        # Skripte bleiben in der Seite (0.5.74)

    def test_page_built_once_per_file_state(self):
        self.get('/')
        with mock.patch.object(page_scripts, 'inline_scripts', side_effect=AssertionError('neu zusammengesetzt')):
            r, _ = self.get('/')
        self.assertEqual(r.status, 200)

    def test_files_revalidate_with_etag(self):
        for path, ctype in (('/style.css', 'text/css'), ('/app.js', 'text/javascript'), ('/titleview.js', 'text/javascript')):
            r, body = self.get(path, **{'Accept-Encoding': 'gzip'})
            self.assertEqual((r.status, r.getheader('Content-Type'), r.getheader('Cache-Control')), (200, ctype, 'no-cache'), path)
            self.assertEqual(r.getheader('Content-Encoding'), 'gzip')
            tag = r.getheader('ETag')
            self.assertTrue(tag)
            again, empty = self.get(path, **{'If-None-Match': tag})
            self.assertEqual((again.status, empty), (304, b''), path)
            other, body2 = self.get(path, **{'If-None-Match': '"anders"'})
            self.assertEqual(other.status, 200)


class Packing(unittest.TestCase):
    def test_small_or_binary_stays_plain(self):
        self.assertEqual(page_scripts.packed(b'x' * 100, 'text/css', 'gzip')[2], '')
        self.assertEqual(page_scripts.packed(b'x' * 5000, 'image/jpeg', 'gzip')[2], '')
        self.assertEqual(page_scripts.packed(b'x' * 5000, 'text/css', '')[2], '')
        self.assertEqual(page_scripts.packed(b'x' * 5000, 'text/css', 'gzip')[2], 'gzip')

    def test_page_rebuilt_after_change(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d);(d / 'a.js').write_text('one()');(d / 'i.html').write_text('<script src="/a.js"></script>')
            self.assertIn('one()', page_scripts.page(d / 'i.html', d, ('/a.js',)))
            time.sleep(0.01);(d / 'a.js').write_text('two();')
            self.assertIn('two()', page_scripts.page(d / 'i.html', d, ('/a.js',)))


if __name__ == '__main__':
    unittest.main()
