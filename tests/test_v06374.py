"""0.6.374 (Air-Diagnose 0.6.366 G-P): die Wiederholungsprüfung speicherte dieselbe Kennung ohne Genre neu und löschte damit
das abgeleitete Genre (work_genres) – täglich 7–10 Tsd. Werke, die erst der nächste Genre-Durchgang wieder füllte."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

OLD = {'title': 'Sport-Arena', 'kind': 'series', 'provider': 'ARD', 'reference_id': 'ard-1', 'genres': ['Sport'], 'genre_source': 'Sender (abgeleitet)'}


class KeepGenres(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            catalog.ingest(c, [{'title': 'Sport-Arena vom 9.12.', 'topic': 'Sport-Arena', 'duration': 1800, 'channel': 'SWR',
                                'description': 'x' * 80, 'url_video': 'https://example.org/g374.mp4', 'timestamp': 1782086400}])
            self.wid = c.execute('SELECT work_id FROM offers').fetchone()[0]
            c.execute("UPDATE works SET kind='series',title=?,meta=?,state='identified' WHERE id=?", ('Sport-Arena', json.dumps(OLD), self.wid))
            c.execute('DELETE FROM work_genres WHERE work_id=?', (self.wid,))
            c.execute('INSERT INTO work_genres VALUES(?,?)', (self.wid, 'Sport'))

    def save(self, c, **change):
        m = {k: v for k, v in OLD.items() if k not in ('genres', 'genre_source')};m.update(change)
        dest = catalog.save_metadata(c, self.wid, m, 'identified') or self.wid
        meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (dest,)).fetchone()[0])
        return meta, [g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (dest,))]

    def test_same_identity_without_genre_keeps_genre_and_source(self):
        with self.db() as c:
            meta, table = self.save(c)
            self.assertEqual((meta['genres'], meta['genre_source'], table), (['Sport'], 'Sender (abgeleitet)', ['Sport']))

    def test_provider_genre_wins(self):
        with self.db() as c:
            meta, table = self.save(c, genres=['Nachrichten'], genre_source='ARD')
            self.assertEqual((meta['genres'], meta['genre_source'], table), (['Nachrichten'], 'ARD', ['Nachrichten']))

    def test_other_identity_does_not_inherit(self):
        with self.db() as c:
            meta, table = self.save(c, provider='TVDB', reference_id='4711')
            self.assertEqual((meta.get('genres') or [], table), ([], []))


if __name__ == '__main__':
    unittest.main()
