"""0.6.177 – Filme einer Fernsehfilmreihe als IMDb-Folge (Probelauf probe_0675 Teil C: 370 ARD-Filme „prüfen“).

„Bretonisches Gold – Kommissar Dupin“: kein bestätigter Film, aber genau eine belegte Folge der Serie „Kommissar Dupin“
→ das Werk wird diese Folge (als Reihenfilm weiter unter Filme). Mehrdeutig, nur Serie oder Film gefunden: unverändert."""
import gzip
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402

ROWS = {
    'basics': [
        'tt1\ttvSeries\tKommissar Dupin\tKommissar Dupin\t0\t2014\t\\N\t90\tCrime',
        'tt2\ttvEpisode\tBretonisches Gold\tBretonisches Gold\t0\t2015\t\\N\t89\tCrime',
        'tt3\ttvEpisode\tBretonische Brandung\tBretonische Brandung\t0\t2014\t\\N\t89\tCrime',
        'tt10\ttvSeries\tHotel Heidelberg\tHotel Heidelberg\t0\t2016\t\\N\t89\tDrama',
        'tt11\ttvEpisode\tKommen und Gehen\tKommen und Gehen\t0\t2016\t\\N\t89\tDrama',
        'tt20\ttvSeries\tMankells Wallander\tMankells Wallander\t0\t2005\t\\N\t90\tCrime',
        'tt30\ttvSeries\tDoppelt\tDoppelt\t0\t2010\t\\N\t45\tDrama',
        'tt31\ttvEpisode\tGleicher Name\tGleicher Name\t0\t2010\t\\N\t45\tDrama',
        'tt40\ttvSeries\tDoppelt\tDoppelt\t0\t2012\t\\N\t45\tDrama',
        'tt41\ttvEpisode\tGleicher Name\tGleicher Name\t0\t2012\t\\N\t45\tDrama',
        'tt50\tmovie\tDer Film\tDer Film\t0\t2019\t\\N\t90\tDrama',
    ],
    'ratings': ['tt1\t7.0\t100'],
    'episode': ['tt2\ttt1\t1\t3', 'tt3\ttt1\t1\t1', 'tt11\ttt10\t1\t2', 'tt31\ttt30\t1\t1', 'tt41\ttt40\t2\t3'],
    'akas': ['tt2\t1\tBretonisches Gold\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt2\t\\N\t\\N'],
    'principals': ['tt2\t1\tnm1\tactor\t\\N\t["Dupin"]'],
    'people': ['nm1\tPasquale Aleardi\t\\N\t\\N\tactor\ttt1'],
}


def build_archive(root):
    files = {}
    for kind, rows in ROWS.items():
        path = root / (kind + '.gz')
        path.write_bytes(gzip.compress(('\t'.join(imdb_archive.HEADERS[kind]) + '\n' + '\n'.join(rows) + '\n').encode()))
        files[kind] = path
    archive = imdb_archive.Archive(root, threading.Event())
    imdb_archive.build(archive.path, files)
    return imdb_archive.Archive(root, threading.Event())


class ReiheEpisodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.archive.close() if hasattr(cls.archive, 'close') else None
        cls.tmp.cleanup()

    def hit(self, title, duration=5340):
        with patch.object(imdb_archive, 'ACTIVE', self.archive):
            return catalog.reihe_episode({'kind': 'movie', 'title': title, 'year': None},
                                         {'title': title, 'topic': 'Filme im Ersten', 'duration': duration, 'timestamp': 1795100000})

    def test_episode_of_the_reihe(self):
        meta, cand = self.hit('Bretonisches Gold – Kommissar Dupin')
        self.assertEqual((cand['kind'], cand['title'], cand['reference_id'], cand['season'], cand['episode']),
                         ('series', 'Kommissar Dupin', 'tt1', 1, 3))
        self.assertTrue(cand['episode_verified'] and cand['reihe_episode'])
        self.assertEqual(meta['episode_title'], 'Bretonisches Gold')

    def test_reihe_first_and_audio_description(self):
        _, cand = self.hit('Hotel Heidelberg - Kommen und Gehen - Audiodeskription')
        self.assertEqual((cand['reference_id'], cand['episode']), ('tt10', 2))

    def test_no_change_without_unique_episode(self):
        # 0.6.190: nur die Serie (eindeutig, 90 min) → Reihenfilm mit ungeprüfter Folge, nie als bestätigte Folge
        _, cand = self.hit('Die Schuld – Mankells Wallander')
        self.assertTrue(cand['reihe_unverified'] and not cand['episode_verified'] and cand['series_film'])
        self.assertIsNone(self.hit('Gleicher Name – Doppelt'))             # zwei Serien, zwei Folgen
        self.assertIsNone(self.hit('Bretonisches Gold'))                   # kein „A – B“
        self.assertIsNone(self.hit('Ein – Zwei – Drei'))
        with patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertIsNone(catalog.reihe_episode({'kind': 'series', 'title': 'Bretonisches Gold – Kommissar Dupin'}, {}))
        with patch.object(imdb_archive, 'ACTIVE', None):
            self.assertIsNone(catalog.reihe_episode({'kind': 'movie', 'title': 'Bretonisches Gold – Kommissar Dupin'}, {}))


class ServiceTests(unittest.TestCase):
    def test_wired_into_lookup_and_requeue(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("hit=catalog.reihe_episode(m,entry['source'])", src)
        self.assertIn('self.requeue_reihen();', src)
        self.assertIn("'reihe_episode_v06177'", src)

    def test_requeue_selects_two_part_films(self):
        from test_diagnosis_fixes import database
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i, (title, kind, state) in enumerate([('Bretonisches Gold – Kommissar Dupin', 'movie', 'review'),
                                                          ('Der Film', 'movie', 'review'),
                                                          ('Tod in den Bergen (1) – Mordach', 'movie', 'retry'),
                                                          ('A – B', 'series', 'review'),
                                                          ('C – D', 'movie', 'matched')]):
                    c.execute("INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)", ('w%d' % i, title, kind, '{}', state))
                self.assertEqual(sorted(catalog.reihe_works(c)), ['w0', 'w2'])


if __name__ == '__main__':
    unittest.main()
