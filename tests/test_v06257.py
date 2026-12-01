"""0.6.257 – Mac-Prüfung 0.6.256 (Datenschutz beim Ausschluss privater Videos): P1 geteilte Abgleichsantworten,
P2 Abgleichsberichte/ffprobe-Zwischenspeicher mit Pfad und überschriebene Löschungen, P3 Kinderecke sofort."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import kids_catalog  # noqa: E402
import lokal  # noqa: E402
import lokal_purge  # noqa: E402
import portal_enrichment  # noqa: E402
import reference_share  # noqa: E402
import test_v06256 as v256  # noqa: E402


class Private(v256.Folders):
    test_exclude_never_read_and_removes_titles = test_excludes_only_inside_and_dropped_with_folder = None
    test_removed_folder_purges_and_people_reader_checks = test_tracks_run_skips_excluded = None

    def test_shared_answers_checks_and_probe_cache_removed(self):
        lokal.set_dirs(str(self.root), [str(self.share)])
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        rows = [dict(r) for r in db.execute("SELECT id, kind, title, year, path FROM lokal_items WHERE kind='movie'")]
        db.close()
        private = [r for r in rows if 'Privat' in (r['path'] or '')]
        keep = [r for r in rows if 'Ostwind' in (r['path'] or '')][0]
        self.assertTrue(private)
        # Abgleich hat geteilte Antworten, Berichte und ffprobe-Daten hinterlassen
        result = {'candidates': [], 'warnings': []}
        for r in private + [keep]:
            meta = portal_enrichment.identity(r)
            if not reference_share.key(meta):          # ohne Jahr wird nichts geteilt
                r['year'] = 2019
                db = lokal._connect(str(self.root))
                with db:
                    db.execute('UPDATE lokal_items SET year=2019 WHERE id=?', (r['id'],))
                db.close()
                meta = portal_enrichment.identity(r)
            self.assertTrue(reference_share.put(str(self.root), meta, result, lokal.NAME))
        reference_share.put(str(self.root), {'kind': 'movie', 'title': 'Das Boot', 'year': 1981}, result, 'Netzkino')   # fremde Quelle bleibt
        keys = {reference_share.key(portal_enrichment.identity(r)) for r in private}
        db = lokal._connect(str(self.root))
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS lokal_reference_checks(item_id TEXT PRIMARY KEY, checked REAL, identity TEXT, payload TEXT)')
            db.execute('CREATE TABLE IF NOT EXISTS lokal_media(id TEXT PRIMARY KEY, path TEXT NOT NULL, size INTEGER, mtime REAL, probed REAL NOT NULL, payload TEXT NOT NULL)')
            for r in private + [keep]:
                db.execute('INSERT OR REPLACE INTO lokal_reference_checks VALUES(?,?,?,?)', (r['id'], 1, '[]', '{}'))
                db.execute('INSERT OR REPLACE INTO lokal_media VALUES(?,?,?,?,?,?)', (r['id'], r['path'], 1, 1, 1, '{}'))
        db.close()
        _, _, removed = lokal.apply_folders(str(self.root), [str(self.share)], [str(self.share / 'Privat')])
        got = lokal_purge.purge(str(self.root), removed, self.cat)
        self.assertEqual(got['errors'], 0)
        db = lokal._connect(str(self.root))
        try:
            self.assertEqual({r[0] for r in db.execute('SELECT item_id FROM lokal_reference_checks')}, {keep['id']})
            self.assertEqual({r[0] for r in db.execute('SELECT id FROM lokal_media')}, {keep['id']})
            self.assertEqual(db.execute('PRAGMA freelist_count').fetchone()[0] >= 0, True)
        finally:
            db.close()
        sh = sqlite3.connect(str(self.root / 'reference_share.sqlite3'))
        left = sh.execute('SELECT source FROM shared_lookups').fetchall()
        sh.close()
        # die zwei privaten (Lokales Archiv) weg; Ostwind und die Netzkino-Antwort bleiben
        self.assertEqual(sorted(x[0] for x in left), sorted([lokal.NAME, 'Netzkino']))
        self.assertEqual(got['shared'], len(keys))
        # gelöschter Text steht nicht mehr in den Datenbankdateien (secure_delete, WAL geleert)
        for name in ('lokal.sqlite3', 'reference_share.sqlite3', 'watch.sqlite3'):
            for f in self.root.glob(name + '*'):
                self.assertNotIn(b'Privat/Urlaub', f.read_bytes(), f.name)


class KidsNow(unittest.TestCase):
    def test_drop_local_cuts_finished_lists(self):
        shelf = {'movies': [{'id': 'lokal:f' + 'a' * 20, 'source': 'lokal'}, {'id': 'lokal:f' + 'b' * 20, 'source': 'lokal'},
                            {'id': 'netzkino:1', 'source': 'netzkino'}], 'series': []}
        with mock.patch.dict(kids_catalog._LAST, {'/r': shelf}, clear=True), \
                mock.patch.dict(kids_catalog._CACHE, {'/r': (123.0, shelf)}, clear=True):
            self.assertEqual(kids_catalog.drop_local(['f' + 'a' * 20]), 2)       # fertige Liste und Zwischenspeicher
            self.assertEqual([t['id'] for t in kids_catalog._CACHE['/r'][1]['movies']], ['lokal:f' + 'b' * 20, 'netzkino:1'])
            self.assertEqual(kids_catalog._CACHE['/r'][0], float('-inf'))             # gilt als veraltet
            self.assertEqual([t['id'] for t in kids_catalog._LAST['/r']['movies']], ['lokal:f' + 'b' * 20, 'netzkino:1'])

    def test_purge_calls_kids(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(kids_catalog, 'drop_local', return_value=1) as drop:
            got = lokal_purge.purge(tmp, [{'id': 'f' + 'c' * 20}])
        drop.assert_called_once_with(['f' + 'c' * 20])
        self.assertEqual(got['kids_tiles'], 1)


class NotShared(unittest.TestCase):
    def test_reference_share_not_in_mesh(self):
        for name in ('meshpeer.py', 'meshjournal.py', 'streaming.py'):
            self.assertNotIn('reference_share', (ROOT / name).read_text(encoding='utf-8'), name)


if __name__ == '__main__':
    unittest.main()
