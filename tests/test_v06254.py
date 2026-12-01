"""0.6.254 – Code-Review 0.6.252 S4/F3: ein sicherer NFO-Leser (nfo_streams.safe_root) für Archiv und Downloads, Kodierung aus
dem Kopf; eine Sprachschreibweise (Kodi „ger“) in allen geschriebenen Spuren."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import download_nfo  # noqa: E402
import lokal  # noqa: E402
import lokal_details  # noqa: E402
import nfo_streams  # noqa: E402

LATIN1 = ('<?xml version="1.0" encoding="ISO-8859-1"?>\n<movie><title>Grüße aus München</title><year>2007</year>'
          '<uniqueid type="imdb">tt0000007</uniqueid><fileinfo><streamdetails><audio><language>ger</language></audio>'
          '</streamdetails></fileinfo></movie>').encode('latin-1')


class Reader(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name) / 'Film.nfo'

    def test_latin1_read_everywhere(self):
        self.p.write_bytes(LATIN1)
        self.assertEqual(lokal.read_nfo(self.p)['title'], 'Grüße aus München')        # vorher „Gr��e aus M�nchen“
        self.assertEqual(download_nfo.nfo_ids(self.p), {'imdb': 'tt0000007'})
        self.assertEqual(lokal_details.nfo_media(self.p)['audio'][0]['language'] in ('de', 'ger'), True)

    def test_doctype_refused_everywhere(self):
        self.p.write_bytes(b'<!DOCTYPE movie [<!ENTITY x "tt0000001">]><movie><uniqueid type="imdb">&x;</uniqueid></movie>')
        self.assertIsNone(download_nfo.nfo_ids(self.p))
        self.assertEqual(download_nfo._streams_from(self.p), [])
        self.assertIsNone(lokal_details.nfo_media(self.p))
        self.assertNotIn('title', lokal.read_nfo(self.p))

    def test_leading_url_line_and_wrong_declaration(self):
        self.assertEqual(nfo_streams.safe_root(b'https://www.imdb.com/title/tt1/\n<movie><title>x</title></movie>').tag, 'movie')
        root = nfo_streams.safe_root('<?xml version="1.0" encoding="UTF-8"?><movie><title>Grüße</title></movie>'.encode('latin-1'))
        self.assertEqual(root.tag, 'movie')                                         # wie bisher lesbar, mit Ersatzzeichen
        self.assertIsNone(nfo_streams.safe_root(b'kein xml'))

    def test_kodi_lang(self):
        self.assertEqual([nfo_streams.kodi_lang(x) for x in ('de', 'deu', 'ger', 'DEU', 'fra', 'en', 'xx', '')],
                         ['ger', 'ger', 'ger', 'ger', 'fre', 'eng', 'xx', ''])


if __name__ == '__main__':
    unittest.main()
