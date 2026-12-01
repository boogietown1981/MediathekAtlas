"""0.6.235/0.6.236 – BEFUND-06234/06235: „Folgentitel | Reihe“ ist nur eine Folge, wenn die Reihe als Serie belegt ist (pipe_series: ≥ 3 erkannte
Serienwerke mit Datenbank-Kennung – Reihenfilm-Markierung egal –, kein Film des Themas erkannt). Brokenwood-Folgen werden Folgen;
Toni Costa, Neu in unserer Familie, Bremerhaven-Krimi, Annika Bengtzon bleiben Filme; Altfälle anderer Regeln bleiben unberührt."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402

BW = 'Brokenwood - Mord in Neuseeland'


def src(title, topic, duration=5400, desc='Spielfilm, Neuseeland 2017. Mit Neill Rea.'):
    return {'title': title, 'topic': topic, 'channel': 'ZDF', 'duration': duration, 'description': desc,
            'timestamp': 1700000000, 'url_video': 'https://x/v.mp4'}


class Base(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:'); self.c.row_factory = sqlite3.Row; catalog.initialize(self.c)
        self.n = 0

    def work(self, title, topic, kind='movie', state='review', meta=None, offer=None):
        self.n += 1
        wid = 'w%03d' % self.n
        m = dict({'title': title, 'kind': kind, 'provider': 'MediathekViewWeb'}, **(meta or {}))
        self.c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                       (wid, m['title'], kind, json.dumps(m), state, catalog.showkey(m) if kind == 'series' else '', topic))
        self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                       ('o' + wid, wid, json.dumps(offer or src(title, topic)), '', 1, 1.0))
        return wid

    def series(self, name, n=4, extra=None):
        for i in range(n):
            self.work(name, name, 'series', 'identified', dict({'provider': 'IMDb Offline', 'reference_id': 'tt3640276', 'year': 2014}, **(extra or {})),
                      src('%s (%d/20)' % (name, i + 1), name))


class PipeSeries(Base):
    def test_brokenwood(self):
        # 0.6.236 (BEFUND-06235): die meisten Brokenwood-Serienwerke tragen selbst die Reihenfilm-Markierung
        self.series(BW, n=2)
        self.series(BW, n=3, extra={'series_film': 1, 'reihe_episode': True})
        a = self.work('Der letzte Wille | Brokenwood – Mord in Neuseeland', BW)
        b = self.work('Tödliche Niederlage | Brokenwood – Mord in Neuseeland (5)', BW)
        other = self.work('Mordshunger (1/4)', 'Mordshunger')        # Altfall anderer Regel: unberührt
        changed, samples, _ = catalog.reseed_pipe_episodes(self.c)
        self.assertEqual(changed, 2)
        for wid, ep in ((a, 'Der letzte Wille'), (b, 'Tödliche Niederlage')):
            row = self.c.execute('SELECT kind,state,title,meta FROM works WHERE id=?', (wid,)).fetchone()
            self.assertEqual((row['kind'], row['state'], row['title']), ('series', 'pending', BW))
            self.assertEqual(json.loads(row['meta'])['episode_title'], ep)
        self.assertEqual(self.c.execute('SELECT kind FROM works WHERE id=?', (other,)).fetchone()[0], 'movie')
        self.assertEqual(catalog.reseed_pipe_episodes(self.c)[0], 0)

    def test_film_series_stay(self):
        # Reihe ohne Serienwerke (Toni Costa)
        self.work('Der rote Regen | Toni Costa – Kommissar auf Ibiza', 'Toni Costa - Kommissar auf Ibiza')
        # Reihe ohne erkannte Serienwerke (Bremerhaven-Krimi)
        self.work('Geschäft mit dem Tod | Der Bremerhaven-Krimi', 'Der Bremerhaven-Krimi')
        # ein Werk des Themas schon als Film erkannt (Annika Bengtzon)
        self.series('Ein Fall für Annika Bengtzon')
        self.work('Lebenslang | Ein Fall für Annika Bengtzon', 'Ein Fall für Annika Bengtzon', state='matched')
        self.work('Prime Time | Ein Fall für Annika Bengtzon', 'Ein Fall für Annika Bengtzon')
        # zu wenig Serienwerke (Neu in unserer Familie)
        self.series('Neu in unserer Familie', n=2)
        self.work('Ein Baby für alle | Neu in unserer Familie (1)', 'Neu in unserer Familie')
        self.assertEqual(catalog.reseed_pipe_episodes(self.c)[0], 0)

    def test_pure_rules_unchanged(self):
        s = src('Der letzte Wille | Brokenwood – Mord in Neuseeland', BW)
        self.assertTrue(catalog.film_shaped(s, s['title'], BW, s['description']))
        self.assertEqual(catalog.unknown_role(s, 10)[0], 'movie')
        self.assertTrue(catalog.pipe_episode(s['title'], BW))
        self.assertFalse(catalog.pipe_episode('Die Rache | Tatort', 'Filme'))
        self.assertFalse(catalog.pipe_episode('Brokenwood | Brokenwood', 'Brokenwood'))

    def test_classify_unknown_uses_evidence(self):
        self.series(BW)
        wid = self.work('Fang des Tages | Brokenwood – Mord in Neuseeland', BW, kind='unknown', state='pending')
        self.c.execute("UPDATE works SET attempts=1,meta=json_set(meta,'$.kind','unknown') WHERE id=?", (wid,))
        lone = self.work('Der Fang | Ohne Serie Krimi', 'Ohne Serie Krimi', kind='unknown', state='pending')
        self.c.execute("UPDATE works SET attempts=1,meta=json_set(meta,'$.kind','unknown') WHERE id=?", (lone,))
        catalog.classify_unknown(self.c, [wid, lone], {BW: 10, 'Ohne Serie Krimi': 10})
        self.assertNotEqual(self.c.execute('SELECT kind FROM works WHERE id=?', (wid,)).fetchone()[0], 'movie')
        self.assertEqual(self.c.execute('SELECT kind FROM works WHERE id=?', (lone,)).fetchone()[0], 'movie')

    def test_service(self):
        s = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.reseed_pipe_episodes(c,after,cache=cache)', s)
        self.assertNotIn("'film_seed_v06234'", s)


if __name__ == '__main__':
    unittest.main()
