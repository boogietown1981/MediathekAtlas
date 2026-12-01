"""0.6.227 – BEFUND-06226: K1 die Helix-Regel nimmt nur winzigen, nie bestätigten IMDb-Kennungen die Kennung (nicht ganzen Reihen
aus ended_db_tile_moves, nicht Wiederholungen mit bestätigten Folgen); V2 zurückgenommen (Tagesgespräch BR ← SRF)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
import test_v06226 as v226  # noqa: E402


class K1(base.Base):
    def run_both(self, end=2016):
        with mock.patch('imdb_archive.ACTIVE', v226.Archive(end)):
            moves = catalog.ended_db_tile_moves(self.c, now=base.NOW)
            catalog.apply_topic_tiles(self.c, moves)
            return moves, catalog.stale_guest_identity_moves(self.c, now=base.NOW)

    def test_whole_series_keeps_identity(self):
        """Die langen großen Ferien: 21 identified, IMDb-Reihe 2015, ZDF/KiKA-Wiederholung."""
        self.put('i', {'title': 'Die langen großen Ferien', 'provider': 'IMDb Offline', 'reference_id': 'tt4641870', 'year': 2015}, 21,
                 'Die langen großen Ferien', channel='KiKA')
        self.put('s', self.sendung('Die langen großen Ferien'), 30, 'Die langen großen Ferien', 'format', channel='ZDF')
        moves, stale = self.run_both()
        self.assertEqual(len(moves), 21)                  # Kachel zusammengelegt
        self.assertEqual(stale, [])                       # Kennung bleibt

    def test_confirmed_siblings_keep_identity(self):
        """Karen in Action: 3 identified-Gäste neben bestätigten Folgen derselben Kennung."""
        show = self.row(self.put('s', self.sendung('Karen in Action'), 30, 'Karen in Action', 'format', channel='BR')[0])['show_key']
        ident = {'title': 'Karen in Action', 'provider': 'IMDb Offline', 'reference_id': 'tt0944059', 'year': 2003, '_show': show}
        self.put('g', ident, 3, 'Karen in Action', channel='BR', guest=True)
        self.put('m', dict(ident, _show=None), 1, 'Karen in Action', 'matched', channel='BR', verified=True)
        with mock.patch('imdb_archive.ACTIVE', v226.Archive(2010)):
            self.assertEqual(catalog.stale_guest_identity_moves(self.c, now=base.NOW), [])

    def test_helix_still_released(self):
        show = self.row(self.put('w', self.sendung('Helix'), 30, 'Helix', 'format', channel='WDR')[0])['show_key']
        g = self.put('g', {'title': 'Helix', 'provider': 'IMDb Offline', 'reference_id': 'tt2758950', 'year': 2014, '_show': show},
                     1, 'Helix', channel='WDR', guest=True)
        with mock.patch('imdb_archive.ACTIVE', v226.Archive(2015)):
            self.assertEqual([w for w, *_ in catalog.stale_guest_identity_moves(self.c, now=base.NOW)], g)


class V2Reverted(base.Base):
    def test_tagesgespraech(self):
        ident = {'title': 'Tagesgespräch', 'provider': 'ARD Mediathek', 'reference_id': 'br'}
        self.put('h', ident, 60, 'Tagesgespräch', channel='BR')
        self.put('x', ident, 9, 'Tagesgespräch', channel='SRF')         # alter Erkennungsfehler
        self.assertTrue(catalog.foreign_to_identity(self.c, 'SRF', ident))
        self.assertFalse(catalog.foreign_to_identity(self.c, 'BR', ident))


class Speed(unittest.TestCase):
    def test_one_tile_read(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.ended_db_tile_moves(c,fresh)+catalog.wikidata_tile_moves(c,fresh)', src)


if __name__ == '__main__':
    unittest.main()
