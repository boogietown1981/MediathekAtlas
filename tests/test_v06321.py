"""0.6.321 – Björns Nachtauftrag 8.12.2026 (Erkennung verbessern, auf Fehlzuordnungen achten). Aus den Mac-Stichproben
(PROBE-06320-OFFENE-TITEL, PROBE-06320-HANDPRUEFUNG): Filmjahr hinter einem Sprachvermerk, Fassungsvermerke im Suchtitel,
TVDB-Genre „Musical“ allein = Musiksendung, und der Magazin-Schutz (4.256 Ausgaben von „nano“ an einer fremden Telenovela)."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402


class FilmYearBehindNote(unittest.TestCase):
    def test_year_behind_language_note(self):
        self.assertEqual(metadata.film_suffix_year('Bleib bei uns - Spielfilm, Frankreich 2022 (Französisch)'), 2022)
        self.assertEqual(metadata.query_title('Bleib bei uns - Spielfilm, Frankreich 2022 (Französisch)'), 'Bleib bei uns')

    def test_plain_suffix_unchanged(self):
        self.assertEqual(metadata.film_suffix_year('Der Fall - Spielfilm, USA 1993'), 1993)
        self.assertIsNone(metadata.film_suffix_year('Bleib bei uns (Französisch)'))
        self.assertIsNone(metadata.film_suffix_year('Reise nach 2022 (Französisch)'))

    def test_version_notes_leave_query(self):
        for raw in ('Ein Sommer (Langfassung)', 'Ein Sommer (Türkische Fassung)'):
            self.assertEqual(metadata.query_title(raw), 'Ein Sommer', raw)
        # ein Klammerzusatz, der zum Titel gehört, bleibt
        for raw in ('Brazil (1985)', 'Der Pass (Teil 2)', 'M (Eine Stadt sucht einen Mörder)', 'Ein Sommer (Fassung 2020)'):
            self.assertEqual(metadata.query_title(raw), raw)


class TvdbMusical(unittest.TestCase):
    def test_musical_alone_is_music(self):
        self.assertEqual(metadata.tvdb_series_genres([{'name': 'Musical'}]), ['Musik'])

    def test_musical_with_story_genre_stays(self):
        found = metadata.tvdb_series_genres([{'name': 'Musical'}, {'name': 'Comedy'}])
        self.assertIn('Musical', found)
        self.assertNotIn('Musik', found)

    def test_empty_and_broken(self):
        self.assertEqual(metadata.tvdb_series_genres(None), [])
        self.assertEqual(metadata.tvdb_series_genres([{'id': 1}, 'x']), [])


def cand(**kw):
    base = {'kind': 'series', 'provider': 'TMDB', 'reference_id': '205001', 'title': 'Nano', 'genres': ['Drama'],
            'similarity': 1, 'episode_verified': False}
    base.update(kw)
    return base


class MagazineGuard(unittest.TestCase):
    ROW = {'channel': '3Sat', 'topic': 'nano', 'title': 'nano vom 8. Dezember 2026', 'duration': 1700}
    META = {'title': 'Nano', 'kind': 'series'}

    def run_guard(self, row, meta, found):
        with mock.patch.object(metadata, '_candidates', return_value={'candidates': found}):
            return metadata.candidates(row, meta, {})['candidates']

    def test_known_magazine_only_on_own_channel(self):
        self.assertEqual(metadata.known_magazine(self.ROW, self.META), ['Wissenschaft'])
        self.assertEqual(metadata.known_magazine({**self.ROW, 'channel': 'ARD'}, self.META), [])
        self.assertEqual(metadata.known_magazine({'channel': '3Sat', 'topic': 'Kulturzeit'}, {'title': 'Kulturzeit'}), [])

    def test_foreign_fiction_series_blocked(self):
        for genres in (['Drama'], ['Soap', 'Drama'], []):
            c = self.run_guard(self.ROW, self.META, [cand(genres=genres)])[0]
            self.assertTrue(c.get('magazine_contradicted'), genres)
            self.assertIn(metadata.MAGAZINE_ISSUE, c['plausibility_issues'])
            self.assertIn(metadata.MAGAZINE_ISSUE, matching.issues(self.META, c, work_only=True))

    def test_right_series_passes(self):
        # die echte Reihe des Magazins trägt nur Sachgenres
        c = self.run_guard(self.ROW, self.META, [cand(provider='TVDB', reference_id='7', genres=['Dokumentation'])])[0]
        self.assertFalse(c.get('magazine_contradicted'))
        self.assertNotIn(metadata.MAGAZINE_ISSUE, matching.issues(self.META, c, work_only=True))

    def test_verified_episode_wins(self):
        c = self.run_guard(self.ROW, self.META, [cand(episode_verified=True)])[0]
        self.assertFalse(c.get('magazine_contradicted'))
        self.assertNotIn(metadata.MAGAZINE_ISSUE, matching.issues(self.META, {**c, 'magazine_contradicted': True}, work_only=True))

    def test_other_shows_and_kinds_untouched(self):
        other = {'channel': 'ARD', 'topic': 'Nano', 'title': 'Nano', 'duration': 2700}
        self.assertFalse(self.run_guard(other, self.META, [cand()])[0].get('magazine_contradicted'))
        film = self.run_guard(self.ROW, self.META, [cand(kind='movie')])[0]
        self.assertFalse(film.get('magazine_contradicted'))
        sender = self.run_guard(self.ROW, self.META, [cand(provider='ARD Mediathek', genres=[])])[0]
        self.assertFalse(sender.get('magazine_contradicted'))

    def test_guard_failure_keeps_candidates(self):
        with mock.patch.object(metadata, 'known_magazine', side_effect=RuntimeError('x')), \
                mock.patch.object(metadata.diagnostics, 'error') as err:
            got = self.run_guard(self.ROW, self.META, [cand()])
        self.assertEqual(len(got), 1)
        err.assert_called_once()


class IdentitySuspect(unittest.TestCase):
    """Nur merken: viele Werke an einer Kennung mit kurzer, vollständiger Folgenliste und keiner bestätigten Folge."""
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        catalog.initialize(self.c)

    def fill(self, n, show='nano', ref='205001', verified=0):
        for i in range(n):
            meta = {'title': show, 'kind': 'series', 'provider': 'TMDB', 'reference_id': ref, 'episode_verified': i < verified}
            wid = '%s%d' % (show, i)
            self.c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'identified',?)",
                           (wid, show, 'series', None, show, json.dumps(meta), show))
            self.c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(
                {'title': 'nano vom %d. Tag' % i, 'channel': '3Sat', 'duration': 1700, 'topic': show}), None, 1, 0))
            self.c.execute('INSERT OR REPLACE INTO episode_queue VALUES(?,?,?,?,?)', (wid, time.time() + 86400, 3, 'unresolved', 1))

    def apply(self, episodes, show='nano', ref='205001', complete=True):
        cand = {'show_key': show, 'title': show, 'provider': 'TMDB', 'ref': ref, 'n': 0}
        return catalog.db_episode_apply(self.c, cand, episodes, complete)

    EPISODES = [{'season': 1, 'episode': i, 'title': 'Capítulo %d' % i, 'runtime': 45} for i in range(1, 11)]

    def test_noted_without_change(self):
        self.fill(60)
        before = self.c.execute('SELECT id,meta,state FROM works ORDER BY id').fetchall()
        out = self.apply(self.EPISODES)
        self.assertEqual(out['confirmed'], 0)
        suspects = catalog.get_state(self.c, 'identity_suspects', {})
        self.assertEqual(suspects['TMDB:205001'][1:], ['nano', 60, 10])
        self.assertEqual([tuple(r) for r in before], [tuple(r) for r in self.c.execute('SELECT id,meta,state FROM works ORDER BY id')])
        self.assertEqual(catalog.db_episode_overview(self.c)['identity_suspects'], 1)

    def test_not_noted_when_small_long_list_or_verified(self):
        self.fill(40)
        self.apply(self.EPISODES)                               # zu wenige Werke
        self.assertEqual(catalog.get_state(self.c, 'identity_suspects', {}), {})
        self.fill(60, show='lang', ref='2')
        self.apply(self.EPISODES * 3, show='lang', ref='2')     # 60 Werke, 30 Folgen: nicht mehr als das Dreifache
        self.fill(60, show='echt', ref='3', verified=1)
        self.apply(self.EPISODES, show='echt', ref='3')         # eine bestätigte Folge genügt als Gegenbeleg
        self.fill(60, show='halb', ref='4')
        self.apply(self.EPISODES, show='halb', ref='4', complete=False)
        self.assertEqual(catalog.get_state(self.c, 'identity_suspects', {}), {})

    def test_note_leaves_when_no_longer_true(self):
        self.fill(60)
        self.apply(self.EPISODES)
        self.assertIn('TMDB:205001', catalog.get_state(self.c, 'identity_suspects', {}))
        self.c.execute("UPDATE works SET meta=json_set(meta,'$.episode_verified',json('true')) WHERE id='nano0'")
        self.apply(self.EPISODES)
        self.assertEqual(catalog.get_state(self.c, 'identity_suspects', {}), {})


if __name__ == '__main__':
    unittest.main()
