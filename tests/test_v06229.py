"""0.6.229 – BEFUND-06228 G1/G2: generic_topic_tile_moves paart gleichnamige Kacheln nur mit Beleg (gleicher Folgentitel oder
Laufzeit bis auf 0,5 %)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import test_v06223 as base  # noqa: E402


class Evidence(base.Base):
    def tvdb(self, title, ref, year=2016):
        return {'title': title, 'provider': 'TVDB', 'reference_id': ref, 'year': year}

    def offers(self, ids, items):
        for wid, (title, duration) in zip(ids, items):
            row = self.c.execute('SELECT payload FROM offers WHERE work_id=?', (wid,)).fetchone()
            p = json.loads(row['payload']); p['title'] = title; p['duration'] = duration
            self.c.execute('UPDATE offers SET payload=? WHERE work_id=?', (json.dumps(p), wid))

    def test_g1_die_ersten_menschen(self):
        a = self.put('p', self.tvdb('Die ersten Menschen', '334140', 2024), 1, 'Dokumentationen', channel='phoenix')
        self.offers(a, [('Die ersten Menschen – 1491 – Amerika vor Kolumbus', 2673)])
        b = self.put('z', self.sendung('Die ersten Menschen'), 2, 'Natur', 'format', channel='ZDF')
        self.offers(b, [('Vom Wald in die Savanne', 2589), ('Aus Afrika in die ganze Welt', 2609)])
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [])

    def test_g2_mythos_kongo(self):
        a = self.put('a', self.tvdb('Mythos Kongo', '277750'), 1, 'Dokumentationen', channel='ARD')
        self.offers(a, [('Folge 3: Abenteuer Kongo', 2657)])
        b = self.put('d', self.sendung('Mythos Kongo'), 2, 'Reise', 'format', channel='3sat')
        self.offers(b, [('Mythos Kongo (1/2)', 2603), ('Mythos Kongo (2/2)', 2610)])
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [])

    def test_same_episode_title(self):
        """Neue Deutsche Welle: gleiche Teile mit Folgentitel, Laufzeiten unterschiedlich gekürzt."""
        a = self.put('i', self.tvdb('Neue Deutsche Welle', '9', 2023), 2, 'Dokumentationen', channel='ZDFinfo')
        self.offers(a, [('Neue Deutsche Welle – Folge 1: Ich will Spaß', 2580), ('Neue Deutsche Welle – Folge 2: Da da da', 2585)])
        b = self.put('s', self.sendung('Neue Deutsche Welle'), 1, 'Film', 'format', channel='3sat')
        self.offers(b, [('Neue Deutsche Welle (1/2): Ich will Spaß', 2400)])
        host = self.row(a[0])['show_key']
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [(b[0], host)])

    def test_same_runtime(self):
        """Big Pacific: 2584 s auf beiden Seiten."""
        a = self.put('i', self.tvdb('Big Pacific Doku', '10', 2020), 2, 'Dokumentationen', channel='ZDFinfo')
        self.offers(a, [('Big Pacific Doku', 2584), ('Big Pacific Doku', 2590)])
        b = self.put('s', self.sendung('Big Pacific Doku'), 1, 'Natur', 'format', channel='3sat')
        self.offers(b, [('Big Pacific Doku (1/4)', 2586)])
        host = self.row(a[0])['show_key']
        self.assertEqual(catalog.generic_topic_tile_moves(self.c), [(b[0], host)])

    def test_counter_only_is_no_title(self):
        self.assertEqual(catalog._generic_offer_evidence(self.c, 'x', 'y'), (set(), []))
        self.assertFalse(catalog.generic_pair_evidence(self.c, 'x', 'y', 'mythos kongo'))


if __name__ == '__main__':
    unittest.main()
