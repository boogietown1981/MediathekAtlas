"""0.6.282 – BEFUND-06281 H1–H4 und Folgensuche über die Folgenlisten von TVDB/TMDB (Björn 7.12., Probe 06281).

H1 Titelform „4. Die Kriegerin“ / „Überleben · Krieg der Träume“ / „(Hörfassung)“, H2/H3 Anzeige und Rückfrage (Oberfläche),
H4 Gründe ohne Sendungsnamen; db_episodes: ruhende Folgen einer erkannten Serie über die Folgenliste ihrer Kennung, nur bei
eindeutigem eigenem Folgentitel, Staffel/Nummer, passender Laufzeit und ohne andere Folge unter derselben Nummer."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06265 import _db  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
GUIDE = [{'season': 1, 'episode': 4, 'title': 'Die Kriegerin'}, {'season': 2, 'episode': 1, 'title': 'Überleben'},
         {'season': 1, 'episode': 2, 'title': 'Der Fall'}, {'season': 1, 'episode': 3, 'title': 'Doppelt'},
         {'season': 2, 'episode': 3, 'title': 'Doppelt'}]


class TitleForm(unittest.TestCase):
    def hit(self, title):
        return fs.title_hit(GUIDE, title, 'Krieg der Träume')

    def test_variants(self):
        self.assertEqual(self.hit('4. Die Kriegerin')[0]['episode'], 4)
        self.assertEqual(self.hit('Überleben · Krieg der Träume')[0]['season'], 2)
        self.assertEqual(self.hit('Der Fall (Hörfassung)')[0]['episode'], 2)
        self.assertEqual(self.hit('Der Fall (Audiodeskription)')[0]['episode'], 2)

    def test_doubtful_stays_open(self):
        self.assertEqual(self.hit('5. Die Kriegerin'), (None, 'Nummer im Titel weicht ab'))
        self.assertEqual(self.hit('Doppelt (Hörfassung)'), (None, 'Titel mehrdeutig'))
        self.assertEqual(self.hit('Ganz anders · Krieg der Träume'), (None, 'Titel nicht im Episodenführer'))
        self.assertEqual(self.hit('Krieg der Träume'), (None, 'kein eigener Folgentitel'))
        self.assertEqual(self.hit('1. FC Köln')[1], 'Titel nicht im Episodenführer')

    def test_exact_title_first(self):
        guide = GUIDE + [{'season': 3, 'episode': 9, 'title': '4. Die Kriegerin'}]
        self.assertEqual(fs.title_hit(guide, '4. Die Kriegerin', 'X')[0]['season'], 3)


LIST = [{'season': 3, 'episode': 1, 'title': 'Eins', 'runtime': 45, 'date': ''},
        {'season': 3, 'episode': 2, 'title': 'Zwei', 'runtime': 45, 'date': ''},
        {'season': 3, 'episode': 3, 'title': 'Drei', 'runtime': 45, 'date': ''},
        {'season': 3, 'episode': 4, 'title': 'Vier', 'runtime': 90, 'date': ''},
        {'season': 3, 'episode': 5, 'title': 'Fünf', 'runtime': 45, 'date': ''}]


class DbEpisodes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        self.settings = {'tvdb': 'k', 'tmdb': 'k'}
        with _db(self.path) as c:
            catalog.initialize(c)
            for wid, title in (('a1', 'Eins'), ('a2', 'Zwei · Die Serie'), ('a3', 'Vier'), ('a4', 'Folge 7'), ('a5', 'Unbekannt')):
                self.work(c, wid, 'Die Serie', title, 'TVDB', '4711')
            for wid, title in (('i1', 'Eins'), ('i2', 'Zwei'), ('i3', 'Drei')):
                self.work(c, wid, 'Die Doku', title, 'IMDb Offline', 'tt0000001', outcome='no_imdb_episodes')
        self.svc = catalog_service.Service(self.db, lambda: self.settings, threading.Event(), self.root)
        self.svc.DB_RETRY_WAIT = 0     # 0.6.304: Wiederholung nach Netzfehler ohne Wartezeit im Test
        self.calls = []

    def db(self):
        return _db(self.path)

    def work(self, c, wid, show, title, provider, ref, outcome='unresolved', duration=2700):
        meta = {'title': show, 'kind': 'series', 'provider': provider, 'reference_id': ref, 'episode_verified': False}
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'identified',?)",
                  (wid, show, 'series', None, show.lower(), json.dumps(meta), show))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(
            {'title': title, 'channel': 'ZDF', 'timestamp': 1700000000, 'duration': duration, 'topic': show}), None, 1, 0))
        c.execute("INSERT OR REPLACE INTO episode_queue VALUES(?,?,?,?,?)", (wid, time.time() + 30 * 86400, 3, outcome, 1))

    def fetch(self, provider, ref):
        self.calls.append((provider, ref))
        return list(LIST), True

    def find(self, imdb):
        self.calls.append(('find', imdb))
        return '999'

    def state(self, offer):
        with self.db() as c:
            st, meta = c.execute("SELECT w.state,w.meta FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id=?", (offer,)).fetchone()
        return st, json.loads(meta)

    def test_confirms_only_unique_titles_with_runtime(self):
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out['shows'], 2)
        self.assertEqual(out['confirmed'], 5)          # a1, a2 (· Reihe abgetrennt); i1–i3 über TMDB find
        st, m = self.state('o-a1')
        self.assertEqual((st, m['season'], m['episode'], m['episode_match']), ('matched', 3, 1, 'tvdb'))
        self.assertEqual(m['reason'], catalog.DB_EPISODE_SOURCE['tvdb'])
        self.assertEqual(m['db_before'], {'episode_verified': False})
        self.assertEqual(self.state('o-a2')[1]['episode'], 2)
        self.assertEqual(self.state('o-a3')[0], 'identified')     # 45 min gegen 90 min Liste
        self.assertEqual(self.state('o-a4')[0], 'identified')     # kein eigener Folgentitel
        self.assertEqual(self.state('o-a5')[0], 'identified')
        st, m = self.state('o-i1')
        self.assertEqual((st, m['episode_match'], m['episode_list_ref'], m['provider'], m['reference_id']),
                         ('matched', 'tmdb_find', '999', 'IMDb Offline', 'tt0000001'))
        self.assertEqual(out.get('Laufzeit passt nicht'), 1)
        self.assertEqual(out.get('kein eigener Folgentitel'), 1)
        self.assertIn(('TVDB', '4711'), self.calls)
        self.assertIn(('find', 'tt0000001'), self.calls)
        with self.db() as c:
            stats = catalog.get_state(c, 'db_episode_stats')
        self.assertEqual((stats['shows'], stats['confirmed']), (2, 5))
        self.assertEqual(stats['by_provider']['tmdb_find'], [3, 3])
        # in der Frist kein zweiter Abruf
        self.calls.clear()
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))
        self.assertEqual(self.calls, [])

    def test_conflict_with_other_episode_under_same_number(self):
        with self.db() as c:
            self.work(c, 'b1', 'Die Serie', 'Etwas anderes', 'TVDB', '4711')
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='b1'").fetchone()[0])
            catalog.save_metadata(c, 'b1', dict(meta, season=3, episode=1, episode_verified=True, episode_title='Etwas anderes',
                                                state='auto_matched'), 'matched')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out.get('andere Folge unter dieser Nummer'), 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')

    def test_incomplete_list_confirms_nothing(self):
        out = self.svc.db_episodes_hourly(force=True, fetch=lambda p, r: (list(LIST), False), find=lambda i: '')
        self.assertEqual(out['confirmed'], 0)
        with self.db() as c:
            checked = catalog.get_state(c, 'db_episode_checked')
        self.assertEqual(checked['TVDB:4711'][1], 'unvollständig')
        self.assertEqual(checked['IMDb Offline:tt0000001'][1], 'keine Folgenliste')

    def test_provider_error_stops_without_marking(self):
        def broken(p, r):
            raise ValueError('Dienst antwortet mit HTTP 503')
        out = self.svc.db_episodes_hourly(force=True, fetch=broken, find=self.find)
        self.assertEqual(out['shows'], 0)
        with self.db() as c:
            self.assertEqual(catalog.get_state(c, 'db_episode_checked', {}), {})

    def test_switches_and_keys(self):
        self.settings = {'tvdb': 'k', 'tmdb': 'k', 'db_episodes': False}
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))
        self.settings = {'tvdb': 'k', 'tmdb': 'k', 'auto_metadata': False}
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))
        self.settings = {}
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))
        self.assertEqual(self.calls, [])
        self.settings = {'tvdb': 'k'}                   # ohne TMDB-Schlüssel nur die TVDB-Sendung
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out['shows'], 1)
        self.assertNotIn(('find', 'tt0000001'), self.calls)

    def test_daily_cap(self):
        with self.db() as c:
            catalog.set_state(c, 'db_episode_day', {time.strftime('%Y-%m-%d'): catalog.DB_EPISODE_SHOWS_PER_DAY})
        self.assertIsNone(self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find))
        self.assertEqual(self.calls, [])


class Ui(unittest.TestCase):
    def test_strings(self):
        js = (ROOT / 'web' / 'app.js').read_text()
        self.assertIn("confirm('Testlauf beenden und '", js)                     # H3
        self.assertNotIn('mismatch_start||0', js)                                 # H2
        self.assertIn("db_episodes:$('db_episodes').checked", js)
        html = (ROOT / 'web' / 'index.html').read_text()
        self.assertIn('id="db_episodes" checked', html)
        src = (ROOT / 'server.py').read_text()
        self.assertIn("'db_episodes':True", src)
        svc = (ROOT / 'catalog_service.py').read_text()
        self.assertIn("re.split(r'[:(]|\\d',str(why),maxsplit=1)[0]", svc)          # H4


class ReasonWithoutName(unittest.TestCase):
    def test_h4(self):
        from test_v06279_fs import Flow
        from test_v06265 import Opener, series_html
        flow = Flow('setUp');flow.setUp()
        opener = Opener({'/in-aller-freundschaft': series_html('Ganz andere Reihe', ['Arztserie'], 1998, 'Das Erste')})
        flow.svc.fs_episodes_hourly(force=True, opener=opener)
        with flow.db() as c:
            t = catalog.fs_episode_trial(c)
        flow.doCleanups()
        self.assertNotIn('Ganz andere', json.dumps(t, ensure_ascii=False))
        self.assertTrue(any(k.startswith('Sendung: ') for k in t['reasons']), t['reasons'])


if __name__ == '__main__':
    unittest.main()
