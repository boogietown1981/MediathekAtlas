"""0.6.231 – probe_06230_rest „kennungen“: SRF-Archiv-Ausgaben mit Erstsendedatum neben der beendeten IMDb-Reihe (Schauplatz, Netto,
Antenne …) werden eine Kachel, wenn beide Kacheln in der Laufzeit der Reihe gesendet sind; zwei reine Datenbank-Kacheln verschiedener
Datenbanken mit Beleg (Mit offenen Augen, Bergfreundinnen) werden eine (db_pair_tile_moves)."""
import json
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
import test_v06229 as ev  # noqa: E402

RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'wikidata_tile_moves',
         'generic_topic_tile_moves', 'sender_db_tile_moves', 'db_pair_tile_moves')


class Archive:
    updated = 1

    def __init__(self, start, end):
        self.start, self.end = start, end

    def _lookup(self, sql, args, cache):
        return [{'startYear': self.start, 'endYear': self.end}]


def ts(year):
    return int(time.mktime((year, 5, 1, 12, 0, 0, 0, 0, -1)))


class ArchiveEditions(base.Base):
    def setUp(self):
        super().setUp()
        self.db = self.put('i', {'title': 'Schauplatz', 'provider': 'IMDb Offline', 'reference_id': 'tt16476010', 'year': 1980}, 9,
                           'Schauplatz', ts=ts(1985))
        self.eds = self.put('s', self.sendung('Schauplatz'), 4, 'Schauplatz', 'format', ts=ts(1987))

    def moves(self):
        with mock.patch('imdb_archive.ACTIVE', Archive(1980, 1990)):
            return catalog.ended_db_tile_moves(self.c, now=base.NOW)

    def test_archive_joins_bigger(self):
        moves = self.moves()
        host = self.row(self.db[0])['show_key']
        self.assertEqual(sorted(moves), sorted((w, host) for w in self.eds))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        with mock.patch('imdb_archive.ACTIVE', Archive(1980, 1990)):
            for name in RULES + ('ended_db_tile_moves',):
                self.assertEqual(getattr(catalog, name)(self.c), [], name)
            self.assertEqual(catalog.stale_guest_identity_moves(self.c), [])
        self.assertEqual(catalog.orphan_guests(self.c), [])
        self.assertEqual(self.meta(self.db[0])['reference_id'], 'tt16476010')

    def test_editions_bigger_host(self):
        more = self.put('t', self.sendung('Schauplatz'), 8, 'Schauplatz', 'format', ts=ts(1988))
        host = self.row(self.eds[0])['show_key']
        for w in more:
            self.c.execute('UPDATE works SET show_key=? WHERE id=?', (host, w))
        self.assertEqual(sorted(self.moves()), sorted((w, host) for w in self.db))

    def test_current_editions_stay(self):
        """Heureka-Fall: neue Ausgaben (2026) neben der alten Reihe, die selbst nur in ihrer Laufzeit gesendet wurde."""
        self.c.execute("UPDATE offers SET payload=json_set(payload,'$.timestamp',?) WHERE work_id LIKE 's%'", (ts(2026),))
        self.assertEqual(self.moves(), [])

    def test_other_family(self):
        self.c.execute("UPDATE offers SET payload=json_set(payload,'$.channel','ZDF') WHERE work_id LIKE 's%'")
        self.assertEqual(self.moves(), [])


class DbPair(ev.Evidence):
    def two(self, title, a, b, topic='Aktuelles und Gesellschaft - Hintergrund', ch=('ARTE.DE', 'ARTE.DE'), years=(2023, 2022), n=(5, 3), p='xy'):
        x = self.put(p[0], {'title': title, 'provider': a[0], 'reference_id': a[1], 'year': years[0]}, n[0], topic, channel=ch[0])
        y = self.put(p[1], {'title': title, 'provider': b[0], 'reference_id': b[1], 'year': years[1]}, n[1], topic, channel=ch[1])
        return x, y

    def test_mit_offenen_augen(self):
        x, y = self.two('Mit offenen Augen', ('TMDB', '219841'), ('TVDB', '427756'))
        host = self.row(x[0])['show_key']
        moves = catalog.db_pair_tile_moves(self.c)
        self.assertEqual(sorted(moves), sorted((w, host) for w in y))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)
        self.assertEqual(self.meta(y[0])['reference_id'], '427756')

    def test_left_alone(self):
        # gleiche Datenbank, zwei Kennungen = zwei Reihen
        self.two('Agree to Disagree', ('TMDB', '1'), ('TMDB', '2'), p='ab')
        # Jahre zu weit auseinander
        self.two('Das Traumhotel', ('TVDB', '483698'), ('TMDB', '61902'), topic='Film', years=(2025, 2004), p='cd')
        # ohne Beleg (andere Laufzeiten)
        x, y = self.two('Im Land der Feuerberge', ('TMDB', '118219'), ('IMDb Offline', 'tt25437066'), topic='Natur', ch=('3sat', 'ZDFinfo'), p='ef')
        self.offers(x, [('Im Land der Feuerberge', 2600)] * 5)
        self.offers(y, [('Im Land der Feuerberge', 2900)] * 3)
        # familienfremd
        self.two('Bergfreundinnen', ('TMDB', '309551'), ('TVDB', '420248'), topic='Bergfreundinnen', ch=('BR', 'SRF'), p='gh')
        self.assertEqual(catalog.db_pair_tile_moves(self.c), [])


class Pass(unittest.TestCase):
    def test_wired(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.db_pair_tile_moves', src)


if __name__ == '__main__':
    unittest.main()
