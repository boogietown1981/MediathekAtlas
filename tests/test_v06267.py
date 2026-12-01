"""0.6.267 – Kinderecke ohne Querscrollen (Raster, „Alle anzeigen“); NFO-Kennungen und Schreiben an einer Stelle (Code-Review D4)."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import nfo_streams  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class Ids(unittest.TestCase):
    def ids(self, xml):
        return nfo_streams.ids(nfo_streams.safe_root(xml.encode()))

    def test_uniqueids_and_fallbacks(self):
        self.assertEqual(self.ids('<movie><uniqueid type="imdb">tt0080684</uniqueid><uniqueid type="tmdb">1891</uniqueid></movie>'),
                         {'imdb': 'tt0080684', 'tmdb': '1891'})
        self.assertEqual(self.ids('<movie><imdbid>tt0080684</imdbid><tmdbid>1891</tmdbid></movie>'), {'imdb': 'tt0080684', 'tmdb': '1891'})
        # ungültige uniqueid wird von gültigem <imdbid> ersetzt (lokal nahm früher das gültige)
        self.assertEqual(self.ids('<movie><uniqueid type="imdb">kaputt</uniqueid><imdbid>tt0080684</imdbid></movie>')['imdb'], 'tt0080684')
        self.assertEqual(self.ids('<movie><uniqueid type="youtube">abcdefghijk</uniqueid></movie>'), {'youtube': 'abcdefghijk'})

    def test_lokal_and_downloads_read_the_same(self):
        import download_nfo
        import lokal
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'f.nfo'
            p.write_text('<movie><title>X</title><uniqueid type="themoviedb">1891</uniqueid><id>tt0080684</id></movie>', encoding='utf-8')
            info = lokal.read_nfo(p)
            self.assertEqual((info.get('imdb_id'), info.get('tmdb_id')), ('tt0080684', '1891'))
            self.assertEqual(download_nfo.nfo_ids(p), {'themoviedb': '1891', 'imdb': 'tt0080684'})

    def test_write_with_single_backup(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'f.nfo';p.write_bytes(b'alt')
            nfo_streams.write(p, b'neu', backup=True);nfo_streams.write(p, b'neuer', backup=True)
            self.assertEqual((p.read_bytes(), (Path(d) / 'f.nfo.bak').read_bytes()), (b'neuer', b'alt'))
            self.assertFalse(list(Path(d).glob('*.partial')))


class KidsGrid(unittest.TestCase):
    def test_rows_are_grids_without_side_scroll(self):
        js = (ROOT / 'web' / 'kids.js').read_text(encoding='utf-8')
        css = (ROOT / 'web' / 'kids.css').read_text(encoding='utf-8')
        self.assertIn("'kids-grid kids-preview'", js)
        self.assertNotIn("grid ? box : scroller(box)", js)
        self.assertIn(".kids-preview>[hidden]{display:none!important}", css)


if __name__ == '__main__':
    unittest.main()
