"""0.6.273 – eine Titel-Normalisierung (Code-Review 0.6.252 D5: neun eigene Fassungen).

title_norm bündelt die Stufen; jedes Modul ruft seine Vorgabe. Gespeicherte Schlüssel (IMDb-Archiv-Index, catalog.key,
reference_share, people.sqlite der Besetzungsfotos) dürfen sich nicht ändern: geprüft gegen wörtliche Kopien der alten
Fassungen an echten Titeln und 30.000 Zufallstiteln aus Sonderzeichen (Ligaturen, Fraktur, kombinierende Zeichen, ẞ, İ …)."""
import html
import json
import random
import re
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cast_photos  # noqa: E402
import catalog  # noqa: E402
import fernsehserien  # noqa: E402
import imdb_archive  # noqa: E402
import kids_catalog  # noqa: E402
import live_tv  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402
import portal_sources  # noqa: E402
import reference_share  # noqa: E402
import title_norm  # noqa: E402
import unified_index  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


# ---- wörtliche Kopien der Fassungen bis 0.6.272
def old_metadata(s): return re.sub(r'[^\w]+', ' ', str(s).casefold().replace('&', ' und ')).strip()
def old_imdb(s): return ' '.join(re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', s or '').casefold().replace('&', ' und ')).split())
def old_matching(s): return ' '.join(re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', str(s or '')).casefold().replace('&', ' und ')).split())


def old_fs(text):
    t = unicodedata.normalize('NFKC', html.unescape(str(text or ''))).casefold().replace('–', '-').replace('—', '-')
    return ' '.join(re.findall(r'\w+', t))


def old_portal(value):
    normal = unicodedata.normalize('NFKD', str(value or '')[:300].casefold())
    return re.sub(r'[^\w]+', ' ', ''.join(ch for ch in normal if not unicodedata.combining(ch))).strip()


def old_catalog(s):
    s = unicodedata.normalize('NFKD', str(s or '').casefold())
    return re.sub(r'[^\w]+', ' ', ''.join(c for c in s if not unicodedata.combining(c))).strip()


def old_reference(title):
    raw = unicodedata.normalize('NFKD', str(title or '').casefold())
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(ch for ch in raw if not unicodedata.combining(ch))).strip()


def old_unified(title):
    text = unicodedata.normalize('NFKD', str(title or '').replace('ß', 'ss'))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'&', ' und ', text))


def old_sort(title):
    text = unicodedata.normalize('NFKD', str(title or '').replace('ß', 'ss'))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r'^[^a-z0-9]+', '', text) or text


