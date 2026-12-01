"""0.6.217 – Nachbesserung nach BEFUND-06216 (Mac-Prüfung 1.12.2026): N1 Tippfehler im Servernamen („itso-hom.local“) schnell
als „nicht gefunden“; B1 Ansehen-Modus nimmt das Bild aller Angebote und meldet ein nicht geladenes Bild."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import netshares  # noqa: E402


class SlowMdnsTypo(unittest.TestCase):
    def test_name_checked_first_with_time_limit(self):
        """mDNS braucht ~5 s für „nicht gefunden“; die Verbindung wird gar nicht erst versucht."""
        connect = mock.Mock()

        def slow(*a, **k):
            time.sleep(.3);raise OSError('nodename nor servname provided')
        with mock.patch('socket.getaddrinfo', side_effect=slow), mock.patch('socket.create_connection', connect):
            started = time.monotonic()
            with self.assertRaisesRegex(netshares.ShareError, 'Servername „itso-hom.local“ nicht gefunden'):
                netshares._check_reachable('itso-hom.local')
        self.assertLess(time.monotonic() - started, 2)      # vorher: Namensauflösung zweimal (9 s)
        connect.assert_not_called()

    def test_no_answer_in_time_counts_as_not_found(self):
        with mock.patch('socket.getaddrinfo', side_effect=lambda *a, **k: time.sleep(2)), \
                mock.patch.object(netshares, 'RESOLVE_SECONDS', .2):
            started = time.monotonic()
            with self.assertRaisesRegex(netshares.ShareError, 'nicht gefunden'):
                netshares._check_reachable('langsam.local')
        self.assertLess(time.monotonic() - started, 1)

    def test_known_name_dead_port(self):
        with mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('192.0.2.7', 445))]), \
                mock.patch('socket.create_connection', side_effect=OSError('timed out')) as connect:
            with self.assertRaisesRegex(netshares.ShareError, 'Port 445'):
                netshares._check_reachable('nas.local')
        self.assertEqual(connect.call_args[0][0], ('192.0.2.7', 445))     # an die Adresse, nicht erneut an den Namen

    def test_ip_needs_no_lookup(self):
        with mock.patch('socket.getaddrinfo') as lookup:
            self.assertEqual(netshares.resolve_addr('192.0.2.1'), '192.0.2.1')
        lookup.assert_not_called()


class WatchModeArt(unittest.TestCase):
    def test_all_offers_and_report(self):
        js = (ROOT / 'web' / 'watch_mode.js').read_text(encoding='utf-8')
        self.assertIn('const offerArt', js)
        self.assertIn("posterOkay(item?.poster) ? item.poster : offerArt(item) || lokalArt(item)", js)
        self.assertIn("Ansehen-Modus: Bild nicht geladen", js)



_PLATFORM = None


def setUpModule():
    """0.6.239: diese Tests prüfen den macOS-Weg (Schritt 1) – auch auf Linux/Windows."""
    global _PLATFORM
    _PLATFORM = mock.patch('netshares.PLATFORM', 'darwin');_PLATFORM.start()


def tearDownModule():
    _PLATFORM.stop()

if __name__ == '__main__':
    unittest.main()
