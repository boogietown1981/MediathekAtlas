"""0.6.320 – Björns Nachtauftrag 8.12.2026 (Erkennung verbessern, auf Fehlzuordnungen achten). Mac-Befund zu 0.6.318/0.6.319:
vier Reihen bekamen über sender_series_ref das Genre einer gleichnamigen fremden Reihe (Verschollen, Das Phantom, ANGST, Hookline);
die engere Regel aus 0.6.319 ließ aber auch Kontrovers/Umschau/Nordseereport (nur Sachgenre) fallen. Jetzt: Ein-Wort-Namen
mit reinem Sachgenre gelten ohne Laufzeitbeleg; einmalige Nachprüfung nimmt nicht mehr bestätigte Genres zurück."""
import gzip
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
from test_v06318 import cat, work  # noqa: E402

T = '\t'
N = '\\N'
ROWS = {'basics': [T.join(('tt1', 'tvSeries', 'Verschollen', 'Verschollen', '0', '2004', '2005', '45', 'Adventure,Drama')),
                   T.join(('tt2', 'tvSeries', 'Kontrovers', 'Kontrovers', '0', '1999', N, N, 'Talk-Show')),
                   T.join(('tt3', 'tvSeries', 'Hotel Heidelberg', 'Hotel Heidelberg', '0', '2016', N, '89', 'Drama')),
                   T.join(('tt4', 'tvSeries', 'Rätselhaft', 'Rätselhaft', '0', '2010', N, N, N)),
                   T.join(('tt90', 'tvEpisode', 'Eins', 'Eins', '0', '2016', N, '89', 'Drama'))],
        'ratings': [T.join(('tt3', '7.0', '100'))], 'episode': [T.join(('tt90', 'tt3', '1', '1'))],
        'akas': [T.join(('tt90', '1', 'Eins', 'DE', 'de', N, N, '0'))], 'crew': [T.join(('tt90', N, N))],
        'principals': [T.join(('tt90', '1', 'nm1', 'actor', N, '["X"]'))], 'people': [T.join(('nm1', 'Eine Person', N, N, 'actor', 'tt3'))]}


def build(root):
    files = {}
    for kind, lines in ROWS.items():
        path = root / (kind + '.gz')
        path.write_bytes(gzip.compress((T.join(imdb_archive.HEADERS[kind]) + '\n' + ''.join(x + '\n' for x in lines)).encode()))
        files[kind] = path
    imdb_archive.build(imdb_archive.Archive(root, threading.Event()).path, files)
    return imdb_archive.Archive(root, threading.Event())


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = build(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ask(self, title, duration=5400):
        pick = metadata.sender_series_identity({'title': 'Folge', 'topic': title, 'duration': duration}, {'title': title, 'kind': 'series'}, self.archive)
        return pick and pick['reference_id']


class OneWordNames(Base):
    def test_nonfiction_only_passes_without_runtime(self):
        self.assertEqual(self.ask('Kontrovers', duration=2700), 'tt2')            # Talk: Name genügt
        self.assertIsNone(self.ask('Verschollen', duration=5400))                 # Erzählgenre: Laufzeit muss passen
        self.assertEqual(self.ask('Verschollen', duration=2700), 'tt1')
        self.assertIsNone(self.ask('Rätselhaft', duration=2700))                  # ohne Genre und ohne Laufzeit: offen

    def test_only_nonfiction(self):
        self.assertTrue(metadata._only_nonfiction(['Talk-Show']))
        self.assertTrue(metadata._only_nonfiction(['Documentary', 'News']))
        self.assertFalse(metadata._only_nonfiction(['Documentary', 'Crime']))
        self.assertFalse(metadata._only_nonfiction([]))


class Recheck(Base):
    def filled(self, c, wid, show, title, ref, duration, source=None, genres=('Drama',)):
        work(c, wid, 'series', 'matched', genres, title=title, show=show)
        c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps({'title': title, 'kind': 'series', 'provider': 'ARD Mediathek',
                  'reference_id': 'x' + wid, 'season': 1, 'episode': 2, 'genres': list(genres),
                  'genre_source': source or catalog.SERIES_REF_SOURCE, 'sender_series_ref': ref}), wid))
        c.execute('UPDATE offers SET payload=? WHERE work_id=?', (json.dumps({'channel': 'ARD', 'title': 'Folge', 'topic': title, 'duration': duration}), wid))

    def test_unconfirmed_genres_are_retracted_once(self):
        c = cat()
        self.filled(c, 'v1', 'verschollen', 'Verschollen', 'tt1', 5400)            # 90 min gegen 45: nicht mehr bestätigt
        self.filled(c, 'v2', 'verschollen', 'Verschollen', 'tt1', 5400)
        self.filled(c, 'h1', 'hotel heidelberg', 'Hotel Heidelberg', 'tt3', 5340)  # bleibt
        self.filled(c, 'k1', 'kontrovers', 'Kontrovers', 'tt2', 2700, genres=('Talk',))   # Sachgenre: bleibt
        self.filled(c, 'o1', 'andere', 'Andere Quelle', 'tt9', 5400, source='TMDB')        # nicht aus sender_series_ref: unberührt
        filled = catalog.sender_series_filled(c)
        self.assertEqual(sorted((s, ref) for s, _, _, _, ref in filled), [('hotel heidelberg', 'tt3'), ('kontrovers', 'tt2'), ('verschollen', 'tt1')])
        drops = []
        for show, _, m, row, ref in filled:
            probe = {k: v for k, v in m.items() if k not in ('genres', 'genre_source', 'sender_series_ref')}
            pick = metadata.sender_series_identity(row, probe, self.archive)
            if not pick or pick['reference_id'] != ref:
                drops.append((show, ref))
        self.assertEqual(drops, [('verschollen', 'tt1')])
        n, samples = catalog.sender_series_retract(c, drops)
        self.assertEqual((n, samples), (2, [{'show': 'verschollen', 'ref': 'tt1', 'works': 2}]))
        left = {wid: [r[0] for r in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))] for wid in ('v1', 'h1', 'k1', 'o1')}
        self.assertEqual(left, {'v1': [], 'h1': ['Drama'], 'k1': ['Talk'], 'o1': ['Drama']})
        meta = json.loads(c.execute("SELECT meta,state FROM works WHERE id='v1'").fetchone()[0])
        self.assertEqual((meta['provider'], meta['reference_id'], meta['episode'], 'sender_series_ref' in meta, 'genres' in meta),
                         ('ARD Mediathek', 'xv1', 2, False, False))                # Zuordnung der Folge bleibt
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('if catalog.get_state(c,catalog.SENDER_SERIES_RECHECK,False):return 0', src)
        self.assertIn("stamp+='|'+self.SENDER_SERIES_RULES", src)


if __name__ == '__main__':
    unittest.main()
