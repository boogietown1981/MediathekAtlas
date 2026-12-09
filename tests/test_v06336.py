"""0.6.336 (BEFUND-06335 H1): eine Suche, bei der ein Anbieter nicht geantwortet hat, entscheidet nicht gegen dessen
gespeicherte Film-Vorschläge. PHOENIX-Doku „Alhambra“ (43 min) nahm ohne Netz den Spielfilm von 1940, weil die
gespeicherten TMDB-Vorschläge (1940/2001/2024) nicht mehr mitzählten. Gegenproben: der Anbieter hat geantwortet, der
Vorschlag meint denselben Film, Serien, IMDb-eigene Vorschläge."""
import json
import unittest
from unittest.mock import patch

import catalog
import core
import imdb_archive
from tests.test_v0683 import Worker

STAMP = 1782086400


def imdb(year=1940, ref='tt0032194', **kw):
    return dict({'kind': 'movie', 'provider': 'IMDb Offline', 'title': 'Alhambra', 'year': year, 'reference_id': ref, 'similarity': 1.0,
                 'confidence': 'high', 'reason': 'Exakter Titel im lokalen IMDb-Archiv'}, **kw)


def tmdb(year, ref, **kw):
    return dict({'kind': 'movie', 'provider': 'TMDB', 'title': 'Alhambra', 'year': year, 'reference_id': ref, 'similarity': 1.0}, **kw)


def result(candidates, checks=(), warnings=(), deferred=()):
    return {'candidates': list(candidates), 'warnings': list(warnings), 'deferred_providers': list(deferred), 'provider_checks': list(checks)}


class Rule(unittest.TestCase):
    META = {'kind': 'unknown', 'title': 'Alhambra', 'suggestions': [tmdb(1940, '1'), tmdb(2001, '2'), tmdb(2024, '3')]}

    def test_rivals_of_a_silent_provider_stand(self):
        got = catalog.unanswered_rivals(self.META, imdb(), result([imdb()]))
        self.assertEqual([(r['reference_id'], r['unanswered_rival']) for r in got], [('2', True), ('3', True)])
        for checks in ([{'provider': 'TMDB', 'status': 'paused', 'count': 0}], [{'provider': 'TMDB', 'status': 'error', 'count': 0}],
                       [{'provider': 'TVDB', 'status': 'checked', 'count': 0}]):
            self.assertEqual(len(catalog.unanswered_rivals(self.META, imdb(), result([imdb()], checks))), 2, checks)

    def test_an_answer_of_the_provider_replaces_the_old_suggestions(self):
        for res in (result([imdb()], [{'provider': 'TMDB', 'status': 'checked', 'count': 0}]),
                    result([imdb()], [{'provider': 'TMDB', 'status': 'negative_cache', 'count': 0}]),
                    result([imdb(), tmdb(1940, '1')])):
            self.assertEqual(catalog.unanswered_rivals(self.META, imdb(), res), [], res)

    def test_same_film_series_and_own_provider_are_no_rivals(self):
        def rivals(suggestions, chosen=None, kind='unknown'):
            return catalog.unanswered_rivals({'kind': kind, 'title': 'Alhambra', 'suggestions': suggestions}, chosen or imdb(), result([imdb()]))
        self.assertEqual(rivals([tmdb(1940, '1'), tmdb(1941, '4'), tmdb(None, '5')]), [])          # derselbe Film, Jahr ±1, ohne Jahr
        self.assertEqual(rivals([tmdb(2001, '2', kind='series')]), [])
        self.assertEqual(rivals([imdb(2001, 'tt2'), dict(tmdb(2001, '2'), provider='MediathekViewWeb')]), [])
        self.assertEqual(rivals([tmdb(2001, '')]), [])
        self.assertEqual(rivals([tmdb(2001, '2')], kind='series'), [])
        self.assertEqual(rivals([tmdb(2001, '2')], chosen=imdb(kind='series')), [])
        self.assertEqual(rivals([tmdb(2001, '2')], chosen=imdb(year=None)), [])
        self.assertEqual(catalog.unanswered_rivals(self.META, None, result([])), [])
        self.assertEqual(len(rivals([tmdb(2001, '2')], kind='movie')), 1)


