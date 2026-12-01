"""0.6.236 – Björns Liste/probe_06234_filmteile: KiKA „1. Der Aufbruch“ … „4. Die Heimkehr“ unter „Filme“ sind Teile des Mehrteilers
„Nils Holgersson“, keine vier Filme (multipart_film_parts, file_multipart_parts)."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402

NILS = [('1. Der Aufbruch', 3397, '2026-11-07', 'Nils Holgersson ist 13 und nicht besonders glücklich mit seinem Leben: Ständig muss er in Schonen auf dem Bauernhof seiner Eltern mithelfen.'),
        ('2. Die Reise', 3493, '2026-11-14', 'Nils genießt das aufregende Leben mit den Gänsen. Vor allem weil der böse Fuchs Smirre ihm das Leben schwer macht.'),
        ('3. Die Bewährung', 3504, '2026-11-21', 'Martin findet eine verletzte Gans, die Daunenfein heißt. Nils gelingt es, den Flügel einzurenken.'),
        ('4. Die Heimkehr', 3436, '2026-11-28', 'Nils ist niedergeschlagen. Er hat keine Hoffnung mehr, vom Zauber des Kobolds erlöst zu werden.')]


def ts(day):
    return int(time.mktime(time.strptime(day, '%Y-%m-%d')))


class Multipart(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:'); self.c.row_factory = sqlite3.Row; catalog.initialize(self.c)
        self.n = 0

    def film(self, title, duration, day, desc, topic='Filme', channel='KiKA', state='review'):
        self.n += 1
        wid = 'w%03d' % self.n
        m = {'title': title, 'kind': 'movie', 'provider': 'MediathekViewWeb'}
        self.c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                       (wid, title, 'movie', json.dumps(m), state, '', topic))
        p = {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'timestamp': ts(day), 'description': desc,
             'url_video': 'https://x/%s.mp4' % wid}
        self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                       ('o' + wid, wid, json.dumps(p), '', 1, 1.0))
        return wid

    def nils(self, rows=NILS, **kw):
        return [self.film(t, d, day, desc, **kw) for t, d, day, desc in rows]

    def test_nils_holgersson(self):
        ids = self.nils()
        parts = catalog.multipart_film_parts(self.c)
        self.assertEqual(sorted(parts), sorted((w, 'Nils Holgersson', i + 1) for i, w in enumerate(ids)))
        self.assertEqual(catalog.file_multipart_parts(self.c, parts), 4)
        rows = self.c.execute('SELECT kind,state,title,show_key,meta FROM works ORDER BY id').fetchall()
        self.assertEqual({(r['kind'], r['state'], r['title']) for r in rows}, {('series', 'format', 'Nils Holgersson')})
        self.assertEqual(len({r['show_key'] for r in rows}), 1)
        metas = [json.loads(r['meta']) for r in rows]
        self.assertEqual([m['episode'] for m in metas], [1, 2, 3, 4])
        self.assertEqual(metas[0]['episode_title'], '1. Der Aufbruch')
        self.assertEqual(catalog.multipart_film_parts(self.c), [])

    def test_left_alone(self):
        # nur zwei Teile
        self.nils(NILS[:2], channel='ARD')
        # Lücke (1, 2, 4)
        self.nils([NILS[0], NILS[1], NILS[3]], channel='ZDF')
        # Laufzeit weicht ab
        self.nils([NILS[0], NILS[1], ('3. Die Bewährung', 5400, '2026-11-21', NILS[2][3])], channel='SWR')
        # zu weit auseinander gesendet
        self.nils([NILS[0], NILS[1], ('3. Die Bewährung', 3504, '2027-06-21', NILS[2][3])], channel='NDR')
        # keine gemeinsame Reihe in den Beschreibungen
        self.nils([(t, d, day, 'Ein Film über das Meer und die Küste.') for t, d, day, _ in NILS[:3]], channel='BR')
        # unter einer Sendung (H2O) – andere Regel
        self.nils(NILS[:3], topic='H2O - Plötzlich Meerjungfrau', channel='HR')
        # erkannt (matched) – unberührt
        self.nils(NILS[:3], channel='MDR', state='matched')
        self.assertEqual(catalog.multipart_film_parts(self.c), [])

    def test_name(self):
        self.assertEqual(catalog._multipart_name([d for *_, d in NILS]), 'Nils Holgersson')
        self.assertIsNone(catalog._multipart_name(['Die Reise beginnt.', 'Die Reise endet.']))

    def test_service(self):
        s = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('self.file_multipart_parts();', s)


if __name__ == '__main__':
    unittest.main()
