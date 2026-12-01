"""0.6.232 – BEFUND-06231 Z1: verwaiste Gäste ziehen direkt zu ihren umgezogenen Gastgebern (rehome_orphans) statt gelöst und neu
zugesetzt zu werden; probe_06231_rest: winzige Datenbank-Kachel neben großer Kachel derselben Sendung (tiny_beside_tile_moves)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06229 as ev  # noqa: E402

RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'wikidata_tile_moves',
         'generic_topic_tile_moves', 'sender_db_tile_moves', 'db_pair_tile_moves', 'tiny_beside_tile_moves')


class Rehome(ev.Evidence):
    def setUp(self):
        super().setUp()
        self.hosts = self.put('h', self.sendung('Vanished – Vertraust du ihm'), 4, 'Vanished – Vertraust du ihm', 'format', channel='ZDF')
        self.guest = self.put('g', self.tvdb('Vanished – Vertraust du ihm', '9', 2025), 1, 'Vanished – Vertraust du ihm', channel='ZDF')
        self.old = self.row(self.hosts[0])['show_key']
        catalog.apply_topic_tiles(self.c, [(self.guest[0], self.old)])

    def test_follows_moved_hosts(self):
        self.c.execute("UPDATE works SET show_key='neu' WHERE id LIKE 'h%'")
        orphans = catalog.orphan_guests(self.c)
        self.assertEqual(orphans, self.guest)
        self.assertEqual(catalog.rehome_orphans(self.c, orphans), (1, []))
        self.assertEqual(self.row(self.guest[0])['show_key'], 'neu')
        self.assertEqual(self.meta(self.guest[0]).get('tile_guest'), 1)
        self.assertEqual(catalog.orphan_guests(self.c), [])
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)

    def test_ambiguous_or_foreign_is_released(self):
        self.c.execute("UPDATE works SET show_key='neu1' WHERE id='h000'")
        self.c.execute("UPDATE works SET show_key='neu2' WHERE id='h001'")
        self.c.execute("UPDATE works SET show_key='neu1' WHERE id IN ('h002','h003')")
        self.assertEqual(catalog.rehome_orphans(self.c, catalog.orphan_guests(self.c)), (0, self.guest))
        self.c.execute("UPDATE works SET show_key='neu1' WHERE id LIKE 'h%'")
        self.c.execute("UPDATE offers SET payload=json_set(payload,'$.channel','SRF') WHERE work_id LIKE 'h%'")
        self.assertEqual(catalog.rehome_orphans(self.c, catalog.orphan_guests(self.c)), (0, self.guest))

    def test_service_wiring(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.rehome_orphans(c,catalog.orphan_guests(c))', src)
        self.assertIn('catalog.tiny_beside_tile_moves', src)


class TinyBeside(ev.Evidence):
    def big(self, title, n=30, topic=None, ch='ZDF', p='b'):
        return self.put(p, dict(self.tvdb(title, '1', 2009), provider='TMDB', reference_id='325599'), n, topic or title, channel=ch)

    def test_same_topic(self):
        big = self.big('ZDF.reportage')
        small = self.put('s', self.tvdb('ZDF.reportage', '274443', 1994), 1, 'ZDF.reportage', channel='ZDF')
        host = self.row(big[0])['show_key']
        moves = catalog.tiny_beside_tile_moves(self.c)
        self.assertEqual(moves, [(small[0], host)])
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)
        self.assertEqual(self.meta(small[0])['reference_id'], '274443')

    def test_rubric_needs_evidence(self):
        big = self.big('NETZ NATUR', topic='NETZ NATUR', ch='SRF')
        small = self.put('s', {'title': 'NETZ NATUR', 'provider': 'IMDb Offline', 'reference_id': 'tt0885453', 'year': 1994}, 1, '3sat', channel='3sat')
        self.offers(small, [('NETZ NATUR: Wildschweine', 2900)])
        self.assertEqual(catalog.tiny_beside_tile_moves(self.c), [])
        self.offers(small, [('NETZ NATUR: Wildschweine', 1500)])
        self.assertEqual(catalog.tiny_beside_tile_moves(self.c), [(small[0], self.row(big[0])['show_key'])])

    def test_left_alone(self):
        # anderes echtes Thema
        self.big('Nordmagazin', topic='Nordmagazin', ch='NDR', p='a')
        self.put('c', self.tvdb('Nordmagazin', '444043', 1990), 1, 'Nordmagazin - Land und Leute', channel='NDR')
        # zu kleine große Kachel
        self.big('Mythos Heinrich', n=6, p='d')
        self.put('e', self.tvdb('Mythos Heinrich', '460311', 2022), 3, 'Mythos Heinrich', channel='ZDF')
        # kurzer Name
        self.big('nano', p='f')
        self.put('g', self.tvdb('nano', '266936', 1999), 1, 'nano', channel='3sat')
        # manuell
        self.big('Literaturclub', ch='SRF', p='h')
        self.put('k', self.tvdb('Literaturclub', '880849', 1990), 4, 'Literaturclub', 'manual', channel='SRF')
        # drei Kacheln
        self.big('Querbeet Garten', ch='BR', p='m')
        self.put('n', self.tvdb('Querbeet Garten', '288184', 2017), 3, 'Querbeet Garten', channel='BR')
        self.put('q', self.tvdb('Querbeet Garten', '2150136', 1994), 2, 'Querbeet Garten', channel='BR')
        # familienfremd
        self.big('Land der Berge', ch='ORF', p='r')
        self.put('t', self.tvdb('Land der Berge', '313424', 1999), 1, 'Land der Berge', channel='ZDF')
        self.assertEqual(catalog.tiny_beside_tile_moves(self.c), [])


if __name__ == '__main__':
    unittest.main()
