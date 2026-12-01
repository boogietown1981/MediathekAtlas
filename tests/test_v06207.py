"""0.6.207 – Mac-Prüfung 0.6.206 (BEFUND-06206): der Kachel-Lauf dauerte 3,5–6 min statt Sekunden (quadratische Doppelt-Prüfung
der Kachel-Züge, Themenabfrage in _carry_tile über den Index work_listing statt work_topic) und wiederholte sich alle 6 h im
Leerlauf auch ohne Änderung."""
import json
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import version  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402


def fill(c, shows=400, per=12):
    """Viele Sendungen mit Datenbank-Reihe + bestätigten Senderfolgen + Sendungseinträgen (wie ZDFzeit/hju)."""
    n = 0
    for s in range(shows):
        name = 'Sendung %d' % s
        db = {'kind': 'series', 'title': name, 'year': 2010, 'provider': 'TVDB', 'reference_id': '%d' % (1000 + s)}
        zdf = {'kind': 'series', 'title': name, 'year': None, 'provider': 'ZDF Mediathek', 'reference_id': 'z%d' % s}
        for i in range(per * 4):
            n += 1
            m = dict(db, episode_title='F%d' % n)
            c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                      ('w%06d' % n, name, 'series', 2010, json.dumps(m), 'identified', catalog.showkey(m), name))
        for i in range(per):
            n += 1
            state = 'matched' if i % 2 else 'format'
            m = dict(zdf, episode_title='Z%d' % n, episode_verified=state == 'matched', season=1, episode=i)
            c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                      ('w%06d' % n, name, 'series', None, json.dumps(m), state, catalog.showkey(m), name))


class Speed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: True)
        self.patch = mock.patch.object(imdb_archive, 'ACTIVE', archive)
        self.patch.start()
        self.db = database(self.tmp.name)
        with self.db() as c:
            catalog.initialize(c)

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_carry_query_uses_topic_index(self):
        src = Path(catalog.__file__).read_text(encoding='utf-8')
        body = src[src.index('def _carry_tile'):src.index('def row_meta')]
        q = re.search(r'"""(SELECT DISTINCT show_key.*?)"""', body, re.S).group(1)
        with self.db() as c:
            plan = ' '.join(r[3] for r in c.execute('EXPLAIN QUERY PLAN ' + q, ['a'] * q.count('?')))
        self.assertIn('work_topic', plan)

    def test_many_moves_in_seconds(self):
        with self.db() as c:
            fill(c)
            started = time.monotonic()
            tiles = catalog.topic_tile_moves(c)
            took = time.monotonic() - started
            self.assertEqual(len(tiles), 400 * 12)                    # bestätigte Folgen + Einträge jeder Sendung
            self.assertEqual(len(tiles), len({w for w, _ in tiles}))   # kein Werk doppelt
            self.assertLess(took, 10)                                  # 0.6.206: quadratisch; hier ~1 s
            catalog.apply_topic_tiles(c, tiles)
            self.assertEqual(catalog.topic_tile_moves(c), [])

    def test_tiles_dedupe(self):
        t = catalog._Tiles()
        t.add('a', 'x'); t.add('a', 'x'); t.add('b', 'x')
        self.assertEqual(list(t), [('a', 'x'), ('b', 'x')])
        self.assertEqual(t.wids, {'a', 'b'})


class IdleOnlyOnChange(unittest.TestCase):
    def test_idle_repeats_only_when_inputs_change(self):
        import catalog_service, diagnostics
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: True)
        events = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive), \
                mock.patch.object(diagnostics, 'event', lambda name, **kw: events.append(name)):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                fill(c, shows=3, per=4)
            svc = catalog_service.Service(db, lambda: {}, threading.Event(), Path(tmp))
            calls = []
            real = svc._topic_majority_pass
            svc._topic_majority_pass = lambda label: calls.append(label) or real(label)
            svc.topic_majority_idle(now=1e9)                                  # erster Leerlauf nach Update: läuft
            self.assertEqual(len(calls), 1)
            with db() as c:
                self.assertTrue(catalog.get_state(c, 'topic_tiles_' + version.VERSION, False))
                self.assertTrue(catalog.get_state(c, 'topic_majority_idle_sig', None))
            svc.topic_majority_idle(now=1e9 + 7 * 3600)                       # 6 h später, nichts geändert: kein Lauf
            self.assertEqual(len(calls), 1)
            self.assertIn('catalog_topic_majority_unchanged', events)
            with db() as c:                                                   # neue Senderfolge kommt hinzu
                m = {'kind': 'series', 'title': 'Sendung 0', 'provider': 'ZDF Mediathek', 'reference_id': 'z0',
                     'episode_verified': True, 'season': 1, 'episode': 99}
                c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                          ('neu', 'Sendung 0', 'series', json.dumps(m), 'matched', catalog.showkey(m), 'Sendung 0'))
            svc.topic_majority_idle(now=1e9 + 14 * 3600)
            self.assertEqual(len(calls), 2)
            with db() as c:
                host = c.execute("SELECT show_key FROM works WHERE id='w000001'").fetchone()[0]
                self.assertEqual(c.execute("SELECT show_key FROM works WHERE id='neu'").fetchone()[0], host)

    def test_interrupted_pass_does_not_store_signature(self):
        import catalog_service
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: True)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                fill(c, shows=2, per=4)
            stop = threading.Event(); stop.set()
            svc = catalog_service.Service(db, lambda: {}, stop, Path(tmp))
            svc.topic_majority_idle(now=1e9)
            with db() as c:
                self.assertIsNone(catalog.get_state(c, 'topic_majority_idle_sig', None))


if __name__ == '__main__':
    unittest.main()
