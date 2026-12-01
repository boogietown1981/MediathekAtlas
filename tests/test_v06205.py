"""0.6.205 – Mac-Prüfung 0.6.204: „Robin Hood“ (495) und „Robin Hood – Schlitzohr von Sherwood“ (237) stehen nach der Regel „eine
Kennung – eine Kachel“ in einer Kachel mit dem kurzen Namen; TOGGO führt die Serie unter dem langen Namen → unter „Alle“ zwei
Kacheln. Alle Namen einer Kachel zählen fürs anbieterübergreifende Zusammenführen."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import unified_index  # noqa: E402
from test_v0555_dashboard_admin import Portal  # noqa: E402


class AllNamesOfATile(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        path = Path(self.dir.name) / 'catalog.db'

        @contextmanager
        def db():
            c = sqlite3.connect(path)
            c.row_factory = sqlite3.Row
            try:
                with c:
                    yield c
            finally:
                c.close()
        self.db = db
        imdb = {'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt1', 'year': 2014}
        host = catalog.showkey(dict(imdb, title='Robin Hood'))
        with db() as c:
            catalog.initialize(c)
            rows = [('a%d' % i, 'Robin Hood', host) for i in range(3)] + [('b%d' % i, 'Robin Hood – Schlitzohr von Sherwood', host) for i in range(2)]
            rows += [('c0', 'Der Zauberer', catalog.showkey(dict(imdb, title='Der Zauberer')))]
            for i, (wid, title, show) in enumerate(rows):
                c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,?,?)",
                          (wid, title, 'series', 2014, show, json.dumps(dict(imdb, title=title)), 'matched', 1.0))
                c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                          ('o%d' % i, wid, json.dumps({'title': title, 'channel': 'ZDF', 'url_video': 'https://example.org/v.mp4'}), '', 1, 1.0))
        self.modules = {'toggo': Portal([{'id': 't1', 'kind': 'series', 'title': 'Robin Hood – Schlitzohr von Sherwood', 'year': 2014},
                                         {'id': 't2', 'kind': 'series', 'title': 'Der Zauberlehrling', 'year': 2014}])}
        unified_index.invalidate()
        # ohne Server-Zwischenspeicher (andere Tests im selben Lauf setzen LISTING_DB; dann käme der Katalog „pending“)
        from unittest import mock
        self.patch = mock.patch.object(catalog, 'LISTING_DB', None)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        unified_index.invalidate()
        self.dir.cleanup()

    def test_one_entry_under_all(self):
        page = unified_index.page(self.dir.name, self.db, kind='series', modules=self.modules)
        self.assertFalse(page.get('pending'), page.get('pending'))
        titles = sorted(i['title'] for i in page['items'])
        self.assertEqual(len(titles), 3, titles)                     # Robin Hood (beide Quellen), Der Zauberer, Der Zauberlehrling
        robin = [i for i in page['items'] if i['title'].startswith('Robin Hood')][0]
        self.assertEqual(sorted(o['source'] for o in robin['offers']), ['mediatheken', 'toggo'])

    def test_tile_names(self):
        with self.db() as c:
            names = catalog.tile_names(c)
        self.assertEqual(sorted(names['a0']), ['Robin Hood', 'Robin Hood – Schlitzohr von Sherwood'])
        self.assertNotIn('c0', names)                                  # Kachel mit einem Namen: nichts zusätzlich


if __name__ == '__main__':
    unittest.main()
