"""0.6.312 – Probe 06313 (fernsehserien.de-Sendungen am M4): ältere Schweizer Sendernamen „SF 1“, „SF zwei“, „SF DRS“ auf der Seite
gelten als SRF. Andere Sender bleiben streng. Netzkino (Probe 06313): sitemap.xml/sitemap-index.xml liefern HTML, /api/sitemap nur
statische Seiten – ehrliche Gründe statt „invalid_payload“."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fernsehserien as fs  # noqa: E402
import netzkino  # noqa: E402
import urllib.error  # noqa: E402
import tempfile  # noqa: E402


def page(text):
    return {'name': 'Der Bestatter', 'channels_text': text, 'start': 2013, 'genres': ['Krimi']}


class SwissNames(unittest.TestCase):
    def test_old_names_count_as_srf(self):
        for text in ('Sendung im SF 1, 2013–2019', 'SF zwei', 'SF DRS'):
            self.assertTrue(fs.judge(page(text), 'Der Bestatter', ['SRF'], [2019], need_genre=False)[0], text)

    def test_other_text_still_rejected(self):
        for text in ('Das Erste, ORF', 'SFX', 'SF 10'):
            ok, why = fs.judge(page(text), 'Der Bestatter', ['SRF'], [2019], need_genre=False)
            self.assertFalse(ok, text)
            self.assertIn('Sender nicht auf der Seite', why)

    def test_sf_only_for_srf(self):
        self.assertFalse(fs.judge(page('SF 1'), 'Der Bestatter', ['ZDF'], [2019], need_genre=False)[0])


HTML = b'<!DOCTYPE html><html><head><title>Netzkino</title></head><body></body></html>'
STATIC = b'''<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.netzkino.de/</loc></url><url><loc>https://www.netzkino.de/info</loc></url>
<url><loc>https://www.netzkino.de/info/[dynamicInfoPage]</loc></url><url><loc>https://www.netzkino.de/plus</loc></url></urlset>'''


class NetzkinoSitemapReasons(unittest.TestCase):
    def test_honest_reasons(self):
        pages = {'https://www.netzkino.de/sitemap.xml': HTML, 'https://www.netzkino.de/sitemap-index.xml': HTML,
                 'https://www.netzkino.de/api/sitemap': STATIC}
        items, used, truncated, errors = netzkino._collect_sitemaps(lambda url: pages[url])
        self.assertEqual((items, used), ([], None))
        self.assertEqual(errors, ['html_statt_sitemap', 'html_statt_sitemap', 'sitemap_ohne_filme'])

    def test_sync_keeps_graphql_and_reports(self):
        pages = {'https://www.netzkino.de/sitemap.xml': HTML, 'https://www.netzkino.de/sitemap-index.xml': HTML,
                 'https://www.netzkino.de/api/sitemap': STATIC}
        home = {'parentCategory': {'title': 'Start', 'content': {'nodes': [{'contentMovie': {'id': 'id-a', 'slug': 'film-a', 'title': 'Film A'}}]},
                                   'subcategories': {'nodes': []}}}
        with tempfile.TemporaryDirectory() as root:
            result = netzkino.sync(Path(root), graphql_fetch=lambda op, v: home, sitemap_fetch=lambda url: pages[url], now=100)
            self.assertTrue(result['ok'])
            st = netzkino.state(Path(root))
            self.assertEqual(st['coverage_status'], 'startpage_only')
            self.assertEqual(st['sitemap_errors'], ['html_statt_sitemap', 'html_statt_sitemap', 'sitemap_ohne_filme'])


if __name__ == '__main__':
    unittest.main()
