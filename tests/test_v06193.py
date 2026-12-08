"""0.6.193 – Diagnose Air 30.11.2026 nachmittags (berichte/diagnose-2026-11-30-nachmittag-06189-air-lokal.md):
L1 Ordner, die während eines Einlesens gespeichert werden, warteten 6 h; L2 Folgen ohne „S01E02“ wurden Filme;
L3 keine Zahlen für Lokale Medien im Dashboard; L4 Fortschritt/Diagnose; L5 Abgleich 9,4 Titel/min; L6 Zeitgrenze."""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import local_titles  # noqa: E402
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import planner  # noqa: E402
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
sys.path.insert(0, str(ROOT / 'tests'))
import test_v06177  # noqa: E402

REIHE_ROWS = {
    'basics': [
        'tt300\ttvSeries\tFrischer Wind\tFrischer Wind\t0\t2025\t\\N\t90\tDrama',
        'tt301\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2025\t\\N\t\\N\tDrama',
        'tt310\ttvSeries\tStudio 6\tStudio 6\t0\t2019\t\\N\t90\tCrime',
        'tt311\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2019\t\\N\t\\N\tCrime',
        'tt320\ttvSeries\tSherlock\tSherlock\t0\t2010\t2017\t88\tCrime',
        'tt321\ttvEpisode\tA Study in Pink\tA Study in Pink\t0\t2010\t\\N\t88\tCrime',
        'tt330\ttvMiniSeries\tDas letzte Problem\tThe Final Problem\t0\t2026\t\\N\t\\N\tCrime',
        'tt331\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2026\t\\N\t\\N\tCrime',
        'tt340\ttvSeries\tEdgar Wallace\tThe Edgar Wallace Mystery Theatre\t0\t1959\t1965\t60\tCrime',
        'tt341\ttvEpisode\tClue of the Twisted Candle\tClue of the Twisted Candle\t0\t1960\t\\N\t60\tCrime',
        'tt350\tmovie\tDer Zinker\tDer Zinker\t0\t1963\t\\N\t89\tCrime',
        'tt360\ttvSeries\tLargo Winch\tLargo Winch\t0\t2001\t\\N\t50\tAction',
        'tt361\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2001\t\\N\t\\N\tAction',
        'tt370\ttvSeries\tHomo Sapiens\tHomo sapiens\t0\t1997\t\\N\t50\tDocumentary',
        'tt371\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t1997\t\\N\t\\N\tDocumentary',
        'tt380\ttvMiniSeries\tSteve McQueen\tSteve McQueen\t0\t\\N\t\\N\t\\N\tDocumentary',
        'tt381\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t\\N\t\\N\t\\N\tDocumentary',
        'tt390\ttvSeries\tSherlock\tSherlock\t0\t1984\t\\N\t\\N\tCrime',
        'tt391\ttvSeries\tSherlock\tSherlock\t0\t2002\t\\N\t\\N\tCrime',
    ],
    'episode': ['tt301\ttt300\t1\t1', 'tt311\ttt310\t1\t1', 'tt321\ttt320\t1\t1', 'tt331\ttt330\t1\t1',
                'tt341\ttt340\t1\t1', 'tt361\ttt360\t1\t1', 'tt371\ttt370\t1\t1',
                'tt3021\ttt300\t1\t2', 'tt3221\ttt320\t1\t2', 'tt3811\ttt380\t1\t1'],
}

MOVIE_NFO = '<movie><title>Das Boot</title><year>1981</year><uniqueid type="imdb">tt0082096</uniqueid></movie>'


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'share';self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4);patch.start();self.addCleanup(patch.stop)
        self.addCleanup(local_titles.invalidate)
        lokal._AGAIN = False

    def video(self, rel):
        p = self.share / rel;p.parent.mkdir(parents=True, exist_ok=True);p.write_bytes(b'video');return p

    def text(self, rel, value):
        p = self.share / rel;p.parent.mkdir(parents=True, exist_ok=True);p.write_text(value, encoding='utf-8');return p


