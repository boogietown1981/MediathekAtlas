"""0.6.261 – Björn 1.12.2026.

* 22:33: „The Four Seasons“ 4× (54/62 min, eine Kennung) ist der Rip einer Blu-ray mit vier Teilen – eine Kachel mit
  Teil 1–4 in Reihenfolge, nicht vier Kacheln und nicht vier Fassungen. Nur eindeutige Fälle (Teil-/Endnummern oder
  eigener Ordner mit eigenen Teilnamen); sonst bleibt alles wie bisher.
* 22:38: „warum hat sich an den unbekannten Serien und Filmen in 0.6.259 nichts geändert“ – der Werkkatalog zählte jede
  Reihe mit auch nur einer genrelosen Folge als „Unbekannt“ und blieb bis zu 15 min alt. Jetzt: „Unbekannt“ = keine Folge
  mit Genre, „Unbekannt (einzelne Folgen)“ getrennt; neue Genres zählen sofort; Stand des Nachtrags sichtbar.
* Diagnose 0.6.259: DW-Beiträge (7 min) unter der Reihe „Deutschland“ bekamen deren Drama/Thriller aus dem Reihen-Nachtrag."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import lokal  # noqa: E402


def row(i, path, ref='tt4009722', ref_title='The Four Seasons', ref_year=2002, minutes=58, gb=5.0, title=None, poster=''):
    return {'id': 'f%020d' % i, 'title': title or ref_title, 'year': ref_year, 'duration': minutes * 60, 'size': int(gb * 1e9),
            'state': 'ok', 'playable': 1, 'offline_share': False, 'poster': poster,
            'reference': {'provider': 'IMDb Offline', 'id': ref, 'title': ref_title, 'year': ref_year},
            '_facts': lokal._file_facts(path)}


def tiles(rows):
    return lokal.group_versions(rows)


class Parts(unittest.TestCase):
    def test_numbered_parts_one_tile_in_order(self):
        rows = [row(i, '/share/Filme/The Four Seasons - Splendid Spring %d - (2002) - 1080p.mp4' % i, minutes=54 if i % 2 else 62)
                for i in (3, 1, 4, 2)]
        out = tiles(rows)
        self.assertEqual(len(out), 1)
        parts = out[0]['parts']
        self.assertEqual([p['number'] for p in parts], [1, 2, 3, 4])
        self.assertEqual([p['name'] for p in parts], ['Splendid Spring %d' % i for i in (1, 2, 3, 4)])
        self.assertEqual(out[0]['id'], 'f%020d' % 1)              # Teil 1 führt die Kachel
        self.assertEqual(out[0]['parts_duration'], (54 + 62 + 54 + 62) * 60)
        self.assertFalse(out[0].get('versions'))

    def test_named_parts_in_own_folder(self):
        # Blu-ray-Rip: Dateien ohne Titelwort im Ordner des Titels (eine NFO für alle) – Reihenfolge nach Jahreszeit
        folder = '/share/Dokus/The Four Seasons (2002)/'
        names = ['Wondrous Winter.mkv', 'Splendid Spring.mkv', 'Golden Autumn.mkv', 'Sultry Summer.mkv']
        out = tiles([row(i, folder + n, minutes=(54, 62, 54, 62)[i]) for i, n in enumerate(names)])
        self.assertEqual(len(out), 1)
        self.assertEqual([p['name'] for p in out[0]['parts']], ['Splendid Spring', 'Sultry Summer', 'Golden Autumn', 'Wondrous Winter'])
        self.assertFalse(out[0].get('versions'))
        # gleiche Namen mit „The Four Seasons - …“ davor sind ebenfalls Teile, keine Fassungen
        out = tiles([row(i, folder + 'The Four Seasons - ' + n, minutes=(54, 62, 54, 62)[i]) for i, n in enumerate(names)])
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]['parts']), 4)
        self.assertFalse(out[0].get('versions'))

    def test_part_with_versions(self):
        folder = '/share/Dokus/The Four Seasons (2002)/'
        rows = [row(1, folder + 'Splendid Spring 1 - 1080p.mkv', gb=8), row(2, folder + 'Splendid Spring 1 - 720p.mkv', gb=3),
                row(3, folder + 'Splendid Spring 2 - 1080p.mkv', gb=8)]
        out = tiles(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]['parts']), 2)
        self.assertEqual(len(out[0]['parts'][0]['versions']), 2)

    def test_cd1_cd2(self):
        out = tiles([row(1, '/share/Film/Film.CD2.mkv', ref_title='Film', ref_year=None), row(2, '/share/Film/Film.CD1.mkv', ref_title='Film', ref_year=None)])
        self.assertEqual(len(out), 1)
        self.assertEqual([p['file'] for p in out[0]['parts']], ['Film.CD1.mkv', 'Film.CD2.mkv'])

    def test_doubtful_cases_stay_apart(self):
        # Barbie-Fall (Mac-Prüfung 0.6.182): anderer Film mit falscher Kennung im gemeinsamen Ordner – keine Teile
        shared = '/share/Filme/'
        out = tiles([row(1, shared + 'Barbie Dreamtopia (2016).mp4', ref='tt5', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=45),
                     row(2, shared + 'Barbie Dreamtopia - Chelsea im Traumland (2016).mp4', ref='tt5', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=41),
                     row(3, shared + 'Bolt (2008).mp4', ref='tt6', ref_title='Bolt', ref_year=2008, minutes=96)])
        self.assertFalse(any(r.get('parts') for r in out))
        # „Rio 2“ und „Rio 2 (1)“: die 2 gehört zum Titel, nur eine Datei hat eine Nummer – keine Teile
        out = tiles([row(1, '/share/Rio 2/Rio 2.mp4', ref='tt7', ref_title='Rio 2', ref_year=2014, minutes=101),
                     row(2, '/share/Rio 2/Rio 2 (1).mp4', ref='tt7', ref_title='Rio 2', ref_year=2014, minutes=32)])
        self.assertFalse(any(r.get('parts') for r in out))
        self.assertEqual(len(out), 2)
        # Sprachfassungen im eigenen Ordner bleiben Fassungen
        out = tiles([row(1, '/share/Film (2010)/Film (2010) German.mkv', ref='tt8', ref_title='Film', ref_year=2010, minutes=100),
                     row(2, '/share/Film (2010)/Film (2010) English.mkv', ref='tt8', ref_title='Film', ref_year=2010, minutes=101)])
        self.assertEqual(len(out), 1)
        self.assertFalse(out[0].get('parts'))
        self.assertEqual(len(out[0]['versions']), 2)
        # Ostwind 2013/2017 im selben Ordner: Jahr passt nicht zur Kennung
        out = tiles([row(1, '/share/Ostwind/Ostwind (2013) Teil 1.mp4', ref='tt9', ref_title='Ostwind', ref_year=2013, minutes=97),
                     row(2, '/share/Ostwind/Ostwind (2017) Teil 2.mp4', ref='tt9', ref_title='Ostwind', ref_year=2013, minutes=101)])
        self.assertFalse(any(r.get('parts') for r in out))
        # zwei Teile in verschiedenen Ordnern
        out = tiles([row(1, '/share/A/Film CD1.mkv', ref_title='Film'), row(2, '/share/B/Film CD2.mkv', ref_title='Film')])
        self.assertFalse(any(r.get('parts') for r in out))

    def test_parts_listing_item_and_groups(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        folder = root / 'archiv' / 'The Four Seasons (2002)'
        folder.mkdir(parents=True)
        nfo = ('<movie><title>The Four Seasons</title><year>2002</year><uniqueid type="imdb">tt4009722</uniqueid>'
               '<runtime>58</runtime></movie>')
        for name in ('Splendid Spring.mkv', 'Sultry Summer.mkv', 'Golden Autumn.mkv', 'Wondrous Winter.mkv'):
            (folder / name).write_bytes(b'\0' * (21 * 1024 * 1024))
            (folder / name).with_suffix('.nfo').write_text(nfo, encoding='utf-8')     # je Datei dieselbe Kennung
        lokal.set_dirs(root, [str(root / 'archiv')])
        lokal.scan(root)
        items = lokal.listing(root, 'movies', limit='all')['items']
        self.assertEqual(len(items), 1, [i.get('file_name') for i in items])
        parts = items[0]['parts']
        self.assertEqual([p['name'] for p in parts], ['Splendid Spring', 'Sultry Summer', 'Golden Autumn', 'Wondrous Winter'])
        got = lokal.item(root, parts[2]['id'])['item']
        self.assertEqual([p['id'] for p in got['parts']], [p['id'] for p in parts])
        groups = lokal.version_groups(root, seconds=0)
        self.assertEqual({groups[p['id']] for p in parts[1:]}, {items[0]['id']})
        self.assertEqual(lokal.duplicate_candidates(root)['same_title_groups'], 0)


class Lokal(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        import lokal_enrichment
        self.le = lokal_enrichment
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'Filme'
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        for rel in ('Privat/IMG_0042.mov', 'Privat/IMG_0043.mov', 'Privat/Sommer/IMG_0100.mov',
                    'Kopflos - Der Film (1997) - 2026-10-08T20-15-00.mp4'):
            f = self.share / rel;f.parent.mkdir(parents=True, exist_ok=True);f.write_bytes(b'video')
        lokal.set_dirs(str(self.root), [str(self.share)])
        lokal.scan(str(self.root))
        p = mock.patch.object(lokal_enrichment, '_archive_hits', lambda *_a: None);p.start();self.addCleanup(p.stop)
        db = lokal._connect(str(self.root))
        self.rows = {r[1]: (r[0], r[2]) for r in db.execute("SELECT id, path, year FROM lokal_items WHERE kind='movie'")}
        db.close()
        for path, (item_id, _) in self.rows.items():
            if 'IMG' in path:
                self.le.enrich(str(self.root), item_id, {}, archive=lambda *_a: None)

    def test_group_button_only_shown_group(self):
        privat = str(self.share / 'Privat')
        got = sorted(x['file'] for x in self.le.unassigned(str(self.root), privat))
        self.assertEqual(got, ['IMG_0042.mov', 'IMG_0043.mov'])          # „Sommer“ ist eine eigene Gruppe
        self.assertEqual([x['file'] for x in self.le.unassigned(str(self.root), privat + '/Sommer')], ['IMG_0100.mov'])

    def test_date_stamp_is_no_year(self):
        year = next(y for p, (_, y) in self.rows.items() if 'Kopflos' in p)
        self.assertEqual(year, 1997)
        self.assertEqual(lokal.parse_name('Nobody ist der Größte (1975) - 2026-10-07T21-40.mkv'), {'kind': 'movie', 'title': 'Nobody ist der Größte', 'year': 1975})
        self.assertIsNone(lokal.parse_name('Film 2026-10-08.mkv')['year'])
        self.assertEqual(lokal.parse_name('Blade Runner 2049 (2017).mkv')['year'], 2017)
        self.assertEqual(lokal.parse_name('2012 (2009).mp4'), {'kind': 'movie', 'title': '2012', 'year': 2009})

    def test_old_rows_with_date_year_are_read_again(self):
        db = lokal._connect(str(self.root))
        db.execute("UPDATE lokal_items SET year=2026 WHERE path LIKE '%Kopflos%'");db.commit();db.close()
        lokal.scan(str(self.root))
        db = lokal._connect(str(self.root))
        self.assertEqual(db.execute("SELECT year FROM lokal_items WHERE path LIKE '%Kopflos%'").fetchone()[0], 1997)
        db.close()


@contextmanager
def _db(path):
    c = sqlite3.connect(path, timeout=10);c.row_factory = sqlite3.Row
    try:
        yield c;c.commit()
    finally:
        c.close()


def offer(title, topic, channel, n, duration):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'description': '',
            'url_video': 'https://example.org/%s-%d.mp4' % (channel.replace(' ', ''), n)}


class Catalog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'catalog.db'
        self.c = sqlite3.connect(self.path);self.c.row_factory = sqlite3.Row
        self.addCleanup(self.c.close)
        catalog.initialize(self.c)

    def series(self, rows, genres):
        """rows: offers; genres: {title: [genres]} – eigene Genres (IMDb), übrige ohne."""
        catalog.ingest(self.c, rows)
        self.c.execute('DELETE FROM work_genres')
        for w in self.c.execute("""SELECT w.id,w.meta,w.topic,(SELECT json_extract(o.payload,'$.title') FROM offers o WHERE o.work_id=w.id) title
                                   FROM works w""").fetchall():
            m = json.loads(w['meta']);m.update(kind='series', title=w['topic'], year=None)
            own = genres.get(w['title'])
            m['genres'] = own or [];m['genre_source'] = 'IMDb Offline' if own else 'Unbekannt'
            self.c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state='identified' WHERE id=?",
                           (w['topic'], catalog.showkey(m), json.dumps(m), w['id']))
            for g in own or []:
                self.c.execute('INSERT INTO work_genres VALUES(?,?)', (w['id'], g))
        self.c.commit()

    def genres(self):
        return {r['title']: {g for (g,) in self.c.execute('SELECT genre FROM work_genres WHERE work_id=?', (r['id'],))}
                for r in self.c.execute("""SELECT w.id,(SELECT json_extract(o.payload,'$.title') FROM offers o WHERE o.work_id=w.id) title FROM works w""")}

    def test_short_items_get_no_fiction_from_siblings(self):
        eps = [offer('Folge %d' % i, 'Deutschland', 'ARD', i, 2700) for i in range(1, 5)]
        self.series(eps + [offer('Wadephul: Signal an Moskau', 'Deutschland', 'DW', 9, 430),
                           offer('Folge 5', 'Deutschland', 'ARD', 5, 2650)],
                    {'Folge %d' % i: ['Drama', 'Thriller'] for i in range(1, 5)})
        stats = {}
        catalog.backfill_genres(self.c, None, stats=stats)
        got = self.genres()
        self.assertEqual(got['Folge 5'], {'Drama', 'Thriller'})
        self.assertEqual(got['Wadephul: Signal an Moskau'], set())
        self.assertEqual(stats.get('kurzbeitrag_ohne_fiktion'), 1)
        # Kinderserie mit 12-min-Folgen: gleich lang wie die Geschwister – Genre geht über
        kids = [offer('Kid %d' % i, 'Trickserie', 'ARD', 20 + i, 720) for i in range(1, 6)]
        self.series(kids, {'Kid %d' % i: ['Komödie'] for i in range(1, 5)})
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres()['Kid 5'], {'Komödie'})

    def test_header_canon_heal_once(self):
        self.series([offer('Doku %d' % i, 'Langzeit', 'NDR', 40 + i, 2700) for i in range(1, 3)], {'Doku 1': ['Langzeitdokumentation'], 'Doku 2': ['Reportagen', 'Kultur']})
        self.assertEqual(catalog.heal_header_canon(self.c), 2)
        got = self.genres()
        self.assertEqual(got['Doku 1'], {'Dokumentation'})
        self.assertEqual(got['Doku 2'], {'Reportage', 'Kultur'})
        meta = [json.loads(m) for (m,) in self.c.execute('SELECT meta FROM works')]
        self.assertTrue(all('Langzeitdokumentation' not in m['genres'] and 'Reportagen' not in m['genres'] for m in meta))
        self.assertEqual(catalog.heal_header_canon(self.c), 0)                    # nur einmal

    def test_tree_counts_series_without_any_genre(self):
        rows = [offer('A %d' % i, 'Reihe A', 'ARD', i, 1800) for i in range(1, 4)] + \
               [offer('B %d' % i, 'Reihe B', 'ZDF', 10 + i, 1800) for i in range(1, 3)] + \
               [offer('C 1', 'Reihe C', 'SWR', 30, 1800)]
        self.series(rows, {'A 1': ['Krimi'], 'C 1': ['Kultur']})
        tree = {(r['kind'], r['genre']): r['n'] for r in catalog.tree(self.c)}
        self.assertEqual(tree[('series', 'Ohne Genre')], 1)                       # nur Reihe B
        self.assertEqual(tree[('series', catalog.UNKNOWN_EPISODES)], 1)          # Reihe A: Folgen 2, 3 ohne
        self.assertEqual(tree[('series', 'Krimi')], 1)
        listed = catalog.listing(self.c, kind='series', genre='Ohne Genre')
        self.assertEqual([i['metadata']['title'] for i in listed['items']], ['Reihe B'])
        self.assertEqual([i['metadata']['title'] for i in catalog.listing(self.c, kind='series', genre='Unbekannt')['items']], ['Reihe B'])   # alte Links
        listed = catalog.listing(self.c, kind='series', genre=catalog.UNKNOWN_EPISODES)
        self.assertEqual([i['metadata']['title'] for i in listed['items']], ['Reihe A'])


class Status(unittest.TestCase):
    def test_status_and_hook(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / 'catalog.db'
        with _db(path) as c:
            catalog.initialize(c)
            catalog.ingest(c, [offer('Der grässliche Ghul', 'Filme', 'KiKA', 1, 5400)])
            c.execute('DELETE FROM work_genres')
            for w in c.execute('SELECT id,meta FROM works').fetchall():
                m = json.loads(w['meta']);m['genres'] = [];m['kind'] = 'movie'
                c.execute("UPDATE works SET kind='movie',meta=?,state='identified' WHERE id=?", (json.dumps(m), w['id']))
        service = catalog_service.Service(lambda: _db(path), lambda: {}, threading.Event(), Path(tmp.name))
        calls = []
        catalog_service.AFTER_GENRES.append(lambda: calls.append(1))
        self.addCleanup(catalog_service.AFTER_GENRES.pop)
        service.heal_derived_genres = lambda: 0
        service.undo_genre_backfill = lambda: 0
        service.backfill_genres(force=True)
        status = service.genre_status
        self.assertFalse(status['running'])
        self.assertGreaterEqual(status['works'], 1)
        self.assertIn('seconds', status)
        self.assertGreater(status['next'], status['at'])
        self.assertEqual(calls, [1])


if __name__ == '__main__':
    unittest.main()
