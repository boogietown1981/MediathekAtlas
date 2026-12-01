"""0.6.256 – Björn 1.12.2026 21:01/21:03: mehrere Unterordner einer Freigabe ankreuzen statt je Ordner ein Durchgang;
„zu umständlich und fehleranfällig … private Videos in die Filme aufgenommen“. Ausgetragenes verschwindet überall,
ausgeschlossene Unterordner werden nie gelesen, der NFO-Lauf schreibt dort nichts."""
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
import kids_rules  # noqa: E402
import lokal  # noqa: E402
import lokal_purge  # noqa: E402
import lokal_tracks  # noqa: E402
import people  # noqa: E402
import watch_state  # noqa: E402


class Folders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'Filme'
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        for rel in ('Kinder/Ostwind (2013)/Ostwind (2013).mkv', 'Kinder/Bibi (2014)/Bibi (2014).mkv',
                    'Privat/Urlaub 2019/Strand.mp4', 'Privat/Urlaub 2019/Hotel.mp4', 'Das Boot (1981)/Das Boot (1981).mkv'):
            f = self.share / rel;f.parent.mkdir(parents=True, exist_ok=True);f.write_bytes(b'video')
        self.catalog = Path(tmp.name) / 'catalog.db'
        with self.cat() as c:
            c.executescript(kids_rules.SCHEMA if hasattr(kids_rules, 'SCHEMA') else
                            'CREATE TABLE IF NOT EXISTS kids_choices(key TEXT PRIMARY KEY, choice TEXT NOT NULL, title TEXT, kind TEXT, updated REAL);')

    @contextmanager
    def cat(self):
        c = sqlite3.connect(self.catalog)
        try:
            with c:
                yield c
        finally:
            c.close()

    def items(self):
        db = lokal._connect(str(self.root))
        try:
            return {r[0]: r[1] for r in db.execute("SELECT path, id FROM lokal_items WHERE kind IN ('movie','episode')")}
        finally:
            db.close()

    def test_exclude_never_read_and_removes_titles(self):
        lokal.set_dirs(str(self.root), [str(self.share)])
        lokal.scan(str(self.root))
        before = self.items()
        self.assertEqual(sum('Privat' in p for p in before), 2)
        private = [i for p, i in before.items() if 'Privat' in p]
        # Verlauf, Merkliste (auch im Kinderprofil), Kinderecke-Freigabe, Personenverzeichnis
        watch_state.progress(str(self.root), 'lokal:' + private[0], pos=30, duration=100, info={'title': 'Strand'})
        watch_state.mark(str(self.root), 'kp1:lokal:' + private[1], favorite=True, info={'title': 'Hotel'})
        keep = [i for p, i in before.items() if 'Ostwind' in p][0]
        watch_state.progress(str(self.root), 'lokal:' + keep, pos=30, duration=100, info={'title': 'Ostwind'})
        with self.cat() as c:
            c.executemany('INSERT INTO kids_choices VALUES(?,?,?,?,?)', [('tile:lokal:' + private[0], 'allow', 'Strand', 'movie', 1),
                                                                         ('tile:lokal:' + keep, 'allow', 'Ostwind', 'movie', 1)])
        db = people._db(str(self.root))
        with db:
            db.executemany('INSERT INTO catalog_refs VALUES(?,?,?,?,?,?,?)', [('tt0000001', 'lokal', private[0], 'movie', 'Strand', 2019, ''),
                                                                               ('tt0000002', 'lokal', keep, 'movie', 'Ostwind', 2013, '')])
        db.close()
        dirs, ex, removed = lokal.apply_folders(str(self.root), [str(self.share)], [str(self.share / 'Privat')])
        self.assertEqual(ex, [str(self.share / 'Privat')])
        self.assertEqual(sorted(r['id'] for r in removed), sorted(private))
        got = lokal_purge.purge(str(self.root), removed, self.cat)
        self.assertEqual((got['watch'], got['kids'], got['people'], got['errors']), (2, 1, 1, 0))
        with watch_state._db(str(self.root)) as c:
            keys = {r[0] for r in c.execute('SELECT key FROM entries')}
        self.assertEqual(keys, {'lokal:' + keep})
        with self.cat() as c:
            self.assertEqual([r[0] for r in c.execute('SELECT key FROM kids_choices')], ['tile:lokal:' + keep])
        # neu einlesen: der ausgeschlossene Ordner wird nicht betreten
        with mock.patch.object(lokal.os, 'scandir', wraps=lokal.os.scandir) as scan:
            lokal.scan(str(self.root))
        self.assertFalse(any('Privat' in str(a.args[0]) for a in scan.call_args_list))
        self.assertFalse(any('Privat' in p for p in self.items()))
        self.assertEqual(lokal.state(str(self.root))['excludes'], [str(self.share / 'Privat')])

    def test_excludes_only_inside_and_dropped_with_folder(self):
        lokal.set_dirs(str(self.root), [str(self.share / 'Kinder')])
        _, ex, _ = lokal.apply_folders(str(self.root), [str(self.share / 'Kinder')],
                                       [str(self.share / 'Privat'), str(self.share / 'Kinder'), str(self.share / 'Kinder' / 'Bibi (2014)'), 'relativ'])
        self.assertEqual(ex, [str(self.share / 'Kinder' / 'Bibi (2014)')])       # außerhalb, der Ordner selbst, relativ: nein
        _, ex, _ = lokal.apply_folders(str(self.root), [str(self.share / 'Kinder')])  # ohne Angabe: bleiben
        self.assertEqual(len(ex), 1)
        _, ex, _ = lokal.apply_folders(str(self.root), [str(self.share / 'Das Boot (1981)')])
        self.assertEqual(ex, [])                                                    # Ordner ausgetragen: Ausschluss weg

    def test_removed_folder_purges_and_people_reader_checks(self):
        lokal.set_dirs(str(self.root), [str(self.share / 'Kinder'), str(self.share / 'Privat')])
        lokal.scan(str(self.root))
        private = [i for p, i in self.items().items() if 'Privat' in p]
        db = people._db(str(self.root))
        with db:
            db.execute('INSERT INTO catalog_refs VALUES(?,?,?,?,?,?,?)', ('tt0000001', 'lokal', private[0], 'movie', 'Strand', 2019, ''))
        db.close()
        _, _, removed = lokal.apply_folders(str(self.root), [str(self.share / 'Kinder')])
        self.assertEqual(sorted(r['id'] for r in removed), sorted(private))
        # auch ohne Bereinigung zeigt die Personenseite den ausgetragenen Titel nicht mehr
        self.assertEqual(people.catalog_titles_for(str(self.root), self.cat, ['tt0000001']), {})

    def test_tracks_run_skips_excluded(self):
        lokal.set_dirs(str(self.root), [str(self.share)])
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        with db:                                     # als wäre der Eintrag noch da (z. B. Lauf vor dem Ausschluss gestartet)
            db.execute('INSERT INTO lokal_state(name,value) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',
                       ('excludes', json.dumps([str(self.share / 'Privat')])))
        db.close()
        seen = []
        paths = dict((i, p) for p, i in self.items().items())
        lokal_tracks.run_once(str(self.root), pause=0, probe=lambda root, iid: seen.append(paths[iid]) or {'source': 'nfo'})
        self.assertTrue(seen)
        self.assertFalse(any('Privat' in str(p) for p in seen))


class Wiring(unittest.TestCase):
    def test_server_and_ui(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("lokal_purge.purge(ROOT,removed,db)", server)
        self.assertIn("d.get('excludes') if 'excludes' in d else None", server)
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertNotIn('ns-mount', js)
        self.assertIn('Bestätigen und einlesen', js)
        self.assertIn("'lokal_purge.py'", (ROOT / 'build_macos.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
