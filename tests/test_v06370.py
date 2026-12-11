"""0.6.370 (BEFUND-06369, FREIGABE NEIN für 0.6.369): der Reihen-Beleg eines Serienwerks ging über die Kachel des Themas auf
alle Geschwister über („Abenteuer Alpen“ auf 248 Werke von SRF „DOK“, 1.724 Kennungswechsel an erkannten Werken). Jetzt steht
das Werk für sich: keine Übernahme, keine Vorlage; Thema = Reihe bekommt den Beleg gar nicht; die einmalige Neu-Suche holt
nur Serienwerke, deren Titel eine andere Reihe als das Thema nennt."""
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

FOUND = {'title': 'Abenteuer Alpen', 'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt9466696', 'season': 1, 'episode': 1,
         'episode_verified': True, 'episode_title': 'Die Gipfelstürmer', 'reihe_episode': True, 'reihe_solo': True}


class Solo(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        with self.db() as c:
            catalog.initialize(c)
        self.svc = catalog_service.Service(self.db, lambda: {}, threading.Event(), self.root)
        with self.db() as c:
            self.sibling(c, 'd1', 'review', {}, 'Abenteuer Alpen: Die Gipfelstürmer')
            self.sibling(c, 'd2', 'format', {'state': 'format'}, 'Blindflug')
            self.sibling(c, 'd3', 'identified', {'provider': 'TVDB', 'reference_id': '99'}, 'Expedition Dhaulagiri')
            self.sibling(c, 'd4', 'review', {}, 'Blaulicht-Geschichten')
            self.sibling(c, 'd5', 'retry', {}, 'Abenteuer Alpen: Über den Grat (2018/3)')

    def sibling(self, c, wid, state, extra, offer):
        meta = dict({'title': 'DOK', 'kind': 'series'}, **extra)
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,?,?)",
                  (wid, 'DOK', 'series', None, 'dok', json.dumps(meta), state, 'DOK'))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(
            {'title': offer, 'channel': 'SRF', 'timestamp': 1700000000, 'duration': 2700, 'topic': 'DOK'}), None, 1, 0))

    def db(self):
        return test_v06282._db(self.path)

    def state(self, offer):
        with self.db() as c:
            st, meta = c.execute("SELECT w.state,w.meta FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id=?", (offer,)).fetchone()
        return st, json.loads(meta)

    def snapshot(self):
        with self.db() as c:
            return {r[0]: tuple(r)[1:] for r in c.execute("SELECT id,state,show_key,meta FROM works WHERE id IN ('d2','d3','d4','d5')")}

    def store(self, rec):
        with self.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', ('d1',)).fetchone()
            return self.svc.store_outcome(c, row, {'source': {'title': 'Abenteuer Alpen: Die Gipfelstürmer', 'topic': 'DOK', 'channel': 'SRF'}},
                                          json.loads(row['meta']), rec, rec, {'candidates': [], 'warnings': []}, 'review')

    def test_proof_changes_only_the_one_work(self):
        before = self.snapshot()
        outcome, dest = self.store(dict(FOUND))
        self.assertEqual(outcome, 'matched')
        st, meta = self.state('o-d1')
        self.assertEqual((st, meta['reference_id'], meta['title']), ('matched', 'tt9466696', 'Abenteuer Alpen'))
        self.assertEqual(self.snapshot(), before)                  # format, erkannt, prüfen, später: unberührt
        with self.db() as c:
            self.assertNotEqual(c.execute('SELECT show_key FROM works WHERE id=?', (dest,)).fetchone()[0], 'dok')   # eigene Kachel
            self.assertEqual(c.execute('SELECT COUNT(*) FROM series_templates').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM series_focus').fetchone()[0], 0)

    def test_without_the_mark_the_tile_would_follow(self):
        """Gegenprobe: genau dieser Weg hat in 0.6.369 die Kennung verteilt."""
        before = self.snapshot()
        self.store({k: v for k, v in FOUND.items() if k != 'reihe_solo'})
        self.assertNotEqual(self.snapshot(), before)

    def test_requeue_takes_only_titles_naming_another_reihe(self):
        with self.db() as c:
            self.sibling(c, 'w1', 'review', {}, 'Weltspiegel: Reportage aus Kiew')
            c.execute("UPDATE works SET topic='Weltspiegel',title='Weltspiegel' WHERE id='w1'")
            c.execute("UPDATE offers SET payload=json_set(payload,'$.topic','Weltspiegel') WHERE id='o-w1'")
            self.assertEqual(sorted(catalog.reihe_title_works(c, series=True)), ['d1', 'd5'])
            self.assertEqual(catalog.reihe_title_works(c), [])     # 0.6.371: Serienwerke werden nicht neu gesucht


class TopicIsReihe(unittest.TestCase):
    setUpClass = classmethod(lambda cls: test_v06369.Gruppe4.setUpClass.__func__(cls))
    tearDownClass = classmethod(lambda cls: test_v06369.Gruppe4.tearDownClass.__func__(cls))
    hit = test_v06369.Gruppe4.hit

    def test_sendung_of_the_topic_keeps_what_it_has(self):
        d = next(x for x in test_v06369.CASES if x['angebot']['title'].startswith('Geheimnisse des BND'))
        got = self.hit(d)
        self.assertTrue(got[1]['reihe_solo'])
        own = dict(d, angebot=dict(d['angebot'], topic='Geheimnisse des BND'))
        self.assertIsNone(self.hit(own))                           # Thema = Reihe: kein Beleg, die Sendung behält ihre Kennung

    def test_unknown_work_is_not_solo(self):
        d = next(x for x in test_v06369.CASES if x['kind'] == 'unknown' and x['erwartet'] == 'richtig' and x['reihe']['primaryTitle'].startswith('Die Kanarischen'))
        self.assertNotIn('reihe_solo', self.hit(d)[1])


class Wiring(unittest.TestCase):
    def test_service(self):
        text = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("solo=bool(recognized.get('reihe_solo')) and m.get('kind')=='series'", text)
        self.assertIn("if solo and recognized:recognized['reihe_solo']=True", text)
        self.assertIn('reihe_title_v06371', text)


if __name__ == '__main__':
    unittest.main()
