"""0.6.350. (1) PROBE-06350-ARTE-FASSUNGEN: eine offene ARTE-Sprachfassung übernimmt die Kennung der erkannten Fassung mit
gleicher Programmnummer – nur bei einhelliger Kennung, gleicher Länge, reinem Werk; keine Reihen-Kennung an „-000“ ohne
bestätigte Folge. (2) BEFUND-06349 H1: „seit“ und Stufe der YouTube-Pause beginnen nach einer ruhigen Zeit von vorn."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import download_retry  # noqa: E402
import youtube_downloads as yd  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

FILM = {'title': 'Z', 'kind': 'movie', 'year': 1969, 'provider': 'IMDb Offline', 'reference_id': 'tt0065234', 'state': 'auto_matched', 'genres': ['Thriller']}


class ArteSiblings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        self.n = 0
        with self.db() as c:
            catalog.initialize(c)

    def add(self, c, title, channel, number, minutes=121, state='retry', meta=None, topic='Kino', site=True, kind=None):
        self.n += 1
        url = 'https://example.org/v%d.mp4' % self.n
        o = {'title': title, 'topic': topic, 'duration': minutes * 60, 'channel': channel, 'description': 'x' * 80 + str(self.n),
             'url_video': url, 'timestamp': 1782086400 + self.n}
        if site:o['url_website'] = 'https://www.arte.tv/%s/videos/%s-A/titel/' % (channel[-2:].lower(), number)
        catalog.ingest(c, [o])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        if meta:
            c.execute('UPDATE works SET title=?,kind=?,meta=?,state=? WHERE id=?', (meta['title'], meta['kind'], json.dumps(meta), state, wid))
        else:
            c.execute('UPDATE works SET state=?,attempts=3,next_try=9e9 WHERE id=?', (state, wid))
            if kind:c.execute('UPDATE works SET kind=? WHERE id=?', (kind, wid))
        return wid

    def where(self, c, url_n):
        row = c.execute("SELECT w.meta,w.state FROM offers o JOIN works w ON w.id=o.work_id WHERE json_extract(o.payload,'$.url_video')=?",
                        ('https://example.org/v%d.mp4' % url_n,)).fetchone()
        return json.loads(row[0]).get('reference_id'), row[1]

    def test_open_version_takes_the_identity(self):
        with self.db() as c:
            self.add(c, 'Z - Anatomie eines politischen Mordes', 'ARTE.DE', '033128-000', state='matched', meta=FILM)     # v1
            self.add(c, 'Z (mit Untertitel)', 'ARTE.FR', '033128-000')                                                    # v2
            self.add(c, 'Z', 'ARTE.FR', '033128-000', state='review')                                                     # v3
            plan = catalog.arte_sibling_plan(c)
            self.assertEqual(len(plan['adopt']), 2)
            events = []
            self.assertEqual(catalog.adopt_arte_siblings(c, lambda name, **kw: events.append((name, kw))), 2)
            self.assertEqual([self.where(c, n) for n in (1, 2, 3)], [('tt0065234', 'matched')] * 3)
            self.assertEqual(events[0][0], 'catalog_arte_siblings_adopted')
            self.assertEqual(catalog.adopt_arte_siblings(c), 0)                                                           # nichts mehr offen
            m = json.loads(c.execute("SELECT w.meta FROM works w WHERE json_extract(w.meta,'$.reference_id')='tt0065234'").fetchone()[0])
            self.assertNotEqual(m.get('state'), 'user_confirmed')

    def test_guards(self):
        with self.db() as c:
            # andere Länge (Trailer/Ausschnitt)
            self.add(c, 'Aelita', 'ARTE.DE', '009357-000', minutes=113, state='matched', meta=dict(FILM, title='Aelita', reference_id='tt0014646'))
            short = self.add(c, 'Aelita, reine de Mars', 'ARTE.FR', '009357-000', minutes=3)
            # zwei erkannte Fassungen mit verschiedenen Kennungen
            self.add(c, 'Red River', 'ARTE.EN', '111111-000', state='matched', meta=dict(FILM, title='Red River', reference_id='tt1498568'))
            self.add(c, 'Río Rojo', 'ARTE.ES', '111111-000', state='matched', meta=dict(FILM, title='Río Rojo', reference_id='tt27172727'))
            clash = self.add(c, 'Roter Fluss', 'ARTE.DE', '111111-000')
            # Reihen-Kennung an einer Nummer -000 ohne bestätigte Folge („Kino+“ an einem Spielfilm)
            self.add(c, 'Père Ubu', 'ARTE.DE', '222222-000', state='identified',
                     meta={'title': 'Kino+', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt14622282', 'state': 'work_identified'})
            reihe = self.add(c, 'Père Ubu (VO)', 'ARTE.FR', '222222-000')
            # andere Folge derselben Reihe: andere Nummer
            self.add(c, 'Loulou (3/10)', 'ARTE.DE', '081791-003', minutes=5, state='matched',
                     meta={'title': 'Loulou', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '333843', 'season': 2, 'episode': 3, 'episode_verified': True})
            other = self.add(c, 'Loulou (4/10)', 'ARTE.FR', '081791-004', minutes=5)
            # von Hand bestätigt offen gibt es nicht; ohne Adresse keine Nummer
            self.add(c, 'Ohne Adresse', 'ARTE.DE', '333333-000', state='matched', meta=dict(FILM, title='Ohne Adresse', reference_id='tt5'), site=False)
            nosite = self.add(c, 'Sans adresse', 'ARTE.FR', '333333-000', site=False)
            # fremder Sender mit ähnlicher Adresse zählt nicht
            self.add(c, 'ZDF-Film', 'ARTE.DE', '444444-000', state='matched', meta=dict(FILM, title='ZDF-Film', reference_id='tt6'))
            zdf = self.add(c, 'ZDF-Film', 'ZDF', '444444-000')
            plan = catalog.arte_sibling_plan(c)
            self.assertEqual(plan['adopt'], [])
            self.assertEqual((plan['length'], plan['clash'], plan['reihe']), (1, 1, 1))
            self.assertEqual(catalog.adopt_arte_siblings(c), 0)
            for wid in (short, clash, reihe, other, nosite, zdf):
                self.assertEqual(c.execute('SELECT state FROM works WHERE id=?', (wid,)).fetchone()[0], 'retry')

    def test_mixed_work_and_episode(self):
        with self.db() as c:
            ep = {'title': 'Loulou', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '333843', 'season': 2, 'episode': 3, 'episode_verified': True, 'state': 'auto_matched'}
            self.add(c, 'Loulou - Staffel 2 (3/10) - Die Taufe', 'ARTE.DE', '081791-003', minutes=5, state='matched', meta=ep, topic='Loulou')      # v1
            self.add(c, 'Loulou - Saison 2 (3/10) - Le baptême', 'ARTE.FR', '081791-003', minutes=5, topic='Loulou')                               # v2
            # gemischtes Werk: ein zweites Angebot mit anderer Nummer im selben offenen Werk
            self.add(c, 'Film A', 'ARTE.DE', '555555-000', state='matched', meta=dict(FILM, title='Film A', reference_id='tt7'))                    # v3
            mixed = self.add(c, 'Film A (VF)', 'ARTE.FR', '555555-000')                                                                            # v4
            extra = self.add(c, 'Film B', 'ARTE.FR', '666666-000')                                                                                 # v5
            c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (mixed, extra))
            plan = catalog.arte_sibling_plan(c)
            self.assertEqual(len(plan['adopt']), 1);self.assertEqual(plan['mixed'], 1)
            catalog.adopt_arte_siblings(c)
            ref, state = self.where(c, 2)
            self.assertEqual((ref, state), ('333843', 'matched'))
            self.assertEqual(c.execute('SELECT state FROM works WHERE id=?', (mixed,)).fetchone()[0], 'retry')

    def test_series_keeps_the_show_key_of_the_recognised_work(self):
        # 0.6.351 (BEFUND-06350 H1): die Reihe steht unter einem anderen Schlüssel als showkey(meta) – der bleibt
        with self.db() as c:
            ep = {'title': 'Agree to Disagree', 'kind': 'series', 'year': 2021, 'provider': 'TMDB', 'reference_id': '325208', 'season': 2, 'episode': 2,
                  'episode_verified': True, 'state': 'auto_matched'}
            donor = self.add(c, 'Agree to Disagree! - Folge 2', 'ARTE.DE', '118858-003', minutes=30, state='matched', meta=ep, topic='Agree to Disagree!')
            c.execute("UPDATE works SET show_key='reihe-schluessel',title='Agree to Disagree!' WHERE id=?", (donor,))
            self.add(c, 'Les questions qui fâchent - 2', 'ARTE.FR', '118858-003', minutes=30, topic='Les questions qui fâchent')
            und = {'title': 'Kurzschluss', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '77', 'state': 'work_identified'}
            d2 = self.add(c, 'Kurzschluss - Ausgabe 20', 'ARTE.DE', '128693-020', minutes=50, state='identified', meta=und, topic='Kurzschluss')
            c.execute("UPDATE works SET show_key='kurz-schluessel' WHERE id=?", (d2,))
            self.add(c, 'Court-circuit 20', 'ARTE.FR', '128693-020', minutes=50, topic='Court-circuit')
            self.assertEqual(catalog.adopt_arte_siblings(c), 2)
            self.assertEqual(c.execute("SELECT DISTINCT show_key,title FROM works WHERE json_extract(meta,'$.reference_id')='325208'").fetchall()[0][:],
                             ('reihe-schluessel', 'Agree to Disagree!'))
            self.assertEqual([r[0] for r in c.execute("SELECT show_key FROM works WHERE json_extract(meta,'$.reference_id')='77'")], ['kurz-schluessel'] * 2)

    def test_foreign_identity_is_not_passed_on_and_run_is_wired(self):
        with self.db() as c:
            bad = {'title': 'Découverte', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt4651048', 'season': 1, 'episode': 2, 'episode_verified': True}
            self.add(c, 'Découverte', 'ARTE.DE', '777777-002', minutes=40, state='matched', meta=bad, topic='Découverte')
            self.add(c, 'Découverte', 'ARTE.FR', '777777-002', minutes=40, topic='Découverte')
            self.assertEqual(catalog.arte_sibling_plan(c)['adopt'], [])
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('self.sender_count_hourly()\n            self.arte_siblings_hourly()', src)


class PauseStartsAfresh(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        download_retry.clear();self.addCleanup(download_retry.clear)

    def hit(self, now, kind='forbidden'):
        return yd.bot_failure(self.root, now=now, refresh=lambda *a: '', kind=kind)

    def test_since_is_the_start_of_the_current_series(self):
        now = 3_000_000.0
        self.hit(now)                                              # ein einzelner 403
        week = now + 7 * 86400
        for i in range(4):
            until, text = self.hit(week + i)
        self.assertEqual(yd.bot_state(self.root)['since'], week)
        self.assertEqual(until, week + 3 + 6 * 3600)

    def test_since_stays_within_a_series_and_across_kinds(self):
        now = 3_000_000.0
        self.hit(now);self.hit(now + 600, kind='bot');self.hit(now + 1200)
        self.assertEqual(yd.bot_state(self.root)['since'], now)

    def test_level_starts_over_after_a_calm_day(self):
        now = 3_000_000.0
        for i in range(4):u1, _ = self.hit(now + i)
        later = u1 + 10
        for i in range(4):u2, _ = self.hit(later + i)
        self.assertEqual(u2, later + 3 + 12 * 3600)                # direkt danach: nächste Stufe
        calm = u2 + 25 * 3600
        for i in range(4):u3, _ = self.hit(calm + i)
        self.assertEqual(u3, calm + 3 + 6 * 3600)                  # nach einem ruhigen Tag wieder 6 h
        self.assertEqual(yd.bot_state(self.root)['since'], calm)


if __name__ == '__main__':
    unittest.main()
