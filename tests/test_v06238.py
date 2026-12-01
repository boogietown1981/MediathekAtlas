"""0.6.238 – Rest Doppelkacheln (probe_06236_rest): Ausgaben-Kachel neben ihrer Datenbank-Kachel trotz Schreibweise des Themas
(„rbbKultur“/„rbb Kultur“), Rubrik-/Senderthemen („Gesellschaft“, „SR“) und beendeter IMDb-Reihe mit bestätigten Folgen („Im Knast“)."""
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
from test_v06226 import Archive  # noqa: E402

RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'wikidata_tile_moves',
         'generic_topic_tile_moves', 'sender_db_tile_moves', 'db_pair_tile_moves', 'tiny_beside_tile_moves')


def tmdb(title, ref, year=2019):
    return {'title': title, 'provider': 'TMDB', 'reference_id': ref, 'year': year}


class Edition(base.Base):
    def joined(self, editions, host):
        moves = catalog.edition_tile_moves(self.c)
        self.assertEqual(sorted(moves), sorted((w, self.row(host[0])['show_key']) for w in editions))
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            self.assertEqual(getattr(catalog, name)(self.c), [], name)

    def test_topic_spelling(self):
        host = self.put('d', tmdb('rbbKultur', '306077'), 8, 'rbbKultur', 'identified', channel='rbb')
        ed = self.put('a', self.sendung('rbbKultur'), 41, 'rbbKultur', 'format', channel='rbb')
        ed += self.put('b', self.sendung('rbbKultur'), 6, 'rbb Kultur', 'format', channel='rbb')
        self.joined(ed, host)

    def test_channel_topic(self):
        host = self.put('d', tmdb('Saarthema', '328938', 2016), 88, 'SAARTHEMA', 'identified', channel='SR')
        ed = self.put('a', self.sendung('SAARTHEMA'), 3, 'SAARTHEMA', 'format', channel='SR')
        ed += self.put('b', self.sendung('SAARTHEMA'), 2, 'SR', 'format', channel='SR')
        self.joined(ed, host)

    def test_rubric_topic(self):
        host = self.put('d', tmdb('Politik und Gesellschaft', '1'), 30, 'Politik und Gesellschaft', 'identified', channel='3sat')
        ed = self.put('a', self.sendung('Politik und Gesellschaft'), 5, 'Politik und Gesellschaft', 'format', channel='ZDF')
        ed += self.put('b', self.sendung('Politik und Gesellschaft'), 1, 'Gesellschaft', 'format', channel='3sat')
        self.joined(ed, host)

    def test_rubric_majority_or_other_topic_stays(self):
        self.put('d', tmdb('Wilde Welt', '2'), 30, 'Wilde Welt', 'identified', channel='ZDF')
        # mehr Rubrik als Thema: unklar
        self.put('a', self.sendung('Wilde Welt'), 2, 'Wilde Welt', 'format', channel='ZDF')
        self.put('b', self.sendung('Wilde Welt'), 3, 'Natur', 'format', channel='ZDF')
        # anderes echtes Thema (Nordmagazin – Land und Leute)
        self.put('n', tmdb('Nordmagazin', '3'), 30, 'Nordmagazin', 'identified', channel='NDR')
        self.put('m', self.sendung('Nordmagazin'), 4, 'Nordmagazin - Land und Leute', 'format', channel='NDR')
        self.assertEqual(catalog.edition_tile_moves(self.c), [])

    def test_rubric_topic_with_space_as_before(self):
        """BEFUND-06238: ORF „Formel 1“ (Rubrik mit Leerzeichen) zieht wie bis 0.6.237 in die Formel-1-Kachel."""
        import metadata
        self.assertTrue(metadata.generic_topic('formel 1'))
        host = self.put('d', tmdb('Formel 1', '387219'), 34, 'Formel 1', 'identified', channel='ORF')
        ed = self.put('a', self.sendung('Formel 1'), 3, 'Formel 1', 'format', channel='ORF')
        self.joined(ed, host)

    def test_rubric_lead_as_before(self):
        """Rubrik als führendes Thema wie bis 0.6.237: Gastgeber mit demselben Rubrik-Thema."""
        host = self.put('d', tmdb('Sternstunden', '4'), 10, 'Dokumentationen', 'identified', channel='phoenix')
        ed = self.put('a', self.sendung('Sternstunden'), 3, 'Dokumentationen', 'format', channel='phoenix')
        self.joined(ed, host)


class EndedHost(base.Base):
    def setUp(self):
        super().setUp()
        self.host = self.put('d', {'title': 'Im Knast', 'provider': 'IMDb Offline', 'reference_id': 'tt4699934', 'year': 2015}, 7, 'Im Knast', 'identified', channel='ZDF')
        self.ed = self.put('a', self.sendung('Im Knast'), 2, 'Im Knast', 'format', channel='ZDF')

    def verify(self, n):
        for wid in self.host[:n]:
            self.c.execute("UPDATE works SET state='matched',meta=json_set(meta,'$.episode_verified',1) WHERE id=?", (wid,))

    def test_ended_without_verified_stays(self):
        self.verify(2)
        with mock.patch('imdb_archive.ACTIVE', Archive(2017)):
            self.assertEqual(catalog.edition_tile_moves(self.c), [])

    def test_ended_with_verified_takes_editions(self):
        self.verify(5)
        show = self.row(self.host[0])['show_key']
        with mock.patch('imdb_archive.ACTIVE', Archive(2017)):
            self.assertEqual(sorted(catalog.edition_tile_moves(self.c)), [(w, show) for w in self.ed])
            catalog.apply_topic_tiles(self.c, catalog.edition_tile_moves(self.c))
            self.assertEqual(catalog.ended_db_tile_moves(self.c), [])
            self.assertEqual(catalog.edition_tile_moves(self.c), [])

    def test_running_series_unchanged(self):
        with mock.patch('imdb_archive.ACTIVE', Archive(None)):
            self.assertEqual(len(catalog.edition_tile_moves(self.c)), 2)


if __name__ == '__main__':
    unittest.main()
