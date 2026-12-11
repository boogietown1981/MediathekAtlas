"""0.6.348 (BEFUND-06347). H1: KiKA „Adventskalender“ nimmt die Kennung der französischen Miniserie nicht mehr an.
H2: einmalige Neu-Suchen reihen nur Werke mit aktivem Angebot ein; vorher gestrandete Werke kommen zurück nach
„prüfen“/„später erneut“. H3: die Rücknahme der drei Filme (0.6.347) ist von der Rücknahme der Serien (0.6.338) getrennt."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06175 import Sweep, offer  # noqa: E402
from test_v06347 import fill  # noqa: E402


class Lock(unittest.TestCase):
    def test_adventskalender_only_for_kika(self):
        m = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt14078262'}
        self.assertEqual(catalog.foreign_identity(m, 'KiKA')['name'], 'Adventskalender')
        self.assertIsNone(catalog.foreign_identity(m, 'ARTE.FR'))
        self.assertIn('tt14078262', catalog.FOREIGN_IDS)


class SplitUndo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)
            # ein Serienwerk mit der fremden Kennung „Nano“
            catalog.ingest(c, [{'title': 'nano vom 1. Dezember', 'topic': 'nano', 'duration': 1700, 'channel': '3Sat',
                                'description': 'x' * 80, 'url_video': 'https://example.org/nano.mp4', 'timestamp': 1782086400}])
            self.nano = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')='https://example.org/nano.mp4'").fetchone()[0]
            m = {'title': 'Nano', 'kind': 'series', 'provider': 'TMDB', 'reference_id': '205001', 'genres': ['Soap']}
            c.execute("UPDATE works SET title='Nano',kind='series',meta=?,state='identified' WHERE id=?", (json.dumps(m), self.nano))
            catalog.retract_foreign_identities(c)
            catalog.retract_foreign_films(c)

    def ref(self, c, wid):
        return json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0]).get('reference_id')

    def test_films_alone(self):
        with self.db() as c:
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['restorable'], over['films_restorable']), (1, 3))
            self.assertEqual(catalog.undo_foreign_identities(c, part='films'), 3)
            self.assertEqual(self.ref(c, self.ids['unter']), 'tt0289361')
            self.assertNotEqual(self.ref(c, self.nano), '205001')                  # Serien-Berichtigung bleibt
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['restorable'], over['films_restorable'], over['films_undone']), (1, 0, 3))
            self.assertNotIn('undone', over)
            self.assertEqual(catalog.retract_foreign_films(c), 0)                  # Merker bleibt, kein zweiter Lauf

    def test_series_alone(self):
        with self.db() as c:
            self.assertEqual(catalog.undo_foreign_identities(c, part='series'), 1)
            self.assertEqual(self.ref(c, self.nano), '205001')
            self.assertNotEqual(self.ref(c, self.ids['unter']), 'tt0289361')       # Film-Berichtigung bleibt
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['restorable'], over['films_restorable'], over['undone']), (0, 3, 1))

    def test_route_never_undoes_both(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        # 0.6.368: zwei weitere Teile ('round', 'brackets'); ohne Angabe weiter nur der Serien-Lauf, nie alles zusammen
        self.assertIn("part=part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'", src)
        app = (Path(__file__).resolve().parents[1] / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("foreignUndoButton('foreign-films-undo','films'", app)
        self.assertIn('id="foreign-films-undo"', (Path(__file__).resolve().parents[1] / 'web' / 'index.html').read_text(encoding='utf-8'))


class ActiveOnly(Sweep):
    def test_requeue_skips_works_without_active_offer_and_heals_stranded(self):
        self.load([offer('Film mit Angebot', 'Filme', channel='ZDF', n=1, duration=5400),
                   offer('Film ohne Angebot', 'Filme', channel='ZDF', n=2, duration=5400),
                   offer('Gestrandet mit Vorschlag', 'Filme', channel='ZDF', n=3, duration=5400),
                   offer('Gestrandet ohne Vorschlag', 'Filme', channel='ZDF', n=4, duration=5400),
                   offer('Wartet mit Angebot', 'Filme', channel='ZDF', n=5, duration=5400)], {})
        with self.db() as c:
            ids = {t: w for w, t in c.execute('SELECT id,title FROM works')}
            a, b, s1, s2, p = (ids[t] for t in ('Film mit Angebot', 'Film ohne Angebot', 'Gestrandet mit Vorschlag',
                                                 'Gestrandet ohne Vorschlag', 'Wartet mit Angebot'))
            c.execute("UPDATE works SET state='review',next_try=5 WHERE id IN (?,?)", (a, b))
            c.execute('UPDATE offers SET active=0 WHERE work_id IN (?,?,?)', (b, s1, s2))
            c.execute("UPDATE works SET state='pending',next_try=-1e6,meta=? WHERE id=?", (json.dumps({'title': 'x', 'kind': 'movie', 'suggestions': [{'title': 'y'}]}), s1))
            c.execute("UPDATE works SET state='pending',next_try=-1e6 WHERE id IN (?,?)", (s2, p))
            self.assertEqual(catalog_service.requeue_active(c, [b, a]), [a])
            self.assertEqual(catalog.with_active_offer(c, []), [])
            state = lambda w: c.execute('SELECT state FROM works WHERE id=?', (w,)).fetchone()[0]
            self.assertEqual((state(a), state(b)), ('pending', 'review'))
        self.assertEqual(self.service.heal_stranded_pending(), 2)
        self.assertEqual(self.service.heal_stranded_pending(), 0)                  # einmal
        with self.db() as c:
            state = lambda w: c.execute('SELECT state FROM works WHERE id=?', (w,)).fetchone()[0]
            self.assertEqual((state(s1), state(s2), state(p), state(a)), ('review', 'retry', 'pending', 'pending'))
            self.assertTrue(catalog.get_state(c, 'stranded_pending_v06348', False))

    def test_every_one_time_requeue_uses_the_filter(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('ids=requeue_active(c,ids)'), 26)   # 0.6.375: + requeue_query_noise_v06375, 0.6.377: + requeue_reihe_sendung, 0.6.378: + requeue_year_film
        #   # 0.6.353: + requeue_spelling, 0.6.354: + requeue_reihe_title, 0.6.358: + requeue_contradicted_rivals
        self.assertEqual(src.count('[(i-1e6,w) for i,w in enumerate(ids)]'), 1)
        self.assertEqual(src.count('self.heal_stranded_pending();'), 2)


if __name__ == '__main__':
    unittest.main()
