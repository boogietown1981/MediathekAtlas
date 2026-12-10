"""0.6.360 (BEFUND-06359): Reihenfilm als IMDb-Folge – „·“ trennt, die Sendung des Angebots ist zusätzlich Reihe."""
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
        'tt800\ttvSeries\tDer Ranger - Paradies Heimat\tDer Ranger - Paradies Heimat\t0\t2018\t\\N\t89\tDrama',
        'tt801\ttvEpisode\tJunge Liebe\tJunge Liebe\t0\t2021\t\\N\t88\tDrama',
        'tt802\ttvEpisode\tSturm\tSturm\t0\t2021\t\\N\t88\tDrama',
        'tt810\ttvSeries\tDie Diplomatin\tDie Diplomatin\t0\t2016\t\\N\t89\tCrime',
        'tt811\ttvEpisode\tTod einer Nonne\tTod einer Nonne\t0\t2022\t\\N\t89\tCrime',
        'tt820\ttvSeries\tDer Masuren-Krimi\tDer Masuren-Krimi\t0\t2021\t\\N\t89\tCrime',
        'tt821\ttvEpisode\tMord in Galindien\tMord in Galindien\t0\t2022\t\\N\t89\tCrime',
        'tt830\ttvSeries\tZweimal\tZweimal\t0\t2020\t\\N\t89\tCrime',
        'tt831\ttvEpisode\tDer Fall\tDer Fall\t0\t2021\t\\N\t89\tCrime',
        'tt832\ttvEpisode\tDer Fall\tDer Fall\t0\t2022\t\\N\t89\tCrime',
        'tt840\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama',
    ],
    'ratings': ['tt800\t6.0\t10'],
    'episode': ['tt801\ttt800\t1\t5', 'tt802\ttt800\t1\t6', 'tt811\ttt810\t1\t8', 'tt821\ttt820\t4\t2', 'tt831\ttt830\t1\t1', 'tt832\ttt830\t1\t2'],
    'akas': ['tt800\t1\tDer Ranger - Paradies Heimat\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt840\tnm1\t\\N'],
    'principals': ['tt801\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt840'],
}


class ReiheEpisode(unittest.TestCase):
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

    def hit(self, title, topic, minutes=88):
        source = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': minutes * 60, 'description': ''}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode({'kind': 'movie', 'title': metadata.query_title(title)}, source)
        return (got[1].get('reference_id'), got[1].get('season'), got[1].get('episode'), got[1].get('episode_verified')) if got else None

    def test_dot_separates_reihe_and_episode(self):
        self.assertEqual(self.hit('Mord in Galindien · Der Masuren-Krimi (Audiodeskription)', 'Der Masuren-Krimi'), ('tt820', 4, 2, True))

    def test_sendung_is_the_reihe_when_the_title_names_it_differently(self):
        self.assertEqual(self.hit('Junge Liebe · Der Ranger (5)', 'Der Ranger - Paradies Heimat'), ('tt800', 1, 5, True))
        self.assertEqual(self.hit('Tod einer Nonne – Die Diplomatin in Rom', 'Die Diplomatin'), ('tt810', 1, 8, True))

    def test_sendung_alone_never_makes_an_unverified_reihe_film(self):
        # kein Folgentitel bei IMDb: über die Sendung gibt es nur den strengen Beleg, sonst nichts
        self.assertIsNone(self.hit('Unbekannte Folge – Die Diplomatin in Rom', 'Die Diplomatin'))
        self.assertIsNone(self.hit('Ein Film', 'Die Diplomatin'))
        self.assertIsNone(self.hit('Junge Liebe', 'Filme'))

    def test_reihe_named_in_the_title_keeps_the_old_way(self):
        # zwei Folgen dieses Namens: wie bei „Folge – Reihe“ seit 0.6.190 Reihenfilm der Reihe, Folge ungeprüft
        self.assertEqual(self.hit('Der Fall · Zweimal', 'Zweimal'), ('tt830', None, None, False))
        self.assertEqual(self.hit('Der Fall – Zweimal', 'Zweimal'), ('tt830', None, None, False))


if __name__ == '__main__':
    unittest.main()
