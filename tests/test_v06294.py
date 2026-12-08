"""0.6.294 – BEFUND-06293: H1 Halter mit fremdem Angebot (über Sendernummer bei IMDb bestätigt) ist eine andere Folge; H2 ein 404
einer Kennung beendet den Lauf nicht mehr; H3 IMDb-Platzhalter „Episode #S.E“ unter dieser Nummer sperrt nicht."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import tvdb  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402
from test_v06293 import Archive  # noqa: E402


class Holder(DbEpisodes):
    def setup(self, holder_offer):
        with self.db() as c:
            self.work(c, 'h', 'Die Wache', holder_offer, 'IMDb Offline', 'tt0000009', outcome='unresolved')
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', ('h',)).fetchone()[0])
            catalog.save_metadata(c, 'h', dict(m, season=3, episode=2, episode_verified=True, episode_title='Zwei',
                                               state='auto_matched'), 'matched')
            for wid, title in (('u1', 'Eins'), ('u2', 'Zwei'), ('u3', 'Drei')):
                self.work(c, wid, 'Die Wache', title, 'IMDb Offline', 'tt0000009', outcome='unresolved')

    def test_foreign_holder_offer_blocks(self):
        self.setup('Udos Konflikt (S05/E10)')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([]))
        self.assertEqual(self.state('o-u2')[0], 'identified')
        self.assertEqual(self.state('o-u1')[0], 'matched')
        self.assertGreaterEqual(out.get('andere Folge unter dieser Nummer', 0), 1)

    def test_same_holder_offer_joins(self):
        self.setup('Zwei (S03/E02)')
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([]))
        self.assertEqual(self.state('o-u2')[0], 'matched')

    def test_holder_without_own_title_joins(self):
        self.setup('Folge 12')
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([]))
        self.assertEqual(self.state('o-u2')[0], 'matched')


class NotFound(DbEpisodes):
    def fetch404(self, provider, ref):
        if provider == 'TVDB':
            raise tvdb.TVDBError(404)
        return self.fetch(provider, ref)

    def test_404_continues(self):
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch404, find=self.find)
        self.assertNotIn('stopped', out)
        self.assertEqual(out['shows'], 2)
        self.assertEqual(self.state('o-i2')[0], 'matched')
        with self.db() as c:
            self.assertEqual(catalog.get_state(c, 'db_episode_checked', {})['TVDB:4711'][1], 'keine Folgenliste')

    def test_quota_still_stops(self):
        def fetch429(provider, ref):
            raise tvdb.TVDBError(429)
        out = self.svc.db_episodes_hourly(force=True, fetch=fetch429, find=self.find)
        self.assertIn('stopped', out)
        self.assertEqual(out['shows'], 0)


class Placeholder(DbEpisodes):
    def test_generic_imdb_entry_no_block(self):
        with self.db() as c:
            for wid, title in (('u1', 'Eins'), ('u2', 'Zwei'), ('u3', 'Drei')):
                self.work(c, wid, 'Die Wache', title, 'IMDb Offline', 'tt0000009', outcome='unresolved')
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find,
                                    archive=Archive([(3, 2, 'Episode #3.2'), (3, 3, 'Drei (Version française)'), (3, 1, 'Anders')]))
        self.assertEqual(self.state('o-u2')[0], 'matched')
        self.assertEqual(self.state('o-u3')[0], 'matched')
        self.assertEqual(self.state('o-u1')[0], 'identified')


if __name__ == '__main__':
    unittest.main()
