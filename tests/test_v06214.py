"""0.6.214 (Björn 1.12.2026): Netzfreigaben direkt einbinden – macOS, SMB, Zugangsdaten im Schlüsselbund.

Die Mac-Befehle (dns-sd, security, smbutil, mount_smbfs, umount) werden hier nachgestellt; geprüft wird, was
MediathekAtlas aufruft, dass das Passwort nie in einer Befehlszeile, Datei oder Antwort steht, und dass ein nicht
erreichbarer Server nichts löscht."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import netshares  # noqa: E402

BROWSE = """Browsing for _smb._tcp.local.
DATE: ---Mon 01 Dec 2026---
 9:01:02.123  ...STARTING...
Timestamp     A/R    Flags  if Domain               Service Type         Instance Name
 9:01:02.200  Add        3  14 local.               _smb._tcp.           DS920
 9:01:02.201  Add        2  14 local.               _smb._tcp.           Björns MacBook Air
 9:01:02.300  Add        2  14 local.               _smb._tcp.           DS920
"""
RESOLVE = """Lookup DS920._smb._tcp.local.
 9:01:03.100  DS920._smb._tcp.local. can be reached at DS920.local.:445 (interface 14)
"""
VIEW = """Share                                           Type    Comments
-------------------------------
Movie                                           Disk    Filme
Serien und Dokus                                Disk
IPC$                                            Pipe    IPC Service
home$                                           Disk
Drucker                                         Printer

