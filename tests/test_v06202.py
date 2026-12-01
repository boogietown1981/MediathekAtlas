"""0.6.202 – Mac-Prüfung 0.6.201: Weiterschauen speicherte je Datei – nach zwei Fassungen standen zwei Einträge „Paddington (2014)“.
Fassungen eines lokalen Films sind ein Eintrag, die zuletzt gesehene führt (HTTP-Weg: tests/browser/lokal_versions.cjs)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import watch_state  # noqa: E402


def entry(key, at):
    return {'key': key, 'title': 'Paddington', 'watched_at': at}


class CollapseVersions(unittest.TestCase):
    def test_one_entry_per_film(self):
        view = {'continue': [entry('lokal:b', 20), entry('job:x', 15), entry('lokal:a', 10), entry('lokal:c', 5)],
                'progress': {'lokal:a': {'pos': 176, 'at': 10000}, 'lokal:b': {'pos': 70, 'at': 20000}, 'lokal:c': {'pos': 3, 'at': 5000}}}
        out = watch_state.collapse_versions(view, {'b': 'a'})
        self.assertEqual([e['key'] for e in out['continue']], ['lokal:b', 'job:x', 'lokal:c'])
        self.assertEqual(out['progress']['lokal:a']['pos'], 70)          # Kachel zeigt die zuletzt gesehene Fassung

    def test_without_groups_unchanged(self):
        view = {'continue': [entry('lokal:a', 1), entry('lokal:b', 2)], 'progress': {}}
        self.assertEqual(len(watch_state.collapse_versions(view, {})['continue']), 2)


if __name__ == '__main__':
    unittest.main()


sys.path.insert(0, str(ROOT / 'tests'))
import test_v06198 as _t98  # noqa: E402
import catalog  # noqa: E402
import version  # noqa: E402


class TopicTiles(unittest.TestCase):
    """0.6.202 (Probe 06198 nach 0.6.200, 378 Doppelkacheln): hält die kleinere Kennung nur bestätigte Folgen (In aller
    Freundschaft ARD 69, Pfefferkörner ARD 1), behält sie Kennung, Staffel und Folge, steht aber in der Kachel der führenden."""
    setUp = _t98.TopicMajority.setUp
    tearDown = _t98.TopicMajority.tearDown
    add = _t98.TopicMajority.add
    idents = _t98.TopicMajority.idents
    ident = staticmethod(_t98.ident)

    def tiles(self, c):
        tiles = catalog.topic_tile_moves(c)
        return catalog.apply_topic_tiles(c, tiles)

    def shows(self, c, ids):
        return {r[0] for r in c.execute('SELECT show_key FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    def test_in_aller_freundschaft_sender_and_imdb_episodes_join_tvdb_tile(self):
        tvdb = self.ident('TVDB', '147521', 'In aller Freundschaft', 1998)
        ard = self.ident('ARD Mediathek', 'Y3JpZDovL21kci', 'In aller Freundschaft')
        imdb = self.ident('IMDb Offline', 'tt0178142', 'In aller Freundschaft', 1999)  # anderes Jahr = eigene Kachel
        with self.db() as c:
            host = self.add(c, tvdb, 20, 'In aller Freundschaft') + self.add(c, tvdb, 10, 'In aller Freundschaft', state='matched', verified=True)
            guests = self.add(c, ard, 6, 'In aller Freundschaft', state='matched', verified=True)
            guests += self.add(c, imdb, 2, 'In aller Freundschaft', state='matched', verified=True)
            self.assertEqual(catalog.topic_majority_moves(c), [])
            self.assertEqual(self.tiles(c), 8)
            self.assertEqual(self.shows(c, host + guests), {catalog.showkey(tvdb)})
            # Kennung, Staffel und Folge bleiben
            self.assertEqual(self.idents(c, guests[:6]), {('ARD Mediathek', 'Y3JpZDovL21kci')})
            self.assertEqual(self.idents(c, guests[6:]), {('IMDb Offline', 'tt0178142')})
            self.assertEqual(self.tiles(c), 0)          # zweiter Lauf ändert nichts

    def test_pfefferkoerner_single_sender_episode_joins_imdb_tile(self):
        imdb = self.ident('IMDb Offline', 'tt0280289', 'Die Pfefferkörner', 1999)
        ard = self.ident('ARD Mediathek', 'pfeffer', 'Die Pfefferkörner')
        with self.db() as c:
            self.add(c, imdb, 20, 'Die Pfefferkörner')
            self.add(c, imdb, 5, 'Die Pfefferkörner', state='matched', verified=True)
            guest = self.add(c, ard, 1, 'Die Pfefferkörner', state='matched', verified=True)
            self.assertEqual(self.tiles(c), 1)
            self.assertEqual(self.shows(c, guest), {catalog.showkey(imdb)})
            self.assertEqual(self.idents(c, guest), {('ARD Mediathek', 'pfeffer')})

    def test_left_alone(self):
        with self.db() as c:
            # Datenbank-Reihen verschiedener Jahre (Kulturzeit IMDb 1995 / TVDB 2023 mit einer bestätigten Folge)
            self.add(c, self.ident('IMDb Offline', 'tt0284746', 'Kulturzeit', 1995), 30, 'Kulturzeit')
            self.add(c, self.ident('TVDB', '445718', 'Kulturzeit', 2023), 1, 'Kulturzeit', state='matched', verified=True)
            # keine klare Mehrheit (Die jungen Ärzte TVDB 328 / IMDb 147 bestätigt)
            title = 'In aller Freundschaft - Die jungen Ärzte'
            self.add(c, self.ident('TVDB', '291180', title, 2015), 20, title)
            self.add(c, self.ident('TVDB', '291180', title, 2015), 10, title, state='matched', verified=True)
            self.add(c, self.ident('IMDb Offline', 'tt3833900', title, 2015), 14, title, state='matched', verified=True)
            # zwei Einträge derselben Datenbank
            self.add(c, self.ident('IMDb Offline', 'tt0', 'Heidi', 2014), 20, 'Heidi')
            self.add(c, self.ident('IMDb Offline', 'tt9', 'Heidi', 2015), 2, 'Heidi', state='matched', verified=True)
            # anderes Thema
            self.add(c, self.ident('IMDb Offline', 'tt7', 'Reporter', 2019), 20, 'Reporter')
            self.add(c, self.ident('ARD Mediathek', 'funk-rep', 'Reporter'), 2, 'reporter (funk)', state='matched', verified=True)
            # zu kleine führende Kennung
            self.add(c, self.ident('IMDb Offline', 'tt5', 'Kleinkram', 2019), 4, 'Kleinkram')
            self.add(c, self.ident('ARD Mediathek', 'klein', 'Kleinkram'), 1, 'Kleinkram', state='matched', verified=True)
            self.assertEqual(catalog.topic_tile_moves(c), [])

    def test_guest_does_not_push_its_identity_onto_the_hosts(self):
        imdb = self.ident('IMDb Offline', 'tt0280289', 'Die Pfefferkörner', 1999)
        ard = self.ident('ARD Mediathek', 'pfeffer', 'Die Pfefferkörner')
        host = catalog.showkey(imdb)
        self.assertTrue(catalog.tile_guest(host, ard, dict(ard, episode=4)))
        self.assertFalse(catalog.tile_guest(host, ard, imdb))                       # neue Kennung: wie bisher weitergeben
        self.assertFalse(catalog.tile_guest(catalog.showkey(ard), ard, ard))         # eigene Kachel
        self.assertFalse(catalog.tile_guest(host, dict(ard, reference_id=''), dict(ard, reference_id='')))
        self.assertFalse(catalog.tile_guest('', ard, ard))
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("catalog.tile_guest(row['show_key'],catalog.row_meta(row),recognized)", src)
        self.assertIn('catalog.topic_tile_moves(c)', src)

    def test_propagation_skipped_for_guest(self):
        """Ende zu Ende über store_outcome: eine erneut erkannte Gast-Folge bleibt in der Kachel und ändert die Gastgeber nicht."""
        import catalog_service
        imdb = self.ident('IMDb Offline', 'tt0280289', 'Die Pfefferkörner', 1999)
        ard = self.ident('ARD Mediathek', 'pfeffer', 'Die Pfefferkörner')
        with self.db() as c:
            hosts = self.add(c, imdb, 20, 'Die Pfefferkörner')
            self.add(c, imdb, 5, 'Die Pfefferkörner', state='matched', verified=True)
            guest = self.add(c, ard, 1, 'Die Pfefferkörner', state='matched', verified=True)
            self.tiles(c)
            row = c.execute('SELECT * FROM works WHERE id=?', guest).fetchone()
            svc = catalog_service.Service.__new__(catalog_service.Service)
            svc.settings = lambda: {'complete_series': False}
            recognized = dict(json.loads(row['meta']), kind='series')
            entry = {'source': {'topic': 'Die Pfefferkörner'}}
            svc.store_outcome(c, row, entry, json.loads(row['meta']), recognized, recognized, {}, 'matched')
            self.assertEqual(self.idents(c, hosts), {('IMDb Offline', 'tt0280289')})
            self.assertEqual(self.shows(c, guest), {catalog.showkey(imdb)})


    def test_sender_episode_not_into_unconfirmed_database_tile(self):
        """Mac-Probe 06202 (2): ZDF „Heureka“ (aktuell, 1 bestätigte Folge) → IMDb „Heureka!“ 1986–1991 mit 21 ungeprüften Werken."""
        imdb = self.ident('IMDb Offline', 'tt11800448', 'Heureka', 1986)
        zdf = self.ident('ZDF Mediathek', 'heureka-100', 'Heureka')
        with self.db() as c:
            self.add(c, imdb, 21, 'Heureka')
            self.add(c, zdf, 1, 'Heureka', state='matched', verified=True)
            self.assertEqual(catalog.topic_tile_moves(c), [])


    def test_handwerkskunst_no_tile_into_smaller_name_twin(self):
        """BEFUND-06202 Weg B: Thema „Handwerkskunst“ – TMDB führt (ARD trat bei); Thema „Handwerkskunst!“ – ARD führt dort mit 60.
        Bestätigte IMDb/TVDB-Folgen dürfen nicht in die kleinere ARD-Kachel neben der großen TMDB-Kachel."""
        with self.db() as c:
            self.add(c, self.ident('TMDB', '223270', 'Handwerkskunst', 2015), 492, 'Handwerkskunst')
            self.add(c, self.ident('TMDB', '223270', 'Handwerkskunst', 2015), 10, 'Handwerkskunst', state='matched', verified=True)
            self.add(c, self.ident('ARD Mediathek', 'swr-hwk', 'Handwerkskunst!'), 60, 'Handwerkskunst!')
            self.add(c, self.ident('TVDB', '321511', 'Handwerkskunst!', 2016), 4, 'Handwerkskunst!', state='matched', verified=True)
            self.add(c, self.ident('IMDb Offline', 'tt5516814', 'Handwerkskunst!', 2015), 3, 'Handwerkskunst!', state='matched', verified=True)
            self.assertEqual(catalog.topic_tile_moves(c), [])


class TopicTilesAtIdle(unittest.TestCase):
    def test_idle_pass_moves_tiles_and_reports(self):
        import tempfile, threading, types
        from unittest import mock
        import catalog_service, diagnostics, imdb_archive
        from test_diagnosis_fixes import database
        imdb = _t98.ident('IMDb Offline', 'tt0280289', 'Die Pfefferkörner', 1999)
        ard = _t98.ident('ARD Mediathek', 'pfeffer', 'Die Pfefferkörner')
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: True)
        events = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive), \
                mock.patch.object(diagnostics, 'event', lambda name, **kw: events.append((name, kw))):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i in range(12):
                    m = dict(imdb, episode_title='I%d' % i)
                    c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                              ('i%d' % i, m['title'], 'series', json.dumps(m), 'matched' if i < 3 else 'identified', catalog.showkey(m), 'Die Pfefferkörner'))
                m = dict(ard, episode_title='A', episode_verified=True, season=1, episode=1)
                c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                          ('a', m['title'], 'series', json.dumps(m), 'matched', catalog.showkey(m), 'Die Pfefferkörner'))
            svc = catalog_service.Service(db, lambda: {}, threading.Event(), Path(tmp))
            with db() as c:
                catalog.set_state(c, 'topic_majority_idle_at', 1e9 - 60)   # 0.6.201 lief eben im Leerlauf (Weg A, BEFUND-06202)
            svc.topic_majority_idle(now=1e9)                                 # 0.6.203: der erste Leerlauf nach dem Update läuft
            with db() as c:
                self.assertEqual({r[0] for r in c.execute('SELECT show_key FROM works')}, {catalog.showkey(imdb)})
                self.assertEqual(json.loads(c.execute("SELECT meta FROM works WHERE id='a'").fetchone()[0])['provider'], 'ARD Mediathek')
            self.assertIn('catalog_topic_tiles_joined', [n for n, _ in events])
            with db() as c:
                self.assertTrue(catalog.get_state(c, 'topic_tiles_'+version.VERSION, False))
                c.execute("UPDATE works SET show_key='x' WHERE id='a'")
            svc.topic_majority_idle(now=1e9 + 60)                            # danach wieder höchstens alle 6 Stunden
            with db() as c:
                self.assertEqual(c.execute("SELECT show_key FROM works WHERE id='a'").fetchone()[0], 'x')


class ReiheBothReadings(unittest.TestCase):
    """0.6.202 (Probe 06198 B, thema_andere_reihe): „Brokenwood - Mord in Neuseeland: Im Freien Fall“ unter Thema „Brokenwood –
    Mord in Neuseeland“ – dieselbe Reihe auch unter „Brokenwood“ gefunden; die Lesart, die das Thema nennt, gilt."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from unittest import mock
        import imdb_archive, test_v06177
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        rows['basics'] += ['tt400\ttvSeries\tBrokenwood\tThe Brokenwood Mysteries\t0\t2014\t\\N\t90\tCrime',
                           'tt401\ttvEpisode\tBlackwater\tBlackwater\t0\t2014\t\\N\t90\tCrime',
                           'tt402\ttvEpisode\tSix Feet Under\tSix Feet Under\t0\t2014\t\\N\t90\tCrime']
        rows['episode'] = rows.get('episode', []) + ['tt401\ttt400\t1\t1', 'tt402\ttt400\t1\t2']
        rows['akas'] = rows.get('akas', []) + ['tt400\t2\tBrokenwood - Mord in Neuseeland\tDE\tde\t\\N\t\\N\t0']
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hit(self, title, minutes, topic):
        from unittest import mock
        import imdb_archive
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive), mock.patch('diagnostics.event') as ev:
            out = catalog.reihe_episode({'kind': 'movie', 'title': title, 'year': None},
                                        {'title': title, 'topic': topic, 'duration': minutes * 60, 'timestamp': 1795100000})
        return out, (ev.call_args[1].get('why') if ev.call_args else None)

    def test_brokenwood(self):
        (meta, cand), why = self.hit('Brokenwood - Mord in Neuseeland: Im Freien Fall', 92, 'Brokenwood – Mord in Neuseeland')
        self.assertEqual(cand['reference_id'], 'tt400')
        self.assertEqual(meta['episode_title'], 'Im Freien Fall')
        self.assertFalse(cand['episode_verified'])
        # 0.6.203 (BEFUND-06202): eine Kachel mit den übrigen „Brokenwood“-Reihenfilmen – gleicher Reihenname wie über „Brokenwood“
        (meta2, cand2), _ = self.hit('Brokenwood – Blutiges Pink', 88, 'Krimis')
        self.assertEqual(cand['title'], cand2['title'])
        self.assertEqual(catalog.showkey(dict(cand, kind='series')), catalog.showkey(dict(cand2, kind='series')))



