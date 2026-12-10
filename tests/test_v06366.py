"""0.6.366 (BEFUND-06365 H1): Folgetitel behält die schließende Klammer; der Kandidat trägt den Folgetitel des Angebots."""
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
import test_v06365  # noqa: E402

ROWS = dict(test_v06365.ROWS)
ROWS['basics'] = ROWS['basics'] + ['tt922\ttvEpisode\tPadoue, Italie\tPadoue, Italie\t0\t2016\t\\N\t26\tDocumentary',
                                   'tt923\ttvEpisode\tLa Roche-Guyon\tLa Roche-Guyon\t0\t2016\t\\N\t26\tDocumentary']
ROWS['episode'] = ROWS['episode'] + ['tt922\ttt920\t1\t3', 'tt923\ttt920\t\\N\t\\N']


class EpisodeName(unittest.TestCase):
    def test_bracket_inside_the_name_stays_closed(self):
        self.assertEqual(imdb_archive.episode_name('Padoue (Italie)'), 'Padoue (Italie)')

    def test_plain_names_and_numbering_are_unchanged(self):
        self.assertEqual(imdb_archive.episode_name('Der Heiler (S01/E12)'), 'Der Heiler')
        self.assertEqual(imdb_archive.episode_name('(Titel)'), 'Titel')
        self.assertEqual(imdb_archive.episode_name('Titel.'), 'Titel')


class ShownTitle(unittest.TestCase):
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

    def got(self, title, topic, minutes, kind='unknown', description=''):
        source = {'title': title, 'topic': topic, 'channel': 'X', 'duration': minutes * 60, 'description': description}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            return catalog.reihe_episode({'kind': kind, 'title': metadata.query_title(title)}, source, strict=kind == 'unknown')

    def test_candidate_keeps_the_closing_bracket(self):
        got = self.got("Jardins d'ici et d'ailleurs - Padoue (Italie)", 'Découverte', 26)
        self.assertEqual((got[1]['season'], got[1]['episode'], got[1]['episode_title']), (1, 3, 'Padoue (Italie)'))

    def test_candidate_carries_the_german_title_for_an_original_episode(self):
        title = 'Mörderische Seiten | Brokenwood – Mord in Neuseeland: Mörderische Seiten'
        got = self.got(title, 'Brokenwood - Mord in Neuseeland', 92, kind='movie',
                       description='Spielfilm Neuseeland 2019 (Brokenwood Mysteries - A Real Page Turner) Die Lesung …')
        self.assertEqual(got[1]['episode_title'], 'Mörderische Seiten')

    def test_episode_without_imdb_number_stays_open(self):
        # BEFUND-06365 H2: „La Roche-Guyon“ hat bei IMDb keine Staffel/Folge – kein Beleg, bleibt offen
        self.assertIsNone(self.got("Jardins d'ici et d'ailleurs - La Roche Guyon (France)", 'Découverte', 26))


if __name__ == '__main__':
    unittest.main()
