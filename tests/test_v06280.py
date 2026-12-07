"""0.6.280 (gesammelt) – Mac-Befund 0.6.279: H1 Laufzeit-Hinweis bei Langfassungen + ⚠ am Cover einzelner Dateien,
H2 „IMDb ohne Folgen“ kein Ruhegrund für TVDB/TMDB-Kennungen (Die WG), H3 Systemmeldungen des Spurenlaufs deutsch."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import errno
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import lokal  # noqa: E402
import lokal_tracks  # noqa: E402
from test_v06279 import EpisodeRestRules  # noqa: E402
from test_v06279_lokal import ReferenceRuntime  # noqa: E402


class LongCut(unittest.TestCase):
    film = ReferenceRuntime.film

    def test_longer_file_names_other_cut(self):
        out = lokal.reference_runtime_hints([self.film(1, 235, ref='tt5', title='Die zwei Türme', year=2002),
                                             self.film(2, 76)], minutes={'tt5': 179, 'tt2': 103})
        self.assertIn('andere Fassung (z. B. Extended) oder falsche NFO-Kennung?', out[0]['runtime_hint'])
        self.assertIn('falsche NFO-Kennung oder gekürzte Fassung?', out[1]['runtime_hint'])

    def test_cover_badge_for_single_file(self):
        js = (ROOT / 'web' / 'unified_catalog.js').read_text(encoding='utf-8')
        self.assertIn("} else if (offers.find(o=>o.source==='lokal')?.raw?.runtime_hint) {", js)


class TvdbNotSendungOnly(EpisodeRestRules):
    def test_imdb_without_episodes_only_counts_for_imdb_ids(self):
        tvdb = self.work(1, 'TVDB', '382574', 'unresolved', attempts=5)
        self.assertEqual(catalog.episode_rest(self.c, tvdb, 'show-a', {'provider': 'TVDB', 'reference_id': '382574'}, True)[0],
                         'episodes_mismatch')
        imdb = self.work(2, 'IMDb Offline', 'tt1', 'unresolved', attempts=5)
        self.assertEqual(catalog.episode_rest(self.c, imdb, 'show-a', {'provider': 'IMDb Offline', 'reference_id': 'tt1'}, True)[0],
                         'sendung_only')

    def test_heal_once(self):
        wg = [self.work(i, 'TVDB', '382574', 'sendung_only') for i in range(3)]
        keep = [self.work(10, 'IMDb Offline', 'tt1', 'sendung_only'), self.work(11, 'ARD Mediathek', 'crid://x', 'sendung_only')]
        now = time.time()
        self.assertEqual(catalog.heal_sendung_only_v06280(self.c, now=now), 3)
        q = {r[0]: (r[1], r[2], r[3]) for r in self.c.execute('SELECT work_id,last_outcome,attempts,next_try FROM episode_queue')}
        for w in wg:
            self.assertEqual(q[w][:2], ('unresolved', 0));self.assertLessEqual(q[w][2], now + 6 * 3600)
        for w in keep:
            self.assertEqual(q[w][0], 'sendung_only')
        self.assertEqual(catalog.heal_sendung_only_v06280(self.c, now=now), 0)      # nur einmal


class GermanSystemText(unittest.TestCase):
    def test_oserror_texts(self):
        self.assertEqual(lokal_tracks._hint(FileNotFoundError(errno.ENOENT, 'No such file or directory', '/x/y.mkv')),
                         'Datei nicht gefunden')
        self.assertEqual(lokal_tracks._hint(PermissionError(errno.EACCES, 'Permission denied')), 'keine Berechtigung')
        self.assertEqual(lokal_tracks._hint(OSError(errno.EHOSTDOWN, 'Host is down')), 'Systemfehler %d' % errno.EHOSTDOWN)


if __name__ == '__main__':
    unittest.main()