4 shares listed
"""


class Runner:
    def __init__(self, results=None):
        self.calls = [];self.results = results or {}

    def __call__(self, args, input=None, capture_output=True, text=True, timeout=None):
        self.calls.append((list(args), input))
        r = self.results.get(args[0], (0, '', ''))
        if callable(r):
            r = r(args)
        return SimpleNamespace(returncode=r[0], stdout=r[1], stderr=r[2])


class Parsing(unittest.TestCase):
    def test_browse_resolve_view(self):
        self.assertEqual(netshares.parse_browse(BROWSE), ['DS920', 'Björns MacBook Air'])
        self.assertEqual(netshares.parse_resolve(RESOLVE), ('DS920.local', 445))
        self.assertEqual(netshares.parse_view(VIEW), ['Movie', 'Serien und Dokus'])

    def test_discover_with_timeouts(self):
        class Proc:
            def __init__(self, args, **kw):self.args = args
            def communicate(self, timeout=None):
                if self.args[1] == '-B':raise subprocess.TimeoutExpired(self.args, timeout)
                return (RESOLVE if 'DS920' in self.args else ''), ''
            def kill(self):self.killed = True
        original = Proc.communicate

        def communicate(self, timeout=None):
            if getattr(self, 'killed', False):return BROWSE, ''
            return original(self, timeout)
        Proc.communicate = communicate
        servers = netshares.discover(seconds=.01, popen=Proc, platform='darwin')
        self.assertEqual(servers, [{'name': 'DS920', 'host': 'DS920.local', 'port': 445}])
        with mock.patch('shutil.which', return_value=None):
            self.assertEqual(netshares.discover(popen=Proc, platform='linux'), [])

    def test_names_checked(self):
        self.assertEqual(netshares.clean_host('smb://bjoern@DS920.local/Movie'), 'DS920.local')
        self.assertEqual(netshares.clean_host('192.168.1.10'), '192.168.1.10')
        for bad in ('', 'nas;rm -rf', '-o evil', 'a b'):
            with self.assertRaises(netshares.ShareError):netshares.clean_host(bad)
        with self.assertRaises(netshares.ShareError):netshares.clean_share('../x')
        self.assertEqual(netshares._url('DS920.local', 'Serien und Dokus', 'Björn'), '//Bj%C3%B6rn@DS920.local/Serien%20und%20Dokus')
        self.assertEqual(netshares._url('nas', 'Movie', guest=True), '//guest:@nas/Movie')

    def test_platforms(self):
        self.assertTrue(netshares.available('darwin')[0])
        # 0.6.239: Linux nur mit GVfs und Desktop-Sitzung, sonst Hinweis (NAS/fstab); Windows geht
        with mock.patch('shutil.which', return_value=None):
            ok, why = netshares.available('linux')
        self.assertFalse(ok);self.assertIn('NAS', why);self.assertIn('fstab', why)
        self.assertTrue(netshares.available('win32')[0])


class Keychain(unittest.TestCase):
    def setUp(self):
        # Testpasswörter nicht in die prozessweite Schwärzungsliste (würde „x“ in späteren Tests schwärzen)
        p = mock.patch('diagnostics.register_secrets');self.registered = p.start();self.addCleanup(p.stop)

    def test_password_only_via_stdin(self):
        run = Runner()
        netshares.save_login('DS920.local', 'björn', 'ge"heim\\ 1', runner=run)
        # 0.6.246: vorher find/delete (ohne Kennwort), dann neu anlegen ohne -U
        args, stdin = [c for c in run.calls if c[0] == ['security', '-i']][0]
        self.assertTrue(all('heim' not in ' '.join(a) for a, _ in run.calls))
        self.assertIn('"add-internet-password" "-a" "björn" "-s" "DS920.local" "-r" "smb "', stdin)
        self.assertIn('"-w" "ge\\"heim\\\\ 1"', stdin)
        self.assertTrue(stdin.endswith('quit\n'))
        self.registered.assert_called_once_with('ge"heim\\ 1')

    def test_refusals(self):
        with self.assertRaises(netshares.ShareError):netshares.save_login('nas', 'b', '', runner=Runner())
        with self.assertRaises(netshares.ShareError):netshares.save_login('nas', 'b', 'a\nb', runner=Runner())
        with self.assertRaises(netshares.ShareError):
            netshares.save_login('nas', 'b', 'x', runner=Runner({'security': (1, '', 'SecKeychainItemCreate error')}))


class Mounting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mounted = set()
        patches = [mock.patch.object(netshares, 'available', return_value=(True, '')),
                   mock.patch.object(netshares, 'reachable', return_value=True),       # 0.6.215: Vorprüfung Port 445
                   mock.patch.object(netshares, 'mounted', side_effect=lambda p, timeout=None: str(p) in self.mounted)]
        for p in patches:
            p.start();self.addCleanup(p.stop)

    def mount_ok(self, args):
        self.mounted.add(args[-1]);return (0, '', '')

    def test_shares_listing_uses_keychain_and_guest(self):
        run = Runner({'smbutil': (0, VIEW, '')})
        self.assertEqual(netshares.shares('DS920.local', 'björn', runner=run), ['Movie', 'Serien und Dokus'])
        self.assertEqual(run.calls[0][0], ['smbutil', 'view', '-N', '//bj%C3%B6rn@DS920.local'])
        netshares.shares('DS920.local', guest=True, runner=run)
        self.assertEqual(run.calls[1][0], ['smbutil', 'view', '-N', '-G', '//guest:@DS920.local'])
        bad = Runner({'smbutil': (68, '', 'smbutil: server rejected the connection: Authentication error')})
        with self.assertRaisesRegex(netshares.ShareError, 'Anmeldung abgelehnt'):netshares.shares('nas', 'b', runner=bad)

    def test_mount_remember_without_password(self):
        run = Runner({'mount_smbfs': self.mount_ok})
        entry = netshares.mount(self.root, 'DS920.local', 'Movie', 'björn', runner=run)
        point = str(self.root / 'mounts' / 'DS920-Movie')
        self.assertEqual(entry['mountpoint'], point)
        self.assertEqual(run.calls[0][0], ['mount_smbfs', '-N', '-o', 'nobrowse', '//bj%C3%B6rn@DS920.local/Movie', point])
        saved = json.loads((self.root / 'netshares.json').read_text())
        self.assertEqual(set(saved[0]), {'id', 'host', 'share', 'user', 'guest', 'mountpoint', 'added'})
        self.assertNotIn('password', (self.root / 'netshares.json').read_text())
        # zweites Einbinden derselben Freigabe: kein zweiter Eintrag, kein zweiter mount
        netshares.mount(self.root, 'ds920.local', 'Movie', 'björn', runner=run)
        self.assertEqual(len(netshares.load(self.root)), 1);self.assertEqual(len(run.calls), 1)
        self.assertTrue(netshares.state(self.root)['shares'][0]['mounted'])

    def test_failed_mount_message_and_not_remembered(self):
        run = Runner({'mount_smbfs': (64, '', 'mount_smbfs: server connection failed: No route to host')})
        with self.assertRaisesRegex(netshares.ShareError, 'nicht erreichbar'):
            netshares.mount(self.root, 'nas', 'Movie', guest=True, runner=run)
        self.assertEqual(netshares.load(self.root), [])

    def test_ensure_remounts_after_sleep_and_keeps_unreachable(self):
        run = Runner({'mount_smbfs': self.mount_ok})
        netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        netshares.mount(self.root, 'nas2', 'Serien', 'b', runner=run)
        self.mounted.clear()      # Ruhezustand: beide weg
        flaky = Runner({'mount_smbfs': lambda a: self.mount_ok(a) if 'nas/' in a[-2] else (64, '', 'Host is down')})
        out = netshares.ensure(self.root, runner=flaky)
        self.assertEqual(out['nas/Movie'], 'wieder eingebunden')
        self.assertEqual(out['nas2/Serien'], 'Server nicht erreichbar')
        self.assertEqual(len(netshares.load(self.root)), 2)     # nichts vergessen

    def test_remove_unmounts_and_only_removes_empty_folder(self):
        run = Runner({'mount_smbfs': self.mount_ok, 'umount': lambda a: (self.mounted.discard(a[-1]) or (0, '', ''))})
        entry = netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        point = netshares.remove(self.root, entry['id'], runner=run)
        self.assertEqual(point, entry['mountpoint'])
        self.assertIn(['umount', point], [c[0] for c in run.calls])
        self.assertFalse(Path(point).exists())
        self.assertEqual(netshares.load(self.root), [])
        with self.assertRaises(netshares.ShareError):netshares.remove(self.root, 'nas/Movie', runner=run)


class ServerRoutes(unittest.TestCase):
    """Über den echten HTTP-Weg (Lehre 29./30.11.): einbinden trägt den Einhängeordner als Archivordner ein."""
    def test_mount_route_adds_archive_folder_and_remove_drops_it(self):
        import http.client
        import threading
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        import server
        root = Path(tmp.name)
        mounted = set()

        def fake_run(args, input=None, capture_output=True, text=True, timeout=None):
            if args[0] == 'mount_smbfs':
                Path(args[-1]).mkdir(parents=True, exist_ok=True);mounted.add(args[-1])
            if args[0] == 'umount':mounted.discard(args[-1])
            return SimpleNamespace(returncode=0, stdout=VIEW if args[0] == 'smbutil' else '', stderr='')
        patches = [mock.patch.object(server, 'ROOT', root), mock.patch.object(netshares, 'available', return_value=(True, '')),
                   mock.patch.object(netshares, 'mounted', side_effect=lambda p, timeout=None: str(p) in mounted),
                   mock.patch.object(netshares, 'reachable', return_value=True),
                   mock.patch.object(netshares.subprocess, 'run', side_effect=fake_run),
                   mock.patch.object(server.lokal, 'start_sync', return_value=True),
                   mock.patch('diagnostics.register_secrets')]
        for p in patches:
            p.start();self.addCleanup(p.stop)
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)

        def call(method, path, body=None):
            c = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=20)
            headers = {'Content-Type': 'application/json', 'X-Atlas-Token': server.TOKEN}
            c.request(method, path, json.dumps(body) if body is not None else None, headers)
            r = c.getresponse();return r.status, json.loads(r.read() or b'{}')
        status, d = call('POST', '/api/netshares-list', {'host': 'DS920.local', 'user': 'b', 'password': 'pw', 'guest': False})
        self.assertEqual((status, d['shares']), (200, ['Movie', 'Serien und Dokus']), d)
        self.assertNotIn('pw', json.dumps(d))
        status, d = call('POST', '/api/netshares-mount', {'host': 'DS920.local', 'share': 'Movie', 'user': 'b'})
        self.assertEqual(status, 200, d)
        point = str(root / 'mounts' / 'DS920-Movie')
        self.assertIn(point, server.lokal.dirs(root))
        status, d = call('GET', '/api/netshares')
        self.assertTrue(d['shares'][0]['mounted'])
        status, d = call('POST', '/api/netshares-remove', {'id': 'DS920.local/Movie'})
        self.assertEqual(status, 200, d)
        self.assertNotIn(point, server.lokal.dirs(root))
        status, d = call('POST', '/api/netshares-mount', {'host': 'nas;x', 'share': 'Movie', 'guest': True})
        self.assertEqual(status, 400)



_PLATFORM = None


def setUpModule():
    """0.6.239: diese Tests prüfen den macOS-Weg (Schritt 1) – auch auf Linux/Windows."""
    global _PLATFORM
    _PLATFORM = mock.patch('netshares.PLATFORM', 'darwin');_PLATFORM.start()


def tearDownModule():
    _PLATFORM.stop()

if __name__ == '__main__':
    unittest.main()
