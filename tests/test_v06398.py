"""0.6.398 (BEFUND-06396 H1): das TVDB-Platzhalterbild zählt wie kein Bild."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import test_v06396 as t96  # noqa: E402
import test_v06397 as t97  # noqa: E402

MISSING = 'https://artworks.thetvdb.com/banners/images/missing/series.jpg'


class Placeholder(t96.TilePoster):
    def test_tile_does_not_borrow_the_placeholder(self):
        with self.db() as c:
            catalog.initialize(c)
            t96.fill(c, 'Auf der Couch', ['', MISSING, MISSING, 'https://img.example/real.jpg'])
            t96.fill(c, 'Nur Platzhalter', [MISSING, MISSING])
            catalog.invalidate_listings(drop=True)
            tiles = self.tiles(c)
            self.assertEqual(tiles['Auf der Couch']['metadata']['poster'], 'https://img.example/real.jpg')
            self.assertFalse(tiles['Nur Platzhalter']['metadata'].get('poster'))
            # Folgenliste und Serienseite zeigen ihn auch nicht; gespeichert bleibt er
            eps = catalog.listing(c, kind='series', show='sk-Nur Platzhalter', archive=True, downloaded='all')['items']
            self.assertEqual([e['metadata'].get('poster') for e in eps], [None, None])
            self.assertFalse(catalog.show_detail(c, 'sk-Nur Platzhalter', archive=True)['show'].get('poster'))
            self.assertEqual(catalog.show_detail(c, 'sk-Auf der Couch', archive=True)['show'].get('poster'), 'https://img.example/real.jpg')
            stored = [json.loads(m)['poster'] for (m,) in c.execute("SELECT meta FROM works WHERE show_key='sk-Nur Platzhalter'")]
            self.assertEqual(stored, [MISSING, MISSING])

    def test_helpers(self):
        self.assertEqual(catalog.real_poster(MISSING), '')
        self.assertEqual(catalog.real_poster('https://image.tmdb.org/t/p/w500/a.jpg'), 'https://image.tmdb.org/t/p/w500/a.jpg')
        m = {'title': 'x'}
        self.assertIs(catalog.without_placeholder(m), m)
        m = {'title': 'x', 'suggestions': [{'title': 'a', 'poster': MISSING}, {'title': 'b', 'poster': 'https://image.tmdb.org/t/p/w500/b.jpg'}]}
        self.assertEqual(catalog.without_placeholder(m)['suggestions'], [{'title': 'a'}, {'title': 'b', 'poster': 'https://image.tmdb.org/t/p/w500/b.jpg'}])
        self.assertEqual(m['suggestions'][0]['poster'], MISSING)    # das Original bleibt
        m = {'title': 'x', 'unknown_before': {'suggestions': [{'title': 'a', 'poster': MISSING}]}}
        self.assertEqual(catalog.without_placeholder(m)['unknown_before']['suggestions'], [{'title': 'a'}])

    def test_lookup_result_with_placeholder_is_not_stored(self):
        m = {'title': 'x', 'kind': 'series'}
        artwork.apply(m, {'poster': MISSING, 'fanart': 'https://assets.fanart.tv/f.jpg'})
        self.assertNotIn('poster', m);self.assertEqual(m['fanart'], 'https://assets.fanart.tv/f.jpg')


for _name in [n for n in dir(t96.TilePoster) if n.startswith('test_')]:
    setattr(Placeholder, _name, None)


class PlaceholderTile(t97.TilePictures):
    def test_tile_with_only_the_placeholder_gets_the_sender_picture(self):
        ids = self.tile('Terra Xplore', [t97.ARD % 41], state='identified', poster=MISSING)
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'series_image': t97.SHOW}):
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (1, 1, False))
        self.assertEqual(self.posters(ids), [t97.SHOW])


for _name in [n for n in dir(t97.TilePictures) if n.startswith('test_')]:
    setattr(PlaceholderTile, _name, None)

if __name__ == '__main__':
    unittest.main()
