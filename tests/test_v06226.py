"""0.6.226 – BEFUND-06225 V2: Senderkennung als Vorlage auch für Übernahmen einer anderen Familie, die unter der Kennung schon als
Minderheit steht (Der Bergdoktor ZDF ← SRF, Kafka NDR ← ORF); nicht bei eigener gleichnamiger Sendung oder als Mehrheit (Panorama)."""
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


class SenderTakeover(base.Base):
    def test_bergdoktor_and_kafka(self):
        for i, (title, prov, home, other, n) in enumerate((('Der Bergdoktor', 'ZDF Mediathek', 'ZDF', 'SRF', 8),
                                                            ('Kafka', 'ARD Mediathek', 'NDR', 'ORF', 6))):
            ident = {'title': title, 'provider': prov, 'reference_id': 'k%d' % i}
            self.put('h%d' % i, ident, 120, title, channel=home)
            self.assertTrue(catalog.foreign_to_identity(self.c, other, ident), title)
            self.put('o%d' % i, ident, n, title, channel=other)
            self.assertFalse(catalog.foreign_to_identity(self.c, other, ident), title)
            self.c.execute('DELETE FROM series_templates')
            self.c.execute('INSERT INTO series_templates VALUES(?,?,?,?)', (catalog.key(title), prov, ident['reference_id'], json.dumps(dict(ident, kind='series'))))
            row = {'kind': 'unknown', 'meta': json.dumps({'title': 'Folge', 'kind': 'unknown'})}
            src = {'channel': other, 'title': 'Folge %d' % i, 'topic': title, 'duration': 3000, 'description': 'x'}
            self.assertEqual((catalog.series_template_candidate(self.c, row, src) or {}).get('reference_id'), 'k%d' % i)

    def test_own_sendung_or_majority_rejected(self):
        ident = {'title': 'Prisma', 'provider': 'ARD Mediathek', 'reference_id': 'hr'}
        self.put('h', ident, 40, 'Prisma', channel='hr')
        self.put('o', ident, 3, 'Prisma', channel='ORF')
        self.assertFalse(catalog.foreign_to_identity(self.c, 'ORF', ident))
        self.put('s', self.sendung('Prisma'), 5, 'Prisma', 'format', channel='ORF')        # eigene ORF-Sendung gleichen Namens
        self.assertTrue(catalog.foreign_to_identity(self.c, 'ORF', ident))
        pano = {'title': 'Panorama', 'provider': 'ARD Mediathek', 'reference_id': 'ndr'}
        self.put('p', pano, 38, 'Panorama', channel='NDR')
        self.put('z', pano, 77, 'Panorama', channel='ZDF')                                   # Mischkachel, ZDF in der Mehrheit
        self.assertTrue(catalog.foreign_to_identity(self.c, 'ZDF', pano))


class Archive:
    updated = 1

    def __init__(self, end):
        self.end = end

    def _lookup(self, sql, args, cache):
        return [{'startYear': 1967, 'endYear': self.end}]


RULES = ('small_db_tile_moves', 'edition_tile_moves', 'identity_tile_moves', 'sibling_tile_moves', 'ended_db_tile_moves', 'wikidata_tile_moves')


class EndedDatabaseTile(base.Base):
    def setUp(self):
        super().setUp()
        self.db = self.put('i', {'title': 'Zur Nacht', 'provider': 'IMDb Offline', 'reference_id': 'tt5319942', 'year': 1967}, 63, 'Zur Nacht')
        self.eds = self.put('s', self.sendung('Zur Nacht'), 52, 'Zur Nacht', 'format')

    def moves(self, end):
        with mock.patch('imdb_archive.ACTIVE', Archive(end)):
            return catalog.ended_db_tile_moves(self.c, now=base.NOW)

    def test_joins_edition_tile(self):
        moves = self.moves(1999)
        host = self.row(self.eds[0])['show_key']
        self.assertEqual(sorted(moves), sorted((w, host) for w in self.db))
        self.assertEqual(catalog.ui_double_tiles(self.c), {'zur nacht': 2})
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        self.assertEqual(self.meta(self.db[0])['reference_id'], 'tt5319942')        # Kennung bleibt
        with mock.patch('imdb_archive.ACTIVE', Archive(1999)):
            for name in RULES:
                fn = getattr(catalog, name)
                self.assertEqual(fn(self.c), [], name)
        self.assertEqual(catalog.orphan_guests(self.c), [])

    def test_left_alone(self):
        self.assertEqual(self.moves(None), [])          # läuft noch
        self.assertEqual(self.moves(2024), [])          # erst kürzlich beendet
        with mock.patch('imdb_archive.ACTIVE', None):
            self.assertEqual(catalog.ended_db_tile_moves(self.c), [])
        self.c.execute("UPDATE works SET state='manual' WHERE id=?", (self.db[0],))
        self.assertEqual(self.moves(1999), [])          # manuell bestätigt

    def test_other_family_or_topic(self):
        self.c.execute("UPDATE offers SET payload=json_set(payload,'$.channel','ZDF') WHERE work_id LIKE 's%'")
        self.assertEqual(self.moves(1999), [])
        self.c.execute("UPDATE offers SET payload=json_set(payload,'$.channel','SRF') WHERE work_id LIKE 's%'")
        self.c.execute("UPDATE works SET topic='Zur Nacht – Lesung' WHERE id LIKE 's%'")
        self.assertEqual(self.moves(1999), [])


class WikidataTile(base.Base):
    def test_ene_mene_bu(self):
        wd = self.put('w', {'title': 'ENE MENE BU', 'provider': 'Wikidata', 'reference_id': 'Q42897625', 'year': 2011}, 30, 'ENE MENE BU', channel='KiKA')
        eds = self.put('s', self.sendung('ENE MENE BU'), 20, 'ENE MENE BU', 'format', channel='KiKA')
        moves = catalog.wikidata_tile_moves(self.c)
        host = self.row(wd[0])['show_key']
        self.assertEqual(sorted(moves), sorted((w, host) for w in eds))          # die kleinere in die größere
        catalog.apply_topic_tiles(self.c, moves)
        self.assertEqual(catalog.ui_double_tiles(self.c), {})
        for name in RULES:
            if name != 'ended_db_tile_moves':
                self.assertEqual(getattr(catalog, name)(self.c), [], name)
        self.assertEqual(catalog.orphan_guests(self.c), [])

    def test_foreign_family_stays(self):
        self.put('w', {'title': 'Aufgeklärt', 'provider': 'Wikidata', 'reference_id': 'Q4622393', 'year': 2002}, 13, 'Aufgeklärt', channel='SRF')
        self.put('s', self.sendung('Aufgeklärt'), 23, 'Aufgeklärt', 'format', channel='ZDFinfo')
        self.assertEqual(catalog.wikidata_tile_moves(self.c), [])


if __name__ == '__main__':
    unittest.main()
