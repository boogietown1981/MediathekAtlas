"""0.6.346 (BEFUND-06345, Mac, ganze Startkette an einer Kopie von Björns Stand): H1 langes Video gegen Serie mit kurzen
Folgen (SRF „Bald“), H3 Sendeplatz „phoenix history“ ist keine Sendung, dazu die einmalige Neu-Suche für offene Filme,
deren heutiger Suchtitel im IMDb-Archiv trifft („Love around the World - Dokumentarfilm von …,“). H2 steht in test_v06333."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402


def series(title='Bald', minutes=8, **kw):
    return dict({'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt14470134', 'title': title, 'year': 2021, 'similarity': 1.0,
                 'confidence': 'high', 'reference_runtime_seconds': minutes * 60 if minutes else None, 'episode_verified': False}, **kw)


class SeriesGuards(unittest.TestCase):
    SOURCE = {'title': 'Bald', 'topic': 'nachtwach', 'channel': 'SRF', 'duration': 52 * 60}

    def judge(self, row, source=None, kind='unknown'):
        meta = {'kind': kind, 'title': row['title']}
        rows = catalog.series_guards(meta, source or self.SOURCE, [row])
        return rows[0], matching.issues(meta, rows[0]), catalog.auto_choice(meta, rows) or catalog.work_choice(meta, rows)

    def test_long_video_is_not_the_series_of_short_episodes(self):
        row, issues, chosen = self.judge(series())
        self.assertIn(matching.SERIES_RUNTIME_FAR_ISSUE, issues)
        self.assertIsNone(chosen)
        # ohne die Regel wäre die Serie gewählt worden
        self.assertIsNotNone(catalog.work_choice({'kind': 'unknown', 'title': 'Bald'}, [series()]))

    def test_counter_examples_keep_the_series(self):
        for name, row, source, kind in (
                ('Folgen 25 min', series(minutes=25), None, 'unknown'), ('Laufzeit unbekannt', series(minutes=None), None, 'unknown'),
                ('Video 30 min', series(), dict(self.SOURCE, duration=30 * 60), 'unknown'),
                ('Folge bestätigt', series(episode_verified=True, season=1, episode=2), None, 'unknown'),
                ('Werk ist Serie', series(), None, 'series'),
                ('Sendung des Senders', series(), {'title': 'Die lange Nacht', 'topic': 'Bald', 'duration': 52 * 60}, 'unknown'),
                ('Folgen 15 min, Video 50', series(minutes=15), dict(self.SOURCE, duration=50 * 60), 'unknown')):
            got, issues, _ = self.judge(row, source, kind)
            self.assertNotIn(matching.SERIES_RUNTIME_FAR_ISSUE, issues, name)

    def test_sender_slot_is_no_programme(self):
        slot = series('phoenix history', 45, reference_id='tt17514692')
        source = {'title': 'Wie "Holocaust" ins Fernsehen kam', 'topic': 'phoenix history', 'channel': 'PHOENIX', 'duration': 88 * 60}
        for kind in ('unknown', 'series', 'movie'):
            got, issues, chosen = self.judge(slot, source, kind)
            self.assertIn(matching.SENDER_SLOT_ISSUE, issues, kind)
            self.assertIsNone(chosen, kind)
        got, issues, _ = self.judge(dict(slot, episode_verified=True, season=1, episode=3), source)
        self.assertNotIn(matching.SENDER_SLOT_ISSUE, issues)
        got, issues, _ = self.judge(series('phoenix runde', 45), dict(source, topic='phoenix runde'))
        self.assertNotIn(matching.SENDER_SLOT_ISSUE, issues)


class ExactNow(unittest.TestCase):
    def test_open_films_whose_title_hits_today_are_searched_once(self):
        long_title = 'Love around the World - Dokumentarfilm von Davor und Andela Rostuha,'
        imdb = [{'provider': 'IMDb Offline', 'kind': 'movie', 'reference_id': 'tt1'}]
        cases = (('a', 'review', [], long_title, 1, 4500), ('b', 'review', imdb, long_title, 1, 4500), ('c', 'review', [], 'Kein Treffer', 1, 4500),
                 ('d', 'review', [], long_title, 0, 4500), ('e', 'review', [], long_title, 1, 1200), ('f', 'matched', [], long_title, 1, 4500),
                 ('g', 'retry', [{'provider': 'TMDB', 'kind': 'movie', 'reference_id': '5'}], long_title, 1, 4500))
        asked = []

        class Archive:
            updated = 1

            def candidates(self, row, meta):
                asked.append(meta['title'])
                return [{'kind': 'movie', 'reference_id': 'tt14054860'}] if meta['title'] == 'Love around the World' else [{'kind': 'series'}]

        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, state, sug, text, active, seconds in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, text, 'movie', json.dumps({'title': text, 'kind': 'movie', 'suggestions': sug}), state, wid))
                    c.execute('INSERT INTO offers(id,work_id,payload,rank,seen,active) VALUES(?,?,?,1,0,?)',
                              ('o' + wid, wid, json.dumps({'title': text, 'channel': '3Sat', 'duration': seconds}), active))
                self.assertEqual(sorted(catalog.exact_now_works(c, Archive())), ['a', 'g'])
                self.assertEqual(set(asked), {'Love around the World', 'Kein Treffer'})
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_exact_now(svc), 0)
            with mock.patch.object(imdb_archive, 'ACTIVE', Archive()):
                self.assertEqual(catalog_service.Service.requeue_exact_now(svc), 2)
                self.assertEqual(catalog_service.Service.requeue_exact_now(svc), 0)
            with db() as c:
                self.assertEqual(dict(c.execute("SELECT id,state FROM works WHERE id IN ('a','b','f','g')")),
                                 {'a': 'pending', 'b': 'review', 'f': 'matched', 'g': 'pending'})

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_director_part();self.requeue_exact_now();'), 2)
        self.assertIn('catalog.series_guards(judged', src)


if __name__ == '__main__':
    unittest.main()
