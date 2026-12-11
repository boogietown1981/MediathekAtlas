"""0.6.371 (BEFUND-06370, FREIGABE NEIN für 0.6.370): die einmalige Neu-Suche holte auch Serienwerke; ohne Netz fanden sie die
IMDb-Serie des Themas, daraus wurde eine Vorlage, 441 erkannte Werke wechselten die Kennung (Weltspiegel, Literaturclub).
Serienwerke werden nicht mehr neu gesucht – nur der Beleg aus dem Angebotstitel wird geprüft (Service.prove_reihe_series)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06282  # noqa: E402
import test_v06369  # noqa: E402


class ProofOnly(unittest.TestCase):
    setUpClass = classmethod(lambda cls: test_v06369.Gruppe4.setUpClass.__func__(cls))
    tearDownClass = classmethod(lambda cls: test_v06369.Gruppe4.tearDownClass.__func__(cls))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        self.case = next(x for x in test_v06369.CASES if x['kind'] == 'series' and x['reihe']['primaryTitle'] == 'Abenteuer Alpen'
                         and x['erwartet'] == 'richtig')
        with self.db() as c:
            catalog.initialize(c)
            self.add(c, 'p1', 'review', {}, self.case['angebot'])
            self.add(c, 'p2', 'review', {'suggestions': [{'provider': 'TMDB', 'reference_id': '1'}]},
                     dict(self.case['angebot'], title='Reportage – Leben am Berg'))
            self.add(c, 'p3', 'identified', {'provider': 'TMDB', 'reference_id': '71487'}, dict(self.case['angebot'], title='Blindflug'))
            self.add(c, 'p4', 'format', {'state': 'format'}, dict(self.case['angebot'], title='Expedition'))
        self.svc = catalog_service.Service(self.db, lambda: {}, threading.Event(), self.root)

    def db(self):
        return test_v06282._db(self.path)

    def add(self, c, wid, state, extra, offer):
        topic = offer.get('topic') or 'DOK'
        meta = dict({'title': topic, 'kind': 'series'}, **extra)
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic,next_try,attempts) VALUES(?,?,?,?,?,?,0,?,?,?,?)",
                  (wid, topic, 'series', None, 'thema', json.dumps(meta), state, topic, 4711.0, 3))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(dict(offer, topic=topic)), None, 1, 0))

    def rest(self):
        with self.db() as c:
            return [tuple(r) for r in c.execute("SELECT id,state,show_key,meta,next_try,attempts FROM works WHERE id IN ('p2','p3','p4') ORDER BY id")]

    def test_only_the_proven_work_changes_and_nothing_is_requeued(self):
        before = self.rest()
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            with self.db() as c:
                self.assertEqual(catalog.reihe_title_works(c), [])                       # keine Neu-Suche für Serienwerke
                ids = catalog.reihe_title_works(c, series=True)
            self.assertEqual(sorted(ids), ['p1', 'p2'])
            self.assertEqual(self.svc.prove_reihe_series(ids), 1)
        self.assertEqual(self.rest(), before)                                            # ohne Beleg: Byte für Byte, auch Zustand
        with self.db() as c:
            st, meta, show = c.execute("SELECT w.state,w.meta,w.show_key FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id='o-p1'").fetchone()
            meta = json.loads(meta)
            self.assertEqual((st, meta['reference_id'], meta['season'], meta['episode']),
                             ('matched', self.case['reihe']['tconst'], self.case['folge']['seasonNumber'], self.case['folge']['episodeNumber']))
            self.assertNotEqual(show, 'thema')
            self.assertEqual(c.execute('SELECT COUNT(*) FROM series_templates').fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE state='pending'").fetchone()[0], 0)

    def test_wiring(self):
        text = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('reihe_title_v06371', text)
        self.assertIn("series=catalog.with_active_offer(c,catalog.reihe_title_works(c,series=True))", text)
        self.assertIn('proven=Service.prove_reihe_series(self,series) if series else 0', text)


if __name__ == '__main__':
    unittest.main()