BACKSTAGE_ROWS = {
    'basics': ['tt390\ttvSeries\tBackstage\tBackstage\t0\t1999\t2000\t30\tDocumentary']
              + ['tt39%02d\ttvEpisode\tEpisode #1.%d\tEpisode #1.%d\t0\t1999\t\\N\t\\N\tDocumentary' % (i, i, i) for i in range(1, 30)]
              + ['tt591\ttvSeries\tAlte Wache\tAlte Wache\t0\t1980\t1991\t45\tCrime',
                 'tt5911\ttvEpisode\tDer Brand\tDer Brand\t0\t1980\t\\N\t45\tCrime',
                 'tt5912\ttvEpisode\tDie Flut\tDie Flut\t0\t1980\t\\N\t45\tCrime'],
    'episode': ['tt39%02d\ttt390\t1\t%d' % (i, i) for i in range(1, 30)] + ['tt5911\ttt591\t1\t1', 'tt5912\ttt591\t1\t2'],
}


class PlaceholderEpisodes(unittest.TestCase):
    """Mac-Probe 06202 (1): ZDF-Making-ofs „Backstage“ (S1E26) waren als IMDb „Backstage“ 1999–2000 „Episode #1.26“ bestätigt;
    die ZDF-Folge zog deshalb in diese Kachel. Platzhalter-Folgen einer seit über 15 Jahren beendeten Reihe bestätigen nichts."""

    @classmethod
    def setUpClass(cls):
        import tempfile
        from unittest import mock
        import test_v06177
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in BACKSTAGE_ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def episode(self, series, title, s, e, year):
        import calendar
        row = {'title': title, 'topic': title, 'duration': 1800, 'timestamp': calendar.timegm((year, 6, 1, 0, 0, 0))}
        meta = {'kind': 'series', 'title': title, 'season': s, 'episode': e, 'episode_title': 'Dr. Nice: Von Weihnachten und Wasserski'}
        return self.archive._episode(row, meta, series, title)

    def test_backstage_number_alone_confirms_nothing(self):
        self.assertFalse(self.episode('tt390', 'Backstage', 1, 26, 2025).get('episode_verified'))
        self.assertTrue(self.archive.stale_placeholder_series('tt390', year=2025))

    def test_counter_checks(self):
        # innerhalb von 15 Jahren nach dem Ende: wie bisher über die Nummer
        self.assertTrue(self.episode('tt390', 'Backstage', 1, 26, 2010).get('episode_verified'))
        # echte Folgentitel: wie bisher über die Nummer, auch Jahrzehnte später
        self.assertTrue(self.episode('tt591', 'Alte Wache', 1, 2, 2025).get('episode_verified'))
        self.assertFalse(self.archive.stale_placeholder_series('tt591', year=2025))

    def test_tiles_and_requeue(self):
        from unittest import mock
        import imdb_archive, tempfile, calendar
        from test_diagnosis_fixes import database
        imdb = _t98.ident('IMDb Offline', 'tt390', 'Backstage', 1999)
        zdf = _t98.ident('ZDF Mediathek', 'backstage-154', 'Backstage')
        alte = _t98.ident('IMDb Offline', 'tt591', 'Alte Wache', 1980)
        stamp = calendar.timegm((2025, 6, 1, 0, 0, 0))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                n = 0
                for meta, count, state, ep in ((imdb, 24, 'matched', 'tt39%02d'), (zdf, 1, 'matched', None), (imdb, 6, 'identified', None),
                                               (alte, 6, 'matched', 'tt591%d')):
                    for i in range(count):
                        n += 1
                        m = dict(meta, episode_title='F%d' % n, episode_verified=state == 'matched', season=1, episode=i + 1,
                                 episode_reference_id=(ep % (i % 2 + 1 if ep.startswith('tt591') else i + 1)) if ep else None)
                        c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                                  ('w%03d' % n, m['title'], 'series', json.dumps(m), state, catalog.showkey(m), meta['title']))
                        c.execute('INSERT INTO offers(id,work_id,payload) VALUES(?,?,?)', ('o%03d' % n, 'w%03d' % n, json.dumps({'timestamp': stamp})))
                self.assertEqual(catalog.topic_tile_moves(c), [])                 # ZDF-Folge nicht in die Platzhalter-Kachel
                again = catalog.placeholder_v06202_works(c)
                self.assertEqual(len(again), 24)                                  # nur die Backstage-Platzhalter, nicht Alte Wache
                self.assertTrue(all(int(w[1:]) <= 24 for w in again))
                # 0.6.203: Neubeginn von den Senderdaten, Vorlage der Platzhalter-Reihe weg
                c.execute("INSERT INTO series_templates VALUES(?,?,?,?)", (catalog.key('Backstage'), 'IMDb Offline', 'tt390', json.dumps(imdb)))
                c.execute("UPDATE offers SET payload=? WHERE work_id='w001'", (json.dumps({'timestamp': stamp, 'title': 'Backstage: Die Bergretter', 'topic': 'Backstage', 'channel': 'ZDF'}),))
                done = catalog.reseed_placeholder_works(c, again)
                self.assertEqual(sorted(done), sorted(again))
                m = json.loads(c.execute("SELECT meta FROM works WHERE id='w001'").fetchone()[0])
                self.assertNotEqual(m.get('reference_id'), 'tt390')
                self.assertEqual(c.execute("SELECT state FROM works WHERE id='w001'").fetchone()[0], 'pending')
                self.assertEqual(c.execute('SELECT COUNT(*) FROM series_templates').fetchone()[0], 0)
                # Alte Wache (echte Folgentitel) unberührt
                self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE state='matched' AND json_extract(meta,'$.reference_id')='tt591'").fetchone()[0], 6)
                # die Platzhalter-Reihe führt keine Sendung mehr (zählt wie ohne Folgen)
                self.assertTrue(catalog._no_episodes_check()({'provider': 'IMDb Offline', 'reference_id': 'tt390'}))
                self.assertFalse(catalog._no_episodes_check()({'provider': 'IMDb Offline', 'reference_id': 'tt591'}))