class LooseEpisodes(Base):
    """L2"""

    def test_season_folder_names(self):
        p = lokal.parse_name('/x/Serien-1/Tatort/Staffel 2/01 - Mord.mkv')
        self.assertEqual((p['kind'], p['show'], p['season'], p['episode'], p['title']), ('episode', 'Tatort', 2, 1, 'Mord'))
        p = lokal.parse_name('/x/Serien-1/Tatort/Staffel 2/Folge 2.mkv')
        self.assertEqual((p['kind'], p['show'], p['season'], p['episode']), ('episode', 'Tatort', 2, 2))
        p = lokal.parse_name('/x/Serien/Heidi (2015)/Season 1/Episode 03 - Die Alm.mp4')
        self.assertEqual((p['show'], p['season'], p['episode'], p['title']), ('Heidi', 1, 3, 'Die Alm'))
        p = lokal.parse_name('/x/Serien/Heidi/S2/Der Besuch.mkv')
        self.assertEqual((p['kind'], p['season'], p['episode'], p['title']), ('episode', 2, None, 'Der Besuch'))
        # unverändert: SxxEyy, Filme
        self.assertEqual(lokal.parse_name('/x/Serien/Babylon Berlin/Staffel 1/Babylon.Berlin.S01E02.mkv')['episode'], 2)
        self.assertEqual(lokal.parse_name('/x/Movie-1/Das Boot (1981)/Das.Boot.1981.mkv')['kind'], 'movie')
        self.assertEqual(lokal.parse_name('/x/Movie-1/2012 (2009).mkv')['kind'], 'movie')

    def test_tvshow_nfo_and_movie_nfo(self):
        self.text('Serien/Pumuckl/tvshow.nfo', '<tvshow><title>Meister Eder und sein Pumuckl</title><year>1982</year></tvshow>')
        ep = self.video('Serien/Pumuckl/05 Das Spielzeugauto.mkv')
        info = lokal.describe(str(ep), False)
        self.assertEqual((info['kind'], info['show'], info['episode'], info['title']),
                         ('episode', 'Meister Eder und sein Pumuckl', 5, 'Das Spielzeugauto'))
        film = self.video('Serien/Extras/Staffel 1/Der Film.mkv')
        self.text('Serien/Extras/Staffel 1/Der Film.nfo', '<movie><title>Der Film</title><year>2001</year></movie>')
        self.assertEqual(lokal.describe(str(film), False)['kind'], 'movie')       # <movie>-NFO gilt

    def test_scan_turns_old_movies_into_episodes(self):
        self.video('Serien/Tatort/Staffel 2/01 - Mord.mkv');self.video('Serien/Tatort/Staffel 2/02 - Totschlag.mkv')
        lokal.set_dirs(str(self.root), str(self.share))
        with mock.patch.object(lokal, 'DESCRIBE_VERSION', '6189'), mock.patch.object(lokal, 'parse_name',
                lambda path: {'kind': 'movie', 'title': Path(path).stem, 'year': None}):
            lokal.scan(str(self.root))
        self.assertEqual(lokal.state(str(self.root))['movies'], 2)
        lokal.scan(str(self.root))                      # neue Beschreibungsversion liest alles neu
        s = lokal.state(str(self.root))
        self.assertEqual((s['movies'], s['series'], s['episodes']), (0, 1, 2))


class FoldersAddedWhileScanning(Base):
    """L1"""

    def test_request_during_run_scans_again(self):
        calls = []

        def fake(root):
            calls.append(lokal.dirs(root))
            if len(calls) == 1:
                lokal.set_dirs(root, '\n'.join(lokal.dirs(root) + [str(self.share / 'Serien-1')]))
                self.assertFalse(lokal.start_sync(root))          # läuft: vorgemerkt
                self.assertTrue(lokal.state(root)['queued'])
            return [{'folder': f, 'reachable': True, 'new': 1, 'changed': 0, 'gone': 0, 'files': 1} for f in lokal.dirs(root)]
        (self.share / 'Movie-1').mkdir();(self.share / 'Serien-1').mkdir()
        lokal.set_dirs(str(self.root), str(self.share / 'Movie-1'))
        lokal._ACTIVE = True
        with mock.patch.object(lokal, 'scan', fake), mock.patch('kids_catalog.invalidate'):
            lokal._run(str(self.root))
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(calls[1]), 2)
        self.assertFalse(lokal._ACTIVE or lokal._AGAIN)

    def test_seven_folders_in_quick_succession(self):
        names = ['Movie-1', 'Movie-2', 'Movie-3', 'Movie-4', 'Serien-1', 'Serien-2', 'Serien-3']
        for n in names:
            self.video(n + '/Titel %s (2001).mkv' % n[-1])
        added = []
        with mock.patch('kids_catalog.invalidate'):
            for n in names:
                added.append(str(self.share / n))
                lokal.set_dirs(str(self.root), '\n'.join(added))
                lokal.start_sync(str(self.root))
                time.sleep(0.01)
            for _ in range(500):
                if not lokal._ACTIVE:
                    break
                time.sleep(0.02)
        s = lokal.state(str(self.root))
        self.assertFalse(s['running'])
        self.assertEqual(sorted(f['folder'] for f in s['folders'] if not f.get('pending')), sorted(added))
        self.assertEqual(s['movies'], 7)

    def test_never_scanned_folder_does_not_wait_for_rhythm(self):
        self.video('A/Film (2001).mkv');(self.share / 'B').mkdir()
        lokal.set_dirs(str(self.root), str(self.share / 'A'))
        lokal.scan(str(self.root))
        self.assertFalse(lokal.should_sync(str(self.root)))      # nächstes Einlesen in 6 h
        lokal.set_dirs(str(self.root), '%s\n%s' % (self.share / 'A', self.share / 'B'))
        self.assertTrue(lokal.should_sync(str(self.root)))
        lokal.set_rhythm(str(self.root), 0)                       # auch „nur von Hand“: einmal einlesen
        self.assertTrue(lokal.should_sync(str(self.root)))


