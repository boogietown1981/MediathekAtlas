"""0.6.241 – Erkennung: Reihenfilm-Doppel bei verschieden langem Reihennamen in derselben Kachel (BEFUND-06237, Brokenwood
„Blutiges Pink“/„Im freien Fall“); V2 neu: Senderkennung nimmt Koproduktions-/Übernahme-Partner mit bestätigten Folgen auf
(Der Bergdoktor ← SRF, Kafka ← ORF), nicht alte Erkennungsfehler (Tagesgespräch BR ← SRF); NFS ohne rdonly."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402


class FilmCore(unittest.TestCase):
    def test_core(self):
        self.assertEqual(catalog.series_film_core('Brokenwood – Blutiges Pink', 'Brokenwood'), 'blutiges pink')
        self.assertEqual(catalog.series_film_core('Brokenwood - Mord in Neuseeland – Blutiges Pink', 'Brokenwood - Mord in Neuseeland'),
                         'blutiges pink')
        self.assertEqual(catalog.series_film_core('Tatort – Unvergänglich (1/2)', 'Tatort'), 'unverganglich 1 2')
        self.assertEqual(catalog.series_film_core('Tatort', 'Tatort'), 'tatort')

    def test_one_film_per_tile_and_core(self):
        R = 'Brokenwood - Mord in Neuseeland'
        base_meta = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt3640276', 'episode_verified': True,
                     'reihe_episode': True, 'season': 1, 'episode': 1}
        rows = [('w1', dict(base_meta, title='Brokenwood', episode_title='Blutiges Pink', series_film=1,
                            series_film_title='Brokenwood – Blutiges Pink', series_film_year=2016)),
                ('w2', dict(base_meta, title=R, episode_title='Blutiges Pink', series_film=1,
                            series_film_title=R + ' – Blutiges Pink', series_film_year=2016)),
                ('w3', dict(base_meta, title=R, episode_title='Im freien Fall', series_film=1,
                            series_film_title=R + ' – Im freien Fall', series_film_year=2017)),
                # andere Kachel, gleicher Film-Name: bleibt (eigene Reihe)
                ('w4', dict(base_meta, title='Der Usedom-Krimi', reference_id='tt9', episode_title='Blutiges Pink', series_film=1,
                            series_film_title='Der Usedom-Krimi – Blutiges Pink', series_film_year=2020))]
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, meta in rows:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key) VALUES(?,?,?,?,?,?)",
                              (wid, meta['title'], 'series', json.dumps(meta), 'matched',
                               'usedom' if wid == 'w4' else 'brokenwood'))
                    payload = {'title': 'x', 'topic': 'Krimis', 'channel': 'ZDF', 'duration': 5340, 'description': 'Ein Fall.'}
                    c.execute('INSERT INTO offers(id,work_id,payload,active) VALUES(?,?,?,1)', ('o' + wid, wid, json.dumps(payload)))
                catalog.mark_series_films(c, '', 500, {})
                got = sorted(r[0] for r in c.execute('SELECT w.id FROM works w WHERE ' + catalog.MOVIE_VIEW_SQL))
                self.assertEqual(got, ['w1', 'w3', 'w4'])
                self.assertEqual(catalog.mark_series_films(c, '', 500, {})[0], 0)


class V2(base.Base):
    def test_coproduction_partner_with_confirmed_episodes(self):
        ident = {'title': 'Der Bergdoktor', 'provider': 'ZDF Mediathek', 'reference_id': 'bergdoktor'}
        self.put('h', ident, 60, 'Der Bergdoktor', channel='ZDF')
        self.put('s', ident, 8, 'Der Bergdoktor', 'matched', channel='SRF', verified=True)
        self.assertFalse(catalog.foreign_to_identity(self.c, 'SRF', ident))
        self.assertTrue(catalog.foreign_to_identity(self.c, 'ORF', ident))       # ORF steht nicht darunter

    def test_kafka_above_share(self):
        ident = {'title': 'Kafka', 'provider': 'ARD Mediathek', 'reference_id': 'kafka'}
        self.put('h', ident, 13, 'Kafka', channel='NDR')
        self.put('o', ident, 6, 'Kafka', 'matched', channel='ORF', verified=True)  # 32 %
        self.assertFalse(catalog.foreign_to_identity(self.c, 'ORF', ident))

    def test_unconfirmed_or_own_sendung_stays_foreign(self):
        ident = {'title': 'Tagesgespräch', 'provider': 'ARD Mediathek', 'reference_id': 'br'}
        self.put('h', ident, 60, 'Tagesgespräch', channel='BR')
        self.put('x', ident, 9, 'Tagesgespräch', channel='SRF')                  # nur erkannt
        self.assertTrue(catalog.foreign_to_identity(self.c, 'SRF', ident))
        ident2 = {'title': 'Puls', 'provider': 'ARD Mediathek', 'reference_id': 'puls'}
        self.put('p', ident2, 40, 'Puls', channel='BR')
        self.put('q', ident2, 4, 'Puls', 'matched', channel='SRF', verified=True)
        self.put('r', self.sendung('Puls'), 20, 'Puls', 'format', channel='SRF')  # eigene gleichnamige Sendung
        self.assertTrue(catalog.foreign_to_identity(self.c, 'SRF', ident2))


class Nfs(unittest.TestCase):
    def test_not_read_only(self):
        src = (ROOT / 'netshares.py').read_text(encoding='utf-8')
        self.assertIn("'nobrowse,soft,intr'", src);self.assertNotIn('rdonly', src)
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertIn("q('ns-export-label').hidden=!!(r.shares||[]).length", js)


if __name__ == '__main__':
    unittest.main()
