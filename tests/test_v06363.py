"""0.6.363 (PROBE-06363-PORTALREIHE): Portaltitel mit mehreren Reihen-Teilen – übrig bleibt der Folgetitel."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
import test_v06340  # noqa: E402

ROWS = {
    'basics': [
        'tt900\ttvSeries\tBrokenwood - Mord in Neuseeland\tThe Brokenwood Mysteries\t0\t2014\t\\N\t90\tCrime',
        'tt901\ttvEpisode\tMörderische Seiten\tDead Men Don\'t Shoot Ducks\t0\t2021\t\\N\t90\tCrime',
        'tt910\ttvSeries\tWolfsland\tWolfsland\t0\t2016\t\\N\t89\tCrime',
        'tt911\ttvEpisode\tEwig Dein\tEwig Dein\t0\t2016\t\\N\t89\tCrime',
        'tt920\ttvSeries\tMord im Revier\tMord im Revier\t0\t2025\t\\N\t89\tCrime',
        'tt921\ttvEpisode\tDie tote Braut\tDie tote Braut\t0\t2026\t\\N\t89\tCrime',
        'tt930\ttvSeries\tPrime Time\tPrime Time\t0\t1999\t\\N\t45\tComedy',
        'tt931\ttvEpisode\tDämonen\tDämonen\t0\t1999\t\\N\t45\tComedy',
        'tt940\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama',
    ],
    'ratings': ['tt900\t6.0\t10'],
    'episode': ['tt901\ttt900\t7\t3', 'tt911\ttt910\t1\t1', 'tt921\ttt920\t1\t2', 'tt931\ttt930\t1\t4'],
    'akas': ['tt900\t1\tBrokenwood - Mord in Neuseeland\tDE\tde\t\\N\t\\N\t0', 'tt901\t1\tMörderische Seiten\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt940\tnm1\t\\N'],
    'principals': ['tt901\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt940'],
}


class TopicRest(unittest.TestCase):
    def test_three_part_title_leaves_the_episode(self):
        pairs = catalog.reihe_title_pairs('Brokenwood - Mord in Neuseeland - Mörderische Seiten', 'Brokenwood - Mord in Neuseeland')
        self.assertIn(('Brokenwood - Mord in Neuseeland', 'Mörderische Seiten'), pairs)

    def test_capital_i_separates_like_a_pipe(self):
        self.assertEqual(catalog.reihe_title_pairs('Ewig Dein I Wolfsland', 'Wolfsland'), [('Wolfsland', 'Ewig Dein')])

    def test_no_part_belongs_to_the_sendung(self):
        self.assertIsNone(catalog.reihe_topic_rest('Eins – Zwei – Drei', 'Ganz andere Sendung'))

    def test_two_remaining_parts_stay_open(self):
        self.assertIsNone(catalog.reihe_topic_rest('Wolfsland – Ewig Dein – Zweiter Teil', 'Wolfsland'))

    def test_title_equal_to_sendung_gives_nothing(self):
        self.assertIsNone(catalog.reihe_topic_rest('Wolfsland', 'Wolfsland'))

    def test_generic_sendung_is_ignored(self):
        self.assertEqual(catalog.reihe_title_pairs('Ewig Dein I Wolfsland', 'Filme'), catalog.reihe_pairs('Ewig Dein I Wolfsland'))

    def test_wiring_marker(self):
        text = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('reihe_title_v06371', text)   # 0.6.364/0.6.365/0.6.369: Merker erneuert
        self.assertNotIn('reihe_title_v06360', text)


class PortalReiheEpisode(unittest.TestCase):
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

    def hit(self, title, topic, minutes=89):
        source = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': minutes * 60, 'description': ''}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode({'kind': 'movie', 'title': metadata.query_title(title)}, source)
        return (got[1].get('reference_id'), got[1].get('season'), got[1].get('episode'), got[1].get('episode_verified')) if got else None

    def test_brokenwood(self):
        self.assertEqual(self.hit('Brokenwood - Mord in Neuseeland - Mörderische Seiten', 'Brokenwood - Mord in Neuseeland', 90), ('tt900', 7, 3, True))

    def test_wolfsland(self):
        self.assertEqual(self.hit('Ewig Dein I Wolfsland', 'Wolfsland'), ('tt910', 1, 1, True))

    def test_mord_im_revier(self):
        self.assertEqual(self.hit('Mord im Revier - Ein Ruhrpott-Krimi - Die tote Braut', 'Mord im Revier - Ein Ruhrpott-Krimi'), ('tt920', 1, 2, True))

    def test_foreign_series_with_same_episode_name_is_not_taken(self):
        got = self.hit('Dämonen I Nord bei Nordwest', 'Nord bei Nordwest')
        self.assertFalse(got and got[3])


if __name__ == '__main__':
    unittest.main()