class TimeLimit(Base):
    """L6"""

    def test_incomplete_continues_after_ten_minutes(self):
        self.video('A/Eins (2001).mkv');self.video('A/Zwei (2002).mkv');self.video('A/Drei (2003).mkv')
        lokal.set_dirs(str(self.root), str(self.share / 'A'))
        clock = {'t': 0.0}
        real = lokal.describe

        def slow(path, single):
            clock['t'] += 1000.0                                  # jede NFO „dauert“ 1.000 s
            return real(path, single)
        with mock.patch.object(lokal.time, 'monotonic', lambda: clock['t']):
            summary = lokal.scan(str(self.root), seconds=1500, describe_fn=slow)
        self.assertTrue(summary[0].get('incomplete'))
        self.assertEqual(summary[0]['files'], 2)
        s = lokal.state(str(self.root))
        self.assertEqual(s['movies'], 2)                          # Gelesenes bleibt
        self.assertLess(s['next_attempt'] - time.time(), lokal.AGAIN_SECONDS + 5)
        lokal.scan(str(self.root))
        self.assertEqual(lokal.state(str(self.root))['movies'], 3)


class Matching(Base):
    """L3/L5"""

    def setUp(self):
        super().setUp()
        self.video('Filme/Das Boot (1981)/Das.Boot.1981.mkv');self.text('Filme/Das Boot (1981)/Das.Boot.1981.nfo', MOVIE_NFO)
        self.video('Filme/Weg (2001).mkv')
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        try:
            self.ids = {r['title']: r['id'] for r in db.execute("SELECT id,title FROM lokal_items WHERE kind='movie'")}
        finally:
            db.close()

    def test_nfo_imdb_number_without_online_lookup(self):
        def archive(tconst, row):
            return {'title': 'Das Boot', 'kind': 'movie', 'year': 1981, 'provider': 'IMDb Offline', 'reference_id': tconst,
                    'genres': ['Drama'], 'genre_source': 'IMDb Offline', 'similarity': 1.0, 'confidence': 'high',
                    'year_mismatch': False, 'episode_verified': False, 'runtime_agrees': False, 'runtime_mismatch': False,
                    'reason': 'IMDb-Nummer aus der NFO-Datei', 'season': None, 'episode': None, 'poster': '', 'episode_reference_id': None}
        with mock.patch('core.candidates', side_effect=AssertionError('online')):
            result = lokal_enrichment.enrich(str(self.root), self.ids['Das Boot'], {}, archive=archive)
        self.assertTrue(result['offline_only'])
        self.assertEqual(result['status'], 'candidate')
        self.assertIn('tt0082096', json.dumps(result))

    def test_gone_titles_are_not_checked_and_not_counted(self):
        (self.share / 'Filme/Weg (2001).mkv').unlink()
        lokal.scan(str(self.root))
        self.assertNotIn(self.ids['Weg'], lokal_enrichment.pending(str(self.root), limit=10))
        self.assertEqual(lokal_enrichment.metrics(str(self.root))['listed'], 1)

    def test_diagnosis_section(self):
        d = lokal_enrichment.diagnosis(str(self.root))
        self.assertEqual(d['reference_by_kind']['movie/nfo'], {'unchecked': 1})
        self.assertIn('movie_like_episode', d['patterns'])
        self.assertEqual(d['state']['movies'], 2)

    def test_planner_pause(self):
        job = planner.EnrichJob('lokal', lambda root, limit=20: ['a', 'b'], lambda root, item, s: {'offline_only': True}, gap=2.0)
        p = planner.Planner(str(self.root), lambda: {}, threading.Lock(), threading.Event(), enrichment=[job],
                            events=lambda *a, **k: None, errors=lambda *a, **k: None)
        self.assertLessEqual(p.enrich_step(job, {}, time.time()), 0.3 * 4)
        job.enrich = lambda root, item, s: {'status': 'candidate'}
        self.assertEqual(p.enrich_step(job, {}, time.time()) % 2.0, 0)


