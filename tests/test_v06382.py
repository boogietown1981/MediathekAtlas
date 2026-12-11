"""0.6.382 (BEFUND-06381). H1: „Neu in unserer Familie“ – IMDb führt beide ARD-Filme unter tt5201714; die Kennung gilt nur noch
für „Ein Baby für alle“ (Sperre mit Titelbedingung), der Eintrag wird unter eigenem Merker noch einmal gelöst. H2: keine
Film-Kennung vom ARTE-Geschwister an eine gezählte Folge „(n/N)“ ab drei Teilen. R1: Reihenfilm aus dem Reihen-Beleg nur ab
60 min."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import test_v06381  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06350 import ArteSiblings, FILM  # noqa: E402

BABY = {'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt5201714', 'title': 'Neu in unserer Familie - Ein Baby für alle',
        'year': 2016, 'state': 'auto_matched', 'genres': ['Komödie']}


class TitleLock(unittest.TestCase):
    def test_lock_only_for_the_other_film(self):
        self.assertTrue(catalog.foreign_identity(BABY, 'ARD', 'Neu in unserer Familie (1) - Zwei Eltern zu viel'))
        self.assertTrue(catalog.foreign_identity(BABY, 'ARD', 'Neu in unserer Familie – Zwei Eltern zu viel (1) (Audiodeskription)'))
        self.assertIsNone(catalog.foreign_identity(BABY, 'ARD', 'Neu in unserer Familie (2) - Ein Baby für alle'))
        self.assertIsNone(catalog.foreign_identity(BABY, 'ARD'))                    # ohne Titel greift der Eintrag nie
        self.assertIsNone(catalog.foreign_identity(BABY, 'ZDF', 'Zwei Eltern zu viel'))
        self.assertEqual(len(catalog.without_foreign([BABY], 'ARD', 'Zwei Eltern zu viel')), 0)
        self.assertEqual(len(catalog.without_foreign([BABY], 'ARD', 'Ein Baby für alle')), 1)
        self.assertEqual(len(catalog.without_foreign([BABY], 'ARD')), 1)
        # Einträge ohne Titelbedingung unverändert
        self.assertTrue(catalog.foreign_identity({'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt0091785'}, 'NDR'))

    def test_save_metadata_keeps_the_two_films_apart(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            ids = {}
            for i, title in enumerate(('Neu in unserer Familie (1) - Zwei Eltern zu viel', 'Neu in unserer Familie (2) - Ein Baby für alle')):
                url = 'https://example.org/n382-%d.mp4' % i
                catalog.ingest(c, [{'title': title, 'topic': 'Filme im Ersten', 'duration': 5300 + i, 'channel': 'ARD', 'description': 'n' * 70 + str(i),
                                    'url_video': url, 'timestamp': 1782086400 + i}])
                ids[i] = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
            catalog.save_metadata(c, ids[0], dict(BABY), 'matched')
            dest = catalog.save_metadata(c, ids[1], dict(BABY), 'matched')
            rows = {r['id']: json.loads(r['meta']).get('reference_id') for r in c.execute('SELECT id,meta FROM works')}
            self.assertEqual(rows.get(dest), 'tt5201714')
            self.assertIn(ids[0], rows)                                                # Teil 1 bleibt ein eigenes Werk
            self.assertNotEqual(rows[ids[0]], 'tt5201714')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (dest,)).fetchone()[0], 1)


class SecondRun(unittest.TestCase):
    def test_only_the_named_entry_and_the_first_before_state_stays(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            ids = test_v06381.fill(c)
            before = test_v06381.dump(c)
            self.assertEqual(catalog.dissolve_merged_films(c), 3)
            # wie am Mac: die Suche legt „Neu in unserer Familie“ wieder unter dem Film-Eintrag zusammen
            film, fresh = ids['familie']
            row = [r for r in before['works'] if r[0] == film][0]
            c.execute('INSERT INTO works VALUES(%s)' % ','.join('?' * len(row)), row)
            for oid, wid in fresh.items():
                c.execute('UPDATE offers SET work_id=? WHERE id=?', (film, oid))
                c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,));c.execute('DELETE FROM film_hints WHERE work_id=?', (wid,))
                c.execute('DELETE FROM works WHERE id=?', (wid,))
                c.execute('INSERT OR REPLACE INTO work_aliases VALUES(?,?)', (wid, film))
            mum = ids['mum'][0]
            events = []
            n = catalog.dissolve_merged_films(c, lambda name, **kw: events.append(kw), mark=catalog.MERGED_FILMS_MARK2, names=catalog.MERGED_FILMS_AGAIN)
            self.assertEqual(n, 1)
            self.assertEqual((events[0]['mark'], events[0]['by_name']), ('merged_films_v06382', {'Neu in unserer Familie': 1}))
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (film,)).fetchone())
            self.assertIsNone(c.execute('SELECT 1 FROM works WHERE id=?', (mum,)).fetchone())
            self.assertEqual(catalog.dissolve_merged_films(c, mark=catalog.MERGED_FILMS_MARK2, names=catalog.MERGED_FILMS_AGAIN), 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM merged_film_splits').fetchone()[0], 3)
            self.assertEqual(catalog.undo_merged_films(c), 3)
            self.assertEqual(test_v06381.dump(c), before)

    def test_fresh_device_second_run_finds_nothing(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c);test_v06381.fill(c)
            self.assertEqual(catalog.dissolve_merged_films(c), 3)
            self.assertEqual(catalog.dissolve_merged_films(c, mark=catalog.MERGED_FILMS_MARK2, names=catalog.MERGED_FILMS_AGAIN), 0)
            self.assertEqual(catalog.get_state(c, catalog.MERGED_FILMS_MARK2)['dissolved'], 0)

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn('bool(dissolve_merged_films(c,event,mark=MERGED_FILMS_MARK2,names=MERGED_FILMS_AGAIN))', src)
        svc = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(svc.count("entry['source'].get('channel'),entry['source'].get('title'))"), 3)


class CountedSibling(ArteSiblings):
    def test_no_film_identity_for_a_counted_episode(self):
        with self.db() as c:
            film = dict(FILM, title='Hungry Heart', reference_id='1701990', provider='TMDB')   # nicht die seit 0.6.383 gesperrte Kennung
            self.add(c, 'Hungry - Staffel 2 (6/6) - Heart', 'ARTE.DE', '111111-006', minutes=15, state='matched', meta=film)
            self.add(c, 'Hungry - Stagione 2 (6/6) (Originalversion mit Untertitel)', 'ARTE.IT', '111111-006', minutes=15)
            # Zweiteiler und Film ohne Zählung wie bisher
            self.add(c, 'Der Zweiteiler (1/2)', 'ARTE.DE', '222222-001', state='matched', meta=dict(FILM, title='Der Zweiteiler', reference_id='tt0000022'))
            two = self.add(c, 'Le film en deux parties (1/2)', 'ARTE.FR', '222222-001')
            plan = catalog.arte_sibling_plan(c)
            self.assertEqual([a[0] for a in plan['adopt']], [two])
            self.assertEqual(plan.get('counted'), 1)


class ReiheFilmLength(unittest.TestCase):
    def test_reihe_proof_makes_a_series_film_only_from_sixty_minutes(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            ids = {}
            for name, minutes, had in (('kurz', 25, 1), ('mittel', 52, 0), ('lang', 88, 0)):
                url = 'https://example.org/r382-%s.mp4' % name
                catalog.ingest(c, [{'title': 'Kommissar Freytag - Fall %s' % name, 'topic': 'Serien im hr', 'duration': minutes * 60, 'channel': 'HR',
                                    'description': 'r' * 70 + name, 'url_video': url, 'timestamp': 1782086400}])
                wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                m = {'title': 'Kommissar Freytag', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt0163461', 'season': 3, 'episode': len(ids) + 1,
                     'episode_verified': True, 'episode_title': 'Fall %s' % name, 'reihe_episode': True, 'state': 'auto_matched'}
                if had:m.update(series_film=1, series_film_title='Kommissar Freytag – Fall kurz')
                c.execute("UPDATE works SET title=?,kind='series',meta=?,state='matched',show_key='sk' WHERE id=?", (m['title'], json.dumps(m), wid))
                ids[name] = wid
            catalog.mark_series_films(c)
            flag = {n: json.loads(c.execute('SELECT meta FROM works WHERE id=?', (w,)).fetchone()[0]).get('series_film') for n, w in ids.items()}
            self.assertEqual(flag, {'kurz': None, 'mittel': None, 'lang': 1})


del ArteSiblings

if __name__ == '__main__':
    unittest.main()