def old_cast(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    return re.sub(r'[^a-z0-9]+', '', ''.join(c for c in value if not unicodedata.combining(c)))


def old_live(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in value if not unicodedata.combining(c))


def old_kids(title): return re.sub(r'[^0-9a-zäöüß]+', '', str(title or '').casefold())


PAIRS = [('metadata.norm', old_metadata, metadata.norm), ('imdb_archive.norm', old_imdb, imdb_archive.norm),
         ('matching._norm', old_matching, matching._norm), ('fernsehserien.norm', old_fs, fernsehserien.norm),
         ('portal_sources.title_key', old_portal, portal_sources.title_key), ('catalog.key', old_catalog, catalog.key),
         ('reference_share.key', old_reference, lambda t: (reference_share.key({'kind': 'movie', 'title': t, 'year': 2000}) or '||').split('|')[1]),
         ('unified_index.title_key', old_unified, unified_index.title_key), ('unified_index._sort_title', old_sort, unified_index._sort_title),
         ('cast_photos.fold', old_cast, cast_photos.fold), ('live_tv._fold', old_live, live_tv._fold),
         ('kids_catalog._title_key', old_kids, kids_catalog._title_key)]

REAL = ['Billy Kuckuck – Aber bitte mit Sahne!', 'Tatort: Ätzend & Laut', 'Die Sendung mit der Maus', 'ŠKODA Ölprüfung ½',
        'Café Größenwahn', 'STRG_F', 'Löwenzahn', 'ẞTRASSE', 'Star Wars_ Das Imperium schlägt zurück (Episode V)',
        'Rico, Oskar und die Tieferschatten', 'Marvel\'s The Avengers', 'Brokenwood – Mord in Neuseeland', 'Ｆｕｌｌｗｉｄｔｈ',
        'Zoë Ørsted', 'İstanbul', 'ﬁnale', 'Celebrate Culture - Black SHEroes', '&amp; Co', '  ', '', None]
POOL = list("abcXYZ019 _-–—&:.,'!?()[]#/\\äöüÄÖÜßẞéÉèñçøØłŁıİﬁﬂ²³½ⅫＡｂ１㎏Æœ́̈  \t\nΣσςДжあ漢ǅǆ𝔄ⓐ") + \
    ['&amp;', '&quot;', '&#39;', 'Ǆ', 'ŉ', 'ΐ', 'ﬀ']


class SameKeys(unittest.TestCase):
    def test_every_module_keeps_its_keys(self):
        rnd = random.Random(6273)
        cases = REAL + [''.join(rnd.choice(POOL) for _ in range(rnd.randint(0, 16))) for _ in range(30000)]
        for name, old, new in PAIRS:
            for s in cases:
                if name == 'metadata.norm' and s is None:
                    continue                                    # metadata.norm(None) war „none“ und bleibt es
                self.assertEqual(new(s), old(s), '%s %r' % (name, s))
        self.assertEqual(metadata.norm(None), 'none')

    def test_presets(self):
        self.assertEqual(title_norm.strict('Tatort: Ätzend & Laut'), 'tatort ätzend und laut')
        self.assertEqual(title_norm.loose('Tatort: Ätzend & Laut'), 'tatort atzend laut')
        self.assertEqual(title_norm.compact('Tatort: Ätzend & Laut'), 'tatortatzendundlaut')
        self.assertEqual(title_norm.compact_de('Tatort: Ätzend & Laut'), 'tatortätzendlaut')
        self.assertEqual(title_norm.folded('Café'), 'cafe')


class OnePlace(unittest.TestCase):
    def test_no_module_rebuilds_it(self):
        own = re.compile(r"unicodedata\.normalize\('NFK[CD]'.{0,80}casefold|casefold\(\).{0,40}unicodedata\.normalize\('NFK")
        for name in ('metadata', 'imdb_archive', 'matching', 'fernsehserien', 'portal_sources', 'catalog', 'reference_share',
                     'unified_index', 'cast_photos', 'live_tv', 'kids_catalog'):
            text = (ROOT / (name + '.py')).read_text(encoding='utf-8')
            text = re.sub(r'(?s)\ndef _words\(.*?\n\n', '\n', text)          # unified_index._words: bewusst eigen (siehe title_norm)
            self.assertIn('title_norm', text, name)
            self.assertIsNone(own.search(text), name)

    def test_shipped_on_mac(self):
        self.assertIn("'title_norm.py'", (ROOT / 'build_macos.py').read_text(encoding='utf-8'))


class LocalThirdFile(unittest.TestCase):
    """Mac-Befund 0.6.272 D1: Kennung und Laufzeit gleich, why „keine Regel trennt“, trotzdem zwei Kacheln – eine dritte Datei
    ohne NFO-Kennung (über den Titel in der Kachel) hielt die eindeutig gleiche Datei draußen."""
    def row(self, i, path, tt='tt0080684', minutes=128, nfo=True, title='Das Imperium schlägt zurück'):
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v06182 import row
        import lokal
        r = row(i, 'x.mkv', ref=tt, ref_title=title, ref_year=1980, minutes=minutes)
        r['_facts'] = lokal._file_facts(path)
        r['imdb_id'] = tt if nfo else ''
        lokal._fits_reference(r)
        return r

    def tiles(self, rows):
        import lokal
        return sorted(len(r.get('versions') or []) or 1 for r in lokal.group_versions(rows))

    def test_third_file_no_longer_blocks(self):
        import itertools
        import lokal
        base = [('/a/Das Imperium schlägt zurück (1980).mkv', True), ('/b/Das Imperium schlägt zurück.mkv', False),
                ('/c/Star Wars_ Das Imperium schlägt zurück (Episode V).mkv', True)]
        rows = [self.row(i, p, nfo=n) for i, (p, n) in enumerate(base, 1)]
        self.assertEqual(lokal._version_conflict(rows[1], rows[2]), 'Zusatztitel in einer Datei')   # der Blocker
        self.assertEqual(lokal._version_conflict(rows[0], rows[2]), '')                              # starkes Paar
        for order in itertools.permutations(range(3)):
            fresh = [self.row(i + 1, base[i][0], nfo=base[i][1]) for i in order]
            self.assertEqual(self.tiles(fresh), [3], order)

    def test_hard_reasons_still_separate(self):
        rows = [self.row(1, '/a/Film CD1.mkv', title='Film'), self.row(2, '/a/Film CD2.mkv', title='Film'),
                self.row(3, '/b/Film.mkv', nfo=False, title='Film')]
        self.assertEqual(max(self.tiles(rows)), 1)                       # keine Fassungen (CD1/CD2 bleiben Teile)
        rows = [self.row(1, '/a/Film (1980).mkv', title='Film'), self.row(2, '/b/Film (1990).mkv', title='Film')]
        self.assertEqual(self.tiles(rows), [1, 1])

    def test_why_names_every_file(self):
        import lokal
        a = [self.row(1, '/a/Das Imperium schlägt zurück (1980).mkv'), self.row(2, '/b/Das Imperium schlägt zurück.mkv', nfo=False)]
        b = [self.row(3, '/c/Star Wars_ Das Imperium schlägt zurück (Episode V).mkv')]
        self.assertEqual(lokal.tile_split_reason(a, b), 'Zusatztitel in einer Datei')


# Soll je Kennung (Anzahl Kacheln nach group_versions); Mac-Befund 0.6.272 + Koordinator 2.12.
# 0.6.300 (BEFUND-06299-lokal-doppel): Mad Max 1979/1981/1985 – Kopie mit Endnummer, gleiche Größe/Laufzeit = eine Kachel
EXPECTED = {'imdb:tt0076759': 1, 'imdb:tt0080684': 1, 'imdb:tt0086190': 1, 'imdb:tt0115433': 1, 'imdb:tt2294629': 1,
            'imdb:tt2488496': 1, 'imdb:tt2527336': 1, 'imdb:tt0103064': 1, 'imdb:tt0181852': 1,
            # bleiben getrennt: Endnummer ohne NFO (Mad Max), andere Sprache ohne Laufzeit/NFO, Laufzeit >35 % (Blade Runner,
            # Da Vinci, Hobbit, Transformers, Rio 2, Susi, Batman), Teilnummer (Knast), Zusatztitel (Barbie Dreamtopia)
            'imdb:tt0079501': 1, 'imdb:tt0082694': 1, 'imdb:tt0089530': 1, 'imdb:tt0082340': 2, 'imdb:tt0083658': 2,
            'imdb:tt0092991': 2, 'imdb:tt0099044': 2, 'imdb:tt0099423': 2, 'imdb:tt0112864': 2, 'imdb:tt0277434': 2,
            'imdb:tt0327084': 2, 'imdb:tt0382625': 2, 'imdb:tt0454987': 1,   # 0.6.300: ganze Datei + CD1/CD2 = eine Kachel, zwei Fassungen
            'imdb:tt1137470': 2, 'imdb:tt1170358': 2,
            'imdb:tt1323594': 2, 'imdb:tt2109248': 2, 'imdb:tt2357291': 2, 'imdb:tt5788866': 2, 'imdb:tt7025388': 2,
            'imdb:tt8096832': 2, 'tmdb:209112': 2}


class LocalRealPatterns(unittest.TestCase):
    """Alle 31 Kennungen der Mac-Probe (tests/data/d1_06273.json) als Soll/Ist."""
    def rows(self, group):
        import lokal
        out = []
        for f in group['files']:
            key = f['keys'][0]
            db, ref = key.split(':', 1)
            words = list(f['name_words'] or [])
            extra = [w for w in str(f['part_name'] or '').split() if w.casefold() not in words]
            stem = ' '.join(words + extra) + (' (%d)' % f['name_year'] if f['name_year'] else '')
            path = '/share/d%d/%s.mkv' % (f['dir'], stem)
            title = f['ref_title'] or f['title']
            r = {'id': 'f%03d%s' % (f['n'], ref), 'title': f['title'], 'year': f['year'], 'duration': round(f['min'] * 60) or None,
                 'size': 1, 'state': 'ok', 'playable': 1, 'offline_share': False,
                 'reference': {'provider': 'TMDB' if db == 'tmdb' else 'IMDb Offline', 'id': ref, 'title': title,
                               'year': f['ref_year'] or f['year']},
                 'imdb_id': f['nfo_imdb'] or '', '_facts': lokal._file_facts(path)}
            r['_facts'].update(part=f['part'] or '', tail=f['tail'] or '', name_year=f['name_year'], name_words=words)
            out.append(r)
        return out

    def test_all_groups(self):
        import lokal
        data = json.loads((ROOT / 'tests' / 'data' / 'd1_06273.json').read_text(encoding='utf-8'))
        self.assertEqual(len(data['groups']), 31)
        got = {}
        for g in data['groups']:
            rows = self.rows(g)
            out = lokal.group_versions(rows)
            got[g['key']] = len(out)
            # jede Datei steht genau einmal da (als Kachel oder Fassung), keine Teile-Kachel entsteht nebenbei
            # 0.6.300: eine geteilte Fassung (CD1+CD2) zählt mit ihren Teilen
            seen = sorted(p['id'] for r in out for v in (r.get('versions') or [{'id': r['id']}]) for p in (v.get('parts') or [v]))
            self.assertEqual(seen, sorted(r['id'] for r in rows), g['key'])
            self.assertFalse([r for r in out if r.get('parts')], g['key'])
        self.assertEqual(got, EXPECTED)

    def test_copy_and_resolution_are_no_part_names(self):
        import lokal
        r = {'title': 'Terminator 2 - Tag der Abrechnung', 'reference': {}, '_facts': lokal._file_facts('/a/Terminator 2 - Tag der Abrechnung (1991) 240p.mkv')}
        self.assertEqual(lokal._part_name(r), '')
        r['_facts'] = lokal._file_facts('/a/Die Eiskönigin - Völlig unverfroren (2013) Kopieren 1.mkv')
        r['title'] = 'Die Eiskönigin - Völlig unverfroren'
        self.assertEqual(lokal._part_name(r), '')
        r['_facts'] = lokal._file_facts('/a/The Four Seasons (2002)/Splendid Spring.mkv')
        r['title'] = 'The Four Seasons'
        self.assertEqual(lokal._part_name(r), 'Splendid Spring')


class NfoIds(unittest.TestCase):
    """Mac-Befund 0.6.272 (NFO 0.6.266 ↔ 0.6.269): zwei Randfälle der Kennungen wie vor der Zusammenlegung."""
    def read(self, body):
        import lokal
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / 'film.nfo'
        p.write_text('<?xml version="1.0" encoding="UTF-8"?><movie><title>Film</title>%s</movie>' % body, encoding='utf-8')
        return lokal.read_nfo(p)

    def test_invalid_second_imdb_keeps_valid(self):
        got = self.read('<uniqueid type="imdb">tt0080684</uniqueid><uniqueid type="imdb">tt0000000x</uniqueid>')
        self.assertEqual(got.get('imdb_id'), 'tt0080684')

    def test_last_valid_tmdb_or_themoviedb(self):
        self.assertEqual(self.read('<uniqueid type="tmdb">120</uniqueid><uniqueid type="themoviedb">999</uniqueid>').get('tmdb_id'), '999')
        self.assertEqual(self.read('<uniqueid type="themoviedb">999</uniqueid><uniqueid type="tmdb">120</uniqueid>').get('tmdb_id'), '120')
        self.assertEqual(self.read('<uniqueid type="tmdb">120</uniqueid><uniqueid type="tmdb">abc</uniqueid>').get('tmdb_id'), '120')
        self.assertEqual(self.read('<tmdbid>77</tmdbid>').get('tmdb_id'), '77')


class FsDerivedGenre(unittest.TestCase):
    """Mac-Befund 0.6.272 F1: Celebrate Culture stand an Stelle 3.007, weil eine Folge ein abgeleitetes „Kultur“ trug."""
    def test_derived_genre_is_no_genre(self):
        import sqlite3
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v06263 import offer
        with tempfile.TemporaryDirectory() as d:
            c = sqlite3.connect(Path(d) / 'c.db');c.row_factory = sqlite3.Row
            catalog.initialize(c)
            rows = [offer('M%d %d' % (k, i), 'Magazin %d' % k, 'ARD', 'm%d_%d' % (k, i)) for k in range(6) for i in range(30 - k)]
            rows += [offer('Black SHEroes %d' % i, 'Celebrate Culture - Black SHEroes', 'ZDF', 'c%d' % i) for i in range(2)]
            rows += [offer('Echt %d' % i, 'Echte Reihe', 'ZDF', 'e%d' % i) for i in range(2)]
            catalog.ingest(c, rows)
            c.execute('DELETE FROM work_genres')
            for w in c.execute('SELECT id,topic,meta FROM works').fetchall():
                m = json.loads(w['meta']);m.update(kind='series', title=w['topic'], genres=[], genre_source='Unbekannt')
                c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=? WHERE id=?", (w['topic'], w['topic'].lower(), json.dumps(m), w['id']))
            for title, source in (('Black SHEroes 1', 'Sender (abgeleitet)'), ('Echt 1', 'IMDb Offline')):
                wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title')=?", (title,)).fetchone()[0]
                m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
                m.update(genres=['Kultur'], genre_source=source)
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
                c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, 'Kultur'))
            c.commit()
            keys = [x['show_key'] for x in catalog.fs_candidates(c, 20, 90, 30)]
            self.assertEqual(keys[:2], ['magazin 0', 'celebrate culture - black sheroes'])   # kleinste „ohne echtes Genre“
            self.assertGreater(keys.index('echte reihe'), 2)                                  # echte Quelle: hinten
            c.close()