class ReiheMisses(unittest.TestCase):
    """Mac-Prüfung 0.6.192 (BEFUND-06192, 2): Fehlgriffe der ungeprüften Reihenfilme als feste Fälle."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in REIHE_ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hit(self, title, minutes, topic='Filme im Ersten'):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive), mock.patch('diagnostics.event') as ev:
            out = catalog.reihe_episode({'kind': 'movie', 'title': title, 'year': None},
                                        {'title': title, 'topic': topic, 'duration': minutes * 60, 'timestamp': 1795100000})
        return out, (ev.call_args[1].get('why') if ev.call_args else None)

    def test_topic_names_the_reihe(self):
        self.assertIsNotNone(self.hit('Frischer Wind (1) – Schule am Meer', 88)[0])           # ohne Thema: Paar mehrdeutig
        self.assertEqual(self.hit('Frischer Wind (1) – Schule am Meer', 88, 'Schule am Meer'), (None, 'thema_andere_reihe'))
        self.assertEqual(self.hit('Studio 6 – Ein Fall für Annika Bengtzon', 90, 'Ein Fall für Annika Bengtzon'), (None, 'thema_andere_reihe'))
        (meta, cand), _ = self.hit('Sherlock – Das letzte Problem', 88, 'Sherlock')
        self.assertEqual(cand['reference_id'], 'tt320')

    def test_one_episode_is_no_reihe(self):
        self.assertEqual(self.hit('Steve McQueen – Król luzu', 77, 'Kino – Mistrzowie kina'), (None, 'reihe_eine_folge'))

    def test_film_title_is_no_reihe(self):
        # 0.6.322: „Edgar Wallace:“ fällt schon im Suchtitel weg – es entsteht gar kein Paar Reihe/Folge mehr (Ergebnis wie zuvor: kein Reihenfilm)
        self.assertEqual(self.hit('Edgar Wallace: Der Zinker', 89), (None, None))
        self.assertIsNone(self.hit('Largo Winch: Die Burma Verschwörung – Spielfilm', 114)[0])
        self.assertIsNone(self.hit('Homo Sapiens – Dokumentarfilm von Nikolaus Geyrhalter', 94)[0])

    def test_requeue_multipart_unknown(self):
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_diagnosis_fixes import database
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, title, kind, state in (('w1', 'Das weiße Haus am Rhein (2/2)', 'unknown', 'review'),
                                                ('w2', 'Die Dasslers (1/2)', 'unknown', 'review'),
                                                ('w3', 'Tagesschau', 'unknown', 'review'),
                                                ('w4', 'Die Dasslers (2/2)', 'unknown', 'matched')):
                    c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', (wid, title, kind, '{}', state))
                self.assertEqual(sorted(catalog.multipart_unknown_v06193_works(c)), ['w1', 'w2'])


class Wiring(unittest.TestCase):
    def test_dashboard(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('lokal_platform()]', src)
        self.assertIn("'lokal':lambda:lokal_enrichment.diagnosis(ROOT)", src)
        self.assertIn('lokal_enrichment.enrich,gap=2.0)', src)
        js = (ROOT / 'web/unified_catalog.js').read_text(encoding='utf-8')
        self.assertIn("lokal:'lokal-scan'", js)
        self.assertNotIn("source==='lokal' || $('discover')?.hidden", js)
        svc = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(svc.count('self.requeue_multipart_unknown()'), 2)
        self.assertIn("'multipart_unknown_v06194'", svc)                     # 0.6.194: noch einmal, jetzt mit Regel
        self.assertIn("catalog.unknown_multipart(m,entry['source'])", svc)
        self.assertIn("hit=catalog.miniseries_part(dict(m,kind='movie'),entry['source'])", svc)
        self.assertTrue(catalog.unknown_multipart({'title': 'x'}, {'title': 'Das weiße Haus am Rhein (2/2)', 'duration': 5400}))
        self.assertFalse(catalog.unknown_multipart({'title': 'x'}, {'title': 'Das weiße Haus am Rhein (2/2)', 'duration': 1500}))
        self.assertFalse(catalog.unknown_multipart({'title': 'x'}, {'title': 'Tagesschau', 'duration': 5400}))
        js = (ROOT / 'web/unified_catalog.js').read_text(encoding='utf-8')
        self.assertIn("window.api('lokal-platform')", js)
        self.assertIn("@ROUTES.get('/api/lokal-platform')", src)


if __name__ == '__main__':
    unittest.main()
