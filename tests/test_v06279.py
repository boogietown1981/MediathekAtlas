"""0.6.279 (gesammelt) – Code-Review 0.6.252 D2: die Weiterleitungen der Anbieter-Abgleichmodule einmal in
portal_enrichment.bind statt 14 wortgleicher Kopien."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import importlib
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import portal_enrichment  # noqa: E402

MODS = ('crunchyroll', 'dailyme', 'dmax', 'filmfriend', 'joyn', 'justwatch', 'plex', 'pluto', 'rakuten', 'redbulltv',
        'rtlplus', 'servustv', 'toggo', 'youtube')


class EnrichmentBind(unittest.TestCase):
    def test_every_module_has_the_interface(self):
        for name in MODS:
            mod = importlib.import_module(name + '_enrichment')
            self.assertIs(mod.UNCHECKED, portal_enrichment.UNCHECKED)
            for fn in ('cached', 'all_cached', 'enrich', 'pending', 'metrics', 'loop'):
                self.assertEqual(getattr(mod, fn).__module__, mod.__name__, (name, fn))
            self.assertEqual(str(inspect.signature(mod.enrich)), '(root, item_id, settings, *, lookup=None, now=None, force=False)')
            self.assertEqual(str(inspect.signature(mod.loop)), '(root, settings, slots, stop, *, gap=6.0, idle=1800.0)')

    def test_calls_reach_engine_with_own_spec(self):
        for name in MODS:
            mod = importlib.import_module(name + '_enrichment')
            with mock.patch.object(portal_enrichment, 'enrich', return_value='x') as enrich, \
                    mock.patch.object(portal_enrichment, 'pending', return_value=[]) as pending, \
                    mock.patch.object(portal_enrichment, 'loop', return_value=None) as loop:
                self.assertEqual(mod.enrich('/r', 'i', {}, force=True), 'x')
                enrich.assert_called_once_with(mod.SPEC, '/r', 'i', {}, lookup=None, now=None, force=True)
                mod.pending('/r', 5)
                pending.assert_called_once_with(mod.SPEC, '/r', 5, None)
                mod.loop('/r', {}, 1, None, gap=1.0)
                loop.assert_called_once_with(mod.SPEC, '/r', {}, 1, None, gap=1.0, idle=1800.0)

    def test_pluto_keeps_extra_helpers(self):
        import pluto_enrichment
        self.assertTrue(callable(pluto_enrichment._conn) and callable(pluto_enrichment.subject))


class TokenCompare(unittest.TestCase):
    """Code-Review S3: Seitenschlüssel überall zeitkonstant (secrets.compare_digest), kein ==/!= mehr."""
    def test_no_plain_token_compare(self):
        import re
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertFalse(re.search(r"[!=]=\s*TOKEN\b|TOKEN\s*[!=]=", src))
        self.assertIn('def token_ok(value):', src)


if __name__ == '__main__':
    unittest.main()
