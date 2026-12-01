"""0.6.223 – Erkennungsfehler BEFUND-06222: eine Datenbank-Kennung gehört der Senderfamilie, die sie führt. BR-„Rundschau“ unter
SRF-TVDB 323197 (R1), BR/ARD-„PULS“ unter SRF-TMDB 206710 (R2) werden Beitrag ihrer eigenen gleichnamigen Sendung; Vorlage,
Import und Themen-Mehrheit geben die fremde Kennung nicht mehr weiter. WDR-„Helix“ mit der lange beendeten SyFy-Serie (Helix)."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402

NOW = time.mktime((2026, 6, 1, 12, 0, 0, 0, 0, -1))
SRF_TVDB = {'title': 'Rundschau', 'provider': 'TVDB', 'reference_id': '323197', 'year': 2016}


class Base(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)

    def tearDown(self):
        self.c.close()

    def put(self, prefix, meta, count, topic, state='identified', channel='SRF', verified=False, guest=False, ts=NOW):
        ids = []
        for i in range(count):
            wid = '%s%03d' % (prefix, i)
            m = dict(meta, kind='series', episode_title='Ausgabe %s %d' % (prefix, i), episode_verified=verified)
            if guest:
                m['tile_guest'] = 1
            show = m.pop('_show', None) or catalog.showkey(m)
            self.c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                           (wid, m['title'], 'series', m.get('year'), json.dumps(m), state, show, topic))
            payload = {'channel': channel, 'title': 'Ausgabe %s %d' % (prefix, i), 'topic': topic, 'duration': 1500,
                       'timestamp': int(ts), 'description': 'Nachrichten aus der Region.', 'url_video': 'https://x/%s.mp4' % wid}
            self.c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                           ('o' + wid, wid, json.dumps(payload), '', 1, 1.0))
            ids.append(wid)
        return ids

    @staticmethod
    def sendung(title):
        return {'title': title, 'provider': 'Sendung', 'reference_id': None}

    def meta(self, wid):
        return json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])

    def row(self, wid):
        return self.c.execute('SELECT * FROM works WHERE id=?', (wid,)).fetchone()


class ForeignFamily(Base):
    def test_rundschau_br_under_srf_tvdb(self):
        self.put('s', SRF_TVDB, 30, 'Rundschau')
        self.put('v', SRF_TVDB, 1, 'Rundschau', 'matched', verified=True)
        br = self.put('b', SRF_TVDB, 3, 'Rundschau', channel='BR')
        sis = self.put('r', self.sendung('Rundschau'), 5, 'Rundschau', 'format', channel='BR')
        moves = catalog.foreign_identity_moves(self.c)
        self.assertEqual(sorted(w for w, *_ in moves), br)
        self.assertEqual({(f, ident) for _, f, _, ident in moves}, {('Rundschau', 'TVDB:323197')})
        self.assertEqual(catalog.release_foreign_identity(self.c, moves), 3)
        sister_show = self.row(sis[0])['show_key']
        for w in br:
            r = self.row(w);m = self.meta(w)
            self.assertEqual((r['state'], r['show_key'], m['provider'], m['foreign_identity']), ('format', sister_show, 'Sendung', 'TVDB:323197'))
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])          # stabil
        self.assertEqual(self.row('s000')['state'], 'identified')            # SRF unberührt

    def test_puls_br_and_ard(self):
        tmdb = {'title': 'Puls', 'provider': 'TMDB', 'reference_id': '206710', 'year': 2013}
        self.put('s', tmdb, 40, 'Puls in Gebärdensprache')
        foreign = self.put('b', tmdb, 4, 'PULS', channel='BR') + self.put('a', tmdb, 2, 'PULS', channel='ARD')
        self.put('p', self.sendung('PULS'), 6, 'PULS', 'format', channel='ARD')
        moves = catalog.foreign_identity_moves(self.c)
        self.assertEqual(sorted(w for w, *_ in moves), sorted(foreign))
        self.assertEqual({f for _, f, _, _ in moves}, {'PULS'})

    def test_left_alone(self):
        # ohne gleichnamige Sendung der anderen Familie
        self.put('s', SRF_TVDB, 30, 'Rundschau')
        self.put('b', SRF_TVDB, 3, 'Rundschau', channel='BR')
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])
        # Schwester zu klein
        self.put('r', self.sendung('Rundschau'), 2, 'Rundschau', 'format', channel='BR')
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])

    def test_real_series_and_shared_channels_stay(self):
        soko = {'title': 'SOKO Kitzbühel', 'provider': 'TVDB', 'reference_id': '77', 'year': 2001}
        self.put('o', soko, 20, 'SOKO Kitzbühel', channel='ORF')
        self.put('m', soko, 5, 'SOKO Kitzbühel', 'matched', channel='ORF', verified=True)   # echte Serie
        self.put('z', soko, 3, 'SOKO Kitzbühel', channel='ZDF')
        self.put('y', self.sendung('SOKO Kitzbühel'), 4, 'SOKO Kitzbühel', 'format', channel='ZDF')
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])
        nano = {'title': 'nano', 'provider': 'IMDb Offline', 'reference_id': 'tt0220251', 'year': 1994}
        self.put('n', nano, 30, 'nano', channel='ARD')
        self.put('d', nano, 3, 'nano', channel='3sat')                           # gemeinsamer Sender
        self.put('e', self.sendung('nano'), 5, 'nano', 'format', channel='3sat')
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])

    def test_foreign_share_too_big(self):
        self.put('s', SRF_TVDB, 12, 'Rundschau')
        self.put('b', SRF_TVDB, 5, 'Rundschau', channel='BR')
        self.put('r', self.sendung('Rundschau'), 5, 'Rundschau', 'format', channel='BR')
        self.assertEqual(catalog.foreign_identity_moves(self.c), [])


class NoForeignTemplate(Base):
    def setUp(self):
        super().setUp()
        self.put('s', SRF_TVDB, 20, 'Rundschau')
        self.put('r', self.sendung('Rundschau'), 5, 'Rundschau', 'format', channel='BR')     # 0.6.224: BR-Sendung nötig
        self.c.execute('INSERT INTO series_templates VALUES(?,?,?,?)',
                       ('rundschau', 'TVDB', '323197', json.dumps(dict(SRF_TVDB, kind='series'))))

    def source(self, channel):
        return {'channel': channel, 'title': 'Rundschau vom 3. Mai', 'topic': 'Rundschau', 'duration': 1500,
                'timestamp': int(NOW), 'description': 'Nachrichten.', 'url_video': 'https://x/%s.mp4' % channel}

    def test_template_candidate(self):
        row = {'kind': 'unknown', 'meta': json.dumps({'title': 'Rundschau vom 3. Mai', 'kind': 'unknown'})}
        self.assertIsNone(catalog.series_template_candidate(self.c, row, self.source('BR')))
        known = catalog.series_template_candidate(self.c, row, self.source('SRF'))
        self.assertEqual(known['reference_id'], '323197')

    def test_import(self):
        catalog.ingest(self.c, [self.source('BR'), self.source('SRF')])
        rows = {json.loads(r['payload'])['channel']: r['work_id'] for r in self.c.execute('SELECT * FROM offers WHERE id NOT LIKE ?', ('os%',)) if not r['id'].startswith('or')}
        self.assertNotEqual(self.meta(rows['BR']).get('reference_id'), '323197')
        self.assertNotEqual(self.row(rows['BR'])['state'], 'identified')
        self.assertEqual(self.meta(rows['SRF']).get('reference_id'), '323197')
        self.assertEqual(self.row(rows['SRF'])['state'], 'identified')
        # wieder eingelesen: Werke bleiben dieselben
        before = {r[0] for r in self.c.execute('SELECT id FROM works')}
        catalog.ingest(self.c, [self.source('BR'), self.source('SRF')])
        self.assertEqual(before, {r[0] for r in self.c.execute('SELECT id FROM works')})

    def test_foreign_to_identity(self):
        self.assertTrue(catalog.foreign_to_identity(self.c, 'BR', SRF_TVDB))
        self.assertFalse(catalog.foreign_to_identity(self.c, 'SRF', SRF_TVDB))
        self.assertFalse(catalog.foreign_to_identity(self.c, '3sat', SRF_TVDB))
        self.assertFalse(catalog.foreign_to_identity(self.c, 'Unbekannt', SRF_TVDB))
        self.assertFalse(catalog.foreign_to_identity(self.c, 'BR', dict(SRF_TVDB, provider='Sendung')))


class StaleGuest(Base):
    class Archive:
        updated = 1

        def __init__(self, end):
            self.end = end

        def _lookup(self, sql, args, cache):
            return [{'startYear': 2014, 'endYear': self.end}]

    def setUp(self):
        super().setUp()
        self.host = self.put('w', self.sendung('Helix'), 30, 'Helix', 'format', channel='WDR')
        show = self.row(self.host[0])['show_key']
        self.guests = self.put('g', {'title': 'Helix', 'provider': 'IMDb Offline', 'reference_id': 'tt2758950', 'year': 2014, '_show': show},
                               2, 'Helix', channel='WDR', guest=True)

    def moves(self, end):
        with mock.patch('imdb_archive.ACTIVE', self.Archive(end)):
            return catalog.stale_guest_identity_moves(self.c, now=NOW)

    def test_helix(self):
        moves = self.moves(2015)
        self.assertEqual(sorted(w for w, *_ in moves), self.guests)
        self.assertEqual(catalog.release_foreign_identity(self.c, moves), 2)
        for w in self.guests:
            m = self.meta(w)
            self.assertEqual((m['provider'], m.get('tile_guest'), m['foreign_identity']), ('Sendung', None, 'IMDb Offline:tt2758950'))
            self.assertEqual(self.row(w)['show_key'], self.row(self.host[0])['show_key'])
        self.assertEqual(catalog.orphan_guests(self.c), [])
        self.assertEqual(self.moves(2015), [])

    def test_running_or_recent_stays(self):
        self.assertEqual(self.moves(None), [])
        self.assertEqual(self.moves(2024), [])

    def test_no_archive(self):
        with mock.patch('imdb_archive.ACTIVE', None):
            self.assertEqual(catalog.stale_guest_identity_moves(self.c, now=NOW), [])


class Hooks(unittest.TestCase):
    def test_service(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('catalog.foreign_identity_moves(c)', src)
        self.assertIn('catalog.stale_guest_identity_moves(c)', src)
        self.assertIn('catalog_foreign_identity_released', src)
        self.assertIn('catalog.family_foreign(peer[\'lead_channel\'],home)', src)


if __name__ == '__main__':
    unittest.main()
