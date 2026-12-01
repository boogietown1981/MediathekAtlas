"""0.6.239 – Netzfreigaben Schritt 2: Windows (Anmeldeinformationsverwaltung, net use, UNC) und Linux (GVfs, secret-tool),
Durchsuchen per mDNS ohne dns-sd. Passwörter nie in einer Befehlszeile oder Datei."""
import json
import socket
import struct
import tempfile
import unittest
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lokal  # noqa: E402
import netshares  # noqa: E402


class Runner:
    def __init__(self, results=None):
        self.calls = [];self.results = results or {}

    def __call__(self, args, input=None, capture_output=True, text=True, timeout=None, env=None):
        self.calls.append((list(args), input, env))
        r = self.results.get(' '.join(args[:2]), self.results.get(args[0], (0, '', '')))
        if callable(r):
            r = r(args)
        return SimpleNamespace(returncode=r[0], stdout=r[1], stderr=r[2])


def name(text):
    return netshares._dns_name(text)


def rr(owner, rtype, rdata):
    return name(owner) + struct.pack('!HHIH', rtype, 0x8001, 120, len(rdata)) + rdata


def response():
    ptr = rr('_smb._tcp.local', 12, name('DS920._smb._tcp.local'))
    ptr2 = rr('_smb._tcp.local', 12, name('Björns Mac._smb._tcp.local'))
    srv = rr('DS920._smb._tcp.local', 33, struct.pack('!HHH', 0, 0, 445) + name('DS920.local'))
    a = rr('DS920.local', 1, socket.inet_aton('192.168.1.20'))
    return struct.pack('!HHHHHH', 0, 0x8400, 0, 2, 0, 2) + ptr + ptr2 + srv + a


class Mdns(unittest.TestCase):
    def test_query_packet(self):
        q = netshares.mdns_query()
        self.assertEqual(q[:12], struct.pack('!HHHHHH', 0, 0, 1, 0, 0, 0))
        self.assertIn(b'\x04_smb\x04_tcp\x05local\x00', q)
        self.assertEqual(q[-4:], struct.pack('!HH', 12, 0x8001))

    def test_parse_and_servers(self):
        recs = netshares.parse_mdns(response())
        self.assertIn(('DS920.local', 1, '192.168.1.20'), recs)
        servers = {s['name']: s for s in netshares.servers_from_records(recs)}
        self.assertEqual(servers['DS920'], {'name': 'DS920', 'host': 'DS920.local', 'port': 445})
        self.assertNotIn('Björns Mac', servers)          # kein gültiger Rechnername ohne SRV → ausgelassen

    def test_compression_and_garbage(self):
        # Name per Zeiger auf den Fragenteil
        q = netshares.mdns_query()
        ptr = b'\xc0\x0c' + struct.pack('!HHIH', 12, 1, 120, 8) + b'\x03nas\xc0\x0c'
        pkt = struct.pack('!HHHHHH', 0, 0x8400, 1, 1, 0, 0) + q[12:] + ptr
        self.assertEqual(netshares.parse_mdns(pkt), [('_smb._tcp.local', 12, 'nas._smb._tcp.local')])
        self.assertEqual(netshares.servers_from_records(netshares.parse_mdns(pkt)), [{'name': 'nas', 'host': 'nas.local', 'port': 445}])
        loop = struct.pack('!HHHHHH', 0, 0, 0, 1, 0, 0) + b'\xc0\x0c'
        self.assertEqual(netshares.parse_mdns(loop), [])
        self.assertEqual(netshares.parse_mdns(b'\x00\x01'), [])

    def test_browse_with_socket(self):
        class Sock:
            sent = []
            replies = [response()]
            def sendto(self, data, addr):self.sent.append(addr)
            def settimeout(self, t):pass
            def recvfrom(self, n):
                if self.replies:return self.replies.pop(), ('192.168.1.20', 5353)
                raise socket.timeout()
        sock = Sock()
        found = netshares.discover(seconds=.05, platform='win32', sock=sock)
        self.assertEqual(found, [{'name': 'DS920', 'host': 'DS920.local', 'port': 445}])
        self.assertEqual(sock.sent, [netshares.MDNS_ADDR] * 2)


class Base(unittest.TestCase):
    OS = 'win32'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.up = set()
        for p in (mock.patch.object(netshares, 'PLATFORM', self.OS), mock.patch.object(netshares, 'reachable', return_value=True),
                  mock.patch.object(netshares, '_accessible', side_effect=lambda p, timeout=None: str(p) in self.up),
                  mock.patch('diagnostics.register_secrets')):
            p.start();self.addCleanup(p.stop)


