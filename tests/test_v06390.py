"""0.6.390 (BEFUND-06389 H1, „Eisbär, Affe & Co.“): führt die Folgenliste unter einem Namen mehrere Teile („Umzug“, „Umzug (II)“),
wird ein Angebot mit anderer Teilnummer („Umzug (1)“) nicht über den Namen allein bestätigt – zwei verschiedene Sendungen
landeten sonst unter derselben Folge in einem Werk."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fernsehserien as fs  # noqa: E402
import meshjournal  # noqa: E402
import metadata  # noqa: E402

SHOW = 'Eisbär, Affe & Co.'
LIST = [{'season': 2, 'episode': 9, 'title': 'Umzug'}, {'season': 2, 'episode': 29, 'title': 'Umzug (II)'},
        {'season': 2, 'episode': 10, 'title': 'Nachwuchs'}, {'season': 3, 'episode': 1, 'title': 'Abschied (1)'}]


class Teilnummer(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual([fs.part_number(t) for t in ('Umzug', 'Umzug (1)', 'Umzug (II)', 'Umzug (99)', 'Umzug (Hörfassung)')], [None, 1, 2, None, None])   # 0.6.391: (99) ist eine Folgennummer
        self.assertEqual(fs.part_base('Umzug (II)'), fs.part_base('Umzug (1)'))

    def test_exact_title_still_hits(self):
        e, why = fs.title_hit(LIST, 'Folge 83: Umzug', SHOW)
        self.assertEqual((e['season'], e['episode']), (2, 9), why)

    def test_other_part_is_not_the_same_episode(self):
        e, why = fs.title_hit(LIST, 'Folge 63: Umzug (1)', SHOW)
        self.assertIsNone(e);self.assertEqual(why, fs.PART_REASON)

    def test_roman_part_hits_its_own_entry(self):
        e, why = fs.title_hit(LIST, 'Folge 99: Umzug (II)', SHOW)
        self.assertEqual((e['season'], e['episode']), (2, 29), why)

    def test_single_entry_keeps_the_old_behaviour(self):
        # die Liste führt den Namen nur einmal: Teilnummer am Angebot oder an der Liste stört wie bisher nicht
        e, _ = fs.title_hit(LIST, 'Folge 5: Nachwuchs (1)', SHOW)
        self.assertEqual((e['season'], e['episode']), (2, 10))
        e, _ = fs.title_hit(LIST, 'Folge 7: Abschied', SHOW)
        self.assertEqual((e['season'], e['episode']), (3, 1))

    def test_rules_rev_raised(self):
        self.assertGreaterEqual(meshjournal.rules_number(metadata.RULES_REV), meshjournal.rules_number('0.6.390'))


if __name__ == '__main__':
    unittest.main()
