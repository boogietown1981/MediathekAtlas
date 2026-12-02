"""0.6.271 – „Genre jetzt nachschlagen“ (Björn 2.12.2026 00:02: „Billy Kuckuck – Aber bitte mit Sahne ist immer noch bei den
Filmen ohne Genre … warum“).

Billy Kuckuck ist eine Reihe von TV-Filmen (IMDb-Reihe tt15499188, Folgen S1E1–E5) und steht als Reihenfilm unter Filme.
Ohne IMDb-Genre warten die Folgen auf Wikidata (30-Tage-Frist, 429-Pause) und fernsehserien.de (Warteschlange über Tage).
Der gezielte Nachtrag fragt für genau dieses Werk bzw. diese Reihe sofort, mit denselben Annahmeregeln, und meldet ehrlich,
wenn keine Quelle ein Genre nennt. Zuletzt geöffnete Titelseiten ohne Genre kommen in der Warteschlange zuerst.
"""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import http.client
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import catalog  # noqa: E402
import catalog_service  # noqa: E402
import fernsehserien as fs  # noqa: E402
import genre_sources  # noqa: E402
from test_v06262 import binding  # noqa: E402
from test_v06265 import Opener, series_html  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def _db(path):
    c = sqlite3.connect(path, timeout=10);c.row_factory = sqlite3.Row
    try:
        yield c;c.commit()
    finally:
        c.close()


def offer(title, topic, channel, n, stamp=1700000000, duration=5400):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'description': '', 'timestamp': stamp,
            'url_video': 'https://example.org/%s.mp4' % n}


class Base(unittest.TestCase):
    def setUp(self):
        fs._STATE.update(last=0.0, hour=0.0, used=0, paused_until=0.0)
        self.old_pause, fs.PAUSE = fs.PAUSE, 0
        self.addCleanup(setattr, fs, 'PAUSE', self.old_pause)
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        titles = ['Aber bitte mit Sahne! – Billy Kuckuck', 'Billy Kuckuck – Margot muss bleiben', 'Billy Kuckuck – Eine gute Mutter']
        with _db(self.path) as c:
            catalog.initialize(c)
            catalog.ingest(c, [offer(t, 'Billy Kuckuck', 'ARD', i) for i, t in enumerate(titles)] +
                           [offer('Andere Sendung %d' % i, 'Andere Sendung', 'ZDF', 'x%d' % i, duration=1800) for i in range(3)])
            c.execute('DELETE FROM work_genres')
            for w in c.execute('SELECT id,topic,meta FROM works').fetchall():
                m = json.loads(w['meta'])
                m.update(kind='series', title=w['topic'], genres=[], genre_source='Unbekannt')
                if w['topic'] == 'Billy Kuckuck':
                    m.update(provider='IMDb Offline', reference_id='tt15499188', series_film=True)
                c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state='identified' WHERE id=?",
                          (w['topic'], w['topic'].lower(), json.dumps(m), w['id']))
            self.billy = [r[0] for r in c.execute("SELECT id FROM works WHERE show_key='billy kuckuck' ORDER BY id")]
            # wie bei Björn: Kennung schon einmal gefragt (z. B. am 29.11., Antwort ohne Genre) → automatische Läufe ruhen 30 Tage
            catalog.set_state(c, 'wikidata_genre_tried', {'P345:tt15499188': time.time() - 3600})
        self.settings = {}
        self.service = catalog_service.Service(lambda: _db(self.path), lambda: self.settings, threading.Event(), self.root)

    def genres(self, wid):
        with _db(self.path) as c:
            return {g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))}


