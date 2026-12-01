"""0.6.215 – Nachbesserung nach BEFUND-06211-06213 (Mac-Prüfung 1.12.2026): Netzkino N1 ohne extensions.code, Brokenwood
(IMDb Offline/OMDb dieselbe Kennung), „NFO berichtigen“ ohne Zuordnung kein ERROR, Doppel-Rest (Zürich-Krimi, Vogelperspektiven)."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import netzkino  # noqa: E402
from test_v06211 import Response  # noqa: E402
import test_v06213 as t13  # noqa: E402
offer = t13.offer


class PersistedQueryWithoutCode(unittest.TestCase):
    def run_with(self, answers):
        calls = []

        class Opener:
            def open(self, req, timeout=None):
                calls.append(1)
                return Response(json.dumps(answers[len(calls) - 1]).encode())
        with mock.patch.object(netzkino.urllib.request, 'build_opener', lambda *a: Opener()), \
                mock.patch.object(netzkino.time, 'sleep'), mock.patch.object(netzkino, '_notify') as note:
            return netzkino._fetch_graphql('CategoryDataBySlug', {'slug': 'x'}), len(calls), note

    def test_message_only_is_retried(self):
        for miss in ({'errors': [{'message': 'PersistedQueryNotFound'}]},
                     {'errors': [{'message': 'PersistedQueryNotFound', 'extensions': {'code': 'INTERNAL_SERVER_ERROR'}}]},
                     {'errors': [{'message': 'Persisted query not found'}]}):
            data, n, note = self.run_with([miss, {'data': {'category': None}}])
            self.assertEqual((data, n), ({'category': None}, 2), miss)
            self.assertEqual(note.call_args[0][0], 'netzkino_request_retry')

    def test_error_type_names_it(self):
        e = netzkino.GraphQLCatalogError('', 'PersistedQueryNotFound')
        self.assertEqual(netzkino._category_failure_type(e), 'graphql_persisted_query_not_found')
        self.assertEqual(netzkino.GraphQLCatalogError('', 'other').code, 'UNKNOWN')


class OneTilePerImdbSeries(unittest.TestCase):
    def test_imdb_offline_and_omdb_are_one_identity(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)

        def work(i, show, provider, guest=0):
            m = {'title': 'Brokenwood – Mord in Neuseeland', 'kind': 'series', 'provider': provider, 'reference_id': 'tt3640276'}
            if guest:m['tile_guest'] = 1
            c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,?,0)",
                      (i, m['title'], 'series', 2014, show, json.dumps(m), 'matched'))
            c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o' + i, i, '{}', '', 0, 0))
        for k in range(31):work('a%d' % k, 'neu', 'IMDb Offline')
        for k in range(6):work('b%d' % k, 'alt', 'OMDb', 1)
        self.assertEqual(catalog.ui_double_tiles(c), {'brokenwood mord in neuseeland': 2})
        catalog.apply_topic_tiles(c, catalog.identity_tile_moves(c))
        self.assertEqual(catalog.ui_double_tiles(c), {})
        self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE show_key='neu'").fetchone()[0], 37)

    def test_other_imdb_number_stays(self):
        c = sqlite3.connect(':memory:');c.row_factory = sqlite3.Row;catalog.initialize(c)
        for i, show, ref in (('a', 'neu', 'tt1'), ('b', 'alt', 'tt2')):
            m = {'title': 'Brokenwood', 'kind': 'series', 'provider': 'OMDb' if i == 'b' else 'IMDb Offline', 'reference_id': ref}
            c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,?,0)",
                      (i, 'Brokenwood', 'series', 2014, show, json.dumps(m), 'matched'))
        self.assertEqual(catalog.identity_tile_moves(c), [])


class RestTwins(t13.Twins):
    """Erbt die Hilfen von test_v06213.Twins; nur die neuen Fälle laufen hier (die alten dort)."""
    def test_long_title_two_percent(self):
        self.work('Der Zürich-Krimi: Borchert und der fatale Irrtum',
                  [offer('Der Zürich-Krimi: Borchert und der fatale Irrtum - Audiodeskription', 'ARD', 5367, 'Krimi und Thriller')],
                  state='identified', provider='Wikidata', ref='Q95723308')
        self.work('Der Zürich-Krimi: Borchert und der fatale Irrtum',
                  [offer('Der Zürich-Krimi: Borchert und der fatale Irrtum', 'ARD', 5281, 'Krimi und Thriller')],
                  provider='TMDB', ref='699124', year=2020)
        self.work('Vogelperspektiven', [offer('Vogelperspektiven', 'SWR', 5394, 'Dokumentarfilm')], state='review')
        self.work('Vogelperspektiven', [offer('Vogelperspektiven - Dokumentarfilm von Jörg Adolph', '3Sat', 5308, 'Dokumentarfilm')],
                  provider='IMDb Offline', ref='tt26760928', year=2023)
        self.assertEqual(self.merge(), 2)

    def test_short_title_or_short_film_needs_seconds(self):
        self.work('Seitensprung', [offer('Seitensprung', 'ARD', 5400)], provider='TMDB', ref='1', year=2014)
        self.work('Seitensprung', [offer('Seitensprung', '3Sat', 5320)], state='review')
        self.work('Höhenrausch – Die Entwicklung der Höhenmedizin', [offer('Höhenrausch', 'SRF', 3300)], state='review')
        self.work('Höhenrausch – Die Entwicklung der Höhenmedizin', [offer('Höhenrausch', '3Sat', 3270)], state='review')
        self.assertEqual(self.merge(), 0)


for _name in [n for n in dir(t13.Twins) if n.startswith('test_')]:   # die geerbten Fälle laufen schon in test_v06213
    setattr(RestTwins, _name, None)


class NfoRefusalIsNoError(unittest.TestCase):
    def test_route_answers_400_without_error_log(self):
        import server
        src = Path(server.__file__).read_text(encoding='utf-8')
        part = src[src.index("@ROUTES.post('/api/lokal-nfo')"):src.index("@ROUTES.get('/api/kids-episodes')")]
        self.assertIn("except ValueError as e:", part)
        self.assertIn("lokal_nfo_refused", part)
        handler = mock.Mock()
        handler.send = lambda body, status=200: (status, body)
        with mock.patch('lokal_details.write_nfo', side_effect=ValueError('Für diesen Film gibt es noch keine eindeutige Zuordnung.')), \
                mock.patch.object(server.diagnostics, 'error') as err, mock.patch.object(server.diagnostics, 'event'):
            status, body = server.post_lokal_nfo(handler, '/api/lokal-nfo', {'id': 'x'})
        self.assertEqual(status, 400)
        self.assertIn('eindeutige Zuordnung', body['error'])
        err.assert_not_called()



_PLATFORM = None


def setUpModule():
    """0.6.239: diese Tests prüfen den macOS-Weg (Schritt 1) – auch auf Linux/Windows."""
    global _PLATFORM
    _PLATFORM = mock.patch('netshares.PLATFORM', 'darwin');_PLATFORM.start()


def tearDownModule():
    _PLATFORM.stop()

if __name__ == '__main__':
    unittest.main()


class NetSharesFollowUp(unittest.TestCase):
    """BEFUND-06214 A1–A5."""
    def setUp(self):
        import tempfile
        import netshares
        self.ns = netshares
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        p = mock.patch.object(netshares, 'available', return_value=(True, ''));p.start();self.addCleanup(p.stop)

    def runner(self, code=0, err=''):
        calls = []

        def run(args, input=None, capture_output=True, text=True, timeout=None):
            calls.append(args)
            from types import SimpleNamespace
            return SimpleNamespace(returncode=code, stdout='', stderr=err)
        run.calls = calls
        return run

    def test_a1_guest_refusal_message(self):
        run = self.runner(68, 'smbutil: server rejected the connection: Authentication error')
        with mock.patch.object(self.ns, 'reachable', return_value=True):
            with self.assertRaisesRegex(self.ns.ShareError, 'keinen Gast-Zugang'):
                self.ns.shares('ITSO-Home.local', guest=True, runner=run)
            with self.assertRaisesRegex(self.ns.ShareError, 'Benutzername oder Passwort'):
                self.ns.shares('ITSO-Home.local', 'bjoern', runner=run)

    def test_a2_unreachable_fails_fast_without_smb_command(self):
        run = self.runner()
        with mock.patch.object(self.ns, 'reachable', return_value=False):
            with self.assertRaisesRegex(self.ns.ShareError, 'nicht erreichbar'):
                self.ns.shares('192.0.2.1', guest=True, runner=run)
            with self.assertRaisesRegex(self.ns.ShareError, 'nicht erreichbar'):
                self.ns.mount(self.root, '192.0.2.1', 'Movie', guest=True, runner=run)
        self.assertEqual(run.calls, [])
        import time
        started = time.monotonic()
        self.assertFalse(self.ns.reachable('127.0.0.1', port=9, timeout=1))    # geschlossener Port: sofort
        self.assertLess(time.monotonic() - started, 2)

    def test_a3_keepalive_at_start(self):
        import server
        src = Path(server.__file__).read_text(encoding='utf-8')
        self.assertIn("name='netshares_keepalive'", src)
        self.assertEqual(self.ns.KEEPALIVE_SECONDS, 600)

    def test_a4_checkbox_css(self):
        css = (Path(__file__).resolve().parents[1] / 'web' / 'style.css').read_text(encoding='utf-8')
        self.assertIn('.netshare-body .netshare-check input{width:auto', css)

    def test_a5_hanging_mount_check(self):
        import threading
        gate = threading.Event();self.addCleanup(gate.set)
        with mock.patch.object(self.ns.os.path, 'ismount', side_effect=lambda p: gate.wait(5)):
            self.assertIsNone(self.ns.mounted('/x', timeout=.1))
        self.assertFalse(self.ns.mounted(str(self.root / 'nicht-da')))
        (self.root / 'netshares.json').write_text(json.dumps([{'id': 'nas/Movie', 'host': 'nas', 'share': 'Movie', 'user': 'b',
                                                               'guest': False, 'mountpoint': str(self.root / 'm')}]))
        run = self.runner()
        with mock.patch.object(self.ns, 'mounted', return_value=None):
            self.assertEqual(self.ns.ensure(self.root, runner=run), {'nas/Movie': 'hängt – Server antwortet nicht'})
            self.assertTrue(self.ns.state(self.root)['shares'][0]['hanging'])
        self.assertEqual(run.calls, [])     # kein zweites mount auf eine hängende Verbindung
