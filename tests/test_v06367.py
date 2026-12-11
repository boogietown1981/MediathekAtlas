"""0.6.367 (PROBE-06367-KLAMMERN): Folgetitel verliert die schließende Klammer nicht; vierstellige „Staffel“ (S2024/E01)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import imdb_archive  # noqa: E402
import metadata  # noqa: E402


class Brackets(unittest.TestCase):
    def test_episode_title_keeps_the_closing_bracket(self):
        self.assertEqual(metadata.episode_title('Der geheimnisvolle Bungalow (6/30)', 'In aller Freundschaft'), 'Der geheimnisvolle Bungalow (6/30)')
        self.assertEqual(metadata.episode_title('Frühlingserwachen (45)', 'Rote Rosen'), 'Frühlingserwachen (45)')

    def test_episode_title_without_inner_bracket_is_unchanged(self):
        self.assertEqual(metadata.episode_title('(Titel)', 'X'), 'Titel')
        self.assertEqual(metadata.episode_title('Bären sammeln (S04/E02) - Audiodeskription', 'X'), 'Bären sammeln - Audiodeskription')
        self.assertEqual(metadata.episode_title('Rote Rosen: Abschied', 'Rote Rosen'), 'Abschied')

    def test_four_digit_season_is_numbering(self):
        self.assertEqual(imdb_archive.episode_name('Sehnsucht (S2024/E01)'), 'Sehnsucht')
        self.assertEqual(imdb_archive.episode_name('Der Heiler (2/4) (S2016/E05)'), 'Der Heiler (2/4)')


if __name__ == '__main__':
    unittest.main()
