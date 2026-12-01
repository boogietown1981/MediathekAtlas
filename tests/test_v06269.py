"""0.6.269 – externe Bewertung 2.12.: totes Netzkino-Swift-Fenster entfernt, Modulliste als Pflichtprüfung im Bau,
Netzkino-Abdeckung ehrlich „unbekannt“ mit Zahlen."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class SwiftGone(unittest.TestCase):
    def test_no_helper_no_route_no_build_step(self):
        self.assertFalse((ROOT / 'netzkino_webplayer.swift').exists())
        self.assertNotIn('netzkino-watch', (ROOT / 'server.py').read_text(encoding='utf-8'))
        build = (ROOT / 'build_macos.py').read_text(encoding='utf-8')
        self.assertNotIn('swiftc', build)
        self.assertNotIn('WARNUNG', build)
        self.assertIn("sys.exit('FEHLER: macOS-Modulliste weicht ab", build)

    def test_route_answers_404_now(self):
        import server
        self.assertIsNone(server.ROUTES.find('POST', '/api/netzkino-watch', 'api'))


class Coverage(unittest.TestCase):
    def test_state_and_ui_say_unknown(self):
        src = (ROOT / 'netzkino.py').read_text(encoding='utf-8')
        self.assertIn("'coverage':'unknown'", src)
        js = (ROOT / 'web' / 'netzkino.js').read_text(encoding='utf-8')
        self.assertIn('Abdeckung unbekannt (Netzkino nennt keine Gesamtzahl)', js)
        self.assertIn('id="netzkino-coverage"', (ROOT / 'web' / 'index.html').read_text(encoding='utf-8'))

    def test_state_value(self):
        import tempfile
        import netzkino
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(netzkino.state(Path(d))['coverage'], 'unknown')


if __name__ == '__main__':
    unittest.main()
