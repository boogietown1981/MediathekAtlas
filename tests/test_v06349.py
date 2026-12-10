"""0.6.349 (Air-Diagnose 0.6.337). Y3: wiederholte „HTTP Error 403“ beim YouTube-Download pausieren alle YouTube-Downloads
wie eine Bot-Prüfung (eigene Zählung, eigener Text). D2: das Ereignis identity_suspect nennt den Sendungsnamen."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import inspect
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import download_retry  # noqa: E402
import youtube_downloads as yd  # noqa: E402
import test_v06321  # noqa: E402


class ForbiddenPause(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        download_retry.clear();self.addCleanup(download_retry.clear)
        self.refreshed = []

    def refresh(self, root, tool):
        self.refreshed.append(root);return ''

    def hit(self, now, kind='forbidden'):
        return yd.bot_failure(self.root, now=now, refresh=self.refresh, kind=kind)

    def test_four_403_within_six_hours_pause(self):
        now = 2_000_000.0
        for i in range(3):
            self.assertEqual(self.hit(now + 900 * i), (0.0, ''))
        self.assertEqual(download_retry.blocked_until('youtube', now + 2700)[0], 0.0)
        until, text = self.hit(now + 2700)
        self.assertEqual(until, now + 2700 + 6 * 3600)
        self.assertIn('HTTP 403', text);self.assertIn('pausieren bis', text);self.assertNotIn('Anmeldung', text)
        self.assertEqual(download_retry.blocked_until('youtube', now + 2800)[0], until)
        self.assertEqual(len(self.refreshed), 1)                       # yt-dlp wird erneuert
        self.assertEqual(yd.bot_state(self.root)['kind'], 'forbidden')

    def test_spread_out_403_do_not_pause(self):
        now = 2_000_000.0
        for i in range(8):                                             # alle 3 h eine: nie vier in sechs Stunden
            self.assertEqual(self.hit(now + 3 * 3600 * i)[0], 0.0)

    def test_counts_apart_from_bot_checks(self):
        now = 2_000_000.0
        self.hit(now);self.hit(now + 1);self.hit(now + 2)              # drei 403
        self.assertEqual(self.hit(now + 3, kind='bot'), (0.0, ''))     # eine Bot-Prüfung löst nichts aus
        self.assertEqual(self.hit(now + 4, kind='bot')[0], 0.0)
        until, text = self.hit(now + 5, kind='bot')                    # die dritte Bot-Prüfung schon
        self.assertTrue(until);self.assertIn('Anmeldung', text)

    def test_restart_restores_with_its_own_text_and_success_resets(self):
        import time
        now = time.time()
        for i in range(4):
            until, _ = self.hit(now + i)
        download_retry.clear()
        self.assertEqual(yd.bot_restore(self.root, now + 10), until)
        self.assertIn('HTTP 403', download_retry.blocked_until('youtube', now + 10)[1])
        yd.bot_ok(self.root)
        self.assertEqual(yd.bot_state(self.root), {})

    def test_fetch_wires_403(self):
        src = inspect.getsource(yd.fetch)
        self.assertIn("bot_failure(root, tool, kind='forbidden')", src)
        self.assertLess(src.index("if 'not a bot' in errors.lower():"), src.index("kind='forbidden'"))


class SuspectTitle(test_v06321.__dict__[[k for k, v in vars(test_v06321).items() if isinstance(v, type) and hasattr(v, 'EPISODES')][0]]):
    def test_event_names_the_show(self):
        self.fill(60)
        with mock.patch('diagnostics.event') as event:
            self.apply(self.EPISODES)
        calls = [c for c in event.call_args_list if c.args and c.args[0] == 'identity_suspect']
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].kwargs['title'], 'nano')


if __name__ == '__main__':
    unittest.main()
