"""0.6.345 (BEFUND-06344): eine Neu-Suche ohne Netz löschte die gespeicherten TMDB-Vorschläge offener Kurzfilme. Vorschläge
eines Netz-Anbieters, der in der Runde nicht geantwortet hat, bleiben gespeichert; hat er geantwortet, gilt die Antwort."""
import json
import unittest
from unittest.mock import patch

import catalog
import core
import imdb_archive
from tests.test_v0683 import Worker
from tests.test_v06336 import STAMP, result, tmdb


class Rule(unittest.TestCase):
    META = {'kind': 'movie', 'title': 'Affenmädchen', 'suggestions': [tmdb(2021, '1'), {'provider': 'IMDb Offline', 'reference_id': 'tt1', 'kind': 'movie'},
                                                                        {'provider': 'TVDB', 'reference_id': '7', 'kind': 'series'}, 'kaputt', {'provider': 'TMDB'}]}

    def test_silent_providers_keep_their_suggestions(self):
        got = catalog.kept_suggestions(self.META, result([]))
        self.assertEqual([(s['provider'], s['reference_id'], s['kept_from_earlier']) for s in got], [('TMDB', '1', True), ('TVDB', '7', True)])
        got = catalog.kept_suggestions(self.META, result([], [{'provider': 'TMDB', 'status': 'paused', 'count': 0}]))
        self.assertEqual(len(got), 2)

    def test_an_answer_replaces_them(self):
        got = catalog.kept_suggestions(self.META, result([], [{'provider': 'TMDB', 'status': 'checked', 'count': 0}]))
        self.assertEqual([s['provider'] for s in got], ['TVDB'])
        got = catalog.kept_suggestions(self.META, result([tmdb(2020, '9')], [{'provider': 'TVDB', 'status': 'negative_cache', 'count': 0}]))
        self.assertEqual(got, [])

    def test_limit_and_empty(self):
        many = {'suggestions': [tmdb(2000 + i, str(i)) for i in range(30)]}
        self.assertEqual(len(catalog.kept_suggestions(many, result([]))), catalog.KEPT_SUGGESTIONS_MAX)
        self.assertEqual(catalog.kept_suggestions({}, None), [])


class EndToEnd(Worker):
    def fill(self, suggestions):
        with self.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS metadata_cache(id TEXT PRIMARY KEY,payload TEXT,checked REAL)')
            catalog.ingest(c, [{'title': 'Affenmädchen - Kurzfilm, Deutschland 2020', 'topic': 'Spielfilm', 'duration': 1380, 'channel': '3Sat',
                                'description': 'x' * 80, 'url_video': 'https://example.org/a.mp4', 'timestamp': STAMP}])
            wid, meta = c.execute('SELECT id,meta FROM works').fetchone()
            m = json.loads(meta);m['suggestions'] = suggestions
            c.execute("UPDATE works SET meta=?,state='pending',attempts=0,next_try=0 WHERE id=?", (json.dumps(m), wid))

    def search(self, res):
        with patch.object(core, 'candidates', side_effect=lambda *a, **k: json.loads(json.dumps(res))), \
             patch.object(imdb_archive, 'ACTIVE', self.archive):
            for _ in range(4):
                if not self.svc.metadata_once('identity'):break
        with self.db() as c:
            row = c.execute('SELECT state,meta FROM works').fetchone()
        return row['state'], json.loads(row['meta'])

    def test_offline_round_keeps_and_online_round_decides(self):
        self.fill([tmdb(2021, '1', title='Affenmädchen', runtime_agrees=True)])
        state, meta = self.search(result([]))                                              # ohne Netz: kein Anbieter antwortet
        self.assertIn(state, ('review', 'retry'))
        self.assertEqual([(s['provider'], str(s['reference_id']), s.get('kept_from_earlier')) for s in meta['suggestions']], [('TMDB', '1', True)])
        with self.db() as c:
            c.execute("UPDATE works SET state='pending',attempts=0,next_try=0")
            c.execute('DELETE FROM metadata_cache')
        state, meta = self.search(result([], [{'provider': 'TMDB', 'status': 'checked', 'count': 0}]))   # TMDB antwortet: kein Treffer
        self.assertEqual(meta.get('suggestions'), [])
        self.assertIn(state, ('review', 'retry'))


if __name__ == '__main__':
    unittest.main()
