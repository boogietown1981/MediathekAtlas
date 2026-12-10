"""0.6.358 (BEFUND-06357): Werke, die ein widerlegter Rivale festhielt, werden einmal neu gesucht."""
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


def rival(**kw):
    return dict({'kind': 'movie', 'provider': 'TMDB', 'title': 'x', 'year': 1995, 'reference_id': '1', 'unanswered_rival': True}, **kw)


class Requeue(unittest.TestCase):
    def test_open_works_are_searched_once(self):
        cases = (('Widerlegt', [rival(runtime_mismatch=True)], 'review'), ('Einwand', [rival(plausibility_issues=['Laufzeit widersprüchlich'])], 'retry'),
                 ('Echter Rivale', [rival()], 'review'), ('Kein Rivale', [dict(rival(runtime_mismatch=True), unanswered_rival=False)], 'review'),
                 ('Erkannt', [rival(runtime_mismatch=True)], 'matched'))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for n, (title, sug, state) in enumerate(cases):
                    url = 'https://example.org/v%d.mp4' % n
                    catalog.ingest(c, [{'title': title, 'topic': 'Filme', 'duration': 5280, 'channel': 'ARD', 'description': 'x' * 80 + str(n),
                                        'url_video': url, 'timestamp': 1782086400 + n}])
                    wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                    m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0]);m['suggestions'] = sug
                    c.execute("UPDATE works SET meta=?,state=?,kind='movie',attempts=4,next_try=9e9 WHERE id=?", (json.dumps(m), state, wid))
                self.assertEqual(len(catalog.contradicted_rival_works(c)), 2)
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            self.assertEqual(catalog_service.Service.requeue_contradicted_rivals(svc), 2)
            self.assertEqual(catalog_service.Service.requeue_contradicted_rivals(svc), 0)
            with db() as c:
                self.assertEqual(dict(c.execute('SELECT title,state FROM works')), {
                    'Widerlegt': 'pending', 'Einwand': 'pending', 'Echter Rivale': 'review', 'Kein Rivale': 'review', 'Erkannt': 'matched'})
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_reihe_title();self.requeue_contradicted_rivals();'), 2)


if __name__ == '__main__':
    unittest.main()
