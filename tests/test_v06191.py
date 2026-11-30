"""0.6.191 – Mac-Prüfung 0.6.190 (BEFUND-06190): (a) „Das Sacher – In bester Gesellschaft (1/2)“ → Reihe „Symphonie“ 1986
ohne Folgen; (b) offene Reihen/Mehrteiler mit Grund im Protokoll; (c) Serien nach dem Beitritt zur Datenbank-Reihe ohne
Folgenprüfung; (d) Narnia nach Anheben der Altersgrenze erst nach ~19 s."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06177  # noqa: E402

ROWS = {
    'basics': [
        'tt110\ttvMiniSeries\tHotel Sacher\tDas Sacher - In bester Gesellschaft\t0\t2016\t2016\t100\tDrama',
        'tt111\ttvEpisode\tEpisode #1.1\tEpisode #1.1\t0\t2016\t\\N\t\\N\tDrama',
        'tt112\ttvEpisode\tEpisode #1.2\tEpisode #1.2\t0\t2016\t\\N\t\\N\tDrama',
        'tt113\ttvSeries\tSymphonie\tIn bester Gesellschaft\t0\t1986\t\\N\t50\tDrama',
    ],
    'episode': ['tt111\ttt110\t1\t1', 'tt112\ttt110\t1\t2'],
}


class SacherCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        rows = {k: list(v) for k, v in test_v06177.ROWS.items()}
        for k, v in ROWS.items():
            rows[k] = rows.get(k, []) + v
        with mock.patch.object(test_v06177, 'ROWS', rows):
            cls.archive = test_v06177.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def call(self, fn, title, duration=5800):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive), mock.patch('diagnostics.event') as ev:
            out = fn({'kind': 'movie', 'title': title, 'year': None},
                     {'title': title, 'topic': 'Filme im Ersten', 'duration': duration, 'timestamp': 1795100000})
        return out, ev

    def test_series_without_episodes_is_no_reihe(self):
        out, ev = self.call(catalog.reihe_episode, 'Das Sacher - In bester Gesellschaft (1/2)')
        self.assertIsNone(out)
        self.assertEqual(ev.call_args[0][0], 'catalog_reihe_open')
        self.assertEqual(ev.call_args[1]['why'], 'reihe_0')
        (meta, cand), _ = self.call(catalog.miniseries_part, 'Das Sacher - In bester Gesellschaft (1/2)')
        self.assertEqual((cand['reference_id'], cand['episode'], cand['title']), ('tt110', 1, 'Das Sacher - In bester Gesellschaft'))

    def test_open_multipart_logs_reason(self):
        out, ev = self.call(catalog.miniseries_part, 'Das Sacher - In bester Gesellschaft (1/3)')
        self.assertIsNone(out)
        self.assertEqual(ev.call_args[0][0], 'catalog_mehrteiler_open')
        self.assertIn('tt110:2_folgen', ev.call_args[1]['why'])


class Wiring(unittest.TestCase):
    def test_service_prefers_multipart_and_checks_joined_episode(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if not hit or hit[1].get('reihe_unverified'):", src)
        self.assertIn("verified=self.join_episode(entry['source'],joined)", src)
        self.assertIn('def join_episode(self,source,joined):', src)

    def test_raised_limit_adds_local_titles(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('if raised:kids_catalog.add_local(ROOT,db,_UNIFIED_SOURCES)', src)


class AddLocalAll(unittest.TestCase):
    def test_without_id_adds_all_allowed(self):
        import kids_catalog
        kids_catalog._LAST.clear(); kids_catalog._CACHE.clear()
        self.addCleanup(kids_catalog._LAST.clear); self.addCleanup(kids_catalog._CACHE.clear)
        kids_catalog._LAST['/r'] = {'movies': [{'id': 'a'}], 'series': []}
        tiles = [{'id': 'lokal:f1', 'title': 'Narnia'}, {'id': 'lokal:f2', 'title': 'Bolt'}]
        with mock.patch.object(kids_catalog, '_current_limit', return_value=12), \
                mock.patch.object(kids_catalog, '_allowed_local', side_effect=lambda r, d, view, *a, **k: tiles if view == 'movies' else []):
            self.assertTrue(kids_catalog.add_local('/r', None, {}))
        self.assertEqual([t['id'] for t in kids_catalog._LAST['/r']['movies']], ['a', 'lokal:f1', 'lokal:f2'])
        self.assertEqual(kids_catalog._CACHE['/r'][0], float('-inf'))


if __name__ == '__main__':
    unittest.main()