class PlaceholderAllPaths(PlaceholderEpisodes):
    """0.6.203 (BEFUND-06202, Weg 0.6.183 → 0.6.202): die Werke tragen schon die IMDb-Serienkennung; die Folgensuche
    (episode_evidence) bestätigte „Episode #1.n“ weiter. Jeder Weg, jede Angabe."""

    def evidence(self, meta, row):
        return self.archive.episode_evidence(row, dict({'kind': 'series', 'title': 'Backstage', 'year': 1999,
                                                         'provider': 'IMDb Offline', 'reference_id': 'tt390'}, **meta))['candidates']

    def test_episode_queue_variants(self):
        import calendar
        now = calendar.timegm((2025, 6, 1, 0, 0, 0))
        variants = [
            ({'season': 1, 'episode': 18}, {'title': 'Backstage', 'topic': 'Backstage', 'timestamp': now}),
            ({'season': 1, 'episode': 18}, {'title': 'Backstage', 'topic': 'Backstage'}),                    # ohne Sendezeit
            ({'episode_title': 'Episode #1.18'}, {'title': 'Backstage - Episode #1.18', 'topic': 'Backstage', 'timestamp': now}),
            ({'episode_title': 'Folge 18'}, {'title': 'Backstage: Folge 18', 'topic': 'Backstage', 'timestamp': now}),
            ({'episode': 18}, {'title': 'Backstage (18)', 'topic': 'Backstage', 'timestamp': now}),
        ]
        for meta, row in variants:
            with self.subTest(meta=meta, row=row):
                self.assertEqual([c for c in self.evidence(meta, row) if c.get('episode_verified')], [])

    def test_real_titles_still_found_without_timestamp(self):
        out = self.archive.episode_evidence({'title': 'Alte Wache', 'topic': 'Alte Wache'},
                                            {'kind': 'series', 'title': 'Alte Wache', 'year': 1980, 'provider': 'IMDb Offline',
                                             'reference_id': 'tt591', 'season': 1, 'episode': 2})['candidates']
        self.assertEqual(out[0]['episode_reference_id'], 'tt5912')


