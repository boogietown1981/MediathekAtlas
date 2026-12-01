"""0.6.250 – Björn 1.12.2026 19:47: „ob wir Bewertungen von Rotten Tomatoes etc. noch dazu bekommen und auch Sammlungen von
Filmen anlegen könnten, da wo es sinnvoll Sammlungen gibt“ (Vorbild Infuse)."""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import film_collections  # noqa: E402
import lokal  # noqa: E402
import ratings  # noqa: E402

NFO = ('<movie><title>{t}</title><year>{y}</year><uniqueid type="imdb">{i}</uniqueid>'
       '<set tmdbcolid="86311"><name>Marvel\'s The Avengers Filmreihe</name></set>'
       '<ratings><rating name="imdb" max="10" default="true"><value>8.4</value><votes>1200000</votes></rating>'
       '<rating name="themoviedb" max="10"><value>8.2</value></rating>'
       '<rating name="tomatometerallcritics" max="100"><value>94</value></rating>'
       '<rating name="metacritic" max="100"><value>78</value></rating></ratings></movie>')

BINDINGS = [
    {'score': {'value': '94%'}, 'byLabel': {'value': 'Rotten Tomatoes'}, 'methodLabel': {'value': 'Tomatometer score'}, 'date': {'value': '2023-01-01T00:00:00Z'}},
    {'score': {'value': '90%'}, 'byLabel': {'value': 'Rotten Tomatoes'}, 'methodLabel': {'value': 'Tomatometer score'}, 'date': {'value': '2019-05-01T00:00:00Z'}},
    {'score': {'value': '90%'}, 'byLabel': {'value': 'Rotten Tomatoes'}, 'methodLabel': {'value': 'Rotten Tomatoes average audience score'}},
    {'score': {'value': '78/100'}, 'byLabel': {'value': 'Metacritic'}, 'methodLabel': {'value': 'Metascore'}},
    {'score': {'value': '8.9/10'}, 'byLabel': {'value': 'Metacritic'}, 'methodLabel': {'value': 'Metacritic user score'}},
    {'score': {'value': '8.4/10'}, 'byLabel': {'value': 'IMDb'}},
]


