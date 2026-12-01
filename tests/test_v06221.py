"""0.6.221 – Nachträge BEFUND-06220: Archivordner von „Lokale Medien“ im Download-Ordner bleiben unberührt (D5), Personenseite
„wird aufgebaut“ vor dem ersten Index (P3), neue Werke einer zusammengeführten Reihe folgen ihren Geschwistern (Doppelkacheln)."""
import json
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import people  # noqa: E402
import test_v06219 as base  # noqa: E402

IMDB = {'provider': 'IMDb Offline', 'reference_id': 'tt0386676'}


class SiblingTiles(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:');self.c.row_factory = sqlite3.Row;catalog.initialize(self.c)
        self.n = 0

    def tearDown(self):
        self.c.close()

    def work(self, title, show=None, state='identified', guest=False, **ident):
        self.n += 1
        m = {'title': title, 'kind': 'series', 'season': 1, 'episode': self.n, **(ident or IMDB)}
        if guest:
            m['tile_guest'] = 1
        own = catalog.showkey(m)
        self.c.execute('INSERT INTO works(id,title,kind,show_key,meta,state,updated) VALUES(?,?,?,?,?,?,0)',
                       ('w%d' % self.n, title, 'series', show or own, json.dumps(m), state))
        return 'w%d' % self.n, own

    def test_new_works_follow_guests(self):
        host = catalog.showkey({'title': 'Inspector Barnaby', 'kind': 'series'})
        for _ in range(5):
            self.work('Inspector Barnaby')                                       # Gastgeber
        for _ in range(4):
            _, own = self.work('Inspector Barnaby – Folgen', show=host, guest=True)
        new = [self.work('Inspector Barnaby – Folgen')[0] for _ in range(3)]    # neu aus der Filmliste
        moves = catalog.sibling_tile_moves(self.c)
        self.assertEqual(sorted(moves), sorted((w, host) for w in new))
        self.assertEqual(catalog.apply_topic_tiles(self.c, moves), 3)
        self.assertEqual(catalog.sibling_tile_moves(self.c), [])
        self.assertEqual({r[0] for r in self.c.execute('SELECT DISTINCT show_key FROM works')}, {host})
        # Gäste bleiben beherbergt (keine verwaisten Gäste)
        self.assertEqual(catalog.orphan_guests(self.c), [])

    def test_no_follow_without_same_identity(self):
        host = catalog.showkey({'title': 'Tru Doku', 'kind': 'series'})
        for _ in range(3):
            self.work('Tru Doku')
        for _ in range(3):
            self.work('Tru Doku Spezial', show=host, guest=True)
        self.work('Tru Doku Spezial', provider='ZDF', reference_id='zdf-123')   # fremde Kennung
        self.assertEqual(catalog.sibling_tile_moves(self.c), [])

    def test_no_follow_when_majority_stayed_or_two_hosts(self):
        host = catalog.showkey({'title': 'Tinkas Welt', 'kind': 'series'})
        self.work('Tinkas Welt Extra', show=host, guest=True)
        for _ in range(3):
            self.work('Tinkas Welt Extra')                 # Mehrheit in der eigenen Kachel
        self.assertEqual(catalog.sibling_tile_moves(self.c), [])
        other = catalog.showkey({'title': 'Ungelöste Fälle', 'kind': 'series'})
        a = catalog.showkey({'title': 'Ungelöste Fälle der Archäologie A', 'kind': 'series'})
        self.work('Ungelöste Fälle der Archäologie', show=host, guest=True)
        self.work('Ungelöste Fälle der Archäologie', show=other, guest=True)
        self.work('Ungelöste Fälle der Archäologie')
        self.assertEqual(catalog.sibling_tile_moves(self.c), [])
        del a

    def test_unconfirmed_new_work_waits(self):
        host = catalog.showkey({'title': 'Die jungen Ärzte', 'kind': 'series'})
        for _ in range(2):
            self.work('IaF – Die jungen Ärzte', show=host, guest=True)
        self.work('IaF – Die jungen Ärzte', state='review')
        self.assertEqual(catalog.sibling_tile_moves(self.c), [])

    def test_service_hook(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('self.sibling_tiles(now)', src)
        self.assertIn("catalog_sibling_tiles_joined", src)


class LocalDirsExcluded(unittest.TestCase):
    def test_route_excludes_lokal_dirs(self):
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('local_dirs=lokal.dirs(ROOT)', src)
        self.assertIn("list(s.get('library_dirs') or [])+local_dirs", src)


class PersonPending(base.PersonPage):
    def test_pending_before_first_index(self):
        d = people.person(self.root, self.db, 'nm0000001')
        self.assertTrue(d['index']['pending'])
        people.build_index(self.root, self.db, pause=0)
        self.assertFalse(people.person(self.root, self.db, 'nm0000001')['index']['pending'])
        js = (ROOT / 'web' / 'titleview.js').read_text(encoding='utf-8')
        self.assertIn('d.index?.pending', js)


if __name__ == '__main__':
    unittest.main()