class RuntimeProof(unittest.TestCase):
    """0.6.337 (BEFUND-06336 H1): mit Laufzeitbeleg stellt ein Anbieter, der den gewählten Film selbst nannte, keine Gegner."""

    def rivals(self, chosen, suggestions):
        return catalog.unanswered_rivals({'kind': 'unknown', 'title': 'Emily', 'suggestions': suggestions}, chosen, result([chosen]))

    def test_provider_that_named_the_chosen_film_is_no_rival(self):
        stored = [tmdb(2022, '1'), tmdb(1976, '2'), tmdb(2017, '3')]
        self.assertEqual(self.rivals(imdb(2022, runtime_agrees=True), stored), [])
        self.assertEqual(self.rivals(imdb(2022, runtime_mismatch=False, runtime_agrees=True, runtime_explained='doku_fassung'), stored), [])
        self.assertEqual(self.rivals(imdb(1983, runtime_explained='doku_fassung', runtime_agrees=True), [tmdb(1985, '1')]), [])   # Abstand 2

    def test_without_runtime_proof_the_strict_rule_stays(self):
        stored = [tmdb(1940, '1'), tmdb(2001, '2'), tmdb(2024, '3')]                          # Alhambra: Doku gegen Spielfilm 1940
        self.assertEqual(len(self.rivals(imdb(1940), stored)), 2)
        self.assertEqual(len(self.rivals(imdb(1940, runtime_agrees=False), stored)), 2)
        self.assertEqual(len(self.rivals(imdb(1940, runtime_agrees=True, runtime_mismatch=True), stored)), 2)
        self.assertEqual(len(self.rivals(imdb(1983), [tmdb(1985, '1')])), 1)

    def test_with_proof_other_films_of_other_providers_still_stand(self):
        stored = [tmdb(1963, '1'), tmdb(2006, '2')]                                           # Dinner for One: TMDB kennt 2021 nicht
        self.assertEqual(len(self.rivals(imdb(2021, runtime_agrees=True), stored)), 2)
        mixed = [tmdb(2022, '1'), dict(tmdb(1976, '9'), provider='TVDB')]                     # ein anderer stummer Anbieter widerspricht
        self.assertEqual([r['provider'] for r in self.rivals(imdb(2022, runtime_agrees=True), mixed)], ['TVDB'])


class EndToEnd(Worker):
    """Der ganze Weg: mit gespeichertem Rivalen bleibt das Werk offen und behält ihn; ohne ihn wird es zugeordnet."""

    def fill(self, suggestions):
        with self.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS metadata_cache(id TEXT PRIMARY KEY,payload TEXT,checked REAL)')
            catalog.ingest(c, [{'title': 'Alhambra', 'topic': 'Dokumentationen', 'duration': 2580, 'channel': 'PHOENIX',
                                'description': 'x' * 80, 'url_video': 'https://example.org/alhambra.mp4', 'timestamp': STAMP}])
            wid, meta = c.execute('SELECT id,meta FROM works').fetchone()
            m = json.loads(meta);m['suggestions'] = suggestions
            c.execute("UPDATE works SET meta=?,state='pending',attempts=0,next_try=0 WHERE id=?", (json.dumps(m), wid))
        return wid

    def search(self, res):
        with patch.object(core, 'candidates', side_effect=lambda *a, **k: json.loads(json.dumps(res))), \
             patch.object(imdb_archive, 'ACTIVE', self.archive):
            for _ in range(6):
                if not self.svc.metadata_once('identity'):break
        with self.db() as c:
            row = c.execute('SELECT state,meta FROM works').fetchone()
        return row['state'], json.loads(row['meta'])

    def test_silent_provider_keeps_the_work_open(self):
        self.fill([tmdb(1940, '1'), tmdb(2001, '2'), tmdb(2024, '3')])
        state, meta = self.search(result([imdb()]))
        self.assertEqual(state, 'review')
        self.assertNotEqual(meta.get('provider'), 'IMDb Offline')
        kept = {(s['provider'], str(s['reference_id'])) for s in meta['suggestions']}
        # 0.6.345: auch der gleichjährige TMDB-Vorschlag bleibt gespeichert (catalog.kept_suggestions), vorher nur die Rivalen
        self.assertEqual(kept, {('IMDb Offline', 'tt0032194'), ('TMDB', '1'), ('TMDB', '2'), ('TMDB', '3')})
        state, meta = self.search(result([imdb()]))                                        # zweite Runde: bleibt offen
        self.assertEqual(state, 'review')
        self.assertIn(('TMDB', '2'), {(s['provider'], str(s['reference_id'])) for s in meta['suggestions']})

    def test_without_rival_the_film_is_taken_as_before(self):
        self.fill([tmdb(1940, '1')])
        state, meta = self.search(result([imdb()]))
        self.assertIn(state, ('matched', 'identified'))
        self.assertEqual((meta.get('provider'), meta.get('reference_id')), ('IMDb Offline', 'tt0032194'))

    def test_answering_provider_decides_again(self):
        self.fill([tmdb(2001, '2')])
        state, meta = self.search(result([imdb()], [{'provider': 'TMDB', 'status': 'checked', 'count': 0}]))
        self.assertIn(state, ('matched', 'identified'))
        self.assertEqual(meta.get('reference_id'), 'tt0032194')


if __name__ == '__main__':
    unittest.main()
