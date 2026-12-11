"""0.6.399 (Björn 11.12.2026, Karte „Ja, Vorschaubild der Sendungsseite“): Seitenbilder SRF, ORF, ARTE, 3sat, KiKA."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import sender_images  # noqa: E402
import site_pictures  # noqa: E402
import test_v06397 as t97  # noqa: E402

ORF = 'https://on.orf.at/video/14250001/schau-fenster'
ORF_IMG = 'https://api-tvthek.orf.at/assets/segments/0190/55/thumb_19054321_segments_highlight_teaser.jpg'
KIKA = 'https://www.kika.de/durch-die-wildnis/griechenland/videos/durch-die-wildnis-nordgriechenland-134'
KIKA_SHOW = 'https://www.kika.de/durch-die-wildnis/hohe-tatra/bild-100_v-tlarge169_zc-cc2f4e31.jpg'


def og(url, name='og:image'):
    return ('<html><head><meta property="%s" content="%s"></head></html>' % (name, url.replace('&', '&amp;'))).encode()


class Addresses(unittest.TestCase):
    def test_only_the_fixed_sites(self):
        self.assertEqual(site_pictures.site({'url_website': ORF})[:2], ('on.orf.at', 'ORF Seite'))
        for bad in ('ftp://on.orf.at/video/1/x', 'http://on.orf.at:8080/video/1/x', 'https://on.orf.at/', 'https://on.orf.at:8443/video/1/x', 'https://u@on.orf.at/video/1/x',
                    'https://evil.example/on.orf.at/video/1', 'https://www.phoenix.de/sendungen/a/b', 'https://on.orf.at.evil.example/video/1/x', ''):
            self.assertIsNone(site_pictures.site({'url_website': bad}), bad)

    def test_image_must_come_from_the_broadcasters_image_server(self):
        img = site_pictures.image
        self.assertEqual(img('on.orf.at', ORF_IMG + '?x=1'), ORF_IMG)
        self.assertEqual(img('on.orf.at', 'https://evil.example/assets/a.jpg'), '')
        self.assertEqual(img('on.orf.at', 'https://api-cdn.arte.tv/img/v2/image/abcDEF123/1920x1080'), '')     # fremder Sender
        self.assertEqual(img('www.arte.tv', 'https://api-cdn.arte.tv/img/v2/image/abcDEF123/1920x1080?type=TEXT&watermark=true'),
                         'https://api-cdn.arte.tv/img/v2/image/abcDEF123/940x530')                             # ohne eingebrannten Titel
        self.assertEqual(img('www.arte.tv', 'https://api-cdn.arte.tv/other/abc'), '')
        srf = 'https://il.srgssr.ch/images/?imageUrl=https://download-media.srf.ch/world/image/a.png&format=jpg&width=960'
        self.assertEqual(img('www.srf.ch', srf), srf)
        self.assertEqual(img('www.srf.ch', 'https://il.srgssr.ch/other/?imageUrl=x'), '')
        self.assertEqual(img('www.3sat.de', 'https://www.3sat.de/assets/unterwegs-100~1280x720?cb=1'), 'https://www.3sat.de/assets/unterwegs-100~1280x720')
        self.assertEqual(img('www.3sat.de', 'https://www.3sat.de/assets/fallback.png'), '')                    # Ersatzbild
        self.assertEqual(img('www.kika.de', KIKA_SHOW), KIKA_SHOW)
        self.assertEqual(img('www.kika.de', 'https://www.kika.de/static/logo.png'), '')
        self.assertEqual(img('www.kika.de', 'http://www.kika.de/a.jpg'), '')

    def test_host_lists_agree(self):
        for host in site_pictures.IMAGE_HOSTS:
            self.assertIn(host, artwork.HOSTS);self.assertIn(host, sender_images.HOSTS)
        js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        for line in (js.splitlines()[1], next(x for x in js.splitlines() if x.startswith('function safeArt('))):
            for host in site_pictures.IMAGE_HOSTS:self.assertIn("'%s'" % host, line)
        self.assertTrue(artwork.valid(ORF_IMG));self.assertTrue(sender_images.allowed(ORF_IMG))

    def test_kika_asks_the_episode_first_then_the_season(self):
        # 0.6.401 (BEFUND-06399 H1): bewusst geändert – nicht mehr die Sendungsseite zuerst
        self.assertEqual(site_pictures.pages('www.kika.de', KIKA), [KIKA, 'https://www.kika.de/durch-die-wildnis/griechenland'])
        self.assertEqual(site_pictures.pages('www.kika.de', 'https://www.kika.de/filme/ein-film-100'), ['https://www.kika.de/filme/ein-film-100'])
        self.assertEqual(site_pictures.pages('on.orf.at', ORF), [ORF])

    def test_address_is_ascii_https(self):
        # 0.6.401 (BEFUND-06399 H2): Umlaute und Apostroph kodiert, http als https gefragt
        self.assertEqual(site_pictures.site({'url_website': "https://www.srf.ch/play/tv/glanz-und-gloria/video/zürich's-gäste?urn=urn:srf:video:1-a"})[2],
                         'https://www.srf.ch/play/tv/glanz-und-gloria/video/z%C3%BCrich%27s-g%C3%A4ste?urn=urn:srf:video:1-a')
        self.assertEqual(site_pictures.site({'url_website': 'http://www.3sat.de/film/x/y-100.html'})[2], 'https://www.3sat.de/film/x/y-100.html')
        self.assertEqual(site_pictures.site({'url_website': 'https://www.arte.tv/de/videos/012345-000-A/schon%20kodiert/'})[2],
                         'https://www.arte.tv/de/videos/012345-000-A/schon%20kodiert/')
        site_pictures.site({'url_website': 'https://www.srf.ch/play/tv/a/video/ä'})[2].encode('ascii')


class Fetch(unittest.TestCase):
    def setUp(self):
        broadcaster._CACHE.clear();self.addCleanup(broadcaster._CACHE.clear)

    def test_page_picture_and_cache(self):
        with mock.patch.object(broadcaster, '_fetch', return_value=og(ORF_IMG)) as fetch, mock.patch.object(broadcaster, '_charge') as charge:
            self.assertEqual(site_pictures.picture_limited({'url_website': ORF}), (ORF_IMG, True))
            self.assertEqual(site_pictures.picture_limited({'url_website': ORF}), (ORF_IMG, True))
        self.assertEqual(fetch.call_count, 1);charge.assert_called_once_with('ORF Seite', 'pictures')
        self.assertEqual(fetch.call_args.args[:2], ('ORF Seite', ORF))

    def test_kika_episode_then_season_page(self):
        answers = {KIKA: None, 'https://www.kika.de/durch-die-wildnis/griechenland': og(KIKA_SHOW)}
        with mock.patch.object(broadcaster, '_fetch', side_effect=lambda provider, url, **kw: answers[url]) as fetch, mock.patch.object(broadcaster, '_charge'):
            self.assertEqual(site_pictures.picture_limited({'url_website': KIKA}), (KIKA_SHOW, True))
        self.assertEqual(fetch.call_count, 2)

    def test_gone_page_and_foreign_picture(self):
        with mock.patch.object(broadcaster, '_fetch', return_value=None), mock.patch.object(broadcaster, '_charge'):
            self.assertEqual(site_pictures.picture_limited({'url_website': ORF}), ('', True))
        broadcaster._CACHE.clear()
        with mock.patch.object(broadcaster, '_fetch', return_value=og('https://evil.example/x.jpg')), mock.patch.object(broadcaster, '_charge'):
            self.assertEqual(site_pictures.picture_limited({'url_website': ORF}), ('', True))
        with mock.patch.object(broadcaster, '_fetch') as fetch:
            self.assertEqual(site_pictures.picture_limited({'url_website': 'https://www.phoenix.de/sendungen/a/b'}), ('', False))
        fetch.assert_not_called()

    def test_limit_is_passed_on(self):
        with mock.patch.object(broadcaster, '_charge', side_effect=broadcaster.BudgetExhausted('ORF Seite: Limit')):
            with self.assertRaises(broadcaster.Unavailable):site_pictures.picture_limited({'url_website': ORF})


class TileFromSite(t97.TilePictures):
    def test_tile_of_a_site_broadcaster_gets_the_page_picture(self):
        broadcaster._CACHE.clear();self.addCleanup(broadcaster._CACHE.clear)
        ids = self.tile('SCHAU-FENSTER', [ORF])
        with mock.patch.object(broadcaster, '_fetch', return_value=og(ORF_IMG)), mock.patch.object(broadcaster, '_charge'), \
                mock.patch.object(broadcaster, 'lookup_limited') as ard:
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (1, 1, False))
        ard.assert_not_called()
        self.assertEqual(self.posters(ids), [ORF_IMG])
        with self.db() as c:
            catalog.invalidate_listings(drop=True)
            tile = catalog.listing(c, kind='series', archive=True, downloaded='all')['items'][0]['metadata']
        self.assertEqual((tile['poster'], tile['poster_source']), (ORF_IMG, 'Sender'))

    def test_ard_offer_goes_first(self):
        ids = self.tile('Gemischt', [ORF, t97.ARD % 51])
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'series_image': t97.SHOW}), mock.patch.object(broadcaster, '_fetch') as page:
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (1, 1, False))
        page.assert_not_called()
        self.assertIn(t97.SHOW, self.posters(ids))

    def test_old_marks_are_dropped_once(self):
        self.tile('SCHAU-FENSTER', [ORF])
        with self.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS tile_picture_checks(show_key TEXT PRIMARY KEY,next_try REAL)')
            c.execute("INSERT INTO tile_picture_checks VALUES('sk-SCHAU-FENSTER',?)", (10.0 ** 10,))
            self.assertEqual(artwork.tile_candidates(c, 1000.0), ['sk-SCHAU-FENSTER'])
            c.execute("INSERT INTO tile_picture_checks VALUES('sk-SCHAU-FENSTER',?)", (10.0 ** 10,))
            self.assertEqual(artwork.tile_candidates(c, 1000.0), [])      # der Merker gilt nur einmal


for _name in [n for n in dir(t97.TilePictures) if n.startswith('test_')]:
    setattr(TileFromSite, _name, None)

if __name__ == '__main__':
    unittest.main()
