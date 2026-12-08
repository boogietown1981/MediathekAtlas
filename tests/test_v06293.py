"""0.6.293 – Probe 06293: IMDb-erkannte Folgen mit Ruhegrund 'unresolved' gehen in die Nachprüfung über die TMDB-Liste der
IMDb-Kennung; neue Sperre „IMDb führt diese Folge unter anderer Nummer“; Halter-Vergleich: IMDb-Platzhalter „Episode #S.E“,
Zusatz in Klammern ohne Ziffern, gleicher Angebotstitel bis auf Fassungszusatz."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402


class Archive:
    def __init__(self, rows):
        self.rows = rows

    def _episode_list(self, series):
        return [{'seasonNumber': s, 'episodeNumber': e, 'primaryTitle': t} for s, e, t in self.rows] if series == 'tt0000009' else []


class Unresolved(DbEpisodes):
    def add(self):
        with self.db() as c:
            for wid, title in (('u1', 'Eins'), ('u2', 'Zwei'), ('u3', 'Drei')):
                self.work(c, wid, 'Die Wache', title, 'IMDb Offline', 'tt0000009', outcome='unresolved')

    def test_unresolved_confirmed(self):
        self.add()
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([]))
        st, m = self.state('o-u2')
        self.assertEqual((st, m.get('season'), m.get('episode'), m.get('episode_match')), ('matched', 3, 2, 'tmdb_find'))

    def test_imdb_other_number_blocks(self):
        self.add()
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([(5, 9, 'Zwei')]))
        self.assertEqual(self.state('o-u2')[0], 'identified')
        self.assertEqual(self.state('o-u1')[0], 'matched')

    def test_same_number_too_is_no_block(self):
        self.add()
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([(5, 9, 'Zwei'), (3, 2, 'Zwei')]))
        self.assertEqual(self.state('o-u2')[0], 'matched')

    def test_unnumbered_imdb_entry_is_no_block(self):
        self.add()
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find, archive=Archive([(None, None, 'Zwei')]))
        self.assertEqual(self.state('o-u2')[0], 'matched')

    def test_reason_counted(self):
        with self.db() as c:
            self.work(c, 'u2', 'Die Wache', 'Zwei', 'IMDb Offline', 'tt0000009', outcome='unresolved')
            m = catalog.json.loads(c.execute('SELECT meta FROM works WHERE id=?', ('u2',)).fetchone()[0])
            why = catalog._fs_episode_conflict(c, 'u2', m, {'season': 3, 'episode': 2, 'title': 'Zwei'}, Archive([(4, 1, 'Zwei')]))
        self.assertEqual(why, catalog.IMDB_OTHER_NUMBER_REASON)


class Holder(unittest.TestCase):
    E = {'season': 2, 'episode': 2, 'title': 'Abgeschnitten'}

    def same(self, held, own=None, e=None):
        e = e or self.E
        return catalog._same_episode_title(held, fs.episode_key(e['title']), e, own)

    def test_generic_imdb(self):
        self.assertTrue(self.same('Episode #2.2'))
        self.assertFalse(self.same('Episode #2.3'))

    def test_note_without_digits(self):
        self.assertTrue(self.same('Abgeschnitten (Coupés du monde)'))
        self.assertFalse(self.same('Abgeschnitten (Teil zwei)'))
        self.assertFalse(self.same('Angeschnitten (Coupés du monde)'))

    def test_same_offer_title(self):
        e = {'season': 5, 'episode': 13, 'title': 'Lawinenhunde'}
        self.assertTrue(self.same('65. Lawinenhunde', '65. Lawinenhunde (Hörfassung', e))
        self.assertFalse(self.same('65. Lawinenhunde', '66. Lawinenhunde', e))
        self.assertFalse(self.same('65. Lawinenhunde', None, e))     # wie bisher: Vorsatz ≠ Folgennummer


if __name__ == '__main__':
    unittest.main()
