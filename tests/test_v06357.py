"""0.6.357 (BEFUND-06356 H2): ein gespeicherter Vorschlag, dessen Laufzeit widerspricht, ist kein Rivale eines belegten Films."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_v06336 import imdb, tmdb, result  # noqa: E402


class ContradictedRival(unittest.TestCase):
    def rivals(self, chosen, suggestions):
        return catalog.unanswered_rivals({'kind': 'movie', 'title': 'Unter einem Dach', 'suggestions': suggestions}, chosen, result([chosen]))

    def test_rival_with_contradicting_runtime_does_not_hold_a_proven_film(self):
        stored = [tmdb(1995, '1', runtime_mismatch=True), tmdb(1990, '2', plausibility_issues=['Erscheinungsjahr widersprüchlich', 'Laufzeit widersprüchlich'])]
        self.assertEqual(self.rivals(imdb(2025, 'tt38682329', runtime_agrees=True), stored), [])

    def test_rival_without_that_objection_still_stands(self):
        stored = [tmdb(1995, '1', runtime_mismatch=True), tmdb(1990, '2'), tmdb(1980, '3', plausibility_issues=['Erscheinungsjahr widersprüchlich'])]
        self.assertEqual([r['reference_id'] for r in self.rivals(imdb(2025, 'tt38682329', runtime_agrees=True), stored)], ['2', '3'])

    def test_unproven_film_keeps_the_strict_rule(self):
        stored = [tmdb(1995, '1', runtime_mismatch=True)]                                     # Alhambra-Fall: ohne Beleg entscheidet nichts
        self.assertEqual(len(self.rivals(imdb(2025, 'tt38682329'), stored)), 1)
        self.assertEqual(len(self.rivals(imdb(2025, 'tt38682329', runtime_agrees=True, runtime_mismatch=True), stored)), 1)


if __name__ == '__main__':
    unittest.main()
