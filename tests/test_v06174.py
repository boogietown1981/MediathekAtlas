"""0.6.174 – Ordner/Dateien per Auswahlfenster (fs_browse.py, web/folder_picker.js), „Lokale Medien“ unter Plattformen.
Browser-Ablauf: tests/browser/lokal_archive.cjs (Auswahlfenster, Plattform-Reiter) und kids_corner.cjs („Mehr davon“)."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import fs_browse  # noqa: E402
import kids_lock  # noqa: E402
from _wiring import routed  # noqa: E402

WEB = ROOT / 'web'


class ListingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        for d in ('Staffel 10', 'Staffel 2', 'alpha', '.versteckt', '@eaDir', '$RECYCLE.BIN'):
            (self.base / d).mkdir()
        for f in ('film.mkv', 'Film.NFO', 'notiz.txt', '._film.mkv', '.DS_Store'):
            (self.base / f).write_bytes(b'x')

    def test_dirs_sorted_naturally_without_hidden(self):
        d = fs_browse.listing(str(self.base))
        self.assertEqual([x['name'] for x in d['dirs']], ['alpha', 'Staffel 2', 'Staffel 10'])
        self.assertEqual(d['files'], [])                   # Ordnermodus: keine Dateien
        self.assertEqual(d['path'], str(self.base))
        self.assertEqual(d['parent'], str(self.base.parent))
        self.assertFalse(d['truncated'])
        self.assertTrue(d['writable'])

    def test_file_mode_with_extensions(self):
        d = fs_browse.listing(str(self.base), 'file', ['mkv', '.nfo', 'x y'])
        self.assertEqual([x['name'] for x in d['files']], ['film.mkv', 'Film.NFO'])
        self.assertEqual(d['files'][0]['size'], 1)
        everything = fs_browse.listing(str(self.base), 'file')
        self.assertEqual(len(everything['files']), 3)      # ohne ._ und .DS_Store

    def test_rejects_relative_missing_and_files(self):
        with self.assertRaisesRegex(ValueError, 'vollständigen Pfad'):
            fs_browse.listing('Filme')
        with self.assertRaisesRegex(ValueError, 'Kein Ordner'):
            fs_browse.listing('  ')
        with self.assertRaisesRegex(ValueError, 'gibt es nicht'):
            fs_browse.listing(str(self.base / 'fehlt'))
        with self.assertRaisesRegex(ValueError, 'kein Ordner'):
            fs_browse.listing(str(self.base / 'film.mkv'))
        with self.assertRaises(ValueError):
            fs_browse.listing('/tmp/\x00x')

    def test_normalises_and_truncates(self):
        d = fs_browse.listing(str(self.base) + '/alpha/..')
        self.assertEqual(d['path'], str(self.base))
        for i in range(30):
            (self.base / 'alpha' / ('d%02d' % i)).mkdir()
        cut = fs_browse.listing(str(self.base / 'alpha'), limit=10)
        self.assertTrue(cut['truncated'])
        self.assertEqual(len(cut['dirs']), 10)

    def test_root_has_no_parent(self):
        self.assertEqual(fs_browse.listing('/')['parent'], '')

    @unittest.skipIf(os.name == 'nt' or os.geteuid() == 0, 'root darf jeden Ordner lesen')
    def test_permission_error_is_explained(self):
        locked = self.base / 'zu'
        locked.mkdir()
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o755)
        with self.assertRaisesRegex(ValueError, 'Berechtigung'):
            fs_browse.listing(str(locked))


class RootsTests(unittest.TestCase):
    def test_home_first_and_platform_entries(self):
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / 'Movies').mkdir()
            mac = fs_browse.roots('darwin', home)
            self.assertEqual(mac[0], {'path': home, 'name': 'Benutzerordner', 'kind': 'home'})
            self.assertIn({'path': str(Path(home) / 'Movies'), 'name': 'Filme', 'kind': 'home'}, mac)
            self.assertNotIn(str(Path(home) / 'Desktop'), [r['path'] for r in mac])    # fehlt → nicht gezeigt
            self.assertEqual(len({r['path'] for r in mac}), len(mac))                  # keine Doppel
            linux = fs_browse.roots('linux', home)
            self.assertIn('/', [r['path'] for r in linux])


class NativeTests(unittest.TestCase):
    def run_with(self, code, out='', err=''):
        calls = []

        def runner(args, **kw):
            calls.append((args, kw))
            return SimpleNamespace(returncode=code, stdout=out, stderr=err)
        return calls, runner

    def test_only_on_local_mac(self):
        self.assertFalse(fs_browse.native_available(True, 'darwin'))
        self.assertFalse(fs_browse.native_available(False, 'linux'))

    def test_choose_folder_and_cancel(self):
        calls, runner = self.run_with(0, '/Volumes/Filme/\n')
        self.assertEqual(fs_browse.native_choose('dir', '', 'Ordner "x"', runner=runner), '/Volumes/Filme')
        args = calls[0][0]
        self.assertEqual(args[:3], ['/usr/bin/osascript', '-e', 'activate'])
        self.assertIn('choose folder with prompt "Ordner \\"x\\""', args[4])
        self.assertNotIn('System Events', ' '.join(args))   # keine Rückfrage „… möchte System Events steuern“
        calls, runner = self.run_with(1, '', 'execution error: User canceled. (-128)')
        self.assertEqual(fs_browse.native_choose('file', runner=runner), '')
        self.assertIn('choose file', calls[0][0][4])
        _, runner = self.run_with(1, '', 'kaputt')
        with self.assertRaisesRegex(ValueError, 'kaputt'):
            fs_browse.native_choose(runner=runner)

    def test_timeout_is_cancel(self):
        def runner(args, **kw):
            raise subprocess.TimeoutExpired(args, 1)
        self.assertEqual(fs_browse.native_choose(runner=runner), '')

    def test_start_folder_used(self):
        with tempfile.TemporaryDirectory() as d:
            calls, runner = self.run_with(0, d + '/')
            fs_browse.native_choose('dir', d, runner=runner)
            self.assertIn('default location (POSIX file "%s")' % d, calls[0][0][4])


class WiringTests(unittest.TestCase):
    def test_routes_and_kids_lock(self):
        self.assertTrue(routed('/api/fs-roots', 'GET', 'api'))
        self.assertTrue(routed('/api/fs-list', 'GET', 'api'))
        self.assertTrue(routed('/api/fs-native', 'POST', 'api'))
        for path in ('/api/fs-roots', '/api/fs-list'):
            self.assertFalse(kids_lock.allowed('GET', path))      # gesperrter Kinder-Browser sieht keine Ordner
        self.assertFalse(kids_lock.allowed('POST', '/api/fs-native'))

    def test_page_wiring(self):
        page = (WEB / 'index.html').read_text(encoding='utf-8')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'/folder_picker.js'", server)
        self.assertLess(page.index('/app.js'), page.index('/folder_picker.js'))
        self.assertLess(page.index('/folder_picker.js'), page.index('/lokal_archive.js'))
        self.assertIn('data-platform="lokal"', page)
        portals = page[page.index('<section id="portals"'):page.index('<section id="dailyme"')]
        self.assertIn('id="lokal-archive-panel"', portals)          # Lokale Medien liegt unter Plattformen
        settings = page[page.index('<section id="settings"'):]
        self.assertIn('id="lokal-archive-goto"', settings)          # Einstellungen verweisen dorthin
        self.assertNotIn('id="lokal-archive-dirs"', settings)
        self.assertIn('id="library_dirs" data-picker="dir"', page)
        self.assertIn('id="mesh_dir" data-picker="dir"', page)
        self.assertIn('fs_browse.py', (ROOT / 'build_macos.py').read_text(encoding='utf-8'))

    def test_scripts_use_picker(self):
        self.assertIn('AtlasFolderPicker.open', (WEB / 'lokal_archive.js').read_text(encoding='utf-8'))
        self.assertIn('AtlasFolderPicker?.attach', (WEB / 'storage_locations.js').read_text(encoding='utf-8'))
        self.assertIn("AtlasFolderPicker?.attach(input,{mode:'file'", (WEB / 'app.js').read_text(encoding='utf-8'))
        self.assertIn("if(name==='lokal')window.AtlasLokal", (WEB / 'app.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
