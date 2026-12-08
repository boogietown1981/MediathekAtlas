"""0.6.198 – Probe 06198 am Mac: eine Sendung (gleiches Thema, gleicher Name) – eine Kennung. Ungeprüfte Werke einer schwächeren
Serienkennung treten der führenden bei (Forum am Freitag, NDR Info, Berlin und wir!); bestätigte Folgen, zwei Einträge derselben
Datenbank, Datenbank-Reihen verschiedener Jahre und knappe Mehrheiten bleiben, wie sie sind."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

NO_EPISODES = {'tt1402377', 'tt10959818'}


def ident(provider, ref, title, year=None, **extra):
    return dict({'kind': 'series', 'title': title, 'year': year, 'provider': provider, 'reference_id': ref}, **extra)


class TopicMajority(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: ref not in NO_EPISODES)
        self.patch = mock.patch.object(imdb_archive, 'ACTIVE', archive)
        self.patch.start()
        self.db = database(self.tmp.name)
        with self.db() as c:
            catalog.initialize(c)
        self.n = 0

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def add(self, c, meta, count, topic, state='identified', verified=False):
        ids = []
        for _ in range(count):
            self.n += 1
            wid = 'w%04d' % self.n
            m = dict(meta, episode_title='Folge %d' % self.n, episode_verified=verified,
                     season=1 if verified else None, episode=self.n if verified else None)
            c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                      (wid, m['title'], 'series', m.get('year'), json.dumps(m), state, catalog.showkey(m), topic))
            ids.append(wid)
        return ids

    def heal(self, c):
        moves = catalog.topic_majority_moves(c)
        return catalog.apply_topic_majority(c, moves), moves

    def idents(self, c, ids):
        return {tuple(json.loads(r[0])[k] for k in ('provider', 'reference_id'))
                for r in c.execute('SELECT meta FROM works WHERE id IN (%s)' % ','.join('?' * len(ids)), ids)}

    def test_forum_am_freitag_imdb_without_episodes_joins_confirmed_sender(self):
        zdf = ident('ZDF Mediathek', 'forum-am-freitag-154', 'Forum am Freitag', 2024)
        imdb = ident('IMDb Offline', 'tt1402377', 'Forum am Freitag', 2007)
        with self.db() as c:
            confirmed = self.add(c, zdf, 6, 'Forum am Freitag', state='matched', verified=True)
            moved = self.add(c, imdb, 20, 'Forum am Freitag')           # Mehrheit, aber ohne IMDb-Folgen
            done, _ = self.heal(c)
            self.assertEqual(done, 20)
            self.assertEqual(self.idents(c, moved), {('ZDF Mediathek', 'forum-am-freitag-154')})
            keys = {r[0] for r in c.execute('SELECT show_key FROM works')}
            self.assertEqual(len(keys), 1)                                # eine Kachel
            row = c.execute('SELECT meta,state FROM works WHERE id=?', (confirmed[0],)).fetchone()
            self.assertEqual((row[1], json.loads(row[0])['episode_verified']), ('matched', True))   # bestätigte Folge unberührt
            self.assertEqual(self.heal(c)[0], 0)                          # zweiter Lauf: nichts mehr

    def test_template_of_yielding_identity_goes(self):
        zdf = ident('ZDF Mediathek', 'forum-am-freitag-154', 'Forum am Freitag', 2024)
        imdb = ident('IMDb Offline', 'tt1402377', 'Forum am Freitag', 2007)
        with self.db() as c:
            self.add(c, zdf, 6, 'Forum am Freitag', state='matched', verified=True)
            self.add(c, imdb, 8, 'Forum am Freitag')
            for m in (imdb, zdf):
                c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', (catalog.key('Forum am Freitag'), m['provider'], m['reference_id'], json.dumps(m)))
            self.heal(c)
            left = [r[0] for r in c.execute('SELECT reference FROM series_templates')]
            self.assertEqual(left, ['forum-am-freitag-154'])

    def test_ndr_info_sender_joins_clear_majority(self):
        imdb = ident('IMDb Offline', 'tt5511158', 'NDR Info', 2007)
        ard = ident('ARD Mediathek', 'Y3JpZDovL25kci5kZS80NT', 'NDR Info')
        with self.db() as c:
            self.add(c, imdb, 15, 'NDR Info')
            moved = self.add(c, ard, 4, 'NDR Info')
            self.assertEqual(self.heal(c)[0], 4)
            self.assertEqual(self.idents(c, moved), {('IMDb Offline', 'tt5511158')})

    def test_phoenix_vor_ort_small_imdb_joins_sender(self):
        ard = ident('ARD Mediathek', 'Y3JpZDovL3Bob2VuaXguZG', 'phoenix vor ort')
        imdb = ident('IMDb Offline', 'tt21037466', 'phoenix vor ort', 2022)
        with self.db() as c:
            self.add(c, ard, 30, 'phoenix vor ort')
            moved = self.add(c, imdb, 3, 'phoenix vor ort')
            self.assertEqual(self.heal(c)[0], 3)
            self.assertEqual(self.idents(c, moved), {('ARD Mediathek', 'Y3JpZDovL3Bob2VuaXguZG')})

    def test_berlin_und_wir_sender_and_empty_imdb_join_confirmed_tvdb(self):
        tvdb = ident('TVDB', '335011', 'Berlin und wir!', 2016)
        zdf = ident('ZDF Mediathek', 'berlin-und-wir-118', 'Berlin und wir!')
        imdb = ident('IMDb Offline', 'tt10959818', 'Berlin und wir!', 2016)
        with self.db() as c:
            self.add(c, tvdb, 8, 'Berlin und wir!')
            self.add(c, tvdb, 1, 'Berlin und wir!', state='matched', verified=True)
            moved = self.add(c, zdf, 7, 'Berlin und wir!') + self.add(c, imdb, 3, 'Berlin und wir!')
            self.assertEqual(self.heal(c)[0], 10)
            self.assertEqual(self.idents(c, moved), {('TVDB', '335011')})

    def test_left_alone(self):
        with self.db() as c:
            # zwei Einträge derselben Datenbank (zwei „Heidi“, Jahre nah beieinander)
            self.add(c, ident('IMDb Offline', 'tt0', 'Heidi', 2014), 20, 'Heidi')
            self.add(c, ident('IMDb Offline', 'tt9', 'Heidi', 2015), 2, 'Heidi')
            # Datenbank-Reihen verschiedener Jahre
            self.add(c, ident('IMDb Offline', 'tt5', 'Kulturzeit', 1995), 30, 'Kulturzeit')
            self.add(c, ident('TVDB', '445718', 'Kulturzeit', 2023), 3, 'Kulturzeit')
            # knappe Mehrheit (DER TAG 1.264 / 1.040)
            self.add(c, ident('IMDb Offline', 'tt30028600', 'DER TAG', 2024), 12, 'DER TAG')
            self.add(c, ident('ARD Mediathek', 'Y3Jp', 'DER TAG'), 10, 'DER TAG')
            # anderes Thema
            self.add(c, ident('IMDb Offline', 'tt7', 'Reporter', 2019), 20, 'Reporter')
            self.add(c, ident('ARD Mediathek', 'funk-rep', 'Reporter'), 2, 'reporter (funk)')
            # vom Sender bestätigte Folgen der kleineren Kennung
            self.add(c, ident('IMDb Offline', 'tt0280289', 'Die Pfefferkörner', 1999), 20, 'Die Pfefferkörner')
            self.add(c, ident('ARD Mediathek', 'pfeffer', 'Die Pfefferkörner'), 2, 'Die Pfefferkörner', state='matched', verified=True)
            # zwei bestätigte Datenbank-Reihen mit verschiedenen Jahren: nicht entscheidbar
            self.add(c, ident('TMDB', '311137', 'Die Nordreportage', 2015), 6, 'Die Nordreportage', state='matched', verified=True)
            self.add(c, ident('TVDB', '315502', 'Die Nordreportage', 2009), 2, 'Die Nordreportage', state='matched', verified=True)
            self.add(c, ident('ARD Mediathek', 'nord', 'Die Nordreportage'), 30, 'Die Nordreportage')
            self.assertEqual(self.heal(c), (0, []))

    def test_live_path(self):
        imdb = ident('IMDb Offline', 'tt5511158', 'NDR Info', 2007)
        ard = ident('ARD Mediathek', 'Y3JpZDovL25kci5kZS80NT', 'NDR Info')
        with self.db() as c:
            self.add(c, imdb, 15, 'NDR Info')
            led = catalog.prefer_topic_majority(c, dict(ard, episode_title='Nachrichten'), {'topic': 'NDR Info'})
            self.assertEqual((led['provider'], led['reference_id'], led['episode_verified']), ('IMDb Offline', 'tt5511158', False))
            self.assertIsNone(catalog.prefer_topic_majority(c, imdb, {'topic': 'NDR Info'}))                 # schon führend
            self.assertIsNone(catalog.prefer_topic_majority(c, dict(ard, episode_verified=True), {'topic': 'NDR Info'}))
            self.assertIsNone(catalog.prefer_topic_majority(c, ard, {'topic': 'Anderes'}))

    def test_wired(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("led=catalog.prefer_topic_majority(c,recognized,entry['source'])", src)
        self.assertEqual(src.count('self.heal_topic_majority()'), 2)
        self.assertEqual(src.count('self.requeue_reihen_v06198()'), 2)

    def test_reihe_requeue_selection(self):
        with self.db() as c:
            for wid, title, state in (('a', 'Eifersucht – Mankells Wallander', 'review'), ('b', 'Eifersucht', 'review'),
                                      ('c', 'Die Schuld – Mankells Wallander', 'identified')):
                c.execute('INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)', (wid, title, 'movie', '{}', state))
            self.assertEqual(catalog.reihe_v06198_works(c), ['a'])


class ReiheEpisodeNotFilm(unittest.TestCase):
    """Probe 06198 B: „Eifersucht – Mankells Wallander“ (83 min, Reihe 90 min) blieb als folge_ist_film offen, weil es irgendeinen
    Kinofilm „Eifersucht“ gibt. Passt die Laufzeit der Reihe, ist es eine Folge; Zinker/Largo Winch bleiben Filme."""

    @classmethod
    def setUpClass(cls):
        import test_v06177
        import test_v06193
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        extra = dict(test_v06193.REIHE_ROWS)
        extra['basics'] = extra['basics'] + [
            'tt500\ttvSeries\tMankells Wallander\tWallander\t0\t2005\t2013\t90\tCrime',
            'tt501\ttvEpisode\tBefore the Frost\tBefore the Frost\t0\t2005\t\\N\t90\tCrime',
            'tt502\ttvEpisode\tThe Overdose\tThe Overdose\t0\t2005\t\\N\t90\tCrime',
            'tt510\tmovie\tEifersucht\tEifersucht\t0\t1990\t\\N\t85\tDrama']
        extra['episode'] = extra['episode'] + ['tt501\ttt500\t1\t1', 'tt502\ttt500\t1\t2']
        for k, v in extra.items():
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

    def test_wallander(self):
        out, why = self.hit('Eifersucht – Mankells Wallander', 83, 'Mankells Wallander')
        self.assertIsNotNone(out, why)
        self.assertEqual(out[1]['reference_id'], 'tt500')

    def test_films_stay_films(self):
        # 0.6.322: „Edgar Wallace:“ fällt schon im Suchtitel weg – es entsteht gar kein Paar Reihe/Folge mehr (Ergebnis wie zuvor: kein Reihenfilm)
        self.assertEqual(self.hit('Edgar Wallace: Der Zinker', 89), (None, None))
        self.assertIsNone(self.hit('Largo Winch: Die Burma Verschwörung – Spielfilm', 114)[0])


if __name__ == '__main__':
    unittest.main()