class GenreNow(Base):
    def test_one_episode_fills_whole_series_from_wikidata(self):
        with _db(self.path) as c:
            self.assertEqual(genre_sources.candidates(c), {})                     # automatische Warteschlange: gesperrt
        calls = []

        def fetch(prop, ids):
            calls.append((prop, list(ids)))
            return [binding('tt15499188', 'Q100', 'comedy television series|drama television series')]
        r = self.service.genre_now(work_ids=[self.billy[0]], wikidata_fetch=fetch, fs_opener=Opener({}))
        self.assertEqual(calls, [('P345', ['tt15499188'])])
        self.assertEqual((r['works'], r['wikidata'], r['still_without'], r['outcome']), (3, 3, 0, 'all'))
        self.assertIn('Genre gefunden für 3 Werke', r['text'])
        for wid in self.billy:
            self.assertEqual(self.genres(wid), {'Drama', 'Komödie'})
        with _db(self.path) as c:                                                  # andere Reihe unberührt
            other = c.execute("SELECT id FROM works WHERE show_key='andere sendung'").fetchone()[0]
        self.assertEqual(self.genres(other), set())

    def test_honest_when_no_source_names_a_genre(self):
        opener = Opener({'/billy-kuckuck': series_html('Billy Kuckuck', [], 2019, 'Das Erste', guide=False)})
        r = self.service.genre_now(shows=['billy kuckuck'], wikidata_fetch=lambda p, i: [], fs_opener=opener)
        self.assertEqual((r['works'], r['still_without'], r['outcome']), (3, 3, 'nothing'))
        self.assertIn('Keine Quelle nennt ein Genre', r['text'])
        self.assertIn('fernsehserien.de', r['text'])
        self.assertIn('/billy-kuckuck', opener.calls)                             # trotz Warteschlange sofort gefragt
        for wid in self.billy:
            self.assertEqual(self.genres(wid), set())

    def test_fernsehserien_same_rules(self):
        # Seite eines anderen Senders: nicht übernehmen, ehrlich „bleibt offen“
        wrong = Opener({'/billy-kuckuck': series_html('Billy Kuckuck', ['Comedyserien'], 2019, 'RTL', guide=False)})
        r = self.service.genre_now(query='Billy Kuck', wikidata_fetch=lambda p, i: [], fs_opener=wrong)
        self.assertEqual(r['outcome'], 'nothing')
        self.assertIn('passen nicht eindeutig', r['text'])
        # richtige Seite: ganze Reihe
        fs._STATE.update(last=0.0, hour=0.0, used=0, paused_until=0.0)
        (self.root / 'fernsehserien.sqlite3').unlink(missing_ok=True)
        right = Opener({'/billy-kuckuck': series_html('Billy Kuckuck', ['Comedyserien'], 2019, 'Das Erste', guide=False)})
        r = self.service.genre_now(query='billy kuckuck', wikidata_fetch=lambda p, i: [], fs_opener=right)
        self.assertEqual(r['outcome'], 'all', r)
        self.assertTrue(all(self.genres(wid) == {'Komödie'} for wid in self.billy))

    def test_unreachable_is_not_reported_as_nothing(self):
        def broken(prop, ids):
            raise OSError('HTTP Error 429: Too Many Requests')
        self.settings['fernsehserien'] = False
        r = self.service.genre_now(work_ids=[self.billy[1]], wikidata_fetch=broken)
        self.assertEqual(r['outcome'], 'error')
        self.assertIn('Wikidata', r['text'])
        # 0.6.272 (Koordinator 2.12.): die Pause gilt auch für den Knopf – weitere Klicks lösen keine Anfrage aus
        calls = []
        for _ in range(3):
            r = self.service.genre_now(work_ids=[self.billy[1]], wikidata_fetch=lambda p, i: calls.append(i) or [])
            self.assertEqual(r['outcome'], 'error')
            self.assertIn('nachgeholt', r['text'])
        self.assertEqual(calls, [])
        with _db(self.path) as c:
            self.assertIn('billy kuckuck', catalog.genre_interest(c))             # Warteschlange vorn
        self.service.wikidata_pause_until = 0
        r = self.service.genre_now(work_ids=[self.billy[1]], wikidata_fetch=lambda p, i: [])
        self.assertEqual(r['outcome'], 'nothing')
        self.assertIn('ausgeschaltet', r['text'])

    def test_retry_after_respected(self):
        import email.message
        import urllib.error
        headers = email.message.Message();headers['Retry-After'] = '7200'

        def throttled(prop, ids):
            raise urllib.error.HTTPError('https://query.wikidata.org/sparql', 429, 'Too Many Requests', headers, None)
        self.settings['fernsehserien'] = False
        started = time.time()
        r = self.service.genre_now(shows=['billy kuckuck'], wikidata_fetch=throttled)
        self.assertEqual(r['outcome'], 'error')
        self.assertGreaterEqual(self.service.wikidata_pause_until, started + 7200)
        self.assertLess(self.service.wikidata_pause_until, started + 7300)

    def test_nothing_to_do_and_bad_input(self):
        self.assertIn('error', self.service.genre_now(query='ab'))
        r = self.service.genre_now(query='gibt es nicht', wikidata_fetch=lambda p, i: [])
        self.assertEqual((r['works'], r['outcome']), (0, 'none'))


