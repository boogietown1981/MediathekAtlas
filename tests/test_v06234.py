"""0.6.234 – BEFUND-06215: „Folgentitel | Reihe“ unter dem Thema der Reihe (7 Brokenwood-Folgen als Film/prüfen) ist eine Folge,
kein Film (catalog.pipe_episode in film_shaped und unknown_role; einmaliger Neu-Seed reseed_pipe_episodes)."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402

TOPIC = 'Brokenwood - Mord in Neuseeland'


def src(title, topic=TOPIC, duration=5400, desc='Krimi, Neuseeland 2017. Mit Neill Rea.'):
    return {'title': title, 'topic': topic, 'channel': 'ZDF', 'duration': duration, 'description': desc}


class Rule(unittest.TestCase):
    def test_episodes(self):
        for t in ('Der letzte Wille | Brokenwood – Mord in Neuseeland', 'Tödliche Niederlage | Brokenwood – Mord in Neuseeland (5)',
                  'Die Vogelscheuche | Brokenwood - Mord in Neuseeland'):
            s = src(t)
            self.assertTrue(catalog.pipe_episode(t, TOPIC), t)
            self.assertFalse(catalog.film_shaped(s, t, TOPIC, s['description']), t)
            self.assertEqual(catalog.unknown_role(s, 10), ('contribution', TOPIC), t)

    def test_films_stay(self):
        cases = [('Die Rache | Tatort', 'Filme'),                      # Rubrik-Thema
                 ('Der Medicus | Historienfilm', 'Der Medicus'),        # Reihe ≠ Thema
                 ('Brokenwood | Brokenwood', 'Brokenwood'),             # kein eigener Folgentitel
                 ('Kurzer Prozess', 'Spielfilm')]
        for t, topic in cases:
            s = src(t, topic, desc='Spielfilm, USA 2008')
            self.assertFalse(catalog.pipe_episode(t, topic), t)
            self.assertTrue(catalog.film_shaped(s, t, topic, s['description']), t)


class Reseed(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:'); self.c.row_factory = sqlite3.Row; catalog.initialize(self.c)

    def add(self, wid, title, topic=TOPIC):
        m = {'title': title, 'kind': 'movie', 'provider': 'MediathekViewWeb', 'reason': 'Film laut Sender'}
        self.c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                       (wid, title, 'movie', json.dumps(m), 'review', '', topic))
        self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                       ('o' + wid, wid, json.dumps(dict(src(title, topic, desc='Spielfilm, Neuseeland 2017'), timestamp=1700000000,
                                                        url_video='https://x/%s.mp4' % wid)), '', 1, 1.0))

    def test_reseed(self):
        self.add('w1', 'Der letzte Wille | Brokenwood – Mord in Neuseeland')
        self.add('w2', 'Kurzer Prozess', 'Spielfilm')
        changed, samples, _ = catalog.reseed_non_films(self.c)
        self.assertEqual(changed, 1)
        row = self.c.execute("SELECT kind,state FROM works WHERE id='w1'").fetchone()
        self.assertNotEqual(row['kind'], 'movie')
        self.assertEqual(row['state'], 'pending')
        self.assertEqual(self.c.execute("SELECT kind FROM works WHERE id='w2'").fetchone()[0], 'movie')

    def test_service_once(self):
        s = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("'film_seed_v06234'", s)
        self.assertIn('self.reseed_pipe_episodes();', s)


if __name__ == '__main__':
    unittest.main()
