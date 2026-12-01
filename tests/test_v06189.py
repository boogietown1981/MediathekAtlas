"""0.6.189 – Mac-Prüfung 0.6.188: POST /api/kids-rules mit max_age/live → 400 (UnboundLocalError 'kind'), die Kinderliste
wurde nicht neu aufgebaut. Test über den echten HTTP-Weg (eigener Server-Prozess) für alle Varianten von kids-rules."""
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def call(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        c.request(method, path, json.dumps(body) if body is not None else None, {'Content-Type': 'application/json', **(headers or {})})
        r = c.getresponse()
        return r.status, r.read().decode('utf-8', 'replace')
    finally:
        c.close()


class KidsRulesOverHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        home = Path(os.path.realpath(cls.tmp.name))
        cls.home = home
        cls.port = free_port()
        env = {k: v for k, v in os.environ.items() if not k.startswith(('MEDIATHEKATLAS_', 'ATLAS_', 'SYNOPKG_'))}
        env.update(MEDIATHEKATLAS_DISABLE_BACKGROUND='1', MEDIATHEKATLAS_HOME=str(home), MEDIATHEKATLAS_LISTEN='127.0.0.1',
                   MEDIATHEKATLAS_PORT=str(cls.port), MEDIATHEKATLAS_DOWNLOAD_DIR=str(home / 'share'), HOME=str(home))
        cls.proc = subprocess.Popen([sys.executable, 'server.py', '--no-browser'], cwd=ROOT, env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + 60
        page = None
        while time.monotonic() < deadline:
            try:
                status, page = call(cls.port, 'GET', '/')
                if status == 200 and 'atlas-token' in page:
                    break
            except OSError:
                pass
            time.sleep(.2)
        m = re.search(r'name="atlas-token" content="([^"]+)"', page or '')
        if not m:
            cls.proc.terminate()
            raise AssertionError('Server ohne Token: %s' % (page or '')[:300])
        cls.headers = {'X-Atlas-Token': m.group(1)}

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(10)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.proc.stderr.close()
        cls.tmp.cleanup()

    def post(self, body):
        status, text = call(self.port, 'POST', '/api/kids-rules', body, self.headers)
        self.assertEqual(status, 200, '%s → %s %s' % (body, status, text[:300]))
        return json.loads(text)

    def logged(self):
        out = ''
        for p in self.home.rglob('*.log'):
            try:
                out += p.read_text(encoding='utf-8', errors='replace')
            except OSError:
                pass
        return out

    def test_all_variants(self):
        self.assertEqual(self.post({'max_age': 6})['max_age'], 6)
        self.assertEqual(self.post({'max_age': 12})['max_age'], 12)
        self.assertIs(self.post({'live': True})['live'], True)
        self.assertIs(self.post({'live': False})['live'], False)
        for kind, ident in (('show', 'heidi'), ('work', 'w1'), ('tile', 'lokal:f0123456789abcdef0123')):
            self.assertEqual(self.post({'kind': kind, 'id': ident, 'title': 'Test', 'choice': 'block'}).get('choice'), 'block')
            self.post({'kind': kind, 'id': ident, 'title': 'Test', 'choice': ''})              # Zurück
            self.assertEqual(self.post({'kind': kind, 'id': ident, 'title': 'Test', 'choice': 'allow'}).get('choice'), 'allow')
            self.post({'kind': kind, 'id': ident, 'title': 'Test', 'choice': ''})
        status, text = call(self.port, 'GET', '/api/kids-rules', None, self.headers)
        self.assertEqual(status, 200, text[:300])
        self.assertEqual(json.loads(text)['summary'].get('max_age', 12), 12)
        status, _ = call(self.port, 'GET', '/api/kids', None, self.headers)
        self.assertEqual(status, 200)
        log = self.logged()
        self.assertNotIn('UnboundLocalError', log)
        self.assertNotIn('http_post_failed', log)


class Wiring(unittest.TestCase):
    def test_no_locals_lookup(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        body = src.split("def post_kids_rules(self,path,d):", 1)[1].split('\n@ROUTES', 1)[0]
        self.assertNotIn('locals()', body)
        self.assertIn("kind=value=title=before=''", body)


if __name__ == '__main__':
    unittest.main()
