"""0.6.307 – Mac zu 0.6.305: der Titelschlüssel ohne Leerzeichen setzte verschiedene Titel gleich (Datumsangaben „vom 21.1.2024“ =
„vom 2.11.2024“, tagesschau24 „Ukrainekrieg · X“ = „Ukraine-Krieg · Y“, Studio 404 „Room-Tour (Baby Edition)“ = „Roomtour (Mücken
Edition)“). Jetzt nur für den ganzen Titel und nie mit Ziffern."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog  # noqa: E402
import metadata  # noqa: E402


def same(a, b, show):
    return catalog._offer_titles_same(metadata.episode_title(a, show), metadata.episode_title(b, show), show)


class NoSpaceKey(unittest.TestCase):
    def test_different_titles_stay_apart(self):
        for a, b, show in [('SWR Aktuell 18:00 Uhr vom 21.1.2024', 'SWR Aktuell 18:00 Uhr vom 2.11.2024', 'SWR Aktuell Rheinland-Pfalz'),
                           ('Sendung vom 30.6.2025', 'Sendung vom 3.06.2025', 'Landesschau Baden-Württemberg'),
                           ('Ukrainekrieg · Angriff auf Kiew', 'Ukraine-Krieg · Waffenruhe', 'tagesschau24'),
                           ('Room-Tour (Baby Edition)', 'Roomtour (Mücken Edition)', 'Studio 404')]:
            self.assertFalse(same(a, b, show), (a, b))

    def test_apostrophe_cases_still_same(self):
        for a, b, show in [('Ich hab`alles gesehen!', "Ich hab' alles gesehen!", 'Die Borger'),
                           ('Schmirinski‘s', "Schmirinski's", 'SommerLacher'), ('Rock’n’Roll', 'Rock n Roll', 'Musikgeschichten')]:
            self.assertTrue(same(a, b, show), (a, b))


if __name__ == '__main__':
    unittest.main()
