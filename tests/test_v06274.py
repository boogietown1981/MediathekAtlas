"""0.6.274 – Mac-Befund 0.6.273: W1 Wikidata-Pause übersteht Neustart, „Miniserie“/„Seifenoper“ sind kein Filmgenre,
Hinweis bei Fassungen gleicher NFO-Kennung mit deutlich anderer Laufzeit (101 Dalmatiner 79 min; nur Anzeige)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import email.message
import json
import sys
import threading
import time
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))

import catalog  # noqa: E402
import catalog_service  # noqa: E402
import lokal  # noqa: E402
from test_v06271 import Base, _db  # noqa: E402
from test_v06273 import FilmEpisodeTwin as _Twin, LocalThirdFile as _Third  # noqa: E402


class PauseSurvivesRestart(Base):
    def throttled(self, prop, ids):
        headers = email.message.Message();headers['Retry-After'] = '7200'
        raise urllib.error.HTTPError('https://query.wikidata.org/sparql', 429, 'Too Many Requests', headers, None)

    def restart(self):
        return catalog_service.Service(lambda: _db(self.path), lambda: self.settings, threading.Event(), self.root)

    def test_new_service_keeps_pause(self):
        self.settings['fernsehserien'] = False
        started = time.time()
        self.service.genre_now(shows=['billy kuckuck'], wikidata_fetch=self.throttled)
        fresh = self.restart()                                         # Neustart: neuer Dienst, gleiche Datenbank
        self.assertGreaterEqual(fresh.wikidata_pause_until, started + 7200)
        calls = []
        r = fresh.genre_now(shows=['billy kuckuck'], wikidata_fetch=lambda p, i: calls.append(i) or [])
        self.assertEqual(calls, [])                                    # Knopf fragt nicht
        self.assertEqual(r['outcome'], 'error')
        self.assertEqual(fresh.backfill_wikidata_genres(fetch=lambda p, i: calls.append(i) or [], pause=0), 0)
        self.assertEqual(calls, [])                                    # Hintergrundlauf auch nicht
        fresh.wikidata_pause_until = 0
        self.assertEqual(self.restart().wikidata_pause_until, 0)

    def test_stored_pause_never_longer_than_a_day(self):
        with _db(self.path) as c:
            catalog.set_state(c, catalog_service.Service.WIKIDATA_PAUSE_KEY, time.time() + 30 * 86400)
        self.assertLessEqual(self.restart().wikidata_pause_until, time.time() + 86400 + 5)

    def test_parallel_run_stops_when_other_got_429(self):
        # Knopf und Hintergrundlauf 8 s auseinander: bekam der eine 429, fragt der andere vor dem nächsten Stapel nicht mehr
        calls = []

        def fetch(prop, ids):
            calls.append(prop);self.service.wikidata_pause_until = time.time() + 3600
            return []
        with _db(self.path) as c:
            c.execute("DELETE FROM catalog_state WHERE key='wikidata_genre_tried'")
        old = __import__('genre_sources').BATCH
        __import__('genre_sources').BATCH = 1
        try:
            self.service.wikidata_pause_until = 0
            self.service.backfill_wikidata_genres(fetch=fetch, pause=0)
        finally:
            __import__('genre_sources').BATCH = old
        self.assertLessEqual(len(calls), 1)


class FormatsNoFilmGenre(_Twin):
    def set_episode_genres(self, genres):
        wid = self.ids['Aber bitte mit Sahne! – Billy Kuckuck']
        self.c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,))
        for g in genres:
            self.c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))

    def test_formats_dropped(self):
        self.set_episode_genres(['Drama', 'Miniserie', 'Seifenoper'])
        self.assertEqual(catalog.film_episode_genres(self.c)[:2], (1, 1))
        self.assertEqual(self.genres('Billy Kuckuck - Aber bitte mit Sahne'), {'Drama'})

    def test_only_formats_leave_film_without_genre(self):
        self.set_episode_genres(['Seifenoper'])
        catalog.film_episode_genres(self.c)
        self.assertEqual(self.genres('Billy Kuckuck - Aber bitte mit Sahne'), set())

    def test_genres_from_0_6_273_are_cleaned(self):
        film = self.ids['Billy Kuckuck - Aber bitte mit Sahne']
        other = self.ids['Billy Kuckuck - Ganz anders']
        for wid, genres, source in ((film, ['Miniserie', 'Seifenoper'], catalog.FILM_EPISODE_SOURCE),
                                    (other, ['Seifenoper'], 'IMDb Offline')):          # echte Quelle bleibt unberührt
            m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
            m.update(genres=genres, genre_source=source)
            self.c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
            for g in genres:
                self.c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
        self.set_episode_genres(['Miniserie'])
        catalog.film_episode_genres(self.c)
        self.assertEqual(self.genres('Billy Kuckuck - Aber bitte mit Sahne'), set())
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (film,)).fetchone()[0])
        self.assertNotIn('genre_source', m)
        self.assertEqual(self.genres('Billy Kuckuck - Ganz anders'), {'Seifenoper'})


class RuntimeHint(unittest.TestCase):
    row = _Third.row

    def tile(self, rows):
        return [r for r in lokal.group_versions(rows) if len(r.get('versions') or []) > 1]

    def test_dalmatians(self):
        rows = [self.row(1, '/m/101 Dalmatiner (1980)/101 Dalmatiner (1980) 1080p.mkv', tt='tt0115433', minutes=103, title='101 Dalmatiner'),
                self.row(2, '/m/101 Dalmatiner (1980)/101 Dalmatiner (1980) 720p.mp4', tt='tt0115433', minutes=103, title='101 Dalmatiner'),
                self.row(3, '/m/101 Dalmatiner (1980)/101 Dalmatiner (1980).avi', tt='tt0115433', minutes=79, title='101 Dalmatiner')]
        tiles = self.tile(rows)
        self.assertEqual(len(tiles), 1)
        t = tiles[0]
        self.assertEqual(len(t['versions']), 3)                       # Kachel unverändert
        self.assertIn('79 min statt 103 min', t['runtime_hint'])
        self.assertIn('ändert nichts', t['runtime_hint'])
        self.assertIn('NFO-Kennung', t['runtime_hint'])
        self.assertEqual([(v['id'], v['runtime_off']) for v in t['versions'] if v.get('runtime_off')], [(rows[2]['id'], 'nfo')])
        self.assertEqual({r['imdb_id'] for r in rows}, {'tt0115433'})   # Kennung unverändert

    def test_without_own_nfo_id_neutral(self):
        # Mac-Befund 0.6.274: Shining 120/144 – die abweichende Datei hat keine eigene NFO-Kennung
        rows = [self.row(1, '/m/X (1980)/X (1980) 1080p.mkv', minutes=144),
                self.row(2, '/m/X (1980)/X (1980) 720p.mkv', minutes=120, nfo=False)]
        rows[1]['tmdb_id'] = ''
        t = [r for r in lokal.group_versions(rows) if r.get('runtime_hint')]
        self.assertEqual(len(t), 1)
        self.assertIn('andere Schnittfassung', t[0]['runtime_hint'])
        self.assertNotIn('NFO-Kennung', t[0]['runtime_hint'])
        self.assertEqual({v.get('runtime_off') for v in t[0]['versions']}, {None, 'cut'})

    def test_small_differences_and_editions_quiet(self):
        rows = [self.row(1, '/m/X (1980)/X (1980) 1080p.mkv', minutes=124),
                self.row(2, '/m/X (1980)/X (1980) 720p.mkv', minutes=128)]
        self.assertFalse(self.tile(rows)[0].get('runtime_hint'))
        rows = [self.row(1, '/m/X (1980)/X (1980) 1080p.mkv', minutes=124),
                self.row(2, '/m/X (1980)/X (1980) Extended 1080p.mkv', minutes=146)]
        for t in self.tile(rows):
            self.assertFalse(t.get('runtime_hint'))

    def test_portal_title_passes_hint(self):
        src = (ROOT / 'portal_title.py').read_text(encoding='utf-8')
        self.assertIn("m['runtime_hint']", src)
        self.assertIn("'runtime_off'", src)
        js = (ROOT / 'web' / 'portal_title.js').read_text(encoding='utf-8')
        self.assertIn('m.runtime_hint', js)
        self.assertIn('runtime_hint', (ROOT / 'web' / 'unified_catalog.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
