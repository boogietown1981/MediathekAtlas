"""0.6.280 (gesammelt) – Air-Langzeitdiagnose 0.6.278: Y2 Bot-Prüfung pausiert YouTube-Downloads stufenweise, über einen
Neustart hinweg, mit yt-dlp-Erneuerung und sichtbarem Seit/Bis; P1 gleiche Protokollzeilen zusammengefasst."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog_service  # noqa: E402
import download_retry  # noqa: E402
import youtube_downloads as yd  # noqa: E402


class BotPause(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        download_retry.clear();self.addCleanup(download_retry.clear)
        self.refreshed = []

    def refresh(self, root, tool):
        self.refreshed.append(root);return '2026.12.06'

    def test_three_hits_pause_and_escalate(self):
        now = 1_000_000.0
        self.assertEqual(yd.bot_failure(self.root, now=now, refresh=self.refresh), (0.0, ''))
        self.assertEqual(yd.bot_failure(self.root, now=now + 60, refresh=self.refresh)[0], 0.0)
        until, text = yd.bot_failure(self.root, now=now + 120, refresh=self.refresh)
        self.assertEqual(until, now + 120 + 6 * 3600)
        self.assertIn('Anmeldung', text);self.assertIn('pausieren bis', text)
        self.assertEqual(download_retry.blocked_until('youtube', now + 200)[0], until)
        self.assertEqual(len(self.refreshed), 1)
        # nächste Runde nach Ablauf: 12 h
        later = until + 10
        for i in range(3):
            u2, _ = yd.bot_failure(self.root, now=later + i, refresh=self.refresh)
        self.assertEqual(u2, later + 2 + 12 * 3600)

    def test_old_hits_expire(self):
        now = 1_000_000.0
        yd.bot_failure(self.root, now=now, refresh=self.refresh)
        yd.bot_failure(self.root, now=now + 1, refresh=self.refresh)
        self.assertEqual(yd.bot_failure(self.root, now=now + 25 * 3600, refresh=self.refresh)[0], 0.0)

    def test_survives_restart_and_success_resets(self):
        now = time.time()
        for i in range(3):
            until, _ = yd.bot_failure(self.root, now=now + i, refresh=self.refresh)
        download_retry.clear()                                  # Neustart: Sperre im Speicher weg
        self.assertEqual(yd.bot_restore(self.root, now + 10), until)
        self.assertEqual(download_retry.blocked_until('youtube', now + 10)[0], until)
        yd.bot_ok(self.root)
        self.assertEqual(yd.bot_state(self.root), {})

    def test_fetch_wires_bot_failure(self):
        import inspect
        src = inspect.getsource(yd.fetch)
        self.assertIn("if 'not a bot' in errors.lower():", src)
        self.assertIn('bot_restore(root)', src);self.assertIn('bot_ok(root)', src)


class QuietEvent(unittest.TestCase):
    def test_once_per_window_with_repeats(self):
        svc = catalog_service.Service.__new__(catalog_service.Service)
        calls = []
        with mock.patch.object(catalog_service.diagnostics, 'event', lambda n, **f: calls.append((n, f))):
            for _ in range(5):
                svc.quiet_event('catalog_topic_majority_kept', ('Terra X', 'tt1'), title='Terra X')
            svc.quiet_event('catalog_topic_majority_kept', ('Rockpalast', 'tt2'), title='Rockpalast')
            self.assertEqual(len(calls), 2)
            with mock.patch.object(catalog_service.time, 'monotonic', return_value=time.monotonic() + 7 * 3600):
                svc.quiet_event('catalog_topic_majority_kept', ('Terra X', 'tt1'), title='Terra X')
        self.assertEqual(calls[-1][1]['repeats'], 4)


if __name__ == '__main__':
    unittest.main()
