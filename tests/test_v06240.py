"""0.6.240 – Netzfreigaben Schritt 3: NFS (macOS mount_nfs, Rückfall Finder-Weg; Linux gio mount nfs://; Windows Hinweis)."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import netshares  # noqa: E402

SHOWMOUNT = 'Exports list on nas:\n/volume1/Movie                     192.168.1.0/24\n/volume1/Serien und Dokus          *\n'


class Runner:
    def __init__(self, results=None):
        self.calls = [];self.results = results or {}

    def __call__(self, args, input=None, capture_output=True, text=True, timeout=None, env=None):
        self.calls.append(list(args))
        r = self.results.get(' '.join(args[:2]), self.results.get(args[0], (0, '', '')))
        if callable(r):
            r = r(args)
        return SimpleNamespace(returncode=r[0], stdout=r[1], stderr=r[2])


class Names(unittest.TestCase):
    def test_export_and_parsing(self):
        self.assertEqual(netshares.clean_export('volume1//Movie/'), '/volume1/Movie')
        for bad in ('/a/../b', '/a\nb', '/x"y'):
            with self.assertRaises(netshares.ShareError):netshares.clean_export(bad)
        self.assertEqual(netshares.parse_showmount(SHOWMOUNT), ['/volume1/Movie', '/volume1/Serien und Dokus'])
        self.assertEqual(netshares.nfs_uri('nas', '/volume1/Mein Film'), 'nfs://nas/volume1/Mein%20Film')
        table = '/dev/disk3s1 on / (apfs, local)\nnas:/volume1/Movie on /Volumes/Movie (nfs, nodev, nosuid, mounted by b)\n'
        self.assertEqual(netshares.parse_mount_table(table, 'NAS', '/volume1/Movie'), '/Volumes/Movie')
        self.assertIsNone(netshares.parse_mount_table(table, 'nas', '/volume1/Serien'))

    def test_availability(self):
        self.assertTrue(netshares.available_nfs('darwin')[0])
        ok, why = netshares.available_nfs('win32')
        self.assertFalse(ok);self.assertIn('Client für NFS', why)


class Base(unittest.TestCase):
    OS = 'darwin'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.up = set()
        self.ports = []
        for p in (mock.patch.object(netshares, 'PLATFORM', self.OS),
                  mock.patch.object(netshares, 'reachable', side_effect=lambda h, port=445, timeout=None: self.ports.append(port) or True),
                  mock.patch.object(netshares, 'mounted', side_effect=lambda p, timeout=None: str(p) in self.up),
                  mock.patch.object(netshares, '_accessible', side_effect=lambda p, timeout=None: str(p) in self.up),
                  mock.patch.object(netshares, '_session_bus', return_value=True), mock.patch('shutil.which', return_value='/usr/bin/gio')):
            p.start();self.addCleanup(p.stop)


class Mac(Base):
    def test_exports_on_nfs_port(self):
        run = Runner({'showmount': (0, SHOWMOUNT, '')})
        self.assertEqual(netshares.exports('nas', runner=run), ['/volume1/Movie', '/volume1/Serien und Dokus'])
        self.assertEqual(run.calls[0], ['showmount', '-e', 'nas']);self.assertEqual(self.ports, [2049])
        quiet = Runner({'showmount': (1, '', 'showmount: Cannot retrieve info from host: nas: RPC failed:: RPC: Program not registered')})
        self.assertEqual(netshares.exports('nas', runner=quiet), [])     # dann Pfad eintippen

    def test_mount_nobrowse_in_own_folder(self):
        run = Runner({'mount_nfs': lambda a: (self.up.add(a[-1]) or (0, '', ''))})
        entry = netshares.mount(self.root, 'nas', '/volume1/Movie', protocol='nfs', runner=run)
        point = str(self.root / 'mounts' / 'nas-volume1_Movie')
        self.assertEqual(entry['mountpoint'], point);self.assertEqual(entry['id'], 'nas:/volume1/Movie')
        self.assertEqual(run.calls[0], ['mount_nfs', '-o', 'nobrowse,soft,intr,rdonly', 'nas:/volume1/Movie', point])
        saved = json.loads((self.root / 'netshares.json').read_text())[0]
        self.assertEqual(saved['protocol'], 'nfs');self.assertTrue(saved['guest'])
        self.assertTrue(netshares.state(self.root)['shares'][0]['mounted'])
        # gleichnamige SMB-Freigabe ist ein eigener Eintrag
        self.up.clear()
        self.assertEqual(netshares.ensure(self.root, runner=run), {'nas:/volume1/Movie': 'wieder eingebunden'})
        run2 = Runner({'mount_nfs': lambda a: (self.up.add(a[-1]) or (0, '', '')), 'umount': lambda a: (self.up.discard(a[-1]) or (0, '', ''))})
        self.assertEqual(netshares.remove(self.root, 'nas:/volume1/Movie', runner=run2), point)
        self.assertIn(['umount', point], run2.calls)
        self.assertFalse(Path(point).exists())

    def test_finder_fallback_under_volumes(self):
        table = 'nas:/volume1/Movie on /Volumes/Movie (nfs, nodev, nosuid, mounted by b)\n'

        def osa(args):
            self.up.add('/Volumes/Movie');return (0, '', '')
        run = Runner({'mount_nfs': (1, '', 'mount_nfs: can\'t mount /volume1/Movie from nas onto x: Operation not permitted'),
                      'osascript': osa, 'mount': (0, table, '')})
        entry = netshares.mount(self.root, 'nas', '/volume1/Movie', protocol='nfs', runner=run)
        self.assertEqual(entry['mountpoint'], '/Volumes/Movie')
        self.assertEqual(run.calls[1], ['osascript', '-e', 'mount volume "nfs://nas/volume1/Movie"'])
        self.assertFalse((self.root / 'mounts' / 'nas-volume1_Movie').exists())     # leerer eigener Ordner weg
        # Trennen löscht nie /Volumes/Movie
        with mock.patch.object(Path, 'rmdir') as rmdir:
            netshares.remove(self.root, entry['id'], runner=Runner())
        rmdir.assert_not_called()

    def test_refused_explained(self):
        run = Runner({'mount_nfs': (1, '', 'mount_nfs: Permission denied'), 'osascript': (1, '', 'Zugriff verweigert'), 'mount': (0, '', '')})
        with self.assertRaisesRegex(netshares.ShareError, 'nicht privilegierten Ports'):
            netshares.mount(self.root, 'nas', '/volume1/Movie', protocol='nfs', runner=run)
        self.assertEqual(netshares.load(self.root), [])


class Linux(Base):
    OS = 'linux'
    POINT = '/run/user/1000/gvfs/nfs:host=nas,prefix=%2Fvolume1%2FMovie'

    def test_gio_nfs(self):
        def gio(args):
            if args[1] == 'mount' and '-u' not in args:
                self.up.add(self.POINT);return (0, '', '')
            if args[1] == 'info':
                return (0, 'local path: %s\n' % self.POINT, '')
            return (0, '', '')
        run = Runner({'gio': gio})
        entry = netshares.mount(self.root, 'nas', '/volume1/Movie', protocol='nfs', runner=run)
        self.assertEqual(entry['mountpoint'], self.POINT)
        self.assertEqual(run.calls[0], ['gio', 'mount', 'nfs://nas/volume1/Movie'])
        netshares.remove(self.root, entry['id'], runner=run)
        self.assertEqual(run.calls[-1], ['gio', 'mount', '-u', 'nfs://nas/volume1/Movie'])


class Windows(Base):
    OS = 'win32'

    def test_hint(self):
        with self.assertRaisesRegex(netshares.ShareError, 'Client für NFS'):
            netshares.mount(self.root, 'nas', '/volume1/Movie', protocol='nfs', runner=Runner())
        self.assertFalse(netshares.state(self.root)['nfs'])


class Route(unittest.TestCase):
    def test_server_passes_protocol(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn("netshares.exports(d.get('host'))", src)
        self.assertIn("protocol='nfs' if d.get('protocol')=='nfs' else 'smb'", src)


if __name__ == '__main__':
    unittest.main()
