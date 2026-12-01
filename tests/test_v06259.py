"""0.6.259 – Mac-Prüfung 0.6.257/0.6.258 (BEFUND-06257-06258): G1 Kopfzeile nur mit Genre-Wörtern, G2 Mischrubriken keine
Genrequelle, P2-Rest Schlüssel in Index-Seiten von reference_share (VACUUM), Privattitel im Diagnoseprotokoll; dazu
Wertungs-Symbole (web/rating_icons.js)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import diagnostics  # noqa: E402
import lokal  # noqa: E402
import lokal_purge  # noqa: E402
import portal_enrichment  # noqa: E402
import reference_share  # noqa: E402
import test_v06256 as v256  # noqa: E402
import test_v06258 as v258  # noqa: E402


class HeaderWords(unittest.TestCase):
    def test_only_genre_words(self):
        # alle Nicht-Genres aus G1 bleiben offen
        for word in ('Bundesgartenschau', 'Pre-Show', 'Windsurfen', 'Ski-Star', 'Olympische', 'Musiker', 'Cheerleading',
                     'Interviews', 'Reportagew', 'Hauptstadtderby-Podcast', 'Weihnachtskonzert', 'Comedy-Familienserie',
                     'Schlager', 'Konzert'):
            self.assertEqual(catalog.header_genres('Sendung | ' + word, ''), [], word)
            self.assertEqual(catalog.header_genres('x', word + ' Deutschland 2020 +++ Text'), [], word)
        # Grundwort zusammengesetzter Angaben
        self.assertEqual(catalog.header_genres('x', 'Europamagazin-Doku Deutschland 2021 +++'), ['Dokumentation'])
        self.assertEqual(catalog.header_genres('x | Gesundheits-Reportage', ''), ['Reportage'])
        self.assertEqual(catalog.header_genres('Kreuzer trifft - Sport-Talk, Deutschland 2019', ''), ['Talk'])
        # die guten Fälle der Vorschau bleiben
        self.assertEqual(catalog.header_genres('Blindspot - Psychothriller, Deutschland 2024', ''), ['Thriller'])
        self.assertEqual(catalog.header_genres('Das blaue Wunder - Komödie, Deutschland 2003', ''), ['Komödie'])
        self.assertEqual(catalog.header_genres('Drei Haselnüsse für Aschenbrödel', 'Märchenfilm Tschechoslowakei 1973 +++'), ['Märchenfilm'])
        self.assertEqual(catalog.header_genres('x', 'Langzeitdokumentation Deutschland 2010 +++'), ['Dokumentation'])   # 0.6.260
        # nur Genre-Liste: ein Wort, das categories kennt, aber nicht in der Liste steht, zählt nicht
        self.assertEqual(catalog.header_genres('x | Sport', ''), [])


class MixedRubric(v258.Derived):
    test_films = test_series_name_and_kids_channel_before_siblings = test_tmdb = test_service_without_db_during_fetch = None

    def test_mixed_rubric_is_no_source(self):
        self.assertTrue(catalog.mixed_rubric('Filme, Dokus, Kabarett'))
        self.assertTrue(catalog.mixed_rubric('Filme und Dokus'))     # 0.6.260: nur verschiedene Gattungen sind gemischt
        self.assertFalse(catalog.mixed_rubric('Doku und Reportage'))
        self.assertFalse(catalog.mixed_rubric('Dokus'))
        self.assertFalse(catalog.mixed_rubric('Kulturzeit'))
        self.put([v258.offer('Entführt (1/2)', 'Filme, Dokus, Kabarett', 'ZDF', 1, 'Zweiteiliger Thriller um ein Kind.'),
                  v258.offer('Heute keine Entlassung', 'Filme, Dokus, Kabarett', 'ZDF', 2, 'Romantische Komödie.'),
                  v258.offer('Der Wald', 'Dokus', 'ZDF', 3, 'Ein Film über den Wald.')])
        catalog.backfill_genres(self.c, None)
        g = self.genres()
        self.assertEqual(g['Entführt (1/2)'][0], set())
        self.assertEqual(g['Heute keine Entlassung'][0], set())
        self.assertEqual(g['Der Wald'][0], {'Dokumentation'})


class LogForget(unittest.TestCase):
    def setUp(self):
        self.old = (diagnostics._root, diagnostics._home)
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        diagnostics.setup(self.root)
        self.addCleanup(lambda: diagnostics.setup(self.old[0], self.old[1]) if self.old[0] else
                        [diagnostics.logger.removeHandler(h) or h.close() for h in list(diagnostics.logger.handlers)])

    def test_lines_with_private_titles_go_and_logging_continues(self):
        diagnostics.event('provider_complete', provider='Wikidata', title='Urlaub Mallorca', seconds=3)
        diagnostics.event('provider_complete', provider='Wikidata', title='Das Boot', seconds=3)
        diagnostics.event('lokal_scan', path=str(Path.home() / 'Filme/Privat/Geburtstag Oma Erika (2020).mp4'))
        diagnostics.event('x', title='„Größe“ \"zitiert\"')
        log = self.root / 'diagnostic.jsonl'
        n = diagnostics.forget(['Urlaub Mallorca', str(Path.home() / 'Filme/Privat/Geburtstag Oma Erika (2020).mp4'),
                                '„Größe“ "zitiert"', 'ab', ''])
        self.assertEqual(n, 3)
        data = log.read_bytes()
        self.assertNotIn(b'Mallorca', data)
        self.assertNotIn(b'Oma Erika', data)
        self.assertNotIn('Größe'.encode(), data)
        self.assertIn(b'Das Boot', data)
        diagnostics.event('danach', title='weiter')        # der offene Schreiber schreibt an der richtigen Stelle weiter
        lines = log.read_text(encoding='utf-8').splitlines()
        self.assertEqual([json.loads(x)['event'] for x in lines], ['provider_complete', 'danach'])
        self.assertNotIn(b'\0', log.read_bytes())


class PrivateKeys(v256.Folders):
    test_exclude_never_read_and_removes_titles = test_excludes_only_inside_and_dropped_with_folder = None
    test_removed_folder_purges_and_people_reader_checks = test_tracks_run_skips_excluded = None

    def test_keys_gone_from_reference_share_file_and_log(self):
        old = (diagnostics._root, diagnostics._home)
        diagnostics.setup(self.root)
        self.addCleanup(lambda: diagnostics.setup(old[0], old[1]) if old[0] else
                        [diagnostics.logger.removeHandler(h) or h.close() for h in list(diagnostics.logger.handlers)])
        lokal.set_dirs(str(self.root), [str(self.share)])
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        rows = [dict(r) for r in db.execute("SELECT id, kind, title, year, path FROM lokal_items WHERE kind='movie'")]
        with db:
            db.execute("UPDATE lokal_items SET year=2019 WHERE year IS NULL")
        rows = [dict(r) for r in db.execute("SELECT id, kind, title, year, path FROM lokal_items WHERE kind='movie'")]
        db.close()
        private = [r for r in rows if 'Privat' in (r['path'] or '')]
        self.assertTrue(private)
        # viele Einträge, damit der Primärschlüssel-Index mehrere Seiten hat
        for i in range(300):
            reference_share.put(str(self.root), {'kind': 'movie', 'title': 'Füllfilm %03d' % i, 'year': 2000}, {'candidates': [], 'warnings': []}, 'Netzkino')
        for r in private:
            self.assertTrue(reference_share.put(str(self.root), portal_enrichment.identity(r), {'candidates': [], 'warnings': []}, lokal.NAME))
            diagnostics.event('provider_complete', provider='Wikidata', title=r['title'], seconds=3)
        keys = [reference_share.key(portal_enrichment.identity(r)).encode() for r in private]
        _, _, removed = lokal.apply_folders(str(self.root), [str(self.share)], [str(self.share / 'Privat')])
        self.assertTrue(all(r.get('path') for r in removed if r['kind'] == 'movie'))
        got = lokal_purge.purge(str(self.root), removed, self.cat)
        self.assertEqual(got['errors'], 0)
        self.assertEqual(got['log_lines'], len(private))
        for f in self.root.glob('reference_share.sqlite3*'):
            data = f.read_bytes()
            for k in keys:
                self.assertNotIn(k, data, f.name)
        sh = sqlite3.connect(str(self.root / 'reference_share.sqlite3'))
        self.assertEqual(sh.execute("SELECT count(*) FROM shared_lookups WHERE source='Netzkino'").fetchone()[0], 300)
        sh.close()
        log = (self.root / 'diagnostic.jsonl').read_text(encoding='utf-8')
        for r in private:
            self.assertNotIn(r['title'], log)
        self.assertIn('lokal_purged', log)


class IndexPages(unittest.TestCase):
    def test_keys_not_left_in_index_pages(self):
        """BEFUND-06257-06258: die Schlüssel standen trotz secure_delete noch in Seiten des Primärschlüssel-Index
        (Teilerschlüssel innerer Seiten). Ohne VACUUM bleiben hier mehrere stehen."""
        with tempfile.TemporaryDirectory() as tmp:
            res = {'candidates': [], 'warnings': []}
            rows = []
            for i in range(400):
                reference_share.put(tmp, {'kind': 'movie', 'title': 'Film %05d' % i, 'year': 2000}, res, 'Netzkino')
                if i % 37 == 5:
                    meta = {'kind': 'movie', 'title': 'Privat %05d' % i, 'year': 2019}
                    self.assertTrue(reference_share.put(tmp, meta, res, lokal.NAME))
                    rows.append({'id': 'f%020x' % i, **meta})
            got = lokal_purge.purge(tmp, rows)
            self.assertEqual(got['shared'], len(rows))
            data = b''.join(f.read_bytes() for f in Path(tmp).glob('reference_share.sqlite3*'))
            self.assertEqual([r['title'] for r in rows if reference_share.key(r).encode() in data], [])
            sh = sqlite3.connect(str(Path(tmp) / 'reference_share.sqlite3'))
            self.assertEqual(sh.execute('SELECT count(*) FROM shared_lookups').fetchone()[0], 400)
            sh.close()


class RatingIcons(unittest.TestCase):
    def test_script_loaded_and_own_drawings(self):
        page = (ROOT / 'web/index.html').read_text(encoding='utf-8')
        self.assertLess(page.index('/rating_icons.js'), page.index('/titleview.js'))
        self.assertIn("'/rating_icons.js'", (ROOT / 'server.py').read_text(encoding='utf-8'))
        js = (ROOT / 'web/rating_icons.js').read_text(encoding='utf-8')
        self.assertNotIn('<image', js)          # keine eingebetteten fremden Logodateien
        self.assertNotIn('http', js.replace('http://www.w3.org/2000/svg', ''))


if __name__ == '__main__':
    unittest.main()
