"""0.6.228 – probe_06227_rest/BEFUND-06227: Kacheln desselben Namens, von denen eine nur ein Rubrik-Thema trägt (3sat „Natur“/„Reise“,
„Dokumentationen“, ARTE-Rubriken), werden eine (generic_topic_tile_moves); Kachel-Regeln mit einer gemeinsamen Lesung und Dauer je Regel."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402

RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'wikidata_tile_moves',
         'generic_topic_tile_moves')


class GenericTopic(base.Base):
    def imdb(self, title, ref):
        return {'title': title, 'provider': 'IMDb Offline', 'reference_id': ref, 'year': 2014}

    def test_wildes_indochina(self):
        db = self.put('i', self.imdb('Wildes Indochina', 'tt3902878'), 6, 'Filme, Dokus, Kabarett', channel='3sat')
        eds = self.put('s', self.sendung('Wildes Indochina'), 3, 'Natur', 'format', channel='3sat')
        moves = catalog.generic_topic_tile_moves(self.c)
        host = self.row(db[0])['show_key']
        self.assertEqual(sorted(moves), sorted((w, host) for w in eds))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)
        self.assertEqual(catalog.orphan_guests(self.c), [])

    def test_bigger_plain_hosts(self):
        """Irlands Küsten: Sendung 5 („Reise“) + IMDb 4 (Thema „3sat“) – die kleinere Datenbank-Kachel steht in der Sendung."""
        db = self.put('i', self.imdb('Irlands Küsten', 'tt2208212'), 4, '3sat', channel='3sat')
        eds = self.put('s', self.sendung('Irlands Küsten'), 5, 'Reise', 'format', channel='3sat')
        host = self.row(eds[0])['show_key']
        self.assertEqual(sorted(catalog.generic_topic_tile_moves(self.c)), sorted((w, host) for w in db))

    def test_left_alone(self):
        # kurzer, mehrdeutiger Name
        self.put('a', self.imdb('Indien', 'tt1'), 3, 'Dokumentationen', channel='ARD')
        self.put('b', self.sendung('Indien'), 3, 'Reise', 'format', channel='3sat')
        # beide Themen echt und verschieden (Nordmagazin – Land und Leute)
        self.put('c', self.imdb('Nordmagazin', 'tt2'), 1, 'Nordmagazin - Land und Leute', channel='NDR')
        self.put('d', self.sendung('Nordmagazin'), 30, 'Nordmagazin', 'format', channel='NDR')
        # zwei Datenbank-Kacheln (Die Mosel: IMDb + TVDB)
        self.put('e', self.imdb('Die Moselreise', 'tt3'), 3, '3sat', channel='3sat')
        self.put('f', dict(self.imdb('Die Moselreise', '4'), provider='TVDB', year=2015), 1, 'Filme, Dokus, Kabarett', channel='ZDF')
        self.put('g', self.sendung('Die Moselreise'), 3, 'Natur', 'format', channel='3sat')
        # familienfremd
        self.put('h', self.imdb('Schottlands Inseln', 'tt5'), 3, 'Dokumentationen', channel='SRF')
        self.put('k', self.sendung('Schottlands Inseln'), 3, 'Natur', 'format', channel='ZDF')
        # manuell
        self.put('m', self.imdb('Wildes Patagonien', 'tt6'), 1, 'Dokumentationen', 'manual', channel='phoenix')
        self.put('n', self.sendung('Wildes Patagonien'), 2, 'Natur', 'format', channel='3sat')
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [])


class Pass(unittest.TestCase):
    def test_shared_read_and_seconds(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.generic_topic_tile_moves', src)
        self.assertIn("catalog_tile_rules_seconds", src)
        self.assertIn('catalog.patch_tiles(c,fresh,found)', src)


if __name__ == '__main__':
    unittest.main()
