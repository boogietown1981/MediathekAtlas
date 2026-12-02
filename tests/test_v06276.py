"""0.6.276 – Einlesen des lokalen Archivs ohne neue Dateien (Koordinator 2.12.: 8–14 min; Diagnose Air L8: 97,5 s für 15.893
Dateien auf /Volumes/Dropbox): NFO-Änderungszeit nur für NFO-Dateien, die es laut Auflisten gibt (keine vergebliche
Rückfrage nach movie.nfo), Zeit je Abschnitt im Ereignis lokal_scan. Geänderte NFO wird weiter sofort neu gelesen."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lokal  # noqa: E402


class QuietRescan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'home';self.root.mkdir()
        self.media = Path(tmp.name) / 'media';self.media.mkdir()
        self.films = []
        for i in range(6):
            d = self.media / ('Film %d (200%d)' % (i, i));d.mkdir()
            f = d / ('Film %d (200%d).mkv' % (i, i));f.write_bytes(b'x' * (lokal.MIN_SIZE + 1))
            if i % 2 == 0:
                (d / ('Film %d (200%d).nfo' % (i, i))).write_text('<movie><title>Film %d</title><year>200%d</year></movie>' % (i, i))
            self.films.append(f)
        show = self.media / 'Serie' / 'Staffel 1';show.mkdir(parents=True)
        for e in range(1, 4):
            (show / ('Serie S01E0%d.mkv' % e)).write_bytes(b'x' * (lokal.MIN_SIZE + 1))
        lokal.apply_folders(str(self.root), [str(self.media)])

    def nfo_lookups(self):
        asked = []
        real = Path.stat

        def spy(self, *a, **k):
            if self.suffix == '.nfo':
                asked.append(self.name)
            return real(self, *a, **k)
        with mock.patch.object(Path, 'stat', spy):
            summary = lokal.scan(str(self.root))
        return asked, summary

    def test_no_lookup_for_missing_nfo(self):
        lokal.scan(str(self.root))
        asked, summary = self.nfo_lookups()
        self.assertEqual(sum(e['changed'] + e['new'] for e in summary), 0)
        self.assertEqual(sorted(asked), sorted('Film %d (200%d).nfo' % (i, i) for i in (0, 2, 4)))   # nur vorhandene
        self.assertIn('walk_seconds', summary[0]);self.assertIn('read_seconds', summary[0])

    def test_changed_nfo_still_read_again(self):
        lokal.scan(str(self.root))
        nfo = self.films[0].with_suffix('.nfo')
        nfo.write_text('<movie><title>Film Null</title><year>2000</year></movie>')
        os.utime(nfo, (time.time() + 5, time.time() + 5))
        summary = lokal.scan(str(self.root))
        self.assertEqual(summary[0]['changed'], 1)

    def test_new_movie_nfo_is_seen(self):
        lokal.scan(str(self.root))
        nfo = self.films[1].parent / 'movie.nfo'                      # Film allein im Ordner, NFO kommt dazu
        nfo.write_text('<movie><title>Film Eins</title><year>2001</year></movie>')
        summary = lokal.scan(str(self.root))
        self.assertEqual(summary[0]['changed'], 1)


if __name__ == '__main__':
    unittest.main()
