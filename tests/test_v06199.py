"""0.6.199 – Björn 30.11. 20:16 (0.6.197): lokale Filme im Dashboard weiter doppelt. Ursache im Code: dieselbe IMDb-Nummer hatte
zwei Schreibweisen („IMDb Offline:tt…“ aus dem Abgleich, „imdb:tt…“ aus der NFO, wenn der Abgleich der zweiten Datei noch offen
oder „zu prüfen“ war), und Kennungen verschiedener Datenbanken (IMDb per NFO, TMDB per Abgleich) galten als Widerspruch."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
from test_v06195 import row, tiles  # noqa: E402


def nfo(r, imdb='', tmdb=''):
    r['imdb_id'], r['tmdb_id'] = imdb, tmdb
    return r


class SameFilmTwoSpellings(unittest.TestCase):
    def test_reference_and_nfo_imdb_are_one_key(self):
        out = tiles([row(1, 'Movie-1/101 Dalmatiner (1996).mp4', '101 Dalmatiner', 1996, ref='tt0115433'),
                     nfo(row(2, 'Movie-3/101 Dalmatiner (1996) 1080p.mkv', '101 Dalmatiner', 1996, gb=8), imdb='tt0115433')])
        self.assertEqual(out, [('101 Dalmatiner', 2)])

    def test_nfo_imdb_without_year_in_name(self):
        out = tiles([row(1, 'Movie-1/101 Dalmatiner.mp4', '101 Dalmatiner', 1996, ref='tt0115433'),
                     nfo(row(2, 'Movie-2/Dalmatiner.mkv', '101 Dalmatiner', 1996), imdb='tt0115433')])
        self.assertEqual(out, [('101 Dalmatiner', 2)])

    def test_tmdb_reference_with_nfo_imdb_links_files(self):
        a = row(1, 'Movie-1/Ab in den Knast (2006).mp4', 'Ab in den Knast', 2006)
        a['reference'] = {'provider': 'TMDB', 'id': '1234', 'title': 'Ab in den Knast', 'year': 2006}
        b = nfo(row(2, 'Movie-4/Ab in den Knast (2006).mkv', 'Ab in den Knast', 2006), imdb='tt0456554', tmdb='1234')
        c = row(3, 'Movie-2/Ab in den Knast (2006) 720p.mkv', 'Ab in den Knast', 2006, ref='tt0456554')
        self.assertEqual(tiles([a, b, c]), [('Ab in den Knast', 3)])

    def test_different_databases_same_title_and_year(self):
        a = row(1, 'Movie-1/Die Wolke (2006).mp4', 'Die Wolke', 2006, ref='tt0469263')
        b = row(2, 'Movie-3/Die Wolke (2006).mkv', 'Die Wolke', 2006)
        b['reference'] = {'provider': 'TMDB', 'id': '6610', 'title': 'Die Wolke', 'year': 2006}
        self.assertEqual(tiles([a, b]), [('Die Wolke', 2)])

    def test_still_apart(self):
        # zwei IMDb-Nummern gleichen Titels und Jahres, verschiedene Jahre über zwei Datenbanken
        self.assertEqual(len(tiles([row(1, 'Absolute Power (1997).mkv', 'Absolute Power', 1997, ref='tt0118548'),
                                    nfo(row(2, 'Absolute Power (1997) b.mkv', 'Absolute Power', 1997), imdb='tt9999999')])), 2)
        a = row(1, 'Ben Hur (1959).mkv', 'Ben Hur', 1959, ref='tt0052618')
        b = row(2, 'Ben Hur (2016).mkv', 'Ben Hur', 2016)
        b['reference'] = {'provider': 'TMDB', 'id': '271969', 'title': 'Ben Hur', 'year': 2016}
        self.assertEqual(len(tiles([a, b])), 2)


class DiagnosisDuplicates(unittest.TestCase):
    def test_section_lists_same_title_tiles(self):
        import tempfile
        from unittest import mock
        import local_titles
        import lokal_enrichment
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data'; root.mkdir(); share = Path(tmp) / 'share'
            for name in ('Ben Hur (1959).mkv', 'Ben Hur (2016).mkv', 'Avatar (2009).mkv'):
                f = share / name; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'video')
            with mock.patch.object(lokal, 'MIN_SIZE', 4):
                lokal.set_dirs(str(root), str(share))
                lokal.scan(str(root))
                out = lokal_enrichment.diagnosis(str(root))['duplicates']
            local_titles.invalidate()
        self.assertEqual(out['tiles'], 3)
        self.assertEqual(out['same_title_groups'], 1)
        self.assertEqual(sorted(e['year'] for e in out['examples'][0]), [1959, 2016])
        self.assertEqual({e['folder'] for e in out['examples'][0]}, {1})


class MultiFileCollection(unittest.TestCase):
    def test_only_tiles_with_several_files(self):
        import tempfile
        from unittest import mock
        import local_titles
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data'; root.mkdir(); share = Path(tmp) / 'share'
            for name, size in (('Lola.rennt.1998.720p.mp4', 5), ('Lola.rennt.1998.1080p.mkv', 9), ('Das.Boot.1981.mkv', 5)):
                f = share / name; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b'v' * size)
            with mock.patch.object(lokal, 'MIN_SIZE', 4):
                lokal.set_dirs(str(root), str(share))
                lokal.scan(str(root))
                every = lokal.listing(str(root), 'movies', limit='all')['items']
                multi = lokal.listing(str(root), 'movies', limit='all', collection='mehrfach')['items']
            local_titles.invalidate()
        self.assertEqual(len(every), 2)
        self.assertEqual([(r['title'], len(r['versions'])) for r in multi], [('Lola rennt', 2)])


if __name__ == '__main__':
    unittest.main()
