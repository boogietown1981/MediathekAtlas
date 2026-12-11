"""0.6.352 (PROBE-06352-OFFENE-GRUENDE H1): eine für den Sender als fremd bekannte Kennung steht auch nicht mehr als
Vorschlag am offenen Werk – weder nach einer neuen Suche noch im Bestand (einmaliges Entfernen aus den Vorschlägen)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

REV = {'title': 'REV', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1588221'}
OTHER = {'title': 'Rev.', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1830888'}


class Suggestions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        self.n = 0
        with self.db() as c:
            catalog.initialize(c)

    def add(self, c, channel, state, suggestions, topic='REV'):
        self.n += 1
        url = 'https://example.org/s%d.mp4' % self.n
        catalog.ingest(c, [{'title': 'REV Ausgabe %d' % self.n, 'topic': topic, 'duration': 1560, 'channel': channel, 'description': 'x' * 80 + str(self.n),
                            'url_video': url, 'timestamp': 1782086400 + self.n}])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        m['suggestions'] = suggestions
        c.execute('UPDATE works SET meta=?,state=? WHERE id=?', (json.dumps(m), state, wid))
        return wid

    def look(self, c, wid):
        row = c.execute('SELECT state,meta FROM works WHERE id=?', (wid,)).fetchone()
        return row[0], [s['reference_id'] for s in json.loads(row[1]).get('suggestions') or []]

    def test_filter_is_bound_to_the_channel(self):
        self.assertEqual(catalog.without_foreign([REV, OTHER], 'DW'), [OTHER])
        self.assertEqual(catalog.without_foreign([REV, OTHER], 'ZDF'), [REV, OTHER])
        self.assertEqual(catalog.without_foreign(None, 'DW'), [])

    def test_stock_loses_only_the_foreign_suggestion_once(self):
        with self.db() as c:
            only = self.add(c, 'DW', 'review', [dict(REV)])
            both = self.add(c, 'DW', 'review', [dict(REV), dict(OTHER)])
            later = self.add(c, 'DW', 'retry', [dict(REV)])
            zdf = self.add(c, 'ZDF', 'review', [dict(REV)], topic='REV im Zweiten')
            done = self.add(c, 'DW', 'identified', [dict(REV)], topic='REV fertig')
        svc = SimpleNamespace(db=self.db, busy=lambda *a: None)
        self.assertEqual(catalog_service.Service.drop_foreign_suggestions(svc), 3)
        self.assertEqual(catalog_service.Service.drop_foreign_suggestions(svc), 0)
        with self.db() as c:
            self.assertEqual(self.look(c, only), ('retry', []))
            self.assertEqual(self.look(c, both), ('review', ['tt1830888']))
            self.assertEqual(self.look(c, later), ('retry', []))
            self.assertEqual(self.look(c, zdf), ('review', ['tt1588221']))        # anderer Sender: bleibt
            self.assertEqual(self.look(c, done), ('identified', ['tt1588221']))   # erkannte Werke fasst der Lauf nicht an
            self.assertEqual(catalog.get_state(c, 'foreign_suggestions_v06352')['suggestions'], 3)

    def test_wired(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("catalog.without_foreign(list(result['candidates'])+catalog.kept_suggestions(m,result),entry['source'].get('channel'),entry['source'].get('title'))", src)
        self.assertEqual(src.count('self.heal_stranded_pending();self.drop_foreign_suggestions();'), 2)


if __name__ == '__main__':
    unittest.main()
