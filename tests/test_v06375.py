"""0.6.375 (PROBE-06375-FILME-OHNE-VORSCHLAG, 259 offene Filme ohne Vorschlag): weitere sichere Zusätze im Suchtitel."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import metadata  # noqa: E402

CLEANED = {
    'Breaking Surface - Tödliche Tiefen(swe)': 'Breaking Surface - Tödliche Tiefen',
    'Erwartung(dan)': 'Erwartung',
    'Ein Sommer im Burgenland - Romanze, Deutschland/Österreich 2015': 'Ein Sommer im Burgenland',
    'ma nouvelle vie européenne - Mein Leben in Europa Kurzfilm, Deutschland 2019': 'ma nouvelle vie européenne - Mein Leben in Europa',
    'Jung, Papa, Witwer – Ein Roadtrip - Film von Christian Blome': 'Jung, Papa, Witwer – Ein Roadtrip',
    'Allmen und das Geheimnis der Libellen 1/4': 'Allmen und das Geheimnis der Libellen',
}
# bleiben: Zahlen im Titel, „Film von“ ohne Namen bzw. ohne Strich, Klammern mit Wörtern, Gattung ohne Land/Jahr
KEPT = ['Fahrenheit 9/11', 'Rund um die Uhr 24/7', 'Teil 3/2', 'Ein Film von morgen', 'Der Film von Anna', 'Western - Romanze',
        'Liebe (dan)ach', 'Das Märchen - Abenteuer in Afrika', 'Schule (Dan)', 'Mord im Revier - Romanze']


class Tails(unittest.TestCase):
    def test_cleaned(self):
        for title, want in CLEANED.items():
            self.assertEqual(metadata.query_title(title), want)
            self.assertTrue(metadata.query_noise_v06375(title), title)

    def test_kept(self):
        for title in KEPT:
            self.assertEqual(metadata.query_title(title), title)
            self.assertFalse(metadata.query_noise_v06375(title), title)

    def test_year_of_the_new_tails_is_read(self):
        self.assertEqual(metadata.film_suffix_year('Ein Sommer im Burgenland - Romanze, Deutschland/Österreich 2015'), 2015)
        self.assertEqual(metadata.film_suffix_year('ma nouvelle vie européenne - Mein Leben in Europa Kurzfilm, Deutschland 2019'), 2019)

    def test_wiring(self):
        text = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(text.count('self.requeue_contradicted_rivals();self.requeue_query_noise_v06375();'), 2)
        self.assertEqual(text.count('self.requeue_query_noise_v06375();self.requeue_reihe_sendung();'), 2)   # 0.6.377
        self.assertIn("catalog.get_state(c,'query_noise_v06375',False)", text)
        self.assertIn(metadata.SEARCH_REV, ('v06375', 'v06377', 'v06378'))   # 0.6.377: neue Suchrevision


if __name__ == '__main__':
    unittest.main()