class IdentityTiles(unittest.TestCase):
    """0.6.204 (BEFUND-06203): „Brokenwood“ 31 (Reihenfilme) und „Brokenwood – Mord in Neuseeland“ 6 (ältere Serienwerke aus
    Senderangaben), beide IMDb tt3640276 – eine Kennung, eine Kachel. Gegenproben: Staffel-Kacheln, Sender-Kennungen, fremde
    Namen, Gäste in fremder Kachel (kein Pendeln mit der Kachel-Regel)."""
    setUp = _t98.TopicMajority.setUp
    tearDown = _t98.TopicMajority.tearDown
    add = _t98.TopicMajority.add
    ident = staticmethod(_t98.ident)

    def run_pass(self, c):
        a = catalog.apply_topic_tiles(c, catalog.topic_tile_moves(c))
        b = catalog.apply_topic_tiles(c, catalog.identity_tile_moves(c))
        return a, b

    def shows(self, c, ids):
        return {r[0] for r in c.execute('SELECT show_key FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    def test_brokenwood_one_tile(self):
        reihe = self.ident('IMDb Offline', 'tt3640276', 'Brokenwood', 2014, reihe_episode=True, series_film=1)
        older = self.ident('IMDb Offline', 'tt3640276', 'Brokenwood - Mord in Neuseeland', 2014)
        with self.db() as c:
            big = self.add(c, reihe, 30, 'Filme im Ersten') + self.add(c, reihe, 1, 'Krimis')
            small = self.add(c, older, 6, 'Brokenwood - Mord in Neuseeland')
            self.assertEqual(self.run_pass(c), (0, 6))
            self.assertEqual(self.shows(c, big + small), {catalog.showkey(reihe)})
            # Kennung, Titel und Folge der Werke bleiben
            self.assertEqual({json.loads(r[0])['title'] for r in c.execute('SELECT meta FROM works WHERE id IN (%s)' % ','.join('?' * 6), small)},
                             {'Brokenwood - Mord in Neuseeland'})
            self.assertEqual(self.run_pass(c), (0, 0))                     # zweiter Lauf: nichts

    def test_left_apart(self):
        with self.db() as c:
            # Staffel-Kacheln derselben Kennung
            self.add(c, self.ident('IMDb Offline', 'tt2724814', 'Die Biene Maja', 2012), 20, 'Die Biene Maja')
            self.add(c, self.ident('IMDb Offline', 'tt2724814', 'Die Biene Maja Staffel 2', 2012), 5, 'Die Biene Maja')
            # Sender-Kennung mit zwei Namen
            self.add(c, self.ident('ARD Mediathek', 'abc', 'Tatort'), 20, 'Tatort')
            self.add(c, self.ident('ARD Mediathek', 'abc', 'Tatort Kinder'), 3, 'Tatort')
            # Namen ohne Bezug (Erkennungsfehler, keine Sendung)
            self.add(c, self.ident('IMDb Offline', 'tt0390683', 'Backstage', 1999), 20, 'Backstage')
            self.add(c, self.ident('IMDb Offline', 'tt0390683', 'Making of Bergretter', 1999), 3, 'Bergretter')
            self.assertEqual(catalog.identity_tile_moves(c), [])

    def test_guests_do_not_swing(self):
        """Pfefferkörner: ARD-Gast in der IMDb-Kachel; eine Datenbank-Kennung als Gast (IAF: IMDb 2 in der TVDB-Kachel) mit
        eigener kleiner Kachel woanders – zwei Läufe, danach still."""
        tvdb = self.ident('TVDB', '147521', 'In aller Freundschaft', 1998)
        imdb = self.ident('IMDb Offline', 'tt0178142', 'In aller Freundschaft', 1999)
        with self.db() as c:
            self.add(c, tvdb, 20, 'In aller Freundschaft') + self.add(c, tvdb, 10, 'In aller Freundschaft', state='matched', verified=True)
            guests = self.add(c, imdb, 2, 'In aller Freundschaft', state='matched', verified=True)
            other = self.add(c, imdb, 1, 'Serien im Ersten', state='matched', verified=True)
            first = self.run_pass(c)
            self.assertEqual(self.shows(c, guests), {catalog.showkey(tvdb)})
            self.assertEqual(self.run_pass(c), (0, 0))
            self.assertEqual(self.run_pass(c), (0, 0))
            self.assertEqual(first[0], 2)
