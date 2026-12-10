"""0.6.364 (BEFUND-06363, PROBE-06364): Originalfolge aus dem Kopf der Beschreibung „Gattung Land Jahr (Reihe - Folge)“."""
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
        'tt900\ttvSeries\tThe Brokenwood Mysteries\tThe Brokenwood Mysteries\t0\t2014\t\\N\t90\tCrime',
        'tt901\ttvEpisode\tA Real Page Turner\tA Real Page Turner\t0\t2019\t\\N\t92\tCrime',
        'tt902\ttvEpisode\tDead Men Don\'t Shoot Ducks\tDead Men Don\'t Shoot Ducks\t0\t2019\t\\N\t92\tCrime',
        'tt940\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama',
    ],
    'ratings': ['tt900\t6.0\t10'],
    'episode': ['tt901\ttt900\t6\t2', 'tt902\ttt900\t6\t3'],
    'akas': ['tt900\t1\tBrokenwood - Mord in Neuseeland\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt940\tnm1\t\\N'],
    'principals': ['tt901\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt940'],
}
HEAD = 'Spielfilm Neuseeland 2019 (Brokenwood Mysteries - A Real Page Turner) Die Lesung des Bestsellerautors Jack Rudd (Matt Whelan) …'


class OriginalHead(unittest.TestCase):
    def test_bracket_after_head_names_the_episode(self):
        self.assertEqual(catalog.reihe_original_episode(HEAD), 'A Real Page Turner')

    def test_film_original_title_without_reihe_is_not_an_episode(self):
        self.assertIsNone(catalog.reihe_original_episode('Spielfilm USA 1999 (The Sixth Sense) Ein Junge …'))

    def test_bracket_later_in_the_text_is_ignored(self):
        self.assertIsNone(catalog.reihe_original_episode('Die Lesung von Jack Rudd (Matt Whelan - Autor) versetzt 2019 alle in Aufregung.'))
        self.assertIsNone(catalog.reihe_original_episode('Ein Satz. Spielfilm Neuseeland 2019 (Brokenwood Mysteries - A Real Page Turner)'))

    def test_empty(self):
        self.assertIsNone(catalog.reihe_original_episode(None))


class OriginalEpisode(unittest.TestCase):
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

    def hit(self, description):
        title = 'Mörderische Seiten | Brokenwood – Mord in Neuseeland: Mörderische Seiten'
        source = {'title': title, 'topic': 'Brokenwood - Mord in Neuseeland', 'channel': 'ARD', 'duration': 92 * 60, 'description': description}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode({'kind': 'movie', 'title': metadata.query_title(title)}, source)
        return (got[1].get('reference_id'), got[1].get('season'), got[1].get('episode'), bool(got[1].get('episode_verified'))) if got else None

    def test_original_title_finds_the_episode(self):
        self.assertEqual(self.hit(HEAD), ('tt900', 6, 2, True))

    def test_without_the_head_no_verified_episode(self):
        got = self.hit('Die Lesung des Bestsellerautors Jack Rudd versetzt seine Krimifans in Aufregung.')
        self.assertFalse(got and got[3])

    def test_unknown_original_title_gives_no_verified_episode(self):
        got = self.hit('Spielfilm Neuseeland 2019 (Brokenwood Mysteries - Something Else Entirely) …')
        self.assertFalse(got and got[3])


if __name__ == '__main__':
    unittest.main()