class FilmEpisodeTwin(unittest.TestCase):
    """Mac-Befund 0.6.272 Billy Kuckuck: FILM-Werk „Billy Kuckuck - Aber bitte mit Sahne“ (TMDB, ohne Genre) neben der erkannten
    Folge „Aber bitte mit Sahne!“ (S1E3, Drama/Komödie)."""
    def setUp(self):
        import sqlite3
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v06263 import offer
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.c = c = sqlite3.connect(Path(tmp.name) / 'c.db');c.row_factory = sqlite3.Row;self.addCleanup(c.close)
        catalog.initialize(c)
        catalog.ingest(c, [offer('Aber bitte mit Sahne! – Billy Kuckuck', 'Billy Kuckuck', 'ARD', 'e1', 5300),
                           offer('Margot muss bleiben! – Billy Kuckuck', 'Billy Kuckuck', 'ARD', 'e2', 5300),
                           offer('Billy Kuckuck - Aber bitte mit Sahne', 'Filme im Ersten', 'ARD', 'f1', 5320),
                           offer('Billy Kuckuck - Margot muss bleiben', 'Filme im Ersten', 'ARD', 'f2', 2000),   # Laufzeit passt nicht
                           offer('Billy Kuckuck - Ganz anders', 'Filme im Ersten', 'ARD', 'f3', 5300),           # keine solche Folge
                           offer('Tatort - Aber bitte mit Sahne', 'Filme im Ersten', 'ARD', 'f4', 5300)])        # andere Reihe
        c.execute('DELETE FROM work_genres')
        self.ids = {}
        for wid, title in c.execute("SELECT work_id,json_extract(payload,'$.title') FROM offers").fetchall():
            self.ids[title] = wid
            if title.endswith('– Billy Kuckuck'):
                m = {'kind': 'series', 'title': 'Billy Kuckuck', 'episode_title': title.split(' – ')[0], 'genres': ['Drama', 'Komödie'],
                     'genre_source': 'IMDb Offline', 'provider': 'IMDb Offline', 'reference_id': 'tt15499188'}
                c.execute("UPDATE works SET kind='series',title='Billy Kuckuck',state='matched',meta=? WHERE id=?", (json.dumps(m), wid))
                for g in m['genres']:
                    c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
            else:
                m = {'kind': 'movie', 'title': title, 'genres': [], 'genre_source': 'Unbekannt', 'provider': 'TMDB', 'reference_id': '749341'}
                c.execute("UPDATE works SET kind='movie',title=?,show_key='',state='matched',meta=? WHERE id=?", (title, json.dumps(m), wid))
        c.commit()

    def genres(self, title):
        return {g for (g,) in self.c.execute('SELECT genre FROM work_genres WHERE work_id=?', (self.ids[title],))}

    def test_exact_twin_takes_episode_genre(self):
        pairs, changed, samples = catalog.film_episode_genres(self.c)
        self.assertEqual((pairs, changed), (1, 1))
        self.assertEqual(self.genres('Billy Kuckuck - Aber bitte mit Sahne'), {'Drama', 'Komödie'})
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (self.ids['Billy Kuckuck - Aber bitte mit Sahne'],)).fetchone()[0])
        self.assertEqual(m['genre_source'], catalog.FILM_EPISODE_SOURCE)
        self.assertEqual(m['episode_twin'], self.ids['Aber bitte mit Sahne! – Billy Kuckuck'])
        for other in ('Billy Kuckuck - Margot muss bleiben', 'Billy Kuckuck - Ganz anders', 'Tatort - Aber bitte mit Sahne'):
            self.assertEqual(self.genres(other), set(), other)
        self.assertEqual(catalog.film_episode_genres(self.c)[1], 0)            # zweiter Lauf: nichts mehr

    def test_derived_episode_genre_not_passed_on(self):
        wid = self.ids['Aber bitte mit Sahne! – Billy Kuckuck']
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0]);m['genre_source'] = 'Sender (abgeleitet)'
        self.c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
        self.assertEqual(catalog.film_episode_genres(self.c)[:2], (0, 0))


if __name__ == '__main__':
    unittest.main()
