"""0.6.313 – Live-TV ohne langes Scrollen (Plan 1.12.; Ist-Foto 8.12.: 581 Sender = 27.900 px) und BEFUND-06312 H1 (Netzkino-Seite
nennt, warum die Sitemap nichts beiträgt). Das Verhalten prüfen tests/browser/live_tv_rows.cjs und netzkino_sitemap_note.cjs."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Static(unittest.TestCase):
    def test_live_tv_preview(self):
        js = (ROOT / 'web' / 'live_tv.js').read_text(encoding='utf-8')
        self.assertIn('const PREVIEW_LINES = 2;', js)
        self.assertIn("'Alle anzeigen (' + stations.length + ')'", js)
        self.assertIn('.livetv-preview>[hidden]{display:none!important}', (ROOT / 'web' / 'style.css').read_text(encoding='utf-8'))

    def test_netzkino_reason_text(self):
        js = (ROOT / 'web' / 'netzkino.js').read_text(encoding='utf-8')
        self.assertIn('Netzkino veröffentlicht keine Sitemap mit Filmen', js)
        self.assertIn("'html_statt_sitemap'", js)


if __name__ == '__main__':
    unittest.main()
