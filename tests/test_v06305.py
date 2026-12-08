"""0.6.305 – BEFUND-06304 H1: Apostroph-Schreibweisen galten als verschiedene Titel (2 Fehlsperren: Die Borger „Ich hab`alles gesehen!“/
„Ich hab' alles gesehen!“, SommerLacher „Schmirinski‘s“/„Schmirinski's“)."""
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


class Apostrophe(unittest.TestCase):
    def test_spellings_same(self):
        for a, b, show in [('Ich hab`alles gesehen!', "Ich hab' alles gesehen!", 'Die Borger'),
                           ('Schmirinski‘s', "Schmirinski's", 'SommerLacher'),
                           ('Rock’n’Roll', 'Rock n Roll', 'Musikgeschichten'),
                           ("Mach's gut, Eliane", 'Machs gut Eliane', 'Fertig lustig')]:
            self.assertTrue(same(a, b, show), (a, b))

    def test_still_different(self):
        for a, b, show in [('Der Traumberuf', 'Das Feuer', 'Die Serie'), ('Abenteuer Neuseeland - Teil 1', 'Abenteuer Neuseeland - Teil 2', 'X'),
                           ("Ich hab' alles gesehen!", 'Ich hab nichts gesehen!', 'Die Borger')]:
            self.assertFalse(same(a, b, show), (a, b))


if __name__ == '__main__':
    unittest.main()
