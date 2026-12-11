"""0.6.355 (BEFUND-06354 H2): „· NEU“ – Reihenfilm ohne Reihennamen im Titel, Etikett mitten im Titel."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import metadata  # noqa: E402
import test_v06354  # noqa: E402


class NewLabel(unittest.TestCase):
    def test_label_inside_the_title_becomes_a_separator(self):
        self.assertEqual(metadata.query_title('Sturmtief (27) · NEU · Der Usedom-Krimi'), 'Sturmtief – Der Usedom-Krimi')
        self.assertEqual(metadata.query_title('Küssen verboten (5) · NEU'), 'Küssen verboten')
        self.assertEqual(metadata.query_title('NEU · Etwas anderes'), 'Etwas anderes')
        self.assertEqual(metadata.query_title('Was gibt es Neues · Folge'), 'Was gibt es Neues · Folge')

    def test_sendung_stands_in_for_the_missing_reihe(self):
        self.assertEqual(catalog.reihe_title_pairs('Unter einem Dach (3) · NEU', 'Schule am Meer'), [('Schule am Meer', 'Unter einem Dach')])
        self.assertEqual(catalog.reihe_title_pairs('Der Wikinger – Die Toten am Meer', 'Filme im Ersten')[0], ('Die Toten am Meer', 'Der Wikinger'))
        for title, topic in (('Ein Film', 'Spielfilm'), ('Tatort', 'Tatort'), ('Ein Film', ''), ('Ein Film', None)):
            self.assertEqual(catalog.reihe_title_pairs(title, topic), [], (title, topic))


class WithArchive(test_v06354.ReiheTitle):
    def test_film_named_without_its_reihe(self):
        rows, chosen = self.run_once('Der Wikinger (2) · NEU', 88, 2022, topic='Die Toten am Meer')
        self.assertEqual(([r['reference_id'] for r in rows], (chosen or {}).get('reference_id')), (['tt701'], 'tt701'))
        rows, chosen = self.run_once('Der Wikinger (2) · NEU · Die Toten am Meer', 88, 2022, topic='Filme')
        self.assertEqual([r['reference_id'] for r in rows], ['tt701'])
        # die Sendung allein (erster Film der Reihe) und ein fremder Folgetitel bleiben offen
        self.assertEqual(self.run_once('Die Toten am Meer', 89, 2020, topic='Die Toten am Meer'), ([], None))
        self.assertEqual(self.run_once('Die Tote in den Dünen · NEU', 88, 2026, topic='Der Dänemark-Krimi'), ([], None))


del test_v06354  # die geerbten Tests laufen in ihrer eigenen Datei

if __name__ == '__main__':
    unittest.main()
