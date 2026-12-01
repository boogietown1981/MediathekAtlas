"""0.6.260 – Björn 1.12.2026 22:18: „bei Dateien, die eindeutig ein Film oder eine Serie sind, soll auch online gesucht
werden, aber ein NFO soll erst angelegt werden, wenn auch ein Film erkannt wurde“. Dazu BEFUND-06259: G2 enger
(Mischrubrik nur bei verschiedenen Gattungen), Kopfzeilen-Sonderformen, Rubrik „Reise“, ausgeschlossene Ordner nie im
Diagnose-Export."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import diagnostics  # noqa: E402
import downloads  # noqa: E402
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import test_v06258 as v258  # noqa: E402


def hits_for(table):
    return lambda title, types: [h for h in table.get(title, []) if h[2] in types and True] and \
        [(t, y) for t, y, k in table.get(title, []) if k in types] or ([] if table is not None else None)


class Clear(unittest.TestCase):
    ARCHIVE = {'Ostwind': [('tt1', 2013, 'movie'), ('tt2', 2015, 'movie')], 'Das Boot': [('tt3', 1981, 'movie'), ('tt4', 1985, 'tvSeries')],
               'Zwei Gleiche': [('tt5', 2010, 'movie'), ('tt6', 2011, 'movie')], 'Tatort': [('tt7', 1970, 'tvSeries')],
               'Doppelserie': [('tt8', 2000, 'tvSeries'), ('tt9', 2010, 'tvMiniSeries')]}

    def hits(self, title, types):
        return [(t, y) for t, y, k in self.ARCHIVE.get(title, []) if k in types]

    def test_rules(self):
        c = lambda **row: lokal_enrichment.clear(row, self.hits)[0]
        self.assertTrue(c(kind='movie', title='Irgendwas', imdb_id='tt0000001'))                  # NFO-Kennung
        self.assertTrue(c(kind='movie', title='Irgendwas', tmdb_id='603'))
        self.assertTrue(c(kind='movie', title='Ostwind', year=2013, path='/a/Ostwind (2013).mkv'))
        self.assertTrue(c(kind='movie', title='Das Boot', year=1982))                             # ±1 Jahr
        self.assertFalse(c(kind='movie', title='Ostwind'))                                        # ohne Jahr
        self.assertFalse(c(kind='movie', title='Zwei Gleiche', year=2010))                        # zwei Filme
        self.assertFalse(c(kind='movie', title='Urlaub Mallorca', year=2019))                     # nicht im Archiv
        self.assertFalse(c(kind='movie', title='Ostwind', year=2013, path='/a/IMG_1234.mov'))     # Kameraname
        self.assertFalse(c(kind='movie', title='2019-07-14 Ostwind', year=2013))                  # Datumsname
        self.assertTrue(c(kind='series', title='Tatort'))
        self.assertFalse(c(kind='series', title='Doppelserie'))
        self.assertFalse(c(kind='series', title='Unbekannt'))
        # ohne IMDb-Archiv nur mit Kennung
        self.assertFalse(lokal_enrichment.clear({'kind': 'movie', 'title': 'Ostwind', 'year': 2013}, lambda *_: None)[0])
        self.assertTrue(lokal_enrichment.clear({'kind': 'movie', 'title': 'X', 'imdb_id': 'tt1'}, lambda *_: None)[0])
        for name in ('IMG_0001', 'MVI_1234', 'DSC00012', 'PXL_20240101_120000', 'VID_20200101', 'GOPR0042', 'WhatsApp Video 2020',
                     '20190714_123455', '2019-07-14 Geburtstag', 'Screen Recording 2024'):
            self.assertTrue(lokal_enrichment.camera_name(name), name)
        for name in ('Ostwind (2013)', '1917 (2019)', '2001 - Odyssee im Weltraum', 'Videodrom', 'Das Boot'):
            self.assertFalse(lokal_enrichment.camera_name(name), name)


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        share = Path(tmp.name) / 'Filme'
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        for rel in ('Ostwind (2013)/Ostwind (2013).mkv', 'Privat/Urlaub Mallorca (2019).mp4', 'Privat/IMG_0042.mov'):
            f = share / rel;f.parent.mkdir(parents=True, exist_ok=True);f.write_bytes(b'video')
        (share / 'Ostwind (2013)/Ostwind (2013).nfo').write_text('<movie><title>Ostwind</title><year>2013</year>'
                                                                 '<uniqueid type="imdb">tt2481498</uniqueid></movie>')
        lokal.set_dirs(str(self.root), [str(share)])
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        self.ids = {r[1]: r[0] for r in db.execute("SELECT id, path FROM lokal_items WHERE kind='movie'")}
        db.close()
        self.calls = []

        def lookup(row, meta, settings):
            self.calls.append(meta['title'])
            return {'candidates': [], 'warnings': [], 'provider_checks': [], 'deferred_providers': []}
        import core
        p = mock.patch.object(core, 'candidates', lookup);p.start();self.addCleanup(p.stop)
        p = mock.patch.object(lokal_enrichment, 'archive_candidate', lambda *_a: None);p.start();self.addCleanup(p.stop)
        p = mock.patch.object(lokal_enrichment, '_archive_hits', lambda *_a: None);p.start();self.addCleanup(p.stop)   # kein IMDb-Archiv
        p = mock.patch.object(lokal_enrichment, 'artwork', lambda *a, **k: {'status': 'skip'});p.start();self.addCleanup(p.stop)

    def key(self, item):
        e = lokal_enrichment.engine
        db = e._conn(lokal_enrichment.SPEC, str(self.root))
        try:
            return e._key(e.identity(e.subject(lokal_enrichment.SPEC, db, item)))
        finally:
            db.close()

    def item(self, part):
        return next(i for p, i in self.ids.items() if part in p)

    def enrich(self, part, **kw):
        return lokal_enrichment.enrich(str(self.root), self.item(part), {}, archive=lambda *_a: None, **kw)

    def test_private_not_searched_until_click(self):
        self.enrich('Ostwind')
        self.assertEqual(self.calls, ['Ostwind'])                       # NFO-Kennung: online gesucht
        r = self.enrich('Urlaub')
        self.assertEqual(r['status'], lokal_enrichment.UNASSIGNED)
        self.enrich('IMG_0042')
        self.assertEqual(self.calls, ['Ostwind'])                       # Privatvideos: keine Abfrage
        listed = lokal_enrichment.unassigned(str(self.root))
        self.assertEqual(sorted(x['file'] for x in listed), ['IMG_0042.mov', 'Urlaub Mallorca (2019).mp4'])
        self.assertEqual({x['reason'] for x in listed}, {'Kamera- oder Datumsname', 'ohne IMDb-Archiv nur mit Kennung in der NFO'})
        # die Warteschlange legt sie nicht ständig wieder vor
        self.assertEqual([i for i in lokal_enrichment.pending(str(self.root), 10) if i in (self.item('Urlaub'), self.item('IMG'))], [])
        # Klick „Online suchen“ am Ordner: freigegeben, vorn in der Warteschlange, dann gesucht
        folder = lokal_enrichment.unassigned(str(self.root))[0]['dir']      # 0.6.261 (H2): genau die gezeigte Gruppe
        ids = [x['id'] for x in lokal_enrichment.unassigned(str(self.root), folder)]
        lokal_enrichment.requeue(str(self.root), lokal_enrichment.allow(str(self.root), ids))
        self.assertTrue(set(ids) <= set(lokal_enrichment.pending(str(self.root), 10)))
        self.enrich('Urlaub')
        self.assertEqual(self.calls, ['Ostwind', 'Urlaub Mallorca'])
        self.assertEqual(lokal_enrichment.unassigned(str(self.root)), [])       # beide freigegeben, IMG wartet in der Schlange
        self.enrich('IMG_0042')
        self.assertEqual(self.calls, ['Ostwind', 'Urlaub Mallorca', 'IMG 0042'])

    def test_click_on_title_page_searches(self):
        self.enrich('Urlaub', user=True, force=True)
        self.assertEqual(self.calls, ['Urlaub Mallorca'])

    def test_assigned_title_keeps_assignment_and_refresh(self):
        item = self.item('Urlaub')
        report = {'status': 'candidate', 'from_reference': True, 'metadata': {'title': 'Urlaub Mallorca'},
                  'references': [{'eligible': True, 'provider': 'IMDb Offline', 'reference_id': 'tt0000042'}]}
        db = lokal_enrichment.engine._conn(lokal_enrichment.SPEC, str(self.root))
        with db:
            db.execute('INSERT INTO lokal_reference_checks VALUES(?,?,?,?)', (item, 1.0, self.key(item), json.dumps(report)))
        db.close()
        self.enrich('Urlaub', force=True)
        self.assertEqual(self.calls, ['Urlaub Mallorca'])               # bleibt zugeordnet und wird aufgefrischt

    def test_old_review_report_kept_inside(self):
        item = self.item('Urlaub')
        db = lokal_enrichment.engine._conn(lokal_enrichment.SPEC, str(self.root))
        with db:
            db.execute('INSERT INTO lokal_reference_checks VALUES(?,?,?,?)', (item, 1.0, self.key(item), json.dumps({'status': 'review', 'references': [{'x': 1}]})))
        db.close()
        r = self.enrich('Urlaub', force=True)
        self.assertEqual(r['status'], lokal_enrichment.UNASSIGNED)
        self.assertEqual(r['previous']['status'], 'review')

    def test_folder_removal_drops_permission(self):
        lokal_enrichment.allow(str(self.root), [self.item('Urlaub')])
        share = str(Path(next(iter(self.ids))).parents[1])
        lokal.apply_folders(str(self.root), [share], [share + '/Privat'])
        db = lokal._connect(str(self.root))
        self.assertEqual(db.execute('SELECT count(*) FROM lokal_online_ok').fetchone()[0], 0)
        db.close()


class NfoOnlyWhenRecognized(unittest.TestCase):
    def test_download_rule(self):
        self.assertFalse(downloads.nfo_allowed({'kind': 'movie', 'title': 'Beitrag', 'provider': 'MediathekViewWeb', 'reference_id': None}))
        self.assertFalse(downloads.nfo_allowed({'kind': 'movie', 'title': 'Beitrag'}))
        self.assertTrue(downloads.nfo_allowed({'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt0111161'}))
        self.assertTrue(downloads.nfo_allowed({'kind': 'movie', 'imdb_id': 'tt0111161'}))
        self.assertTrue(downloads.nfo_allowed({'kind': 'movie', 'title': 'Video'}, 'dQw4w9WgXcQ'))   # YouTube behält die NFO
        src = (ROOT / 'downloads.py').read_text(encoding='utf-8')
        self.assertIn("if recognized:nfo.write_bytes", src)
        self.assertIn("if meta['kind']=='series' and recognized:", src)

    def test_archive_nfo_needs_id(self):
        import lokal_details
        with self.assertRaises(ValueError):
            lokal_details.nfo_document({'title': 'x'}, {'status': 'review'})


class GenreFollowUp(v258.Derived):
    test_films = test_series_name_and_kids_channel_before_siblings = test_tmdb = test_service_without_db_during_fetch = None

    def test_mixed_only_with_different_kinds(self):
        for topic in ('Filme, Dokus, Kabarett', 'Filme und Dokus'):
            self.assertTrue(catalog.mixed_rubric(topic), topic)
        for topic in ('Aktuelles und Gesellschaft - Reportagen und Recherchen', 'Dokumentationen und Reportagen', 'Dokus & Reportagen',
                      'Bibi und Tina', 'Kultur und Pop - Musik', 'Dokus', 'Kultur News'):
            self.assertFalse(catalog.mixed_rubric(topic), topic)
        self.put([v258.offer('Recherche eins', 'Aktuelles und Gesellschaft - Reportagen und Recherchen', 'ARTE.DE', 1, 'Text'),
                  v258.offer('Thriller zwei', 'Filme, Dokus, Kabarett', 'ZDF', 2, 'Zweiteiliger Thriller.'),
                  v258.offer('Island', 'Reise', 'ARD', 3, 'Eine Reise.')])
        catalog.backfill_genres(self.c, None)
        g = self.genres()
        self.assertEqual(g['Recherche eins'][0], {'Dokumentation'})
        self.assertEqual(g['Thriller zwei'][0], set())
        self.assertEqual(g['Island'][0], {'Reise'})

    def test_header_forms(self):
        self.assertEqual(catalog.header_genres('x', 'Langzeitdokumentation Deutschland 2010 +++'), ['Dokumentation'])
        self.assertEqual(catalog.header_genres('x | Reportagen', ''), ['Reportage'])
        self.assertEqual(catalog.header_genres('Stalingrad | Geschichte', ''), ['Historie'])


class ExportPrivate(unittest.TestCase):
    def test_excluded_folder_redacted(self):
        self.addCleanup(diagnostics.register_private)
        diagnostics.register_private('/Volumes/Filme/Privat/Oma Erika')
        got = diagnostics.clean({'lokal': {'excludes': ['/Volumes/Filme/Privat/Oma Erika'], 'file': '/Volumes/Filme/Privat/Oma Erika/a.mp4'},
                                 'other': '/Volumes/Filme/Kinder'})
        self.assertEqual(got['lokal']['excludes'], ['[ausgeschlossener Ordner]'])
        self.assertEqual(got['lokal']['file'], '[ausgeschlossener Ordner]/a.mp4')
        self.assertEqual(got['other'], '/Volumes/Filme/Kinder')
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('diagnostics.register_private(*lokal.excludes(ROOT))', server)


class Routes(unittest.TestCase):
    def test_routes_and_ui(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for needle in ("@ROUTES.get('/api/lokal-unassigned')", "@ROUTES.post('/api/lokal-online')", 'user=True'):
            self.assertIn(needle, server)
        js = (ROOT / 'web/lokal_archive.js').read_text(encoding='utf-8')
        self.assertIn('Nicht zugeordnet', js)
        self.assertIn("api('lokal-online',{folder})", js)


if __name__ == '__main__':
    unittest.main()
