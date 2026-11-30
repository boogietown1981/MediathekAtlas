"""0.6.192 – Mac-Prüfung 0.6.191 (BEFUND-06191): (c) Serien matched 33.895 → 33.831, weil vom Sender bestätigte Folgen
(PUR+, Werkel-Ferkel, logo!, Leschs Kosmos …) neu gesucht wurden und der Datenbank-Reihe beitraten; (b) offene Reihen
„Mörder ohne Gesicht – Kommissar Wallander“ (reihe_2), „Maria Wern, Kripo Gotland – Totenwache“ (reihe_kurz, 45 min),
„Die Inselärztin: Rätsel“ (Reihe ohne IMDb-Laufzeit)."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06177  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

ROWS = {
    'basics': [
        'tt200\ttvSeries\tKommissar Wallander\tKommissar Wallander\t0\t1994\t\\N\t90\tCrime',
        'tt201\ttvEpisode\tDie fünfte Frau\tDie fünfte Frau\t0\t1996\t\\N\t\\N\tCrime',
        'tt210\ttvSeries\tMörder ohne Gesicht\tMörder ohne Gesicht\t0\t1994\t\\N\t208\tCrime',
        'tt211\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t1994\t\\N\t\\N\tCrime',
        'tt220\ttvSeries\tMaria Wern, Kripo Gotland\tMaria Wern, Kripo Gotland\t0\t2008\t\\N\t45\tCrime',
        'tt221\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2008\t\\N\t\\N\tCrime',
        'tt230\ttvSeries\tDie Inselärztin\tDie Inselärztin\t0\t2018\t\\N\t\\N\tDrama',
        'tt231\ttvEpisode\tNeue Wege\tNeue Wege\t0\t2018\t\\N\t\\N\tDrama',
        'tt240\ttvSeries\tZeitreise\tZeitreise\t0\t2018\t\\N\t\\N\tDrama',
        'tt241\ttvEpisode\tAnfang\tAnfang\t0\t2018\t\\N\t\\N\tDrama',
    ],
    'episode': ['tt201\ttt200\t1\t2', 'tt211\ttt210\t1\t1', 'tt221\ttt220\t1\t1', 'tt231\ttt230\t1\t1', 'tt241\ttt240\t1\t1',
                'tt2021\ttt200\t1\t3', 'tt2221\ttt220\t1\t2', 'tt2321\ttt230\t1\t2', 'tt2421\ttt240\t1\t2'],
}


class ReiheRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def hit(self, title, minutes):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive), mock.patch('diagnostics.event') as ev:
            out = catalog.reihe_episode({'kind': 'movie', 'title': title, 'year': None},
                                        {'title': title, 'topic': 'Filme im Ersten', 'duration': minutes * 60, 'timestamp': 1795100000})
        return out, ev

    def test_runtime_picks_the_reihe(self):
        (meta, cand), _ = self.hit('Mörder ohne Gesicht – Kommissar Wallander', 89)
        self.assertEqual(cand['reference_id'], 'tt200')
        self.assertTrue(cand.get('reihe_unverified'))

    def test_45_minute_series(self):
        (meta, cand), _ = self.hit('Maria Wern, Kripo Gotland – Totenwache', 86)
        self.assertEqual(cand['reference_id'], 'tt220')

    def test_without_runtime_only_multiword(self):
        (meta, cand), _ = self.hit('Die Inselärztin: Rätsel', 87)
        self.assertEqual(cand['reference_id'], 'tt230')
        out, ev = self.hit('Unbekannt – Zeitreise', 87)
        self.assertIsNone(out)
        self.assertEqual(ev.call_args[1]['why'], 'reihe_ohne_laufzeit')

    def test_short_film_still_open(self):
        out, ev = self.hit('Mörder ohne Gesicht – Kommissar Wallander', 45)
        self.assertIsNone(out)


class SenderVerifiedStays(unittest.TestCase):
    """Alter Stand (wie Björns DB nach 0.6.183): bestätigte Senderfolgen matched, eine ungeprüfte identified."""

    def test_requeue_and_join_leave_verified_works(self):
        imdb = {'kind': 'series', 'title': 'PUR+', 'year': 2005, 'provider': 'IMDb Offline', 'reference_id': 'tt900'}
        zdf = {'kind': 'series', 'title': 'PUR+', 'year': 2024, 'provider': 'ZDF Mediathek', 'reference_id': 'Zpur',
               'episode_title': 'Wie leben Bienen?', 'season': 2024, 'episode': 7, 'episode_verified': True}
        open_ = dict(zdf, reference_id='Zpur2', episode_title='Ohne Folge', season=None, episode=None, episode_verified=False)
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i in range(3):
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                              ('i%d' % i, 'PUR+', 'series', json.dumps(dict(imdb, episode_title='F%d' % i)), 'matched', catalog.showkey(imdb), 'PUR+'))
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                          ('z1', 'PUR+', 'series', json.dumps(zdf), 'matched', catalog.showkey(zdf), 'PUR+'))
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                          ('z2', 'PUR+', 'series', json.dumps(dict(zdf, reference_id='Zpur3', episode=8)), 'identified', catalog.showkey(zdf), 'PUR+'))
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                          ('z3', 'PUR+', 'series', json.dumps(open_), 'identified', catalog.showkey(open_), 'PUR+'))
                before = dict(c.execute("SELECT id,state FROM works"))
            svc = catalog_service.Service(db, lambda: {}, threading.Event(), Path(tmp))
            svc.requeue_sender_series()
            with db() as c:
                after = dict(c.execute("SELECT id,state FROM works"))
                self.assertIsNone(catalog.prefer_database_series(c, zdf, {'topic': 'PUR+'}))
                # neue Erkennung: Beitritt nur auf Probe – der Dienst verwirft ihn ohne IMDb-Folge (Wiring unten)
                self.assertEqual(catalog.prefer_database_series(c, zdf, {'topic': 'PUR+'}, verified_ok=True)['reference_id'], 'tt900')
                self.assertEqual(catalog.prefer_database_series(c, open_, {'topic': 'PUR+'})['reference_id'], 'tt900')
            self.assertEqual(after, dict(before, z3='pending'))           # nur die ungeprüfte Folge wird neu gesucht
            self.assertEqual(sum(s == 'matched' for s in after.values()), sum(s == 'matched' for s in before.values()))


class Wiring(unittest.TestCase):
    def test_verified_join_needs_imdb_episode(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if joined and recognized.get('episode_verified') and not verified:joined=None", src)
        self.assertIn("'sender_series_v06192'", src)


if __name__ == '__main__':
    unittest.main()
