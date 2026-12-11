"""0.6.359 (PROBE-06359-OFFENE-TITEL): „·“ als Trenner, Sendung zusätzlich als Reihe."""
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
import test_v06354  # noqa: E402

ROWS = dict(test_v06354.ROWS, basics=test_v06354.ROWS['basics'] + [
    'tt790\ttvMovie\tDer Ranger - Paradies Heimat\tDer Ranger - Paradies Heimat\t0\t2018\t\\N\t89\tDrama',
    'tt791\ttvMovie\tDer Ranger - Paradies Heimat: Junge Liebe\tDer Ranger - Paradies Heimat: Junge Liebe\t0\t2021\t\\N\t88\tDrama',
    'tt792\ttvMovie\tDie Diplomatin - Tod einer Nonne\tDie Diplomatin - Tod einer Nonne\t0\t2022\t\\N\t89\tCrime',
    'tt793\ttvMovie\tDer Masuren-Krimi - Mord in Galindien\tDer Masuren-Krimi - Mord in Galindien\t0\t2022\t\\N\t89\tCrime',
])


class Pairs(unittest.TestCase):
    def test_dot_separates_and_sendung_is_a_reihe_too(self):
        self.assertIn(('Der Ranger - Paradies Heimat', 'Junge Liebe'), catalog.reihe_title_pairs('Junge Liebe · Der Ranger (5)', 'Der Ranger - Paradies Heimat'))
        self.assertIn(('Die Diplomatin', 'Tod einer Nonne'), catalog.reihe_title_pairs('Tod einer Nonne – Die Diplomatin in Rom', 'Die Diplomatin'))
        self.assertEqual(catalog.reihe_title_pairs('Mord in Galindien · Der Masuren-Krimi (Audiodeskription)', 'Der Masuren-Krimi')[0],
                         ('Der Masuren-Krimi', 'Mord in Galindien'))

    def test_what_adds_nothing(self):
        base = catalog.reihe_pairs('Der Wikinger – Die Toten am Meer')
        for topic in ('Filme im Ersten', 'Spielfilm', '', None, 'Die Toten am Meer', 'Der Wikinger'):
            self.assertEqual(catalog.reihe_title_pairs('Der Wikinger – Die Toten am Meer', topic), base, topic)
        self.assertEqual(catalog.reihe_title_pairs('Unter einem Dach (3) · NEU', 'Schule am Meer'), [('Schule am Meer', 'Unter einem Dach')])
        self.assertEqual(catalog.reihe_title_pairs('Tatort', 'Tatort'), [])


class WithArchive(unittest.TestCase):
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

    def found(self, title, topic, year):
        row = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': 88 * 60, 'description': ''}
        meta = {'kind': 'movie', 'title': metadata.query_title(title), 'year': year}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            rows = metadata.reihe_title_first(row, meta, self.archive.candidates(row, meta))
        judged = catalog.match_meta(meta, row)
        return [r['reference_id'] for r in rows], ((catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)) or {}).get('reference_id')

    def test_films_are_found(self):
        self.assertEqual(self.found('Junge Liebe · Der Ranger (5)', 'Der Ranger - Paradies Heimat', 2021), (['tt791'], 'tt791'))
        self.assertEqual(self.found('Tod einer Nonne – Die Diplomatin in Rom', 'Die Diplomatin', 2022), (['tt792'], 'tt792'))
        self.assertEqual(self.found('Mord in Galindien · Der Masuren-Krimi (Audiodeskription)', 'Der Masuren-Krimi', 2022), (['tt793'], 'tt793'))

    def test_first_film_of_the_reihe_is_never_taken_for_an_episode(self):
        self.assertEqual(self.found('Sturm · Der Ranger (6)', 'Der Ranger - Paradies Heimat', 2021), ([], None))


if __name__ == '__main__':
    unittest.main()
