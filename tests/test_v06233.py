"""0.6.233 – BEFUND-06232 L1: der Kachel-Lauf trägt die Züge jeder Regel in die gemeinsame Lesung ein (patch_tiles), statt nach
jeder Regel alle Serienkacheln neu zu lesen. Ergebnis muss einer frischen Lesung gleichen."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
import test_v06230 as sd  # noqa: E402

RULES = ('edition_tile_moves', 'small_db_tile_moves', 'ended_db_tile_moves', 'wikidata_tile_moves', 'generic_topic_tile_moves',
         'sender_db_tile_moves', 'db_pair_tile_moves', 'tiny_beside_tile_moves')


def public(tiles):
    return {s: {k: v for k, v in t.items() if not k.startswith('_')} for s, t in tiles.items()}


class Patch(base.Base):
    def tvdb(self, title, ref, year=2016):
        return {'title': title, 'provider': 'TVDB', 'reference_id': ref, 'year': year}

    def setUp(self):
        super().setUp()
        self.put('a', sd.ard('Aktuelle Stunde'), 8, 'Aktuelle Stunde', 'format', channel='WDR')
        self.put('b', sd.db('Aktuelle Stunde'), 6, 'Aktuelle Stunde', channel='ARD')
        self.put('c', {'title': 'Mit offenen Augen', 'provider': 'TMDB', 'reference_id': '219841', 'year': 2023}, 5, 'Hintergrund', channel='ARTE.DE')
        self.put('d', {'title': 'Mit offenen Augen', 'provider': 'TVDB', 'reference_id': '427756', 'year': 2022}, 3, 'Hintergrund', channel='ARTE.DE')
        self.put('e', dict(self.tvdb('ZDF.reportage', '1', 2009), provider='TMDB'), 30, 'ZDF.reportage', channel='ZDF')
        self.put('f', self.tvdb('ZDF.reportage', '274443', 1994), 1, 'ZDF.reportage', channel='ZDF')
        self.put('g', {'title': 'Wildes Indochina', 'provider': 'IMDb Offline', 'reference_id': 'tt3902878', 'year': 2014}, 6,
                 'Filme, Dokus, Kabarett', channel='3sat')
        self.put('h', self.sendung('Wildes Indochina'), 3, 'Natur', 'format', channel='3sat')
        self.put('k', self.sendung('Hamburg Journal'), 20, 'Hamburg Journal', 'format', channel='NDR')
        self.put('m', {'title': 'Hamburg Journal', 'provider': 'IMDb Offline', 'reference_id': 'tt0808972', 'year': 2003}, 2,
                 'Hamburg Journal', 'review', channel='NDR')
        self.put('n', {'title': 'ENE MENE BU', 'provider': 'Wikidata', 'reference_id': 'Q42897625', 'year': 2018}, 7, 'ENE MENE BU', channel='KiKA')
        self.put('q', self.sendung('ENE MENE BU'), 4, 'ENE MENE BU', 'format', channel='KiKA')

    def test_patched_equals_fresh(self):
        tiles = catalog._series_tiles(self.c)
        total = 0
        for name in RULES:
            found = getattr(catalog, name)(self.c, tiles)
            total += len(found)
            catalog.patch_tiles(self.c, tiles, found)
            catalog.apply_topic_tiles(self.c, found)
            self.assertEqual(public(tiles), public(catalog._series_tiles(self.c)), name)
        self.assertGreater(total, 10)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})

    def test_negative_counts_remove_tile(self):
        tiles = catalog._series_tiles(self.c)
        show = self.row('f000')['show_key']
        host = self.row('e000')['show_key']
        catalog.patch_tiles(self.c, tiles, [('f000', host), ('e000', host), ('zzz', host)])
        self.assertNotIn(show, tiles)
        self.assertEqual(tiles[host]['works'], 31)


class Service(unittest.TestCase):
    def test_no_reread(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('elif found:catalog.patch_tiles(c,fresh,found)', src)
        self.assertIn('if len(found)>catalog.PATCH_TILES_MAX:fresh=None', src)


if __name__ == '__main__':
    unittest.main()
