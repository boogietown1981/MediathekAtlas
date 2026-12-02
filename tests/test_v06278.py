"""0.6.278 – Code-Review 0.6.252 D9: Fremdcode nur einmal (catalog_identity/media_probe lagen inhaltsgleich in
vendor/archivemedia und vendor/archive_portals und wurden unter zwei Modulnamen geladen)."""
import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class VendorOnce(unittest.TestCase):
    def test_no_identical_vendor_files(self):
        seen = {}
        for path in sorted((ROOT / 'vendor').rglob('*.py')):
            if '__pycache__' in path.parts or path.name == '__init__.py':
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertNotIn(digest, seen, '%s ist inhaltsgleich mit %s' % (path, seen.get(digest)))
            seen[digest] = path

    def test_users_load_archivemedia(self):
        import archive_recognition
        import portal_sources
        self.assertEqual(portal_sources.archive_identity.__name__, 'vendor.archivemedia.catalog_identity')
        self.assertEqual(portal_sources.archive_probe.__name__, 'vendor.archivemedia.media_probe')
        self.assertIs(archive_recognition.identity_rules, portal_sources.archive_identity)


class ForeignXmlGuard(unittest.TestCase):
    """Code-Review S4: MPD/TTML aus dem Netz ohne DOCTYPE/ENTITY."""
    def test_entity_rejected(self):
        import tracks
        bomb = b'<?xml version="1.0"?><!DOCTYPE tt [<!ENTITY a "x">]><tt><body><p begin="00:00:01.000" end="00:00:02.000">&a;</p></body></tt>'
        self.assertEqual(tracks.cues_from_ttml(bomb), [])
        self.assertEqual(tracks.dash_tracks(bomb.decode(), 'https://example.org/'), ([], []))

    def test_plain_ttml_still_read(self):
        import tracks
        ok = b'<tt xmlns="http://www.w3.org/ns/ttml"><body><div><p begin="00:00:01.000" end="00:00:02.000">Hallo</p></div></body></tt>'
        self.assertEqual(len(tracks.cues_from_ttml(ok)), 1)


class ProviderFrameOnce(unittest.TestCase):
    """Code-Review D1: das Anbieter-Gerüst liegt einmal in provider_base."""
    MODS = ('toggo', 'rakuten', 'dmax', 'joyn', 'filmfriend', 'dailyme', 'pluto', 'crunchyroll', 'plex', 'justwatch', 'rtlplus')

    def test_shared_helpers(self):
        import importlib
        import provider_base
        for name in self.MODS + ('servustv', 'samsung_tvplus', 'netzkino'):
            self.assertIs(importlib.import_module(name)._notify, provider_base.notify, name)
        self.assertIsNone(provider_base.int_range('3.5'))
        self.assertEqual(provider_base.number_range('3.5'), 3)
        self.assertIsNone(provider_base.float_range('nan', 0, 10))
        self.assertIsNone(provider_base.int_range(11, 0, 10))

    def test_set_auto_and_run_per_provider(self):
        import importlib
        import tempfile
        import threading
        from unittest import mock
        for name in self.MODS:
            mod = importlib.import_module(name)
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(ValueError):
                    mod.set_auto(tmp, 1)
                self.assertTrue(mod.set_auto(tmp, True)['auto'], name)
                self.assertFalse(mod.set_auto(tmp, False)['auto'], name)
                mod._ACTIVE = True
                with mock.patch.object(mod, 'sync', side_effect=RuntimeError('x')):
                    with self.assertRaises(RuntimeError):
                        mod._run(tmp)
                self.assertFalse(mod._ACTIVE, name)
                self.assertIsInstance(mod._SYNC_LOCK, type(threading.Lock()))


if __name__ == '__main__':
    unittest.main()