class Windows(Base):
    OS = 'win32'
    UNC = '\\\\nas\\Movie'

    def test_login_goes_to_credential_manager(self):
        with mock.patch.object(netshares, '_win_cred_write', return_value=True) as w:
            self.assertTrue(netshares.save_login('nas', 'björn', 'geheim'))
        w.assert_called_once_with('nas', 'björn', 'geheim')
        with mock.patch.object(netshares, '_win_cred_write', return_value=False):
            with self.assertRaisesRegex(netshares.ShareError, 'Anmeldeinformationsverwaltung'):
                netshares.save_login('nas', 'björn', 'geheim')

    def test_share_list_net_view(self):
        view = ('Freigegebene Ressourcen auf \\\\nas\n\nFreigabename  Typ     Verwendet als  Kommentar\n\n'
                '-------------------------------------------------\nMovie         Platte                 Filme\n'
                'Serien und Dokus  Platte\nIPC$          IPC                    Remote-IPC\n'
                'Der Befehl wurde erfolgreich ausgeführt.\n')
        run = Runner({'net view': (0, view, '')})
        self.assertEqual(netshares.shares('nas', 'björn', runner=run), ['Movie', 'Serien und Dokus'])
        self.assertEqual(run.calls[-1][0], ['net', 'view', '\\\\nas', '/all'])
        bad = Runner({'net view': (2, '', 'Systemfehler 1326 aufgetreten.\nAnmeldung fehlgeschlagen')})
        with self.assertRaisesRegex(netshares.ShareError, 'Anmeldung abgelehnt'):netshares.shares('nas', 'b', runner=bad)

    def test_mount_is_unc_without_password(self):
        def use(args):
            self.up.add(args[2]);return (0, 'Der Befehl wurde erfolgreich ausgeführt.', '')
        run = Runner({'net use': use})
        entry = netshares.mount(self.root, 'nas', 'Movie', 'björn', runner=run)
        self.assertEqual(entry['mountpoint'], self.UNC)
        self.assertEqual(run.calls[0][0], ['net', 'use', self.UNC, '/persistent:no'])
        self.assertIsNone(run.calls[0][1])
        self.assertNotIn('password', (self.root / 'netshares.json').read_text())
        self.assertTrue(netshares.state(self.root)['shares'][0]['mounted'])
        # Ruhezustand: wieder verbinden
        self.up.clear()
        self.assertEqual(netshares.ensure(self.root, runner=run), {'nas/Movie': 'wieder eingebunden'})
        # trennen löscht nichts auf der Freigabe
        with mock.patch.object(Path, 'rmdir') as rmdir:
            self.assertEqual(netshares.remove(self.root, 'nas/Movie', runner=run), self.UNC)
        rmdir.assert_not_called()
        self.assertEqual(run.calls[-1][0], ['net', 'use', self.UNC, '/delete', '/y'])

    def test_guest_and_errors(self):
        run = Runner({'net use': lambda a: (self.up.add(a[2]) or (0, '', ''))})
        netshares.mount(self.root, 'nas', 'Movie', guest=True, runner=run)
        self.assertEqual(run.calls[0][0], ['net', 'use', self.UNC, '', '/user:guest', '/persistent:no'])
        busy = Runner({'net use': (2, '', 'Systemfehler 1219 aufgetreten.')})
        with self.assertRaisesRegex(netshares.ShareError, 'anderen Zugangsdaten'):
            netshares.mount(self.root, 'nas2', 'Movie', 'b', runner=busy)
        gone = Runner({'net use': (2, '', 'Systemfehler 53 aufgetreten. Der Netzwerkpfad wurde nicht gefunden.')})
        with self.assertRaisesRegex(netshares.ShareError, 'nicht erreichbar'):
            netshares.mount(self.root, 'nas3', 'Movie', 'b', runner=gone)

    def test_unc_share_is_a_folder(self):
        self.assertTrue(lokal._unc_share(PureWindowsPath(self.UNC)))
        self.assertTrue(lokal._unc_share(PureWindowsPath('//nas/Serien und Dokus')))
        self.assertFalse(lokal._unc_share(PureWindowsPath('C:/')))
        self.assertFalse(lokal._unc_share(Path('/')))


