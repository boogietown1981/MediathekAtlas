"""0.6.268 – geteilte Anbieterantworten (reference_share) absichern: externe Bewertung 2.12.2026, am Code belegt."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reference_share  # noqa: E402

META = {'kind': 'movie', 'title': 'Der Film', 'year': 2001}


def answer(**extra):
    cand = {'provider': 'IMDb Offline', 'reference_id': 'tt0000001', 'kind': 'movie', 'title': 'Der Film', 'year': 2001,
            'similarity': 1.0, 'reference_runtime_seconds': 6000}
    cand.update(extra)
    return {'candidates': [cand], 'warnings': [], 'deferred_providers': [],
            'provider_checks': [{'provider': 'IMDb Offline', 'status': 'checked', 'count': 1},
                                {'provider': 'TMDB', 'status': 'not_configured', 'count': 0}]}


class Shared(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root = Path(t.name)
        self.calls = 0

    def lookup(self, result):
        def fn(row, meta, settings):
            self.calls += 1
            import video_causality
            r = json.loads(json.dumps(result))
            for c in r['candidates']:
                video_causality.annotate(row, c)
            return r
        return fn

    def test_runtime_judged_per_offer(self):
        full = {'duration': 6000}
        first = reference_share.wrap(self.root, self.lookup(answer()), 'A', now=1)(full, dict(META), {})
        self.assertFalse(first['candidates'][0].get('runtime_mismatch'))
        stored = json.loads(sqlite3.connect(self.root / 'reference_share.sqlite3').execute('SELECT payload FROM shared_lookups').fetchone()[0])
        self.assertEqual(stored['format'], 2)
        self.assertNotIn('source_duration_seconds', stored['result']['candidates'][0])
        # gleiche Laufzeit: aus dem Speicher, mit der eigenen Laufzeit bewertet
        same = reference_share.wrap(self.root, self.lookup(answer()), 'B', now=2)({'duration': 6050}, dict(META), {})
        self.assertEqual(self.calls, 1)
        self.assertEqual(same['shared_from'], 'A')
        self.assertEqual(same['candidates'][0]['source_duration_seconds'], 6050)
        # Trailer (90 s) desselben Titels: nicht aus dem Speicher, eigene Prüfung
        short = reference_share.wrap(self.root, self.lookup(answer()), 'C', now=3)({'duration': 90}, dict(META), {})
        self.assertEqual(self.calls, 2)
        self.assertNotIn('shared_from', short)
        self.assertTrue(short['candidates'][0].get('runtime_mismatch'))

    def test_first_offer_mismatch_not_inherited(self):
        reference_share.wrap(self.root, self.lookup(answer()), 'A', now=1)({'duration': 90}, dict(META), {})
        # wird mit 90 s gespeichert; ein volles Angebot fragt frisch (Laufzeit weicht ab) statt den Widerspruch zu erben
        full = reference_share.wrap(self.root, self.lookup(answer()), 'B', now=2)({'duration': 6000}, dict(META), {})
        self.assertFalse(full['candidates'][0].get('runtime_mismatch'))
        stored = reference_share.get(self.root, META, now=3)
        self.assertNotIn('runtime_mismatch', stored['candidates'][0])

    def test_verified_episode_tied_to_first_offer_is_not_shared(self):
        r = answer(runtime_agrees=True, episode_verified=True)
        reference_share.put(self.root, META, r, 'A', now=1, row={'duration': 6000})
        self.assertFalse(reference_share.get(self.root, META, now=2)['candidates'][0]['episode_verified'])

    def test_provider_error_or_pause_not_stored(self):
        for checks, warnings in (([{'provider': 'TMDB', 'status': 'error', 'count': 0}], ['TMDB: HTTP 500']),
                                 ([{'provider': 'TMDB', 'status': 'paused', 'count': 0}], []),
                                 ([], ['Wikidata: Zeitüberschreitung'])):
            r = {**answer(), 'provider_checks': checks, 'warnings': warnings}
            self.assertFalse(reference_share.put(self.root, META, r, 'A', now=1), checks)
        self.assertIsNone(reference_share.get(self.root, META, now=2))

    def test_new_key_invalidates(self):
        reference_share.put(self.root, META, answer(), 'A', now=1, row={'duration': 6000})
        self.assertIsNotNone(reference_share.get(self.root, META, now=2, row={'duration': 6000}, settings={'tmdb': ''}))
        self.assertIsNone(reference_share.get(self.root, META, now=2, row={'duration': 6000}, settings={'tmdb': 'abc'}))

    def test_old_entries_ignored_counted_and_removed(self):
        db = reference_share._connect(self.root)
        with db:
            old = answer(runtime_mismatch=True, source_duration_seconds=90)
            db.execute('INSERT INTO shared_lookups VALUES(?,?,?,?)', (reference_share.key(META), 1, 'A', json.dumps(old)))
            db.execute('INSERT INTO shared_lookups VALUES(?,?,?,?)', ('movie|x|2000||', 1, 'A',
                       json.dumps({**answer(episode_verified=True), 'warnings': ['TMDB: HTTP 500']})))
        db.close()
        self.assertIsNone(reference_share.get(self.root, META, now=2))
        counts = reference_share.audit(self.root)
        self.assertEqual((counts['old_format'], counts['old_runtime_mismatch'], counts['old_episode_verified'], counts['old_incomplete'],
                          counts['old_missing_keys'], counts['removed']), (2, 1, 1, 1, 2, 0))
        self.assertEqual(reference_share.audit(self.root, drop=True)['removed'], 2)
        self.assertEqual(reference_share.stats(self.root)['stored'], 0)

    def test_heal_wired_once(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn("counts=reference_share.audit(ROOT,drop=True)", src)
        self.assertIn("marker=ROOT/'reference_share_v2.done'", src)


if __name__ == '__main__':
    unittest.main()
