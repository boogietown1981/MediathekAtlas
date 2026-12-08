"""0.6.309 – BEFUND-06307 H1/H2 (Trennlauf: Sendungskennung wie das Ursprungswerk, lesbarer Folgentitel) und BEFUND-06308 (nach einem
Ausfall höchstens 5 Fehlanmeldungen vor der 30-min-Pause bei wirklich falschem Passwort)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import netshares  # noqa: E402
import test_v06214  # noqa: E402
import test_v06306  # noqa: E402
import test_v06308  # noqa: E402
from test_v06265 import _db  # noqa: E402


class SplitIdentity(unittest.TestCase):
    def setUp(self):
        self.t = test_v06306.Split('test_plan');self.t.setUp();self.addCleanup(self.t.doCleanups)
        with _db(self.t.path) as c:
            c.execute("UPDATE works SET show_key='b982conni', year=2012 WHERE id='mona'")
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='mona'").fetchone()[0])
            c.execute("UPDATE offers SET payload=json_set(payload,'$.title',?) WHERE id='mona-2'",
                      ('Auf dem Friedhof · Mona mittendrin (Staffel 1, Folge 5) (Audiodeskription)',))
            self.assertNotIn('year', meta)

    def test_show_key_and_title(self):
        with _db(self.t.path) as c:
            catalog.split_mixed_works_v06306(c)
            new = c.execute("SELECT work_id FROM offers WHERE id='mona-2'").fetchone()[0]
            show_key, year, meta = c.execute('SELECT show_key,year,meta FROM works WHERE id=?', (new,)).fetchone()
        self.assertEqual((show_key, year), ('b982conni', 2012))
        self.assertEqual(json.loads(meta)['episode_title'], 'Auf dem Friedhof')

    def test_display_title(self):
        for show, title, want in [('Das kleine 1x1 der Artenkunde', 'Die Spitzmaus ist keine Maus · Das kleine 1x1 der Artenkunde',
                                   'Die Spitzmaus ist keine Maus'),
                                  ('Der Staatsanwalt', 'Flussfahrt in den Tod – (Staffel 18, Folge 1) (Audiodeskription)', 'Flussfahrt in den Tod'),
                                  ('Fertig lustig', "Mach's gut, Eliane", "Mach's gut, Eliane")]:
            self.assertEqual(catalog.episode_display_title(title, show), want)


class WrongPasswordAfterOutage(test_v06308.Base):
    def test_at_most_five_failed_logins(self):
        netshares._OUTAGE['nas'] = 1000
        run = test_v06214.Runner({'mount_smbfs': test_v06308.AUTH, 'security': (0, '', '')})
        t = 1000
        while t < 1000 + 3600:
            netshares.ensure(self.root, runner=run, now=t);t += 600
        self.assertLessEqual(self.mounts(run), 5)
        self.assertGreaterEqual(self.mounts(run), 4)


if __name__ == '__main__':
    unittest.main()
