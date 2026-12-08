"""0.6.296 – Mac 8.12. (Werkel-Ferkel): ein Werk mit state 'work_identified' übersprang die Halter-Prüfung (canonical() → None)
und wurde beim Speichern mit dem Werk einer anderen Folge zusammengeführt."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402


class WorkIdentified(DbEpisodes):
    def setup(self, holder_title, alias=False):
        with self.db() as c:
            for wid in ('a1', 'a2', 'a3', 'a4', 'a5'):
                m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(dict(m, state='work_identified')), wid))
            # Halter unter dem Schlüssel von S3E2 (z. B. über die Sendernummer „(S03/E02)“ entstanden), andere Folge
            meta = {'title': 'Die Serie', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '4711', 'season': 3, 'episode': 2,
                    'episode_verified': True, 'state': 'auto_matched', 'episode_title': holder_title}
            hid = catalog.canonical(meta)
            if alias:
                c.execute('INSERT INTO work_aliases(old_id,new_id) VALUES(?,?)', (hid, 'moved'));hid = 'moved'
            c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'matched',?)",
                      (hid, 'Die Serie', 'series', None, 'die serie', json.dumps(meta), 'Die Serie'))
            c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-h', hid, json.dumps(
                {'title': holder_title + ' (S03/E02)', 'channel': 'ZDF', 'timestamp': 1700000000, 'duration': 2700}), None, 1, 0))
            return hid

    def test_other_episode_not_merged(self):
        hid = self.setup('Cherrys Nachrichten')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(self.state('o-a2')[0], 'identified')
        self.assertGreaterEqual(out.get('andere Folge unter dieser Nummer', 0), 1)
        with self.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM offers WHERE work_id=?', (hid,)).fetchone()[0], 1)

    def test_alias_followed(self):
        self.setup('Cherrys Nachrichten', alias=True)
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(self.state('o-a2')[0], 'identified')

    def test_same_episode_still_joins(self):
        self.setup('Zwei')
        self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(self.state('o-a2')[0], 'matched')


if __name__ == '__main__':
    unittest.main()
