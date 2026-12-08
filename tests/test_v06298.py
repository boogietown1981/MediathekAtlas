"""0.6.298 – Mac 8.12.: (1) Werkel-Ferkel S1E51 gemischt über „Werk und Episode abgeglichen“ – save_metadata führte eine bestätigte
Folge auf jedem Weg mit dem Werk einer anderen Folge zusammen; (2) FS1 „&“ = „und“; (3) FS2 Auswahl über „ohne Treffer“ nur für
episodische Serien."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
import test_v06282  # noqa: E402
from test_v06265 import series_html  # noqa: E402
import test_v06279_fs  # noqa: E402

VERIFIED = {'title': 'Die Serie', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '4711', 'season': 1, 'episode': 51,
            'episode_verified': True, 'state': 'auto_matched', 'episode_title': 'Der Traumberuf'}


class TitlesSame(unittest.TestCase):
    def test_pairs(self):
        same = [('Der Traumberuf (swe', 'Traumberuf'), ('Abgeschnitten (Französisch', 'Abgeschnitten'),
                ('Lawinenhunde (mit Originalton)', 'Lawinenhunde'), ('Willy Brandt', 'Bundeskanzler Willy Brandt'),
                ('4. Die Kriegerin', 'Die Kriegerin'), ('Zwei (Hörfassung', 'Zwei')]
        for a, b in same:
            self.assertTrue(catalog._offer_titles_same(a, b), (a, b))
        for a, b in [('Der Traumberuf', 'Das Feuer'), ('Die Heimkehr', 'Udos Konflikt'), ('Brandt', 'Willy Brandt')]:
            self.assertFalse(catalog._offer_titles_same(a, b), (a, b))


class MergeGuard(test_v06282.DbEpisodes):
    def holder(self, c, offer_title):
        hid = catalog.canonical(VERIFIED)
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'matched',?)",
                  (hid, 'Die Serie', 'series', None, 'die serie', json.dumps(VERIFIED), 'Die Serie'))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-h', hid, json.dumps(
            {'title': offer_title, 'channel': 'ZDF', 'timestamp': 1700000000, 'duration': 2700}), None, 1, 0))
        return hid

    def save(self, wid):
        with self.db() as c:
            return catalog.save_metadata(c, wid, dict(VERIFIED, reason='Werk und Episode abgeglichen'), 'matched')

    def test_other_episode_stays_open(self):
        with self.db() as c:
            hid = self.holder(c, 'Das Feuer')
        dest = self.save('a1')        # Angebot „Eins“
        self.assertEqual(dest, 'a1')
        st, meta = self.state('o-a1')
        self.assertEqual(st, 'identified')
        self.assertFalse(meta['episode_verified'])
        self.assertEqual(meta['reason'], catalog.EPISODE_HOLDER_REASON)
        self.assertIsNone(catalog.canonical(meta))
        with self.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (hid,)).fetchone()[0], 1)

    def test_same_episode_joins(self):
        with self.db() as c:
            hid = self.holder(c, 'Eins (Audiodeskription)')
        self.assertEqual(self.save('a1'), hid)
        self.assertEqual(self.state('o-a1')[0], 'matched')

    def test_holder_without_own_title_joins(self):
        with self.db() as c:
            hid = self.holder(c, 'Die Serie (51)')
        self.assertEqual(self.save('a1'), hid)

    def test_recognition_path(self):
        with self.db() as c:
            hid = self.holder(c, 'Das Feuer')
            row = c.execute('SELECT * FROM works WHERE id=?', ('a1',)).fetchone()
            rec = dict(VERIFIED)
            outcome, dest = self.svc.store_outcome(c, row, {'source': {'title': 'Eins', 'topic': 'Die Serie', 'channel': 'ZDF'}},
                                                   json.loads(row['meta']), rec, rec, {'candidates': [], 'warnings': []}, 'review')
        self.assertEqual((outcome, dest), ('identified', 'a1'))
        self.assertFalse(rec['episode_verified'])
        self.assertEqual(self.state('o-a1')[0], 'identified')
        with self.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (hid,)).fetchone()[0], 1)

    def test_manual_not_blocked(self):
        with self.db() as c:
            hid = self.holder(c, 'Das Feuer')
            self.assertEqual(catalog.save_metadata(c, 'a1', dict(VERIFIED), 'manual'), hid)


class Ampersand(unittest.TestCase):
    def test_judge(self):
        info = fs.parse_series(series_html('Elefant, Tiger und Co.', ['Doku-Soap'], 2003, 'MDR'))
        self.assertTrue(fs.judge(info, 'Elefant, Tiger & Co.', ['MDR'], [2025], need_genre=False)[0])
        self.assertTrue(fs.subtitle_name('Elefant, Tiger und Co. – Neues aus dem Zoo', 'Elefant, Tiger & Co.'))
        self.assertFalse(fs.judge(info, 'Elefant, Tiger', ['MDR'], [2025], need_genre=False)[0])


class Candidates(test_v06282.DbEpisodes):
    def show(self, c, name, titles, duration=1500, genres=(), outcome='unresolved'):
        for i, t in enumerate(titles):
            wid = '%s-%d' % (name, i)
            self.work(c, wid, name, t, 'TVDB', name, outcome=outcome, duration=duration)
            for g in genres:
                c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, g))

    def pick(self):
        with self.db() as c:
            return [x['title'] for x in catalog.fs_episode_candidates(c, 40)]

    def test_unresolved_only_episodic(self):
        with self.db() as c:
            self.show(c, 'Simon', ['Folge %d: Titel %d' % (i, i) for i in range(6)], genres=('Animation',))
            self.show(c, 'Kurz', ['Folge %d' % i for i in range(6)], duration=120)
            self.show(c, 'Ohne Nummer', ['Titel %d' % i for i in range(6)])
            self.show(c, 'Doku-Reihe', ['Folge %d: Titel' % i for i in range(6)], genres=('Dokumentation', 'Geschichte'))
            self.show(c, 'Ruhend', ['Titel %d' % i for i in range(6)], genres=('Dokumentation', 'Geschichte'), outcome='episodes_mismatch')
        got = self.pick()
        self.assertEqual(got[0], 'Ruhend')                 # „Folgen passen nicht“ wie bisher zuerst und ohne Zusatzfilter
        self.assertIn('Simon', got)
        for name in ('Kurz', 'Ohne Nummer', 'Doku-Reihe'):
            self.assertNotIn(name, got)


class SenderNumber(test_v06279_fs.Flow):
    def imdb(self, title):
        with self.db() as c:
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='iaf1'").fetchone()[0])
            c.execute("UPDATE works SET meta=? WHERE id='iaf1'", (json.dumps(dict(meta, provider='IMDb Offline', reference_id='tt0000042')),))
            c.execute("UPDATE offers SET payload=json_set(payload,'$.title',?) WHERE id='o-iaf1'", (title,))

    def test_imdb_sender_number_differs(self):
        self.imdb('Der Unfall (S09/E01)')
        out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertEqual(out['confirmed'], 0)
        self.assertEqual(out.get(catalog.FS_SENDER_NUMBER_REASON), 1)

    def test_tvdb_sender_number_differs(self):
        # 0.6.302 (BEFUND-06298 H1, Siebenstein): auch unter TVDB/TMDB-Kennung bleibt die Folge offen
        with self.db() as c:
            c.execute("UPDATE offers SET payload=json_set(payload,'$.title',?) WHERE id='o-iaf1'", ('Der Unfall (S17/E08)',))
        out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertEqual(out['confirmed'], 0)
        self.assertEqual(out.get(catalog.FS_SENDER_NUMBER_REASON), 1)

    def test_imdb_sender_number_agrees(self):
        self.imdb('Der Unfall (S27/E05)')
        self.assertEqual(self.svc.fs_episodes_hourly(force=True, opener=self.opener())['confirmed'], 1)


import diagnostics  # noqa: E402
import netshares  # noqa: E402
import test_v06214  # noqa: E402


class Redaction(unittest.TestCase):
    def test_counts_kept_keys_hidden(self):
        out = diagnostics.clean({'by_provider': {'tvdb': [10, 3], 'tmdb_find': [2, 0], 'tmdb': 7}, 'tmdb': 'abc123geheim',
                                 'omdb': {'key': 'x'}, 'api_key': 5})
        self.assertEqual(out['by_provider'], {'tvdb': [10, 3], 'tmdb_find': [2, 0], 'tmdb': 7})
        self.assertEqual((out['tmdb'], out['omdb']), ('[REDACTED]', '[REDACTED]'))


class OldLogLines(unittest.TestCase):
    def test_export_blanks_file_names(self):
        rows = [{'event': 'lokal_tracks_checked', 'last_error': 'ffprobe: Ostwind (2017).mp4: Invalid data', 'errors': 1},
                {'event': 'lokal_tracks_checked', 'last_error': 'ffprobe fehlt'},
                {'event': 'anderes', 'text': 'bleibt'}]
        out = diagnostics._export_log('\n'.join(json.dumps(r, ensure_ascii=False) for r in rows).encode()).decode()
        self.assertNotIn('Ostwind', out)
        lines = [json.loads(x) for x in out.split('\n')]
        self.assertEqual(lines[0]['errors'], 1)
        self.assertEqual(lines[1]['last_error'], 'ffprobe fehlt')
        self.assertEqual(lines[2], rows[2])


class AuthPause(test_v06214.Mounting):
    def setUp(self):
        p = mock.patch('netshares.PLATFORM', 'darwin');p.start();self.addCleanup(p.stop)
        super().setUp()
        netshares._AUTH_PAUSE.clear();self.addCleanup(netshares._AUTH_PAUSE.clear)

    def test_rejected_login_pauses_server(self):
        run = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        for share in ('Movie', 'Serien', 'Doku'):
            netshares.mount(self.root, 'nas', share, 'b', runner=run)
        self.mounted.clear()
        bad = test_v06214.Runner({'mount_smbfs': (77, '', 'mount_smbfs: server rejected the connection: Authentication error')})
        out = netshares.ensure(self.root, runner=bad, now=1000)
        self.assertEqual(len([c for c in bad.calls if c[0][0] == 'mount_smbfs']), 1)                              # eine Fehlanmeldung je Runde, nicht drei
        self.assertTrue(all(v.startswith(netshares.AUTH_REASON) for v in out.values()))
        netshares.ensure(self.root, runner=bad, now=1000 + 600)         # 10 min später: Pause (30 min)
        self.assertEqual(len([c for c in bad.calls if c[0][0] == 'mount_smbfs']), 1)
        netshares.ensure(self.root, runner=bad, now=1000 + 1801)        # nach 30 min ein Versuch, dann 60 min Pause
        self.assertEqual(len([c for c in bad.calls if c[0][0] == 'mount_smbfs']), 2)
        netshares.ensure(self.root, runner=bad, now=1000 + 1801 + 3000)
        self.assertEqual(len([c for c in bad.calls if c[0][0] == 'mount_smbfs']), 2)
        netshares.ensure(self.root, runner=bad, now=1000 + 1801 + 3601)
        self.assertEqual(len([c for c in bad.calls if c[0][0] == 'mount_smbfs']), 3)
        # neu anmelden hebt die Pause auf
        netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        self.mounted.clear()
        good = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        out = netshares.ensure(self.root, runner=good, now=1000 + 1801 + 3700)
        self.assertEqual(set(out.values()), {'wieder eingebunden'})

    def test_manual_scan_resumes(self):
        run = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        self.mounted.clear()
        bad = test_v06214.Runner({'mount_smbfs': (77, '', 'Authentication error')})
        netshares.ensure(self.root, runner=bad, now=1000)
        netshares.resume()                                              # „Jetzt einlesen“
        good = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        self.assertEqual(set(netshares.ensure(self.root, runner=good, now=1100).values()), {'wieder eingebunden'})
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        route = src[src.index("@ROUTES.post('/api/lokal-scan')"):][:400]
        self.assertLess(route.index('netshares.resume()'), route.index('lokal.dirs(ROOT)'))   # auch ohne Archivordner

    def test_paused_round_not_logged(self):
        run = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        self.mounted.clear()
        bad = test_v06214.Runner({'mount_smbfs': (77, '', 'Authentication error')})
        with mock.patch.object(netshares, '_event') as ev:
            out = netshares.ensure(self.root, runner=bad, now=1000)
            self.assertEqual(ev.call_count, 1)
            out = netshares.ensure(self.root, runner=bad, now=1600)
            self.assertEqual(ev.call_count, 1)                           # Pause: kein neuer Eintrag
        self.assertIn('Jetzt einlesen', next(iter(out.values())))

    def test_unreachable_not_paused(self):
        run = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        netshares.mount(self.root, 'nas', 'Movie', 'b', runner=run)
        self.mounted.clear()
        down = test_v06214.Runner({'mount_smbfs': (64, '', 'Host is down')})
        netshares.ensure(self.root, runner=down, now=1000)
        netshares.ensure(self.root, runner=down, now=1600)
        self.assertEqual(len(down.calls), 2)


if __name__ == '__main__':
    unittest.main()
