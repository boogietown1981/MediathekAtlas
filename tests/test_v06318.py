"""0.6.318 – Björn 8.12.2026 21:46: „kommen wir wirklich auch mal an eine 99,9 % Erkennungsrate für bekannte Dateien“.
Erkennungsquote nur für zuordenbare Titel: lokal, Mediatheken gesamt und je Sender, Regeln offengelegt, Arbeitsliste."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import lokal  # noqa: E402
import lokal_enrichment  # noqa: E402
import portal_enrichment as engine  # noqa: E402
from test_v06316 import Base, report  # noqa: E402


def cat():
    c = sqlite3.connect(':memory:')
    c.row_factory = sqlite3.Row
    catalog.initialize(c)
    return c


def work(c, wid, kind, state, genres=(), channel='ARD', title=None, show='', active=1):
    c.execute('INSERT INTO works(id,title,kind,year,show_key,meta,state) VALUES(?,?,?,?,?,?,?)',
              (wid, title or wid, kind, 2020, show, '{}', state))
    c.execute('INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,?)',
              ('o' + wid, wid, json.dumps({'channel': channel}), '', 1, time.time(), active))
    for g in genres:
        c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, g))


class CatalogQuota(unittest.TestCase):
    def setUp(self):
        c = self.c = cat()
        work(c, 'f1', 'movie', 'matched', ['Krimi'])
        work(c, 'f2', 'movie', 'identified', ['Drama'], channel='ZDF')        # Film: Werk erkannt = erkannt
        work(c, 'f3', 'movie', 'review', [], title='Offener Film')            # Film ohne Genre zählt
        work(c, 'f4', 'movie', 'pending', ['Dokumentation'])                   # nur Sachgenre: nicht gezählt
        work(c, 'f5', 'movie', 'matched', ['Krimi'], active=0)                 # abgelaufen: nicht gezählt
        for i in range(3):
            work(c, 's%d' % i, 'series', 'pending', ['Krimi'], title='Offene Serie', show='offene serie')
        work(c, 's3', 'series', 'identified', ['Komödie'], title='Halbe Serie', show='halbe serie', channel='ZDF')
        # 0.6.319 (BEFUND-06318 Hinweis 2): Serienfolge mit Erzähl- UND Sachgenre zählt nicht mehr (Nano, Terra X)
        work(c, 's5', 'series', 'identified', ['Komödie', 'Talk'], title='Gemischte Sendung', show='gemischt', channel='ZDF')
        work(c, 's4', 'series', 'matched', ['Seifenoper'], title='Ganze Serie', show='ganze serie', channel='ZDF')
        work(c, 'n1', 'series', 'format', ['Nachrichten'], title='Tagesschau', show='tagesschau')
        work(c, 'n2', 'series', 'pending', [], title='Ohne Genre', show='ohne genre')
        work(c, 'u1', 'unknown', 'pending', ['Krimi'])
        work(c, 'x1', 'other', 'format', [])
        self.q = catalog.assignable_quota(c)

    def test_totals_and_rules(self):
        q = self.q
        self.assertEqual(q['kinds']['movie'], {'assignable': 3, 'full': 2, 'partial': 0, 'single': 0, 'review': 1, 'open': 0})
        self.assertEqual(q['kinds']['series'], {'assignable': 5, 'full': 1, 'partial': 1, 'single': 0, 'review': 0, 'open': 3})
        self.assertEqual(q['total'], {'assignable': 8, 'full': 3, 'partial': 1, 'single': 0, 'review': 1, 'open': 3})
        self.assertEqual(q['excluded'], {'nonfiction': 3, 'series_without_genre': 1})
        self.assertIn('Nachrichten', q['rules'])
        self.assertIn('Folge offen', q['rules'])

    def test_channels(self):
        rows = {r['channel']: r for r in self.q['channels']}
        self.assertEqual((rows['ARD']['assignable'], rows['ARD']['full'], rows['ARD']['open']), (5, 1, 3))
        self.assertEqual((rows['ZDF']['assignable'], rows['ZDF']['full'], rows['ZDF']['series']['partial']), (3, 2, 1))

    def test_worklist(self):
        w = self.q['worklist']
        self.assertEqual(w['series_open'], [{'title': 'Offene Serie', 'works': 3, 'review': 0}])
        self.assertEqual(w['episode_open'], [{'title': 'Halbe Serie', 'works': 1}])
        self.assertEqual(w['movies_open'], [{'title': 'Offener Film', 'year': 2020, 'state': 'review'}])

    def test_no_temp_tables_left_and_repeatable(self):
        again = catalog.assignable_quota(self.c)
        self.assertEqual(again['total'], self.q['total'])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM sqlite_temp_master WHERE name LIKE 'q_%'").fetchone()[0], 0)


class LokalQuota(Base):
    def test_quota(self):
        a = self.film('Heat (1995).mkv'); b = self.film('Alien (1979).mkv'); p = self.film('IMG_0001.mov'); o = self.film('Offen (2001).mkv')
        self.scan()
        self.match(a, report('Heat', 1995, 'tt0113277'))
        rep = report('Alien', 1979, 'tt0078748'); rep['status'] = 'review'; self.match(b, rep)
        self.match(p, {'status': lokal_enrichment.UNASSIGNED, 'reason': 'Kameraname'})
        q = lokal_enrichment.quota(str(self.root))
        self.assertEqual(q['movie'], {'listed': 4, 'not_assignable': 1, 'assignable': 3, 'recognised': 1, 'review': 1, 'open': 1})
        self.assertIn('Nicht zugeordnet', q['rules'])
        self.assertNotIn('Heat', json.dumps(q))                # nur Zahlen, keine Titel
        # ein Abgleich zu einem früheren Titel der Zeile zählt nicht
        db = lokal._connect(str(self.root))
        with db:
            db.execute("UPDATE lokal_reference_checks SET identity='x' WHERE item_id=?", (lokal._hash('f', str(a)),))
        db.close()
        self.assertEqual(lokal_enrichment.quota(str(self.root))['movie']['recognised'], 0)


class Wiring(unittest.TestCase):
    def test_server_and_ui(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        for needle in ("quota['catalog']=catalog.assignable_quota(c)", "quota['lokal']=lokal_enrichment.quota(ROOT)",
                       "'quota':_RECOGNITION['quota']", "'quota':quota_summary()}"):
            self.assertIn(needle, server)
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        for needle in ('function renderQuota(q)', 'renderQuota(d.quota||{})', 'Erkennungsquote (zuordenbare Titel): ',
                       'Nach welchen Regeln zählt „zuordenbar“?', 'Arbeitsliste: häufigste nicht zugeordnete, aber zuordenbare Titel'):
            self.assertIn(needle, app)


class FilmSeriesGenres(unittest.TestCase):
    """Björn 8.12.: „Die Toten am Meer – Tod an der Klippe“ (TMDB ohne Genre) – Genre der Filmreihe, nur einhellig."""
    def film(self, c, wid, title, genres, ref='1', source=None, state='identified'):
        work(c, wid, 'movie', state, genres, title=title)
        meta = {'provider': 'TMDB', 'reference_id': ref} if ref else {}
        if source: meta['genre_source'] = source
        c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(meta), wid))

    def genres(self, c, wid):
        return sorted(r[0] for r in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,)))

    def test_unanimous_series_genre(self):
        c = cat()
        self.film(c, 'a', 'Die Toten am Meer', ['Krimi', 'Drama'], '11')
        self.film(c, 'b', 'Die Toten am Meer – Der Wikinger', ['Krimi', 'Dokumentation'], '12')
        self.film(c, 'x', 'Die Toten am Meer – Tod an der Klippe', [], '1384484')
        n, samples = catalog.film_series_genres(c)
        self.assertEqual((n, self.genres(c, 'x')), (1, ['Krimi']))
        meta = json.loads(c.execute("SELECT meta FROM works WHERE id='x'").fetchone()[0])
        self.assertEqual(meta['genre_source'], catalog.FILM_SERIES_SOURCE)
        self.assertEqual(catalog.film_series_genres(c), (0, []))            # zweiter Lauf: nichts mehr

    def test_stays_open_when_unsure(self):
        c = cat()
        self.film(c, 'a', 'Reihe Eins – Teil A', ['Krimi'], '11')            # nur ein Film mit Genre
        self.film(c, 'x1', 'Reihe Eins – Teil B', [], '12')
        self.film(c, 'b', 'Reihe Zwei – A', ['Krimi'], '21')                 # uneinig
        self.film(c, 'd', 'Reihe Zwei – B', ['Komödie'], '22')
        self.film(c, 'x2', 'Reihe Zwei – C', [], '23')
        self.film(c, 'e', 'Reihe Drei – A', ['Dokumentation'], '31')         # nur Sachgenre
        self.film(c, 'f', 'Reihe Drei – B', ['Dokumentation'], '32')
        self.film(c, 'x3', 'Reihe Drei – C', [], '33')
        self.film(c, 'g', 'Reihe Vier – A', ['Krimi'], '41')
        self.film(c, 'h', 'Reihe Vier – B', ['Krimi'], '42')
        self.film(c, 'x4', 'Reihe Vier – C', [], '')                         # nicht erkannt
        self.film(c, 'x5', 'Reihe Vier', [], '45')                           # kein Trenner im eigenen Titel
        self.film(c, 'x6', 'Reihe Vier – D', [], '46', state='manual')       # von Hand: unberührt
        self.film(c, 'i', 'Reihe Fünf – A', ['Krimi'], '51', source=catalog.FILM_SERIES_SOURCE)   # nachgetragen zählt nicht
        self.film(c, 'j', 'Reihe Fünf – B', ['Krimi'], '52')
        self.film(c, 'x7', 'Reihe Fünf – C', [], '53')
        self.assertEqual(catalog.film_series_genres(c)[0], 0)
        for wid in ('x1', 'x2', 'x3', 'x4', 'x5', 'x6', 'x7'):
            self.assertEqual(self.genres(c, wid), [], wid)

    def test_only_selected_works(self):
        c = cat()
        self.film(c, 'a', 'Nord Nord Mord – A', ['Krimi'], '11')
        self.film(c, 'b', 'Nord Nord Mord: B', ['Krimi', 'Komödie'], '12')
        self.film(c, 'x', 'Nord Nord Mord - C', [], '13')
        self.film(c, 'y', 'Nord Nord Mord – D', [], '14')
        self.assertEqual(catalog.film_series_genres(c, ['y'])[0], 1)
        self.assertEqual((self.genres(c, 'x'), self.genres(c, 'y')), ([], ['Krimi']))

    def test_wired_into_both_passes(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('catalog.film_series_genres('), 2)


class SenderSeries(unittest.TestCase):
    """Björn 8.12.: „Agatha Christies Marple“ – Folgen über die ARD-Seite zugeordnet, Serie ohne Genre."""
    @classmethod
    def setUpClass(cls):
        import tempfile
        import test_v06177
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = test_v06177.build_archive(Path(cls.tmp.name))      # echtes imdb_archive.Archive

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    ROW = {'title': 'Kommen und Gehen', 'topic': 'Hotel Heidelberg', 'duration': 5340, 'channel': 'ARD'}

    def test_identity_only_when_unique(self):
        import metadata
        pick = metadata.sender_series_identity(self.ROW, {'title': 'Hotel Heidelberg', 'kind': 'series'}, self.archive)
        self.assertEqual((pick['reference_id'], pick['genres']), ('tt10', ['Drama']))
        for title in ('Doppelt', 'Gibt es nicht', ''):                    # zwei Reihen gleichen Namens / unbekannt
            self.assertIsNone(metadata.sender_series_identity(dict(self.ROW, topic=title), {'title': title, 'kind': 'series'}, self.archive), title)
        self.assertIsNone(metadata.sender_series_identity(self.ROW, {'title': 'Hotel Heidelberg', 'kind': 'series', 'year': 1990}, self.archive))

    def test_supplement_keeps_sender_match(self):
        import imdb_archive
        import metadata
        before = imdb_archive.ACTIVE
        imdb_archive.ACTIVE = self.archive
        try:
            cand = {'kind': 'series', 'title': 'Hotel Heidelberg', 'provider': 'ARD Mediathek', 'reference_id': 'Y3JpZDovL2FiYw',
                    'season': 1, 'episode': 2, 'genres': [], 'genre_source': 'Unbekannt'}
            self.assertTrue(metadata.sender_series_supplement(self.ROW, {'title': 'Hotel Heidelberg', 'kind': 'series'}, cand))
            own = {'kind': 'series', 'title': 'Hotel Heidelberg', 'provider': 'ARD Mediathek', 'genres': ['Kinder'], 'genre_source': 'Sender (abgeleitet)'}
            metadata.sender_series_supplement(self.ROW, {'title': 'Hotel Heidelberg', 'kind': 'series'}, own)
        finally:
            imdb_archive.ACTIVE = before
        self.assertEqual((cand['provider'], cand['reference_id'], cand['season'], cand['episode']), ('ARD Mediathek', 'Y3JpZDovL2FiYw', 1, 2))
        self.assertEqual((cand['genres'], cand['genre_source'], cand['sender_series_ref']), (['Drama'], 'IMDb Offline (Reihe)', 'tt10'))
        self.assertEqual((own['genres'], own['sender_series_ref']), (['Kinder'], 'tt10'))   # eigenes Genre bleibt

    def sender_work(self, c, wid, show, title, provider='ARD Mediathek', episode=2, duration=5340, state='matched', genres=()):
        work(c, wid, 'series', state, genres, title=title, show=show)
        c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps({'title': title, 'kind': 'series', 'provider': provider,
                  'reference_id': 'x' + wid, 'season': 1, 'episode': episode}), wid))
        c.execute('UPDATE offers SET payload=? WHERE work_id=?', (json.dumps({'channel': 'ARD', 'title': 'Folge ' + wid, 'topic': title, 'duration': duration}), wid))

    def test_backfill_existing_works(self):
        import metadata
        c = cat()
        self.sender_work(c, 'a', 'hotel heidelberg', 'Hotel Heidelberg')
        self.sender_work(c, 'b', 'hotel heidelberg', 'Hotel Heidelberg', episode=3)
        self.sender_work(c, 'k', 'hotel heidelberg', 'Hotel Heidelberg', episode=None, duration=120)    # Kurzbeitrag
        self.sender_work(c, 'h', 'hotel heidelberg', 'Hotel Heidelberg', state='manual')                 # von Hand
        self.sender_work(c, 'i', 'hotel heidelberg', 'Hotel Heidelberg', provider='IMDb Offline')        # eigener Weg
        self.sender_work(c, 'd', 'doppelt', 'Doppelt')
        todo = catalog.sender_series_candidates(c, 'stand1')
        self.assertEqual(sorted(t[0] for t in todo), ['doppelt', 'hotel heidelberg'])
        answers = {show: metadata.sender_series_identity(row, m, self.archive) for show, _, m, row in todo}
        n, samples = catalog.apply_sender_series(c, answers, 'stand1')
        got = {wid: sorted(r[0] for r in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))) for wid in 'abkhid'}
        self.assertEqual((n, got), (2, {'a': ['Drama'], 'b': ['Drama'], 'k': [], 'h': [], 'i': [], 'd': []}))
        meta = json.loads(c.execute("SELECT meta FROM works WHERE id='a'").fetchone()[0])
        self.assertEqual((meta['provider'], meta['reference_id'], meta['episode'], meta['sender_series_ref'], meta['genre_source']),
                         ('ARD Mediathek', 'xa', 2, 'tt10', catalog.SERIES_REF_SOURCE))
        self.assertEqual(catalog.sender_series_candidates(c, 'stand1'), [])          # gleicher Archivstand: nicht noch einmal
        self.assertEqual([t[0] for t in catalog.sender_series_candidates(c, 'stand2')], ['doppelt', 'hotel heidelberg'])   # Kurzbeitrag offen
        self.assertEqual([t[0] for t in catalog.sender_series_candidates(c, 'stand1', shows={'doppelt'})], ['doppelt'])    # Knopf fragt trotzdem

    def test_wiring(self):
        service = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(service.count('self.backfill_sender_series('), 2)
        self.assertIn('sender_series_supplement(row,meta,c)', (ROOT / 'metadata.py').read_text(encoding='utf-8'))
        self.assertIn("m.get('sender_series_ref')", (ROOT / 'artwork.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
