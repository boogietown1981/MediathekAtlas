"""0.6.237 – Korrektur nach der Mac-Prüfung 0.6.236 (BEFUND-06236):

* Reihenfilm-Name ohne doppelte Reihe: „Brokenwood - Mord in Neuseeland – Mord in Neuseeland: Die Vogelscheuche“ wird
  „Brokenwood - Mord in Neuseeland – Die Vogelscheuche“ (series_film_name); gespeicherte Namen werden beim nächsten
  mark_series_films-Lauf berichtigt (series_film_repair)."""
import json
import tempfile
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import streaming  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

R = 'Brokenwood - Mord in Neuseeland'


class NameTests(unittest.TestCase):
    def test_tail_of_reihe_is_not_repeated(self):
        for film in ('Mord in Neuseeland: Die Vogelscheuche', 'Brokenwood – Mord in Neuseeland: Die Vogelscheuche',
                     'Die Vogelscheuche', 'mord in neuseeland - Die Vogelscheuche'):
            self.assertEqual(catalog.series_film_name(R, film), R + ' – Die Vogelscheuche', film)

    def test_ordinary_names_unchanged(self):
        self.assertEqual(catalog.series_film_name('Der Usedom-Krimi', 'Mörderische Brandung'), 'Der Usedom-Krimi – Mörderische Brandung')
        self.assertEqual(catalog.series_film_name('Kommissar Dupin', 'Bretonisches Gold'), 'Kommissar Dupin – Bretonisches Gold')
        self.assertEqual(catalog.series_film_name('Tatort', 'Tatort: Flash'), 'Tatort – Flash')
        # ein einzelnes Wort am Ende der Reihe ist kein Beleg für eine Wiederholung
        self.assertEqual(catalog.series_film_name('Die drei von der Müllabfuhr', 'Müllabfuhr ade'),
                         'Die drei von der Müllabfuhr – Müllabfuhr ade')
        self.assertEqual(catalog.series_film_name(R, 'Neuseeland: Die Vogelscheuche'), R + ' – Neuseeland: Die Vogelscheuche')
        self.assertEqual(catalog.series_film_name(R, ''), R)
        self.assertEqual(catalog.series_film_name(R, 'Brokenwood'), R)

    def test_repair_of_stored_names(self):
        self.assertEqual(catalog.series_film_repair(R + ' – Mord in Neuseeland: Die Vogelscheuche', 'Brokenwood – Mord in Neuseeland'),
                         R + ' – Die Vogelscheuche')
        self.assertEqual(catalog.series_film_repair('Tatort – Unvergänglich (1/2)', 'Tatort'), 'Tatort – Unvergänglich (1/2)')
        self.assertEqual(catalog.series_film_repair('Eigener Name', 'Tatort'), 'Eigener Name')

    def test_player_title(self):
        meta = {'title': R, 'series_film': 1, 'series_film_title': R + ' – Die Vogelscheuche', 'series_film_year': 2015}
        self.assertEqual(streaming._title(meta, {}), R + ' – Die Vogelscheuche (2015)')


class MarkTests(unittest.TestCase):
    def test_stored_double_name_is_repaired(self):
        base = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1', 'episode_verified': True, 'reihe_episode': True,
                'title': R, 'season': 1, 'episode': 2, 'series_film': 1, 'series_film_year': 2015}
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                rows = [('w1', dict(base, episode_title='Mord in Neuseeland: Die Vogelscheuche',
                                    series_film_title=R + ' – Mord in Neuseeland: Die Vogelscheuche')),
                        ('w2', dict(base, episode_title='Der letzte Wille', series_film_title=None, series_film=None, reference_id='tt2'))]
                for wid, meta in rows:
                    meta = {k: v for k, v in meta.items() if v is not None}
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key) VALUES(?,?,?,?,?,?)",
                              (wid, R, 'series', json.dumps(meta), 'matched', 'brokenwood'))
                    payload = {'title': 'Folge | Brokenwood', 'topic': 'Krimis', 'channel': 'ZDF', 'duration': 5340,
                               'description': 'Ein Fall.', 'url_video': 'https://x/%s.mp4' % wid}
                    c.execute('INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,?,1)', ('o' + wid, wid, json.dumps(payload)))
                catalog.mark_series_films(c, '', 500, {})
                got = sorted((r[0], json.loads(r[1]).get('series_film_title')) for r in
                             c.execute('SELECT w.id,w.meta FROM works w WHERE ' + catalog.MOVIE_VIEW_SQL))
                self.assertEqual(got, [('w1', R + ' – Die Vogelscheuche'), ('w2', R + ' – Der letzte Wille')])
                self.assertEqual(catalog.mark_series_films(c, '', 500, {})[0], 0)   # zweiter Lauf ändert nichts


if __name__ == '__main__':
    unittest.main()
