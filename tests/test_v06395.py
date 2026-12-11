"""0.6.395 (Pro-M4-Diagnose 11.12.2026 R1b): lange Folgen einer Doku-Reihe sind kein Reihenfilm."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402


class DokuReihe(unittest.TestCase):
    def test_long_documentary_episode_is_no_series_film(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            ids = {}
            for name, reihe, genre, had in (('doku', 'Berlin - Schicksalsjahre einer Stadt', 'Dokumentation', 1), ('reportage', 'Sagenhaft', 'Reportage', 1),
                                            ('krimi', 'Der Usedom-Krimi', 'Krimi', 0), ('ohne', 'Daheim in den Bergen', None, 0)):
                url = 'https://example.org/r395-%s.mp4' % name
                catalog.ingest(c, [{'title': '%s - Teil %s' % (reihe, name), 'topic': 'Geschichte', 'duration': 89 * 60, 'channel': '3Sat',
                                    'description': 'r' * 70 + name, 'url_video': url, 'timestamp': 1782086400}])
                wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                m = {'title': reihe, 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt18556110', 'season': 1, 'episode': len(ids) + 1,
                     'episode_verified': True, 'episode_title': 'Teil %s' % name, 'reihe_episode': True, 'state': 'auto_matched'}
                if had:m.update(series_film=1, series_film_title='%s – Teil %s' % (reihe, name))
                c.execute("UPDATE works SET title=?,kind='series',meta=?,state='matched',show_key=? WHERE id=?", (reihe, json.dumps(m), 'sk' + name, wid))
                c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,))
                if genre:c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, genre))
                ids[name] = wid
            catalog.mark_series_films(c)
            flag = {n: json.loads(c.execute('SELECT meta FROM works WHERE id=?', (w,)).fetchone()[0]).get('series_film') for n, w in ids.items()}
            self.assertEqual(flag, {'doku': None, 'reportage': None, 'krimi': 1, 'ohne': 1})


if __name__ == '__main__':
    unittest.main()
