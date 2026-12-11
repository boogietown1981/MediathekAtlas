"""0.6.396 (Björn 11.12.2026): Serienkachel ohne eigenes Bild zeigt das Bild ihrer Folgen."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402


def fill(c, show, posters, states=None):
    ids = []
    for n, poster in enumerate(posters):
        url = 'https://example.org/t396-%s-%d.mp4' % (show, n)
        catalog.ingest(c, [{'title': '%s - Folge %d' % (show, n + 1), 'topic': show, 'duration': 1500, 'channel': 'KiKA',
                            'description': 'k' * 70 + str(n), 'url_video': url, 'timestamp': 1782086400}])
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
        m = {'title': show, 'kind': 'series', 'episode_title': 'Folge %d' % (n + 1)}
        if poster:m['poster'] = poster
        c.execute("UPDATE works SET title=?,kind='series',meta=?,state=?,show_key=? WHERE id=?",
                  (show, json.dumps(m), (states or {}).get(n, 'identified'), 'sk-' + show, wid))
        ids.append(wid)
    return ids


class TilePoster(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        catalog.invalidate_listings(drop=True)

    def tiles(self, c):
        return {i['metadata']['title']: i for i in catalog.listing(c, kind='series', archive=True, downloaded='all')['items']}

    def test_tile_borrows_the_most_common_picture_of_its_episodes(self):
        with self.db() as c:
            catalog.initialize(c)
            ids = fill(c, 'Astrobot', ['https://img.example/a.jpg', 'https://img.example/b.jpg', 'https://img.example/b.jpg'])
            first = min(ids)
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (first,)).fetchone()[0]);m.pop('poster')
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), first))
            fill(c, 'Abenteuer Griechenland', ['', ''])
            fill(c, 'Mit Bild', ['https://img.example/own.jpg', 'https://img.example/other.jpg'])
            catalog.invalidate_listings(drop=True)
            tiles = self.tiles(c)
            self.assertIn(tiles['Astrobot']['metadata']['poster'], ('https://img.example/a.jpg', 'https://img.example/b.jpg'))
            self.assertTrue(tiles['Astrobot']['metadata']['poster_borrowed'])
            self.assertFalse(tiles['Abenteuer Griechenland']['metadata'].get('poster'))
            self.assertNotIn('poster_borrowed', tiles['Mit Bild']['metadata'])
            # nichts gespeichert
            self.assertIsNone(json.loads(c.execute('SELECT meta FROM works WHERE id=?', (first,)).fetchone()[0]).get('poster'))

    def test_recognized_picture_beats_an_open_one(self):
        with self.db() as c:
            catalog.initialize(c)
            fill(c, 'Gemischt', ['', 'https://img.example/open.jpg', 'https://img.example/open.jpg', 'https://img.example/known.jpg'],
                 states={0: 'identified', 1: 'review', 2: 'review', 3: 'matched'})
            catalog.invalidate_listings(drop=True)
            self.assertEqual(self.tiles(c)['Gemischt']['metadata']['poster'], 'https://img.example/known.jpg')

    def test_episode_list_is_untouched(self):
        with self.db() as c:
            catalog.initialize(c)
            fill(c, 'Astrobot', ['', 'https://img.example/b.jpg'])
            catalog.invalidate_listings(drop=True)
            eps = catalog.listing(c, kind='series', show='sk-Astrobot', archive=True, downloaded='all')['items']
            self.assertEqual(sorted(bool(e['metadata'].get('poster')) for e in eps), [False, True])

    def test_unified_index_wiring(self):
        source = (Path(__file__).resolve().parent.parent / 'unified_index.py').read_text(encoding='utf-8')
        self.assertIn("catalog.borrow_tile_poster(c, row, work['show_key'])", source)


if __name__ == '__main__':
    unittest.main()
