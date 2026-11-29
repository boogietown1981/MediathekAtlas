"""0.6.180 – Korrekturen nach der Mac-Prüfung 0.6.177/0.6.178 (BEFUND-06177-06178), zusammen mit 0.6.179.

* Reihenfilme, die als IMDb-Folge erkannt wurden (reihe_episode), stehen weiter einzeln unter Filme (Björn 26.11.):
  Filmeintrag gleich bei der Erkennung, mark_series_films behält ihn und trägt ihn bei Werken aus 0.6.177/0.6.178 nach.
* /api/display: gleichzeitiges Speichern ohne „No such file: display.tmp -> display.json“, keine verlorene Änderung."""
import json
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
import ui_prefs  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06177 import build_archive  # noqa: E402


class ReiheFilmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_candidate_carries_the_film_entry(self):
        with patch.object(imdb_archive, 'ACTIVE', self.archive):
            _, cand = catalog.reihe_episode({'kind': 'movie', 'title': 'Bretonisches Gold – Kommissar Dupin', 'year': 2015},
                                            {'title': 'Bretonisches Gold – Kommissar Dupin', 'topic': 'Filme im Ersten', 'duration': 5340})
        self.assertEqual((cand['series_film'], cand['series_film_title'], cand['series_film_year']),
                         (1, 'Kommissar Dupin – Bretonisches Gold', 2015))

    def works(self, db, rows):
        with db() as c:
            catalog.initialize(c)
            for wid, meta in rows:
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key) VALUES(?,?,?,?,?,?)",
                          (wid, meta['title'], 'series', json.dumps(meta), 'matched', 'k-' + meta['title']))
                payload = {'title': meta['episode_title'] + ' – ' + meta['title'], 'topic': 'Filme im Ersten', 'channel': 'ARD',
                           'duration': 5340, 'description': 'Ein Kriminalfall in der Bretagne.', 'url_video': 'https://x/%s.mp4' % wid}
                c.execute('INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,?,1)', ('o' + wid, wid, json.dumps(payload)))

    def listed(self, db):
        with db() as c:
            catalog.mark_series_films(c, '', 500, {})
            return sorted((r[0], json.loads(r[1]).get('series_film_title')) for r in
                          c.execute('SELECT w.id,w.meta FROM works w WHERE ' + catalog.MOVIE_VIEW_SQL))

    def test_reihe_episode_works_stay_under_films(self):
        base = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1', 'episode_verified': True, 'reihe_episode': True}
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            self.works(db, [
                # neu erkannt (0.6.180): Filmeintrag schon da
                ('w1', dict(base, title='Kommissar Dupin', episode_title='Bretonisches Gold', season=1, episode=3,
                            series_film=1, series_film_title='Kommissar Dupin – Bretonisches Gold', series_film_year=2015)),
                # aus 0.6.177/0.6.178 ohne Filmeintrag: wird nachgetragen
                ('w2', dict(base, title='Hotel Heidelberg', episode_title='Kommen und Gehen', season=1, episode=2, reference_id='tt10')),
                # gewöhnliche Serienfolge ohne Reihenfilm-Merkmal: nicht unter Filme
                ('w3', {'kind': 'series', 'title': 'Doppelt', 'episode_title': 'Gleicher Name', 'provider': 'IMDb Offline',
                        'reference_id': 'tt30', 'episode_verified': True, 'season': 1, 'episode': 1}),
            ])
            self.assertEqual(self.listed(db), [('w1', 'Kommissar Dupin – Bretonisches Gold'),
                                               ('w2', 'Hotel Heidelberg – Kommen und Gehen')])
            self.assertEqual(self.listed(db)[0][0], 'w1')          # zweiter Lauf ändert nichts zurück

    def test_wired_into_lookup(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn("OR json_extract(w.meta,'$.reihe_episode')=1", src)


class DisplaySaveTests(unittest.TestCase):
    def test_parallel_saves_do_not_collide(self):
        with tempfile.TemporaryDirectory() as root:
            keys = [k for k in ui_prefs.SWITCHES][:8]
            errors = []

            def flip(k):
                try:
                    for _ in range(15):
                        ui_prefs.save(root, {k: not ui_prefs.DEFAULTS[k]})
                except Exception as e:      # vorher: FileNotFoundError display.tmp -> display.json
                    errors.append(e)
            threads = [threading.Thread(target=flip, args=(k,)) for k in keys]
            [t.start() for t in threads]; [t.join() for t in threads]
            self.assertEqual(errors, [])
            saved = ui_prefs.load(root)
            self.assertTrue(all(saved[k] is (not ui_prefs.DEFAULTS[k]) for k in keys))     # keine Änderung verloren
            self.assertEqual(sorted(p.name for p in Path(root).iterdir()), ['display.json'])


if __name__ == '__main__':
    unittest.main()