class Interest(Base):
    def test_opened_series_first_in_queues(self):
        with _db(self.path) as c:
            catalog.set_state(c, 'wikidata_genre_tried', {})
            before = [x['show_key'] for x in catalog.fs_candidates(c, 5, 30, 30)]
            self.assertEqual(before[0], 'andere sendung')                        # 3 Werke, gleich groß → Name entscheidet
            catalog.genre_interest_add(c, 'billy kuckuck')
            after = [x['show_key'] for x in catalog.fs_candidates(c, 5, 30, 30)]
            self.assertEqual(after[0], 'billy kuckuck')
            # Frist abgelaufen: Vorrang endet
            self.assertEqual(catalog.genre_interest(c, time.time() + 8 * 86400), {})
            # über Werk-Kennung
            catalog.set_state(c, 'genre_interest', {})
            self.assertEqual(catalog.genre_interest_add(c, work_id=self.billy[2]), 1)
            self.assertIn('billy kuckuck', catalog.genre_interest(c))
            self.assertEqual(list(genre_sources.candidates(c))[0], ('P345', 'tt15499188'))


class Ui(unittest.TestCase):
    def test_buttons_and_routes(self):
        js = (ROOT / 'web' / 'titleview.js').read_text(encoding='utf-8')
        self.assertIn("genreNowButton({show:s.show_key}", js)
        self.assertIn("genreNowButton({work_id:item.work_id}", js)
        self.assertIn("api('genre-interest'", js)
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('id="genre-now-run"', html)
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("@ROUTES.post('/api/genre-now')", server)
        self.assertIn("@ROUTES.post('/api/genre-interest')", server)


class Http(Base):
    """Über den echten HTTP-Weg (Lehre 29./30.11.): Knopf → /api/genre-now → Service; Titelseite → /api/genre-interest."""
    def test_routes(self):
        import server
        patches = [mock.patch.object(server, 'ROOT', self.root), mock.patch.object(server, 'SERVICE', self.service, create=True)]
        for p in patches:
            p.start();self.addCleanup(p.stop)
        httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close);self.addCleanup(httpd.shutdown)
        self.service.genre_now = lambda **kw: catalog_service.Service.genre_now(self.service, wikidata_fetch=lambda p, i: [],
                                                                                    fs_opener=Opener({}), **kw)

        def post(path, data):
            c = http.client.HTTPConnection('127.0.0.1', httpd.server_address[1], timeout=30)
            c.request('POST', path, body=json.dumps(data), headers={'Host': '127.0.0.1:%d' % httpd.server_address[1],
                                                                    'Content-Type': 'application/json', 'X-Atlas-Token': server.TOKEN})
            r = c.getresponse();body = json.loads(r.read() or b'{}');c.close()
            return r.status, body
        status, body = post('/api/genre-now', {'work_id': self.billy[0]})
        self.assertEqual((status, body['works'], body['outcome']), (200, 3, 'nothing'), body)
        self.assertEqual(post('/api/genre-now', {'query': 'x'})[0], 400)
        status, body = post('/api/genre-interest', {'work_id': self.billy[1]})
        self.assertEqual((status, body['marked']), (200, 1))
        with _db(self.path) as c:
            self.assertIn('billy kuckuck', catalog.genre_interest(c))


if __name__ == '__main__':
    unittest.main()
