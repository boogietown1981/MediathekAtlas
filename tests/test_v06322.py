"""0.6.322 – Björns Nachtauftrag 8.12.2026. Mac-Probe PROBE-06321-FILM-VARIANTEN mit Handprüfung: Titelteile allein wären zu
einem Drittel falsch (Reihenname – Folgentitel trifft fremde ältere Filme). Übernommen werden nur Zusätze, die sicher eine
Beschreibung sind; alles andere bleibt, wie es ist."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402
import metadata  # noqa: E402

SAFE = {
    'Alma & Oskar - Nach dem Roman "Die Windsbraut" von Hilde Berger': 'Alma & Oskar',
    'Die geschützten Männer - nach dem gleichnamigen Roman  von Robert Merle': 'Die geschützten Männer',
    'Hüftkreisen mit Nancy - Frei nach dem gleichnamigen Roman von Stefan Schwarz': 'Hüftkreisen mit Nancy',
    'Mutter muss weg - Tiefschwarze TV-Komödie mit Bastian Pastewka': 'Mutter muss weg',
    'Heute keine Entlassung - Romantische Komödie mit Peter Sattmann als Ekel': 'Heute keine Entlassung',
    'Heiraten ist nichts für Feiglinge - Komödie': 'Heiraten ist nichts für Feiglinge',
    'Dreiraumwohnung - Komödie frei nach den Romanfiguren "Ziemliche beste Freundinne': 'Dreiraumwohnung',
    'Das Licht in einem dunklen Haus - Krimidrama, Deutschland 2022': 'Das Licht in einem dunklen Haus',
    'Erde - Dokumentarfilm von Nikolaus Geyrhalter,': 'Erde',
    'Endlich Tacheles - Dokumentarfilm von Jana Matthes und Andrea Schramm,': 'Endlich Tacheles',
    'Edgar Wallace: Der Zinker': 'Der Zinker',
    'Edgar Wallace: Der Mönch mit der Peitsche': 'Der Mönch mit der Peitsche',
    'Junger Dokumentarfilm: Born To Fake': 'Born To Fake',
    'Astrid Lindgrens: Neues von uns Kindern aus Bullerbü': 'Neues von uns Kindern aus Bullerbü',
}
# die von Hand als FALSCH befundenen Muster und Titel, die nur so aussehen – der Suchtitel bleibt ganz
UNTOUCHED = (
    'Maria Wern, Kripo Gotland - Eine andere Welt', 'Der Dänemark-Krimi: Die Tote in den Dünen', 'Legenden - Harry Belafonte',
    'Kein schöner Land - Capri', 'Tod eines Pastors – Die Toten am Meer', 'Geschäft mit dem Tod | Der Bremerhaven-Krimi',
    'Liebe versetzt Berge - Alpenglühen II', 'Zwischen Kraut und Rüben – Die Dienstagsfrauen', 'Court-circuit - Fête du cinéma d\'animation',
    'Der Westwall - Die Geschichte einer Grenze', 'Eine Liebe - Drama im Schnee', 'Die Komödie - Eine Tragödie', 'Nach dem Roman',
    'Das Leben - Nach der Flut', 'Tatort - Krimi', 'Wilde Dramen - Die Thriller der Natur', 'Jussi Adler-Olsen: Erlösung',
    'Terra X - Dokumentation', 'Thriller - Drama', 'Rosamunde Pilcher: Wind über der See',
)


class DescriptiveTails(unittest.TestCase):
    def test_safe_tails_and_prefixes(self):
        for raw, want in SAFE.items():
            self.assertEqual(metadata.query_title(raw), want, raw)
            self.assertTrue(metadata.query_noise_v06322(raw), raw)

    def test_series_patterns_stay(self):
        for raw in UNTOUCHED:
            self.assertEqual(metadata.query_title(raw), raw, raw)
            self.assertFalse(metadata.query_noise_v06322(raw), raw)

    def test_year_from_new_genre_words(self):
        self.assertEqual(metadata.film_suffix_year('Das Licht in einem dunklen Haus - Krimidrama, Deutschland 2022'), 2022)
        self.assertEqual(metadata.film_suffix_year('Sargnagel - Der Film - Satire,  Österreich 2020'), 2020)
        self.assertEqual(metadata.query_title('Sargnagel - Der Film - Satire,  Österreich 2020'), 'Sargnagel - Der Film')

    def test_rules_of_0321_count_for_the_requeue(self):
        self.assertTrue(metadata.query_noise_v06322('Bleib bei uns - Spielfilm, Frankreich 2022 (Französisch)'))
        self.assertTrue(metadata.query_noise_v06322('Ein Sommer (Langfassung)'))
        self.assertFalse(metadata.query_noise_v06322('Der Schut - Spielfilm, BRD/Frankreich/Italien 1964'))
        self.assertFalse(metadata.query_noise_v06322('Tatami (Englisch)'))      # schon seit 0.6.175

    def test_search_revision_raised(self):
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06322')


class Requeue(unittest.TestCase):
    def test_only_open_films_with_changed_query(self):
        c = sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory = sqlite3.Row
        catalog.initialize(c)
        rows = (('a', 'Edgar Wallace: Der Zinker', 'movie', 'review'), ('b', 'Erde - Dokumentarfilm von Nikolaus Geyrhalter,', 'unknown', 'retry'),
                ('c', 'Legenden - Harry Belafonte', 'movie', 'review'), ('d', 'Edgar Wallace: Der Hexer', 'movie', 'matched'),
                ('e', 'Mutter muss weg - Tiefschwarze TV-Komödie mit Bastian Pastewka', 'series', 'review'))
        for wid, title, kind, state in rows:
            c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state) VALUES(?,?,?,?,?,?,?)', (wid, title, kind, None, '', json.dumps({}), state))
        self.assertEqual(sorted(catalog.query_noise_works(c, metadata.query_noise_v06322)), ['a', 'b'])
        self.assertEqual(catalog.query_noise_works(c), ['b'])    # Runde aus 0.6.175: nur die abgeschnittene Gattung (dort längst gelaufen)

    def test_wired_once(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("catalog.get_state(c,'query_noise_v06322',False)", src)
        self.assertIn('self.requeue_query_noise_v06322()', src)
        self.assertIn('catalog.query_noise_works(c,metadata.query_noise_v06322)', src)


if __name__ == '__main__':
    unittest.main()
