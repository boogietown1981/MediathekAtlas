"""0.6.316 – Björn 8.12.2026 20:12/20:13: bei erkannten eingebundenen lokalen Filmen Name, Struktur und NFO prüfen und anpassen –
„nach Vorschau und Klick“, nichts von selbst; mit Sicherung und Rücknahme, nur bei sicherer Kennung (lokal_tidy)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import local_titles  # noqa: E402
import lokal  # noqa: E402
import lokal_details  # noqa: E402
import lokal_enrichment  # noqa: E402
import lokal_tidy  # noqa: E402
import portal_enrichment as engine  # noqa: E402
import watch_state  # noqa: E402

OTHER = ('<movie><title>Ostwind</title><year>2013</year><uniqueid type="imdb">tt2347144</uniqueid></movie>')
GOOD = ('<movie><title>Heat</title><year>1995</year><plot>Eigener Text</plot><uniqueid type="imdb">tt0113277</uniqueid></movie>')


def report(title, year, tconst, tmdb=None):
    refs = [{'provider': 'IMDb Offline', 'reference_id': tconst, 'title': title, 'year': year, 'eligible': True}]
    return {'status': 'candidate', 'from_reference': True, 'references': refs,
            'metadata': {'title': title, 'year': year, 'description': 'Text', 'genres': ['Drama']}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data'; self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie'; self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4); patch.start(); self.addCleanup(patch.stop)
        self.addCleanup(local_titles.invalidate)
        lokal.set_dirs(str(self.root), str(self.share))

    def film(self, rel, nfo=None, extra=()):
        path = self.share / rel; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(b'video ' + rel.encode())
        if nfo:
            path.with_suffix('.nfo').write_text(nfo, encoding='utf-8')
        for tail in extra:
            (path.parent / (path.stem + tail)).write_bytes(b'x')
        return path

    def scan(self):
        lokal.scan(str(self.root))

    def match(self, path, rep):
        """Abgleichsbericht so ablegen, wie ihn der Abgleich speichert (mit der Identität der Zeile)."""
        item = lokal._hash('f', str(path))
        db = engine._conn(lokal_enrichment.SPEC, str(self.root))
        try:
            row = dict(db.execute('SELECT * FROM lokal_items WHERE id=?', (item,)).fetchone())
            with db:
                db.execute('INSERT OR REPLACE INTO lokal_reference_checks(item_id,checked,identity,payload) VALUES(?,?,?,?)',
                           (item, time.time(), engine._key(engine.identity(row)), json.dumps(rep)))
        finally:
            db.close()
        return item

    def row(self, item):
        db = lokal._connect(str(self.root))
        try:
            import sqlite3
            db.row_factory = sqlite3.Row
            r = db.execute('SELECT * FROM lokal_items WHERE id=?', (item,)).fetchone()
            return dict(r) if r else None
        finally:
            db.close()

    def tree(self):
        return sorted(str(p.relative_to(self.share)) for p in self.share.rglob('*') if p.is_file())


class Names(unittest.TestCase):
    def test_safe_name(self):
        self.assertEqual(lokal_tidy.safe_name('Mission: Impossible'), 'Mission - Impossible')
        self.assertEqual(lokal_tidy.safe_name('Was ist los? /  Teil*'), 'Was ist los - Teil')
        self.assertEqual(lokal_tidy.safe_name('Ende...'), 'Ende')
        self.assertEqual(lokal_tidy.safe_name('Wall·E'), 'Wall·E')

    def test_target_keeps_version_facts(self):
        self.assertEqual(lokal_tidy.target_stem('Heat', 1995, 'heat.1995.German.Extended.1080p.x265.DTS-GRP'), 'Heat (1995) - German.Extended.1080p.x265.DTS-GRP')      # 0.6.317: Rest wörtlich
        self.assertEqual(lokal_tidy.target_stem('Heat', 1995, 'heat'), 'Heat (1995)')


class Plan(Base):
    def test_plan_changes_nothing_and_needs_secure_id(self):
        a = self.film('ostwind aufbruch 2017 german 720p.mp4', extra=('.de.srt', '-poster.jpg'))
        b = self.film('unbekannt 2001.mkv')
        self.scan()
        self.match(a, report('Ostwind – Aufbruch nach Ora', 2017, 'tt5311972'))
        before = self.tree()
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual(self.tree(), before)
        self.assertEqual(plan['skipped'], {'keine sichere Kennung': 1})
        (p,) = plan['items']
        self.assertEqual((p['new_file'], p['sidecars'], p['nfo'], p['new_dir']),
                         ('Ostwind – Aufbruch nach Ora (2017) - german 720p.mp4', 2, 'anlegen', ''))
        self.assertEqual(set(lokal_tidy.public(p)), {'id', 'title', 'year', 'new_title', 'new_year', 'file', 'new_file', 'dir', 'new_dir',
                                                     'sidecars', 'nfo', 'other_title'})
        self.assertTrue(b.exists())

    def test_ambiguous_report_is_skipped(self):
        a = self.film('heat 1995.mkv')
        self.scan()
        rep = report('Heat', 1995, 'tt0113277'); rep['status'] = 'review'
        self.match(a, rep)
        self.assertEqual(lokal_tidy.plan(str(self.root))['items'], [])

    def test_stale_report_is_not_used(self):
        """Bericht zu einem früheren Titel der Zeile (Identität passt nicht mehr) gilt nicht."""
        a = self.film('heat 1995.mkv')
        self.scan()
        item = self.match(a, report('Heat', 1995, 'tt0113277'))
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_reference_checks SET identity='[\"movie\", \"Anderer\", 1990]' WHERE item_id=?", (item,))
        db.close()
        self.assertEqual(lokal_tidy.plan(str(self.root))['skipped'], {'keine sichere Kennung': 1})

    def test_parts_episodes_and_clashes_are_left(self):
        p1 = self.film('Der Pate CD1.avi'); p2 = self.film('Der Pate CD2.avi')
        v1 = self.film('a/heat.mkv'); v2 = self.film('a/heat kopie.mkv')
        self.scan()
        for p in (p1, p2):
            self.match(p, report('Der Pate', 1972, 'tt0068646'))
        for v in (v1, v2):
            self.match(v, report('Heat', 1995, 'tt0113277'))
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual(plan['items'], [])
        self.assertEqual(plan['skipped'], {'Teil eines mehrteiligen Titels': 2, 'mehrere Dateien mit demselben Zielnamen': 2})

    def test_matching_file_and_nfo_need_nothing(self):
        a = self.film('Heat (1995).mkv', GOOD)
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        plan = lokal_tidy.plan(str(self.root))
        self.assertEqual((plan['items'], plan['ok']), ([], 1))

    def test_existing_target_is_skipped(self):
        a = self.film('heat 1995.mkv'); self.film('Heat (1995).mkv')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        self.assertEqual(lokal_tidy.plan(str(self.root))['skipped'].get('Zielname ist schon vergeben'), 1)

    def test_folder_only_for_own_subfolder(self):
        own = self.film('heat.1995/heat.1995.mkv')
        flat1 = self.film('sammlung/alien 1979.mkv'); self.film('sammlung/blade 1998.mkv')
        self.scan()
        self.match(own, report('Heat', 1995, 'tt0113277'))
        self.match(flat1, report('Alien', 1979, 'tt0078748'))
        items = {p['new_file']: p for p in lokal_tidy.plan(str(self.root))['items']}
        self.assertEqual(items['Heat (1995).mkv']['new_dir'], str(self.share / 'Heat (1995)'))
        self.assertEqual(items['Alien (1979).mkv']['new_dir'], '')

    def test_year_in_file_name_contradicts_id(self):
        a = self.film('heat (2019).mkv')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        self.assertEqual(lokal_tidy.plan(str(self.root))['skipped'], {'Jahr im Dateinamen passt nicht zur Kennung': 1})

    def test_other_language_keeps_shown_title(self):
        """Titel der Kennung in anderer Sprache: Datei und NFO behalten den gezeigten Titel, der andere wird Originaltitel."""
        a = self.film('der.pate.1972.german.mkv')
        self.scan()
        item = self.match(a, report('The Godfather', 1972, 'tt0068646'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual((p['new_file'], lokal_tidy.public(p)['other_title']), ('der pate (1972) - german.mkv', 'The Godfather'))
        lokal_tidy.apply(str(self.root), [item])
        nfo = lokal.read_nfo(str(self.share / 'der pate (1972) - german.nfo'))
        self.assertEqual((nfo['title'], nfo.get('originaltitle'), nfo['imdb_id']), ('der pate', 'The Godfather', 'tt0068646'))
        self.assertEqual(lokal_tidy.plan(str(self.root))['items'], [])       # kein Hin und Her

    def test_name_title(self):
        self.assertEqual(lokal_tidy.name_title('ostwind aufbruch', 'Ostwind – Aufbruch nach Ora'), 'Ostwind – Aufbruch nach Ora')
        self.assertEqual(lokal_tidy.name_title('Der Pate', 'The Godfather'), 'Der Pate')
        self.assertEqual(lokal_tidy.name_title('', 'Heat'), 'Heat')

    def test_archive_root_is_never_renamed(self):
        only = self.film('heat 1995.mkv')
        self.scan()
        self.match(only, report('Heat', 1995, 'tt0113277'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual(p['new_dir'], '')


class Apply(Base):
    def test_apply_renames_writes_nfo_moves_state_and_undo_restores(self):
        a = self.film('ostwind/Ostwind (2017).mp4', OTHER, extra=('.de.srt', '-poster.jpg'))
        other = self.film('heat 1995.mkv')
        self.scan()
        old = lokal._hash('f', str(a))
        self.assertIn('anderen Film', self.row(old)['nfo_note'])
        self.match(a, report('Ostwind – Aufbruch nach Ora', 2017, 'tt5311972'))
        self.match(other, report('Heat', 1995, 'tt0113277'))
        watch_state.progress(str(self.root), 'lokal:' + old, 120, 6000, info={'title': 'Ostwind'})
        watch_state.progress(str(self.root), 'kp2:lokal:' + old, 60, 6000, info={'title': 'Ostwind'})
        before = self.tree(); nfo_before = a.with_suffix('.nfo').read_text(encoding='utf-8')
        now = time.mktime((2026, 12, 8, 21, 0, 0, 0, 0, -1))
        out = lokal_tidy.apply(str(self.root), [old], now=now)          # nur der angekreuzte Film
        self.assertEqual((out['done'], out['renamed'], out['folders'], out['nfo'], out['failed']), (1, 1, 1, 1, []))
        self.assertTrue(other.exists())                                 # nicht angekreuzt = unberührt
        folder = self.share / 'Ostwind – Aufbruch nach Ora (2017)'
        stem = 'Ostwind – Aufbruch nach Ora (2017)'
        names = sorted(p.name for p in folder.iterdir())
        self.assertEqual(names, [stem + '-poster.jpg', stem + '.de.srt', stem + '.mp4', stem + '.nfo', stem + '.nfo.bak-20261208-210000'])
        self.assertEqual((folder / (stem + '.nfo.bak-20261208-210000')).read_text(encoding='utf-8'), nfo_before)   # Sicherung
        nfo = lokal.read_nfo(str(folder / (stem + '.nfo')))
        self.assertEqual((nfo['title'], nfo['year'], nfo['imdb_id']), ('Ostwind – Aufbruch nach Ora', 2017, 'tt5311972'))
        new = lokal._hash('f', str(folder / (stem + '.mp4')))
        self.assertIsNone(self.row(old))
        row = self.row(new)
        self.assertEqual((row['title'], row['year'], row['imdb_id'], row['nfo_note'], row['state']),
                         ('Ostwind – Aufbruch nach Ora', 2017, 'tt5311972', '', 'ok'))
        keys = {e['key'] for e in self.entries()}
        self.assertEqual(keys, {'lokal:' + new, 'kp2:lokal:' + new})
        # Einlesen danach: kein Doppel, keine Leiche
        self.scan()
        self.assertEqual(self.count(), 2)
        # jetzt passt alles: kein weiterer Vorschlag für diesen Film
        self.assertEqual([p['id'] for p in lokal_tidy.plan(str(self.root))['items']], [lokal._hash('f', str(other))])
        # Rücknahme
        self.assertEqual(lokal_tidy.last(str(self.root))['items'], 1)
        back = lokal_tidy.undo(str(self.root))
        self.assertEqual((back['undone'], back['failed']), (1, []))
        self.assertEqual(self.tree(), before)
        self.assertEqual(a.with_suffix('.nfo').read_text(encoding='utf-8'), nfo_before)
        self.assertIsNone(self.row(new))
        self.assertIn('anderen Film', self.row(old)['nfo_note'])
        self.assertEqual({e['key'] for e in self.entries()}, {'lokal:' + old, 'kp2:lokal:' + old})
        self.assertIsNone(lokal_tidy.last(str(self.root)))
        # der Abgleich von vorher gilt wieder: derselbe Vorschlag steht erneut zur Wahl
        self.assertIn(old, [p['id'] for p in lokal_tidy.plan(str(self.root))['items']])
        with self.assertRaisesRegex(ValueError, 'keine Anpassung'):
            lokal_tidy.undo(str(self.root))
        self.scan()
        self.assertEqual(self.count(), 2)

    def entries(self):
        with watch_state._db(str(self.root)) as c:
            return [dict(r) for r in c.execute('SELECT key FROM entries')]

    def count(self):
        db = lokal._connect(str(self.root))
        try:
            return db.execute("SELECT COUNT(*) FROM lokal_items WHERE kind='movie' AND state='ok'").fetchone()[0]
        finally:
            db.close()

    def test_created_nfo_is_removed_on_undo_and_kept_if_edited(self):
        a = self.film('heat 1995.mkv'); b = self.film('alien 1979.mkv')
        self.scan()
        ia = self.match(a, report('Heat', 1995, 'tt0113277')); ib = self.match(b, report('Alien', 1979, 'tt0078748'))
        before = self.tree()
        lokal_tidy.apply(str(self.root), [ia, ib])
        self.assertEqual(self.tree(), ['Alien (1979).mkv', 'Alien (1979).nfo', 'Heat (1995).mkv', 'Heat (1995).nfo'])
        (self.share / 'Alien (1979).nfo').write_text('<movie><title>von Hand</title></movie>', encoding='utf-8')
        back = lokal_tidy.undo(str(self.root))
        self.assertEqual(back['undone'], 2)
        self.assertEqual([f['reason'] for f in back['failed']], ['NFO wurde seither geändert und bleibt'])
        self.assertEqual(self.tree(), ['Alien (1979).nfo', 'alien 1979.mkv', 'heat 1995.mkv'])
        self.assertEqual(len(before), 2)

    def test_good_nfo_is_not_rewritten(self):
        a = self.film('heat.mkv', GOOD)
        self.scan()
        item = self.match(a, report('Heat', 1995, 'tt0113277'))
        (p,) = lokal_tidy.plan(str(self.root))['items']
        self.assertEqual(p['nfo'], '')
        out = lokal_tidy.apply(str(self.root), [item])
        self.assertEqual(out['nfo'], 0)
        self.assertEqual((self.share / 'Heat (1995).nfo').read_text(encoding='utf-8'), GOOD)
        self.assertEqual(self.tree(), ['Heat (1995).mkv', 'Heat (1995).nfo'])
        # Abgleich bleibt an der neuen Kennung gültig
        new = lokal._hash('f', str(self.share / 'Heat (1995).mkv'))
        self.assertEqual(lokal_enrichment.cached(str(self.root), new).get('status'), 'candidate')

    def test_failed_rename_rolls_back_this_film(self):
        a = self.film('heat 1995.mkv', extra=('.srt',))
        self.scan()
        item = self.match(a, report('Heat', 1995, 'tt0113277'))
        before = self.tree()
        real = os.rename
        calls = []

        def flaky(src, dst):
            calls.append(src)
            if len(calls) == 2:
                raise PermissionError(13, 'Keine Berechtigung')
            return real(src, dst)
        with mock.patch.object(os, 'rename', flaky):
            out = lokal_tidy.apply(str(self.root), [item])
        self.assertEqual(out['done'], 0)
        self.assertIn('Umbenennen nicht möglich', out['failed'][0]['reason'])
        self.assertEqual(self.tree(), before)
        self.assertIsNotNone(self.row(item))
        self.assertIsNone(lokal_tidy.last(str(self.root)))

    def test_not_during_scan_and_only_valid_ids(self):
        with mock.patch.object(lokal, '_ACTIVE', True), self.assertRaisesRegex(ValueError, 'Einlesen läuft'):
            lokal_tidy.apply(str(self.root), ['f' + '0' * 20])
        with self.assertRaisesRegex(ValueError, 'Kein Film'):
            lokal_tidy.apply(str(self.root), ['../../etc/passwd'])

    def test_apply_recomputes_and_ignores_unsure(self):
        a = self.film('heat 1995.mkv')
        self.scan()
        item = lokal._hash('f', str(a))
        before = self.tree()
        out = lokal_tidy.apply(str(self.root), [item])
        self.assertEqual((out['done'], out['skipped']), (0, 1))
        self.assertEqual(self.tree(), before)


class Static(unittest.TestCase):
    def test_routes_ui_and_packaging(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for needle in ("@ROUTES.get('/api/lokal-tidy')", "@ROUTES.post('/api/lokal-tidy')", "@ROUTES.post('/api/lokal-tidy-undo')",
                       'lokal_tidy.apply(ROOT,d.get(\'ids\') if isinstance(d.get(\'ids\'),list) else [],catalog_db=db)'):
            self.assertIn(needle, server)
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        for needle in ("api('lokal-tidy',{ids})", "api('lokal-tidy-undo',{})", "box.addEventListener('toggle'", 'go.disabled=true'):
            self.assertIn(needle, js)
        self.assertNotIn('cb.checked=true', js)                       # nichts vorangekreuzt
        self.assertIn("'lokal_tidy.py'", (ROOT / 'build_macos.py').read_text(encoding='utf-8'))

    def test_nothing_calls_apply_by_itself(self):
        """Nur die Route ruft apply/undo – kein Hintergrundlauf, kein Einlesen."""
        for path in ROOT.glob('*.py'):
            if path.name in ('lokal_tidy.py', 'server.py') or path.name.startswith('build_'):
                continue
            self.assertNotIn('lokal_tidy', path.read_text(encoding='utf-8'), path.name)
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertEqual(server.count('lokal_tidy.apply('), 1)
        self.assertEqual(server.count('lokal_tidy.undo('), 1)

    def test_diagnostics_carry_no_names(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for line in server.splitlines():
            if "diagnostics.event('lokal_tidy_" in line:
                self.assertNotIn('title', line); self.assertNotIn('path', line); self.assertNotIn('file', line)


class MigrateRace(unittest.TestCase):
    def test_duplicate_column_is_not_an_error(self):
        """CI 8.12. (dmax_joyn: 500 /api/portals „duplicate column name: kind“): zwei gleichzeitige erste Anfragen."""
        src = (ROOT / 'archive_scan_recovery.py').read_text(encoding='utf-8')
        self.assertIn('duplicate column', src)


if __name__ == '__main__':
    unittest.main()
