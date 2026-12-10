"""0.6.377. (1) BEFUND-06376 H1: der Rücknahme-Eintrag eines früheren Laufs wird von einer späteren Runde nicht mehr verloren.
(2) PROBE-06376-REIHENFILME-PORTAL: Sendung heißt etwas anders als die Reihe der Filmdatenbank („Tatort Schimanski |
restauriert in HD“ → Tatort, „Komödienstadel“ → Der Komödienstadel)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06340  # noqa: E402
import test_v06376  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

ROWS = {'basics': ['tt0806910\ttvSeries\tTatort\tTatort\t0\t1970\t\\N\t90\tCrime',
                   'tt0103049\ttvEpisode\tKinderlieb\tKinderlieb\t0\t1991\t\\N\t87\tCrime',
                   'tt0083173\ttvEpisode\tDuisburg-Ruhrort\tDuisburg-Ruhrort\t0\t1981\t\\N\t97\tCrime',
                   'tt30827514\ttvSeries\tDer Komödienstadel\tDer Komödienstadel\t0\t1959\t\\N\t90\tComedy',
                   'tt9786414\ttvEpisode\tHerz ist Gold\tHerz ist Gold\t0\t2011\t\\N\t89\tComedy',
                   'tt0419353\ttvSeries\tNiedrig und Kuhnt\tNiedrig und Kuhnt\t0\t2003\t\\N\t45\tCrime',
                   'tt14008102\ttvEpisode\tKinderlieb\tKinderlieb\t0\t2009\t\\N\t\\N\tCrime',
                   'tt9999990\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama'],
        'ratings': ['tt0806910\t6.0\t10'],
        'episode': ['tt0103049\ttt0806910\t1\t250', 'tt0083173\ttt0806910\t1\t126', 'tt9786414\ttt30827514\t1\t111', 'tt14008102\ttt0419353\t7\t126'],
        'akas': ['tt0806910\t1\tTatort\tDE\t\\N\t\\N\t\\N\t0', 'tt30827514\t1\tDer Komödienstadel\tDE\t\\N\t\\N\t\\N\t0'],
        'crew': ['tt9999990\tnm1\t\\N'], 'principals': ['tt0103049\t1\tnm1\tactor\t\\N\t["X"]'],
        'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt9999990']}


class SendungNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with mock.patch.object(test_v06340, 'ROWS', ROWS):
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def hit(self, title, topic, minutes):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode({'kind': 'movie', 'title': title}, {'title': title, 'topic': topic, 'duration': minutes * 60, 'channel': 'WDR'})
        return (got[1]['reference_id'], got[1]['season'], got[1]['episode']) if got and got[1].get('episode_verified') else None

    def test_dated_title_under_two_word_sendung(self):
        self.assertEqual(self.hit('Kinderlieb (1991)', 'Tatort Schimanski | restauriert in HD', 87), ('tt0806910', 1, 250))
        self.assertEqual(self.hit('Duisburg Ruhrort (1981)', 'Tatort Schimanski | restauriert in HD', 97), ('tt0806910', 1, 126))

    def test_article_variant(self):
        self.assertEqual(self.hit('Herz ist Gold', 'Komödienstadel', 89), ('tt30827514', 1, 111))

    def test_guards(self):
        self.assertIsNone(self.hit('Kinderlieb', 'Tatort Schimanski | restauriert in HD', 87))        # ohne Jahr im Titel kein erstes Wort
        self.assertIsNone(self.hit('Kinderlieb (1991)', 'Tatort Schimanski | restauriert in HD', 45))  # Laufzeit passt nicht
        self.assertIsNone(self.hit('Loverboy (2013)', 'Tatort Schimanski | restauriert in HD', 88))    # keine solche Folge
        self.assertEqual(catalog.reihe_sendung_names('Die Kanzlei'), ['Die Kanzlei'])
        self.assertEqual(catalog.reihe_sendung_names('Terra X', dated=True), ['Terra X', 'Terra'])
        self.assertEqual(catalog.reihe_sendung_names('ZDF Magazin', dated=True), ['ZDF Magazin'])       # erstes Wort zu kurz
        self.assertEqual(catalog.reihe_title_pairs('Der Geheimcode – Harter Brocken', 'Filme'), catalog.reihe_pairs('Der Geheimcode – Harter Brocken'))


class EarlierEntry(unittest.TestCase):
    def test_entry_of_an_earlier_run_survives_a_later_round_and_its_undo(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            ids = test_v06376.fill(c)
            wid = ids['rev_tvdb']
            c.execute(catalog.RETRACTION_TABLE)
            old = json.dumps({'title': 'REV', 'kind': 'series', 'year': None, 'show_key': 'x', 'state': 'identified', 'attempts': 1, 'next_try': 0,
                              'meta': json.dumps({'title': 'REV', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1588221'}), 'genres': []})
            c.execute('INSERT INTO identity_retractions VALUES(?,?,?,?)', (wid, 'foreign', old, 1.0))
            self.assertEqual(catalog.retract_foreign_round(c, round=catalog.FOREIGN_ROUND3), 4)
            self.assertEqual(c.execute('SELECT rule FROM identity_retractions WHERE work_id=?', (wid,)).fetchone()[0], 'foreign_v06376')
            self.assertEqual(catalog.undo_foreign_identities(c, part='round3'), 4)
            self.assertEqual(tuple(c.execute('SELECT rule,before,at FROM identity_retractions WHERE work_id=?', (wid,)).fetchone()), ('foreign', old, 1.0))
            self.assertEqual(json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])['reference_id'], '172361')
            # die Rücknahme des ersten Laufs findet ihren Eintrag wieder
            self.assertEqual(catalog.undo_foreign_identities(c, part='series'), 1)
            self.assertEqual(json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])['reference_id'], 'tt1588221')


if __name__ == '__main__':
    unittest.main()
