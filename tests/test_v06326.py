"""0.6.326 – Björns Nachtauftrag 8.12.2026. Mac-Stichprobe: „Küchen der Welt“ (ARTE) blieb in „prüfen“, weil TVDB die Sendung
doppelt führt (zwei Nummern, beide bestätigen die Folge), obwohl TMDB sie eindeutig und mit bestätigter Folge kennt."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import matching  # noqa: E402

META = {'title': 'Küchen der Welt', 'kind': 'series'}


def cand(provider, ref, season=1, episode=4, title='Küchen der Welt', verified=True, **kw):
    base = {'kind': 'series', 'provider': provider, 'reference_id': ref, 'title': title, 'year': 2025, 'similarity': 1.0,
            'episode_verified': verified, 'season': season, 'episode': episode}
    base.update(kw)
    return base


class DuplicateProviderEntries(unittest.TestCase):
    def test_unique_provider_decides(self):
        chosen = matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633', season=2, episode=1), cand('TMDB', '287363')])
        self.assertEqual((chosen['provider'], chosen['reference_id']), ('TMDB', '287363'))
        self.assertTrue(chosen['duplicate_provider_resolved'])

    def test_also_when_unique_provider_counts_differently(self):
        chosen = matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363', season=3, episode=9)])
        self.assertEqual(chosen['provider'], 'TMDB')

    def test_two_unique_providers_must_agree(self):
        rows = [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363'), cand('IMDb Offline', 'tt1', season=5, episode=5)]
        self.assertIsNone(matching.choose(META, rows))
        rows[-1] = cand('IMDb Offline', 'tt1')
        self.assertEqual(matching.choose(META, rows)['provider'], 'IMDb Offline')      # Reihenfolge der Anbieter wie bisher

    def test_stays_open_without_a_unique_provider(self):
        self.assertIsNone(matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633', season=2)]))
        self.assertIsNone(matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '1'), cand('TMDB', '2')]))

    def test_cross_provider_numbering_conflict_unchanged(self):
        # ein Eintrag je Anbieter, verschiedene Zählung: bleibt wie bisher offen
        self.assertIsNone(matching.choose(META, [cand('TVDB', '460720'), cand('TMDB', '287363', season=3, episode=9)]))

    def test_different_shows_or_unverified_do_not_count(self):
        rows = [cand('TVDB', '460720'), cand('TVDB', '467633', season=2), cand('TMDB', '287363', title='Die Küche der Welt von gestern')]
        self.assertIsNone(matching.choose(META, rows))
        self.assertIsNone(matching.duplicate_provider_choice([cand('TVDB', '1'), cand('TVDB', '2'), cand('TMDB', '3', verified=False)]))
        films = [dict(cand('TVDB', '1'), kind='movie'), dict(cand('TVDB', '2'), kind='movie'), dict(cand('TMDB', '3'), kind='movie')]
        self.assertIsNone(matching.duplicate_provider_choice(films))

    def test_two_shows_of_one_provider_are_no_duplicate(self):
        # BEFUND-06326 H1: Doctor Who – TMDB 2005 und 2024 sind zwei Sendungen
        rows = [cand('TMDB', '57243', year=2005), cand('TMDB', '239770', year=2024), cand('TVDB', '78804', year=2005)]
        self.assertIsNone(matching.choose({'title': 'Doctor Who', 'kind': 'series'}, [dict(r, title='Doctor Who') for r in rows]))
        # Jahr des eindeutigen Anbieters passt nicht zum Doppel
        self.assertIsNone(matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363', year=2019)]))
        # ohne Jahr kein Urteil
        self.assertIsNone(matching.choose(META, [cand('TVDB', '460720', year=None), cand('TVDB', '467633'), cand('TMDB', '287363')]))
        self.assertEqual(matching.choose(META, [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363', year=2026)])['provider'], 'TMDB')

    def test_sender_count_must_fit(self):
        meta = dict(META, season=1, episode=4)
        rows = [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363')]
        self.assertEqual(matching.choose(meta, rows)['provider'], 'TMDB')
        rows[2] = cand('TMDB', '287363', season=3, episode=9)
        self.assertIsNone(matching.choose(meta, rows))
        self.assertEqual(matching.choose(META, rows)['provider'], 'TMDB')      # ohne Senderzählung gilt die des Anbieters

    def test_no_conflict_no_change(self):
        chosen = matching.choose(META, [cand('TVDB', '460720'), cand('TMDB', '287363')])
        self.assertEqual(chosen['provider'], 'TVDB')
        self.assertNotIn('duplicate_provider_resolved', chosen)


class Requeue(unittest.TestCase):
    def test_only_open_works_with_that_shape(self):
        import json
        import sqlite3
        import catalog
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        catalog.initialize(c)
        twin = [cand('TVDB', '460720'), cand('TVDB', '467633'), cand('TMDB', '287363')]
        rows = (('a', 'unknown', 'review', twin), ('b', 'series', 'review', twin[:2]), ('c', 'unknown', 'review', [twin[0], twin[2]]),
                ('d', 'unknown', 'matched', twin), ('e', 'unknown', 'review', [dict(x, plausibility_issues=['Laufzeit widersprüchlich']) for x in twin]),
                ('f', 'series', 'review', twin))
        for wid, kind, state, sug in rows:
            c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state) VALUES(?,?,?,?,?,?,?)',
                      (wid, 'Küchen der Welt', kind, None, '', json.dumps({'suggestions': sug}), state))
        self.assertEqual(sorted(catalog.duplicate_provider_works(c)), ['a', 'f'])
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("catalog.get_state(c,'duplicate_provider_v06326',False)", src)
        self.assertIn('catalog.duplicate_provider_works(c)', src)


if __name__ == '__main__':
    unittest.main()
