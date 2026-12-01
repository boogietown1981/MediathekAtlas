"""0.6.181 – nach einer Freigabe (Heidi) kein Zwischenstand mit 14 Serien (Mac-Prüfung 0.6.180, ca. 70 s)."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kids_catalog as kc  # noqa: E402

FULL = {'movies': [{'id': 'm1'}], 'series': [{'id': 's%d' % i} for i in range(555)], 'pending': False, 'stamp': 'a'}
PENDING = {'movies': [], 'series': [{'id': 's%d' % i} for i in range(14)], 'pending': True, 'stamp': 'p'}
NEW = {'movies': [{'id': 'm1'}], 'series': [{'id': 's%d' % i} for i in range(556)], 'pending': False, 'stamp': 'b'}


class WidenTests(unittest.TestCase):
    def setUp(self):
        kc.invalidate(); kc._LAST.clear()
        self.addCleanup(kc.invalidate); self.addCleanup(kc._LAST.clear); self.addCleanup(kc._BUILDING.clear)

    def shelf(self, value):
        with mock.patch.object(kc, 'build', return_value=value), mock.patch.object(kc, '_follow_up') as follow, \
                mock.patch('diagnostics.event'):
            out = kc.shelf('/r', None, page=lambda *a, **k: {})
        return out, follow.call_count

    def test_release_keeps_the_finished_list_until_the_new_one(self):
        self.assertEqual(len(self.shelf(FULL)[0]['series']), 555)
        kc.invalidate(widen=True)
        with mock.patch.object(kc, '_refresh') as refresh:   # 0.6.188: bisherige Liste sofort, Aufbau im Hintergrund
            out, _ = self.shelf(PENDING)
        self.assertEqual(len(out['series']), 555)
        self.assertEqual(refresh.call_count, 1)
        with mock.patch.object(kc, 'build', return_value=PENDING), mock.patch.object(kc, '_follow_up') as follow, \
                mock.patch('diagnostics.event'):
            kc._build_store('/r', None, None, True, None)
        out = kc._CACHE['/r'][1]
        self.assertEqual(len(out['series']), 555)            # bisherige fertige Liste statt 14 Serien
        self.assertFalse(out['pending']); self.assertEqual(follow.call_count, 1)    # Nachläufe bauen weiter
        kc._CACHE.clear()
        self.assertEqual(len(self.shelf(NEW)[0]['series']), 556)
        kc._CACHE.clear()
        self.assertTrue(self.shelf(PENDING)[0]['pending'])   # nach der fertigen Liste gilt die Ausnahme nicht mehr

    def test_restriction_never_shows_the_old_list(self):
        self.shelf(FULL)
        kc.invalidate()
        out, _ = self.shelf(PENDING)
        self.assertTrue(out['pending']); self.assertEqual(len(out['series']), 14)

    def test_server_widens_only_for_release(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn("result.get('choice')=='allow' or (not result.get('choice') and before=='block')", src)
        self.assertIn('kids_catalog.invalidate(widen=widen', src)          # 0.6.183: dazu narrow



class RecountAfterImportTests(unittest.TestCase):
    def test_import_hook_recounts_in_background(self):
        import catalog_service
        import server
        self.assertTrue(any(getattr(h, '__name__', '') == '<lambda>' for h in catalog_service.AFTER_IMPORT))
        calls = []
        with mock.patch.object(server, 'refresh_recognition', side_effect=lambda: (calls.append(1), server._RECOGNITION.update(busy=False))):
            server._RECOGNITION['busy'] = False
            for hook in catalog_service.AFTER_IMPORT:
                hook()
            for _ in range(50):
                if calls:
                    break
                import time; time.sleep(.02)
        self.assertEqual(calls, [1])
        server._RECOGNITION['busy'] = True
        self.assertFalse(server.recount_recognition())       # läuft schon: kein zweiter Zähllauf
        server._RECOGNITION['busy'] = False

    def test_hook_called_after_snapshot(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('for hook in list(AFTER_IMPORT):', src)


if __name__ == '__main__':
    unittest.main()