class Ratings(unittest.TestCase):
    def test_nfo_ratings_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.nfo';p.write_text(NFO.format(t='Avengers: Endgame', y=2019, i='tt4154796'), encoding='utf-8')
            nfo = lokal.read_nfo(p)
        self.assertEqual(nfo['set'], "Marvel's The Avengers Filmreihe")
        self.assertEqual(nfo['set_id'], '86311')
        got = ratings.from_nfo(nfo['ratings'])
        self.assertEqual([(r['source'], r['value']) for r in got],
                         [('IMDb', '8,4'), ('TMDB', '8,2'), ('Rotten Tomatoes', '94 %'), ('Metacritic', '78')])
        self.assertEqual(got[0]['votes'], 1200000)

    def test_legacy_rating_and_nonsense(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.nfo';p.write_text('<movie><title>x</title><rating>7.1</rating></movie>', encoding='utf-8')
            self.assertEqual(lokal.read_nfo(p)['ratings'], [{'name': 'default', 'value': 7.1, 'max': 10, 'votes': 0}])
        self.assertEqual(ratings.from_nfo([{'name': 'default', 'value': 7.1, 'max': 10}]), [])    # Quelle unbekannt
        self.assertEqual(ratings.from_nfo([{'name': 'imdb', 'value': 0, 'max': 10}, {'name': 'imdb', 'value': 12, 'max': 10}]), [])

    def test_merge_keeps_first_source(self):
        a = [ratings.entry('IMDb', 8.4, 10, 5, 'Abgleich')]
        b = ratings.from_nfo([{'name': 'imdb', 'value': 7.0, 'max': 10}, {'name': 'metacritic', 'value': 78, 'max': 100}])
        got = ratings.merge(a, b)
        self.assertEqual([(r['source'], r['value'], r['origin']) for r in got], [('IMDb', '8,4', 'Abgleich'), ('Metacritic', '78', 'NFO')])

    def test_wikidata_parse(self):
        got = ratings.parse(BINDINGS)
        self.assertEqual([(r['source'], r['value']) for r in got], [('Rotten Tomatoes', '94 %'), ('RT Publikum', '90 %'), ('Metacritic', '78')])

    def test_wikidata_cached_and_paused(self):
        c = sqlite3.connect(':memory:')
        calls = []

        def query(ref, version=''):
            calls.append(ref)
            return BINDINGS
        self.assertEqual(len(ratings.wikidata(c, 'tt4154796', query=query, now=1000)), 3)
        self.assertEqual(len(ratings.wikidata(c, 'tt4154796', query=query, now=2000)), 3)
        self.assertEqual(calls, ['tt4154796'])                                  # zwischengespeichert
        self.assertEqual(ratings.wikidata(c, 'kein-tt', query=query), [])

        def down(ref, version=''):
            raise OSError('Netz weg')
        with mock.patch.object(ratings, '_PAUSE', [0.0]):
            self.assertEqual(ratings.wikidata(c, 'tt0000001', query=down, now=5000), [])
            self.assertEqual(ratings.wikidata(c, 'tt0000002', query=query, now=5100), [])     # Pause nach Fehler
            self.assertEqual(len(ratings.wikidata(c, 'tt0000002', query=query, now=5000 + ratings.PAUSE + 1)), 3)
        # nach 60 Tagen neu
        ratings.wikidata(c, 'tt4154796', query=query, now=1000 + ratings.FRESH_DAYS * 86400 + 1)
        self.assertEqual(calls.count('tt4154796'), 2)


class Collections(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'Movie';self.share.mkdir()
        p = mock.patch.object(lokal, 'MIN_SIZE', 4);p.start();self.addCleanup(p.stop)
        for t, y, i in (('Avengers: Endgame', 2019, 'tt4154796'), ("Marvel's The Avengers", 2012, 'tt0848228')):
            d = self.share / ('%s (%d)' % (t.replace(':', ''), y));d.mkdir()
            (d / (d.name + '.mkv')).write_bytes(b'video')
            (d / (d.name + '.nfo')).write_text(NFO.format(t=t, y=y, i=i), encoding='utf-8')
        other = self.share / 'Ostwind (2013)';other.mkdir()
        (other / 'Ostwind (2013).mkv').write_bytes(b'video')
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))

    def test_local_parts_by_set(self):
        parts = film_collections.local_parts(str(self.root), "Marvel's The Avengers Filmreihe")
        self.assertEqual([(p['title'], p['year']) for p in parts], [("Marvel's The Avengers", 2012), ('Avengers: Endgame', 2019)])
        self.assertTrue(all(p['playable'] and p['local_id'] for p in parts))
        self.assertEqual(film_collections.local_parts(str(self.root), 'Ostwind'), [])

    def test_tmdb_parts_merged(self):
        def fetch(path, key, params=None):
            self.assertEqual(path, 'collection/86311')
            return {'name': "Marvel's The Avengers Filmreihe", 'parts': [
                {'id': 299534, 'title': 'Avengers: Endgame', 'release_date': '2019-04-24', 'poster_path': '/e.jpg'},
                {'id': 24428, 'title': "Marvel's The Avengers", 'release_date': '2012-04-25'},
                {'id': 99861, 'title': 'Avengers: Age of Ultron', 'release_date': '2015-04-22'},
                {'id': 299536, 'title': 'Avengers: Infinity War', 'release_date': '2018-04-25'}]}
        out = film_collections.collection(str(self.root), "Marvel's The Avengers Filmreihe", '', 'k' * 32, fetch)
        self.assertEqual(out['source'], 'TMDB')
        self.assertEqual([(p['year'], bool(p.get('local_id'))) for p in out['parts']], [(2012, True), (2015, False), (2018, False), (2019, True)])
        self.assertTrue(out['parts'][3]['poster'].startswith('https://image.tmdb.org/'))

    def test_without_key_or_offline(self):
        out = film_collections.collection(str(self.root), "Marvel's The Avengers Filmreihe", '', '')
        self.assertEqual((out['source'], len(out['parts'])), ('NFO', 2))

        def down(path, key, params=None):
            raise OSError('weg')
        out = film_collections.collection(str(self.root), "Marvel's The Avengers Filmreihe", '', 'k' * 32, down)
        self.assertEqual((out['source'], len(out['parts'])), ('NFO', 2))
        self.assertIn('TMDB', out['note'])

    def test_search_only_unique_same_name(self):
        def fetch(path, key, params=None):
            return {'results': [{'id': 1, 'name': 'Avengers Collection'}, {'id': 2, 'name': 'Avengers Filmreihe'}]}
        self.assertEqual(film_collections.find_collection('Avengers', 'k', fetch), '')        # zwei gleiche Kerne: offen
        self.assertEqual(film_collections.find_collection('Ostwind Filmreihe', 'k', lambda *a, **k: {'results': [{'id': 7, 'name': 'Ostwind Collection'}]}), '7')


class Wiring(unittest.TestCase):
    def test_routes_and_ui(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'/api/title-ratings'", server)
        self.assertIn("'/api/film-collection'", server)
        js = (ROOT / 'web' / 'portal_title.js').read_text(encoding='utf-8')
        self.assertIn('collectionSection(m, host, token)', js)
        self.assertIn('atlasLoadRatings', js)
        tv = (ROOT / 'web' / 'titleview.js').read_text(encoding='utf-8')
        self.assertIn('window.atlasLoadRatings=loadRatings', tv)
        mac = (ROOT / 'build_macos.py').read_text(encoding='utf-8')
        self.assertIn("'ratings.py'", mac)
        self.assertIn("'film_collections.py'", mac)


if __name__ == '__main__':
    unittest.main()
