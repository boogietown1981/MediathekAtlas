"""0.6.365 (BEFUND-06364): strenger Reihen-Beleg auch für Art „unbekannt“, Länderzusatz als zweite Lesart, deutscher Folgetitel bleibt."""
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
        'tt910\ttvMiniSeries\tGalapagos\tGalapagos\t0\t2024\t\\N\t\\N\tDocumentary',
        'tt911\ttvEpisode\tVerstecktes Paradies\tVerstecktes Paradies\t0\t2024\t\\N\t44\tDocumentary',
        'tt912\ttvMiniSeries\tGalapagos\tGalapagos\t0\t2006\t\\N\t180\tDocumentary',
        'tt913\ttvEpisode\tBorn of Fire\tBorn of Fire\t0\t2006\t\\N\t50\tDocumentary',
        'tt920\ttvSeries\tJardins d\'ici et d\'ailleurs\tJardins d\'ici et d\'ailleurs\t0\t2016\t\\N\t26\tDocumentary',
        'tt921\ttvEpisode\tVilla d\'Este\tVilla d\'Este\t0\t2016\t\\N\t26\tDocumentary',
        'tt930\ttvSeries\tZweimal\tZweimal\t0\t2020\t\\N\t45\tCrime',
        'tt931\ttvEpisode\tDer Fall\tDer Fall\t0\t2021\t\\N\t45\tCrime',
        'tt932\ttvEpisode\tDer Fall\tDer Fall\t0\t2022\t\\N\t45\tCrime',
        'tt940\tmovie\tEin Film\tEin Film\t0\t2001\t\\N\t90\tDrama',
    ],
    'ratings': ['tt900\t6.0\t10'],
    'episode': ['tt901\ttt900\t6\t2', 'tt911\ttt910\t1\t2', 'tt913\ttt912\t1\t1', 'tt921\ttt920\t1\t16', 'tt931\ttt930\t1\t1', 'tt932\ttt930\t1\t2'],
    'akas': ['tt900\t1\tBrokenwood - Mord in Neuseeland\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt940\tnm1\t\\N'],
    'principals': ['tt901\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt940'],
}


class StrictReihe(unittest.TestCase):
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

    def got(self, title, topic, minutes, kind='unknown', description='', strict=True):
        source = {'title': title, 'topic': topic, 'channel': 'X', 'duration': minutes * 60, 'description': description}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            return catalog.reihe_episode({'kind': kind, 'title': metadata.query_title(title)}, source, strict=strict)

    def ref(self, *a, **k):
        got = self.got(*a, **k)
        return (got[1].get('reference_id'), got[1].get('season'), got[1].get('episode')) if got else None

    def test_unknown_kind_gets_the_strict_proof(self):
        got = self.got('Galapagos - Verstecktes Paradies', 'Dokumentationen', 43)
        self.assertEqual((got[1]['reference_id'], got[1]['season'], got[1]['episode']), ('tt910', 1, 2))
        self.assertEqual(got[0]['kind'], 'series')
        self.assertNotIn('series_film', got[1])

    def test_unknown_kind_without_strict_stays_untouched(self):
        self.assertIsNone(self.got('Galapagos - Verstecktes Paradies', 'Dokumentationen', 43, strict=False))

    def test_country_addition_is_a_second_reading(self):
        got = self.got("Jardins d'ici et d'ailleurs - Villa d'Este (Italie)", 'Découverte', 26)
        self.assertEqual((got[1]['reference_id'], got[1]['season'], got[1]['episode']), ('tt920', 1, 16))
        self.assertEqual(got[0]['episode_title'], "Villa d'Este (Italie)")

    def test_two_episodes_of_that_name_stay_open(self):
        self.assertIsNone(self.got('Zweimal - Der Fall', 'Krimi', 45))

    def test_unknown_episode_gives_no_unverified_reihe(self):
        self.assertIsNone(self.got('Galapagos - Etwas ganz anderes', 'Dokumentationen', 43))

    def test_original_title_keeps_the_german_episode_title(self):
        title = 'Mörderische Seiten | Brokenwood – Mord in Neuseeland: Mörderische Seiten'
        got = self.got(title, 'Brokenwood - Mord in Neuseeland', 92, kind='movie', strict=False,
                       description='Spielfilm Neuseeland 2019 (Brokenwood Mysteries - A Real Page Turner) Die Lesung …')
        self.assertEqual((got[1]['reference_id'], got[1]['season'], got[1]['episode']), ('tt900', 6, 2))
        self.assertEqual(got[0]['episode_title'], 'Mörderische Seiten')
        self.assertIn('Mörderische Seiten', got[1]['series_film_title'])
        self.assertNotIn('Page Turner', got[1]['series_film_title'])

    def test_wiring(self):
        text = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("hit=catalog.reihe_episode(m,entry['source'],strict=True)", text)
        self.assertIn("if (not chosen and m.get('kind')=='unknown') or (not recognized and m.get('kind')=='series'):", text)
        self.assertIn('reihe_title_v06370', text)   # 0.6.369: Merker erneuert


if __name__ == '__main__':
    unittest.main()
