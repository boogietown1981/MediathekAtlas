"""0.6.216 – Nachbesserung nach BEFUND-06215 (Mac-Prüfung 1.12.2026): Netzkino Slug + zweiter Durchgang, Senderbilder ZDF
(neue Adressen, Seitenbild, nicht markieren ohne Abfrage, 16:9 ganz zeigen), Brokenwood-Gäste folgen dem Gastgeber,
Netzfreigaben A2 „Servername nicht gefunden“."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import netzkino  # noqa: E402
from test_netzkino_kit_graphql_catalog import home, cat  # noqa: E402
import test_v06213 as t13  # noqa: E402


class NetzkinoSecondPass(unittest.TestCase):
    def sync(self, fail):
        events = []
        with tempfile.TemporaryDirectory() as tmp:
            seen = {}

            def fetch(op, var):
                if op == 'AllContent':
                    return home()
                slug = var.get('slug')
                seen[slug] = seen.get(slug, 0) + 1
                if fail(slug, seen[slug]):
                    raise netzkino.GraphQLCatalogError('PERSISTED_QUERY_NOT_FOUND', 'PersistedQueryNotFound')
                return cat()
            with mock.patch.object(netzkino, '_notify', lambda name, **kw: events.append((name, kw))):
                out = netzkino.sync(Path(tmp), graphql_fetch=fetch, now=120000)
        return out, events, seen

    def test_requeued_category_counts_once_and_succeeds(self):
        first = {}

        def fail(slug, n):
            first.setdefault('slug', slug)
            return slug == first['slug'] and n == 1
        out, events, seen = self.sync(fail)
        self.assertEqual(out['category_errors'], 0, out)
        self.assertFalse(out['partial'])
        self.assertEqual(seen[first['slug']], 2)
        self.assertEqual(out['categories'], out['categories_checked'])
        self.assertEqual([kw['slug'] for n, kw in events if n == 'netzkino_category_requeued'], [first['slug']])

    def test_error_event_names_slug(self):
        out, events, seen = self.sync(lambda slug, n: slug == 'drama')
        errors = [kw for n, kw in events if n == 'netzkino_category_error']
        if 'drama' in seen:
            self.assertEqual(seen['drama'], 2)
            self.assertEqual([(e['slug'], e['second_pass']) for e in errors], [('drama', True)])
            self.assertEqual(out['category_errors'], 1)
        else:
            self.assertEqual(errors, [])

    def test_fetch_four_attempts_with_slug(self):
        from test_v06211 import Response
        miss = {'errors': [{'message': 'PersistedQueryNotFound'}]}
        calls, notes = [], []

        class Opener:
            def open(self, req, timeout=None):
                calls.append(1)
                return Response(json.dumps(miss if len(calls) < 4 else {'data': {'category': None}}).encode())
        with mock.patch.object(netzkino.urllib.request, 'build_opener', lambda *a: Opener()), \
                mock.patch.object(netzkino.time, 'sleep'), \
                mock.patch.object(netzkino, '_notify', lambda name, **kw: notes.append(kw)):
            self.assertEqual(netzkino._fetch_graphql('CategoryDataBySlug', {'slug': 'krimi'}), {'category': None})
        self.assertEqual(len(calls), 4)
        self.assertEqual({n['slug'] for n in notes}, {'krimi'})


class ZdfAddresses(unittest.TestCase):
    def test_new_zdf_paths(self):
        for url, ident in (('https://www.zdf.de/dokus/10-fakten-zum-christentum-movie-100', '10-fakten-zum-christentum-movie-100'),
                           ('https://www.zdf.de/dokus/ryanair--die-dunkle-seite-des-billigen-fliegens-movie-100',
                            'ryanair--die-dunkle-seite-des-billigen-fliegens-movie-100'),
                           ('https://www.zdf.de/filme/spielfilme/jurassic-park-100.html', 'jurassic-park-100'),
                           ('https://www.zdf.de/video/filme/oasis-102', 'oasis-102')):
            self.assertEqual(broadcaster.reference({'url_website': url}), ('ZDF Mediathek', ident), url)
        for url in ('https://www.zdf.de/dokus', 'https://www.zdf.de/nachrichten/politik/ein-artikel', 'http://www.zdf.de/dokus/x-100'):
            self.assertIsNone(broadcaster.reference({'url_website': url}), url)

    def test_page_image(self):
        page = ('<html><head><meta name="description" content="x"><meta content="https://www.zdf.de/assets/jp~1280x720?cb=1&amp;b=2"'
                ' property="og:image"><meta property="og:image" content="https://evil.example/x.jpg"></head>')
        self.assertEqual(broadcaster.page_image_from_html(page), 'https://www.zdf.de/assets/jp~768x432?cb=1&b=2')   # 0.6.218: kleine Fassung
        self.assertEqual(broadcaster.page_image_from_html('<meta property="og:image" content="https://evil.example/x.jpg">'), '')
        self.assertEqual(broadcaster.page_image_from_html('<meta name="twitter:image" content="https://epg-image.zdf.de/a.jpg">'),
                         'https://epg-image.zdf.de/a.jpg')

    def test_page_fallback_when_api_has_no_image(self):
        row = {'url_website': 'https://www.zdf.de/filme/spielfilme/jurassic-park-100.html'}
        html = b'<meta property="og:image" content="https://www.zdf.de/assets/jp~1280x720">'
        broadcaster._CACHE.clear()
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'image': ''}), \
                mock.patch.object(broadcaster, '_fetch', return_value=html) as page, \
                mock.patch.object(broadcaster, '_charge') as charge:
            self.assertEqual(broadcaster.picture_limited(row), ('https://www.zdf.de/assets/jp~768x432', True, 'page'))
            self.assertEqual(broadcaster.picture_limited(row)[0], 'https://www.zdf.de/assets/jp~768x432')   # zweites Mal aus dem Speicher
        self.assertEqual(page.call_count, 1)
        self.assertEqual(charge.call_count, 1)
        broadcaster._CACHE.clear()

    def test_ard_without_image_does_not_fetch_page(self):
        row = {'url_website': 'https://www.ardmediathek.de/video/x/Y3JpZDovL2Rhc2Vyc3RlLmRlL3g'}
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={}), mock.patch.object(broadcaster, '_fetch') as page:
            self.assertEqual(broadcaster.picture_limited(row), ('', True, ''))
        page.assert_not_called()


class SenderPictureMarks(t13.SenderPicture):
    """Erbt setUp von test_v06213.SenderPicture; die geerbten Fälle laufen dort."""
    def set_offers(self, *urls):
        with self.db() as c:
            rows = c.execute('SELECT id,payload FROM offers WHERE work_id=?', (self.wid,)).fetchall()
            for (oid, payload), url in zip(rows, urls):
                p = json.loads(payload);p['url_website'] = url
                c.execute('UPDATE offers SET payload=? WHERE id=?', (json.dumps(p), oid))

    def test_unaskable_is_not_marked_as_asked(self):
        self.set_offers('https://www.zdf.de/', 'https://www.3sat.de/film/x-100.html')
        with mock.patch.object(broadcaster, 'lookup_limited') as sender, mock.patch.object(broadcaster, '_fetch') as page:
            self.assertEqual(artwork.sender_pictures(self.service), (0, 0, False))
        sender.assert_not_called();page.assert_not_called()
        m = self.meta()
        self.assertNotIn('sender_picture_at', m)
        self.assertEqual(m['sender_picture_unasked'], artwork.SENDER_REF_LEVEL)
        with self.db() as c:     # bis zum nächsten Erkennungsstand nicht wieder Kandidat (blockiert den Durchgang nicht)
            self.assertEqual(artwork.sender_candidates(c, 10**10, 10), [])

    def test_zdf_page_picture(self):
        self.set_offers('https://www.zdf.de/dokus/10-fakten-zum-christentum-movie-100', 'https://www.3sat.de/film/x-100.html')
        broadcaster._CACHE.clear()
        with mock.patch.object(broadcaster, 'lookup_limited', return_value=None), \
                mock.patch.object(broadcaster, '_fetch', return_value=b'<meta property="og:image" content="https://www.zdf.de/assets/c~768x432">'), \
                mock.patch.object(broadcaster, '_charge'):
            self.assertEqual(artwork.sender_pictures(self.service), (1, 1, False))
        broadcaster._CACHE.clear()
        m = self.meta()
        self.assertEqual((m['poster'], m['poster_source'], m['sender_picture_v']), ('https://www.zdf.de/assets/c~768x432', 'Sender', 2))

    def test_mark_of_0_6_215_counts_not(self):
        with self.db() as c:
            m = self.meta();m['sender_picture_at'] = 10**10 - 100
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), self.wid))
            self.assertEqual(artwork.sender_candidates(c, 10**10, 10), [self.wid])
            m['sender_picture_v'] = artwork.SENDER_REF_LEVEL
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), self.wid))
            self.assertEqual(artwork.sender_candidates(c, 10**10, 10), [])

    def test_batch(self):
        self.assertEqual(artwork.SENDER_BATCH, 30)


for _name in [n for n in dir(t13.SenderPicture) if n.startswith('test_')]:
    setattr(SenderPictureMarks, _name, None)


class LandscapeInPosterFrame(unittest.TestCase):
    def test_helper_and_css(self):
        js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        css = (ROOT / 'web' / 'style.css').read_text(encoding='utf-8')
        self.assertIn('atlasMarkLandscape', js)
        self.assertIn("document.addEventListener('load'", js)
        self.assertIn('img.is-landscape{object-fit:contain', css)


class GuestsFollowHost(unittest.TestCase):
    def db(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        return c

    def work(self, c, wid, title, guest=0, topic='Krimi und Thriller', provider='IMDb Offline', ref='tt3640276', state='identified'):
        m = {'title': title, 'kind': 'series', 'year': 2014, 'provider': provider, 'reference_id': ref}
        if guest:
            m['tile_guest'] = 1
        show = catalog.showkey(dict(m, title='Brokenwood')) if guest else catalog.showkey(m)
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated,topic) VALUES(?,?,?,?,?,?,?,0,?)",
                  (wid, title, 'series', 2014, show, json.dumps(m), state, topic))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o' + wid, wid, '{}', '', 0, 0))

    def shows(self, c):
        return {r[0]: r[1] for r in c.execute('SELECT id,show_key FROM works')}

    def test_rename_of_host_takes_guests_along(self):
        """Gastgeber hießen „Brokenwood“ (Kachel a2a6…), Gäste (Senderkennung) standen dort; die Kennung bekommt den deutschen Titel."""
        c = self.db()
        for k in range(3):
            self.work(c, 'h%d' % k, 'Brokenwood')
        for k in range(2):
            self.work(c, 'g%d' % k, 'Brokenwood', guest=1, topic='Brokenwood - Mord in Neuseeland', provider='ARD Mediathek', ref='crid%d' % k)
        old = catalog.showkey({'title': 'Brokenwood', 'year': 2014, 'kind': 'series'})
        new = catalog.showkey({'title': 'Brokenwood – Mord in Neuseeland', 'year': 2014, 'kind': 'series'})
        catalog.propagate_series(c, old, {'title': 'Brokenwood – Mord in Neuseeland', 'year': 2014, 'kind': 'series',
                                          'provider': 'IMDb Offline', 'reference_id': 'tt3640276'})
        self.assertEqual(set(self.shows(c).values()), {new})
        self.assertTrue(all(json.loads(r[0]).get('tile_guest') for r in c.execute("SELECT meta FROM works WHERE id LIKE 'g%'")))
        self.assertEqual(catalog.orphan_guests(c), [])

    def test_orphan_guests_released(self):
        c = self.db()
        for k in range(3):
            self.work(c, 'h%d' % k, 'Brokenwood – Mord in Neuseeland')
        for k in range(6):
            self.work(c, 'g%d' % k, 'Brokenwood – Mord in Neuseeland', guest=1, topic='Brokenwood - Mord in Neuseeland')
        self.assertEqual(catalog.ui_double_tiles(c), {'brokenwood mord in neuseeland': 2})
        orphans = catalog.orphan_guests(c)
        self.assertEqual(sorted(orphans), ['g%d' % k for k in range(6)])
        self.assertEqual(catalog.release_guests(c, orphans), 6)
        self.assertEqual(catalog.ui_double_tiles(c), {})
        self.assertEqual(catalog.orphan_guests(c), [])

    def test_hosted_guest_stays(self):
        c = self.db()
        self.work(c, 'h', 'Brokenwood')
        self.work(c, 'g', 'Brokenwood', guest=1, provider='ARD Mediathek', ref='crid')
        self.assertEqual(catalog.orphan_guests(c), [])
        self.assertEqual(catalog.follow_host(c, catalog.showkey({'title': 'Brokenwood', 'year': 2014, 'kind': 'series'})), 0)

    def test_store_outcome_pins_only_hosted(self):
        import inspect
        import catalog_service
        src = inspect.getsource(catalog_service.Service.store_outcome)
        self.assertIn('catalog.GUEST_HOSTED', src)
        src = inspect.getsource(catalog_service.Service._topic_majority_pass)
        self.assertLess(src.index('orphan_guests'), src.index('topic_tile_moves'))


class ShareNameNotFound(unittest.TestCase):
    def test_unknown_name(self):
        import netshares
        with mock.patch.object(netshares, 'reachable', return_value=False), \
                mock.patch.object(netshares, 'resolves', return_value=False):
            with self.assertRaisesRegex(netshares.ShareError, 'Servername „nas-tippfehler.local“ nicht gefunden'):
                netshares._check_reachable('nas-tippfehler.local')
        with mock.patch.object(netshares, 'reachable', return_value=False), \
                mock.patch.object(netshares, 'resolves', return_value=True):
            with self.assertRaisesRegex(netshares.ShareError, 'Port 445'):
                netshares._check_reachable('192.0.2.1')

    def test_resolves(self):
        import netshares
        self.assertTrue(netshares.resolves('192.0.2.1'))
        self.assertTrue(netshares.resolves('fe80::1'))
        self.assertFalse(netshares.resolves('gibt-es-nicht.invalid'))
        with mock.patch.object(netshares.socket if hasattr(netshares, 'socket') else __import__('socket'), 'getaddrinfo',
                               side_effect=lambda *a, **k: __import__('time').sleep(2)):
            self.assertIsNone(netshares.resolves('langsam.local', timeout=.1))



_PLATFORM = None


def setUpModule():
    """0.6.239: diese Tests prüfen den macOS-Weg (Schritt 1) – auch auf Linux/Windows."""
    global _PLATFORM
    _PLATFORM = mock.patch('netshares.PLATFORM', 'darwin');_PLATFORM.start()


def tearDownModule():
    _PLATFORM.stop()

if __name__ == '__main__':
    unittest.main()