class Linux(Base):
    OS = 'linux'
    POINT = '/run/user/1000/gvfs/smb-share:server=nas,share=movie'

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(netshares, '_session_bus', return_value=True),
                  mock.patch.object(netshares, 'available', return_value=(True, ''))):
            p.start();self.addCleanup(p.stop)

    def run_gio(self, secret='geheim'):
        def gio(args):
            if args[1] == 'mount' and '-u' not in args:
                self.up.add(self.POINT);return (0, '', '')
            if args[1] == 'info':
                return (0, 'display name: Movie auf nas\nlocal path: %s\nuri: smb://nas/movie/\n' % self.POINT, '')
            if args[1] == 'list':
                return (0, 'Movie\nSerien und Dokus\nhome$\n', '')
            return (0, '', '')
        return Runner({'gio': gio, 'secret-tool lookup': (0, secret + '\n', '') if secret else (1, '', ''),
                       'secret-tool store': (0, '', '')})

    def test_login_into_secret_service_via_stdin(self):
        run = self.run_gio()
        netshares.save_login('nas', 'björn', 'ge heim', runner=run)
        args, stdin, _ = run.calls[0]
        self.assertEqual(args[:2], ['secret-tool', 'store'])
        self.assertEqual(stdin, 'ge heim');self.assertNotIn('heim', ' '.join(args))
        self.assertEqual(args[-6:], ['protocol', 'smb', 'server', 'nas', 'user', 'björn'])

    def test_mount_with_gio(self):
        run = self.run_gio()
        entry = netshares.mount(self.root, 'nas', 'Movie', 'björn', runner=run)
        self.assertEqual(entry['mountpoint'], self.POINT)
        mount = [c for c in run.calls if c[0][:2] == ['gio', 'mount']][0]
        self.assertEqual(mount[0], ['gio', 'mount', 'smb://nas/Movie'])
        self.assertEqual(mount[1], 'björn\n\ngeheim\n')
        for args, _, env in run.calls:
            self.assertNotIn('geheim', ' '.join(args))
        self.assertNotIn('geheim', (self.root / 'netshares.json').read_text())
        self.assertEqual(netshares.load(self.root)[0]['mountpoint'], self.POINT)
        netshares.remove(self.root, 'nas/Movie', runner=run)
        self.assertEqual(run.calls[-1][0], ['gio', 'mount', '-u', 'smb://nas/Movie'])

    def test_guest_and_missing_password(self):
        run = self.run_gio(secret='')
        netshares.mount(self.root, 'nas', 'Movie', guest=True, runner=run)
        self.assertEqual(run.calls[0][0], ['gio', 'mount', '-a', 'smb://nas/Movie'])
        self.up.clear()
        with self.assertRaisesRegex(netshares.ShareError, 'Kein gespeichertes Passwort'):
            netshares.mount(self.root, 'nas2', 'Movie', 'björn', runner=run)

    def test_share_list_smbclient_password_in_env(self):
        run = self.run_gio()
        run.results['smbclient'] = (0, 'Disk|Movie|Filme\nIPC|IPC$|IPC\nDisk|Serien|\n', '')
        run.has_smbclient = True
        with mock.patch('shutil.which', return_value=None):
            self.assertEqual(netshares.shares('nas', 'björn', runner=run), ['Movie', 'Serien'])
        args, _, env = run.calls[-1]
        self.assertEqual(args, ['smbclient', '-g', '-L', '//nas', '-U', 'björn'])
        self.assertEqual(env['PASSWD'], 'geheim')

    def test_share_list_gio_fallback(self):
        run = self.run_gio()
        with mock.patch('shutil.which', return_value=None):
            self.assertEqual(netshares.shares('nas', 'björn', runner=run), ['Movie', 'Serien und Dokus'])
        self.assertEqual(run.calls[-1][0], ['gio', 'list', 'smb://nas/'])



class Available(unittest.TestCase):
    def test_available_needs_gvfs_session(self):
        with mock.patch('shutil.which', return_value='/usr/bin/gio'), mock.patch.object(netshares, '_session_bus', return_value=True):
            self.assertEqual(netshares.available('linux'), (True, ''))
        with mock.patch('shutil.which', return_value='/usr/bin/gio'), mock.patch.object(netshares, '_session_bus', return_value=False):
            self.assertFalse(netshares.available('linux')[0])


if __name__ == '__main__':
    unittest.main()
