"""0.6.397 (Björn 11.12.2026): Serienkacheln ganz ohne Bild bekommen das Senderbild (ARD/ZDF)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import artwork  # noqa: E402
import broadcaster  # noqa: E402
import catalog  # noqa: E402

ARD = 'https://www.ardmediathek.de/video/abenteuer/Y3JpZDovL2Rhc2Vyc3RlLmRlL2FiZW50ZXVlcg%d'
SHOW = 'https://api.ardmediathek.de/image-service/images/urn:ard:image:show?w=1280'
EPISODE = 'https://api.ardmediathek.de/image-service/images/urn:ard:image:episode?w=1280'


class TilePictures(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)

        @contextmanager
        def db():
            c = sqlite3.connect(root / 'catalog.db');c.row_factory = sqlite3.Row
            try:
                with c:yield c
            finally:c.close()
        self.db = db
        self.service = mock.Mock(db=db, settings=lambda: {'auto_metadata': True})
        artwork.TILE_QUEUE.update(at=None, keys=[])
        self.addCleanup(lambda: artwork.TILE_QUEUE.update(at=None, keys=[]))
        catalog.invalidate_listings(drop=True)
        with db() as c:catalog.initialize(c)

    def tile(self, show, websites, state='format', poster=''):
        ids = []
        with self.db() as c:
            for n, website in enumerate(websites):
                url = 'https://example.org/t397-%s-%d.mp4' % (show, n)
                catalog.ingest(c, [{'title': '%s - Folge %d' % (show, n + 1), 'topic': show, 'duration': 1500, 'channel': 'ARD',
                                    'description': 's' * 70 + show + str(n), 'url_video': url, 'url_website': website, 'timestamp': 1782086400}])
                wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                m = {'title': show, 'kind': 'series'}
                if poster:m['poster'] = poster
                c.execute("UPDATE works SET title=?,kind='series',meta=?,state=?,show_key=? WHERE id=?", (show, json.dumps(m), state, 'sk-' + show, wid))
                ids.append(wid)
        return ids

    def posters(self, ids):
        with self.db() as c:
            return [json.loads(c.execute('SELECT meta FROM works WHERE id=?', (w,)).fetchone()[0]).get('poster') for w in ids]

    def test_tile_without_any_picture_takes_the_show_picture(self):
        ids = self.tile('Abenteuer', [ARD % 1, ARD % 2])
        with_picture = self.tile('Hat Bild', [ARD % 3, ARD % 4], poster='https://img.example/own.jpg')
        other = self.tile('SRF Sendung', ['https://www.phoenix.de/sendungen/dokumentationen/x/y-a-1.html'])   # 0.6.399: srf.ch hat jetzt einen Bildweg, phoenix nicht
        asked = []

        def lookup(row, purpose='recognition'):
            asked.append((row['url_website'], purpose));return {'image': EPISODE, 'series_image': SHOW}
        with mock.patch.object(broadcaster, 'lookup_limited', side_effect=lookup):
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (1, 1, False))
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0 + artwork.TILE_SCAN_EVERY), (0, 0, False))   # erledigt
        self.assertEqual(len(asked), 1);self.assertEqual(asked[0][1], 'pictures')
        self.assertEqual(sorted(self.posters(ids), key=str), [None, SHOW])
        self.assertEqual(self.posters(other), [None])
        self.assertEqual(self.posters(with_picture), ['https://img.example/own.jpg'] * 2)
        with self.db() as c:
            checks = dict(c.execute('SELECT show_key,next_try FROM tile_picture_checks'))
            self.assertEqual(checks, {'sk-Abenteuer': 1000.0 + artwork.TILE_RETRY, 'sk-SRF Sendung': 1000.0 + artwork.TILE_RETRY})
            catalog.invalidate_listings(drop=True)
            tiles = {i['metadata']['title']: i['metadata'] for i in catalog.listing(c, kind='series', archive=True, downloaded='all')['items']}
        self.assertEqual(tiles['Abenteuer']['poster'], SHOW)
        self.assertFalse(tiles['SRF Sendung'].get('poster'))

    def test_episode_picture_when_the_show_has_none_and_retry_after_a_week(self):
        ids = self.tile('Ohne Sendungsbild', [ARD % 5])
        answers = [{}, {'image': EPISODE}]
        with mock.patch.object(broadcaster, 'lookup_limited', side_effect=lambda row, purpose='recognition': answers.pop(0)):
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (0, 1, False))
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0 + artwork.TILE_SCAN_EVERY), (0, 0, False))
            self.assertEqual(artwork.tile_pictures(self.service, now=2000.0 + artwork.TILE_RETRY), (1, 1, False))
        self.assertEqual(self.posters(ids), [EPISODE])

    def test_budget_stop_keeps_the_tile_in_the_queue(self):
        ids = self.tile('Wartet', [ARD % 6])
        with mock.patch.object(broadcaster, 'lookup_limited', side_effect=broadcaster.BudgetExhausted('ARD Mediathek: Limit')):
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (0, 0, True))
        self.assertEqual(artwork.TILE_QUEUE['keys'], ['sk-Wartet'])
        with self.db() as c:self.assertEqual(c.execute('SELECT COUNT(*) FROM tile_picture_checks').fetchone()[0], 0)
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'series_image': SHOW}):
            self.assertEqual(artwork.tile_pictures(self.service, now=1600.0), (1, 1, False))
        self.assertEqual(self.posters(ids), [SHOW])

    def test_batch_limits_the_requests(self):
        for n in range(4):self.tile('Reihe %d' % n, [ARD % (10 + n)])
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'series_image': SHOW}) as sender:
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0, batch=3), (3, 3, False))
        self.assertEqual(sender.call_count, 3);self.assertEqual(len(artwork.TILE_QUEUE['keys']), 1)

    def test_switched_off(self):
        self.tile('Aus', [ARD % 20])
        self.service.settings = lambda: {'auto_metadata': False}
        with mock.patch.object(broadcaster, 'lookup_limited') as sender:
            self.assertEqual(artwork.tile_pictures(self.service, now=1000.0), (0, 0, False))
        sender.assert_not_called()

    def test_film_picture_keeps_the_film_image(self):
        row = {'url_website': ARD % 30}
        with mock.patch.object(broadcaster, 'lookup_limited', return_value={'image': EPISODE, 'series_image': SHOW}):
            self.assertEqual(broadcaster.picture_limited(row), (EPISODE, True, 'api'))
            self.assertEqual(broadcaster.picture_limited(row, series=True), (SHOW, True, 'api'))

    def test_wiring(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('artwork.sender_pictures(self)', src);self.assertIn('artwork.tile_pictures(self)', src)


if __name__ == '__main__':
    unittest.main()
