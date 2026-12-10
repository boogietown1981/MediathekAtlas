"""0.6.356 (BEFUND-06355 H1): der belegte Reihenfilm geht dem Film vor, der nur wie der Folgetitel heißt."""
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
    'tt780\tmovie\tDer Wikinger\tDer Wikinger\t0\t1965\t\\N\t90\tAdventure',          # fremder Film, Laufzeit passt zufällig
    'tt781\ttvMovie\tKüssen verboten\tKüssen verboten\t0\t2022\t\\N\t88\tDrama',       # gleichnamig, Jahr UND Laufzeit passen
    'tt782\ttvMovie\tDie Toten am Meer - Küssen verboten\tDie Toten am Meer - Küssen verboten\t0\t2022\t\\N\t88\tCrime',
])


class ReiheBeforeEpisodeTitle(unittest.TestCase):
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

    def run_once(self, title, topic, year=2022):
        row = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': 88 * 60, 'description': ''}
        meta = {'kind': 'movie', 'title': metadata.query_title(title), 'year': year}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            local = self.archive.candidates(row, meta)
            rows = metadata.reihe_title_first(row, meta, local)
        judged = catalog.match_meta(meta, row)
        return [x['reference_id'] for x in local], [x['reference_id'] for x in rows], catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)

    def test_foreign_film_named_like_the_episode_gives_way(self):
        before, after, chosen = self.run_once('Der Wikinger (2) · NEU', 'Die Toten am Meer')
        self.assertEqual((before, after, (chosen or {}).get('reference_id')), (['tt780'], ['tt701'], 'tt701'))

    def test_same_named_film_of_that_year_keeps_the_work_open(self):
        before, after, chosen = self.run_once('Küssen verboten (5) · NEU', 'Die Toten am Meer')
        self.assertEqual((before, sorted(after), chosen), (['tt781'], ['tt781', 'tt782'], None))

    def test_without_a_reihe_film_nothing_changes(self):
        before, after, _ = self.run_once('Der Wikinger', 'Filme')
        self.assertEqual(before, after)
        before, after, _ = self.run_once('Der Wikinger', 'Eine andere Reihe')
        self.assertEqual((before, after), (['tt780'], ['tt780']))


if __name__ == '__main__':
    unittest.main()
