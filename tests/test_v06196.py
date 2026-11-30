"""0.6.196 – Mac-Prüfung 0.6.195 (BEFUND-06195): Fassungen nach Laufzeit (160 / 178 Extended / 240 min), Datei ohne Jahr zur
einen Kennung („2 Fast 2 Furious“), geänderte NFO ohne geänderte Videodatei neu lesen, Jahr ist kein Folgentitel."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import local_titles  # noqa: E402
import lokal  # noqa: E402
from test_v06195 import row, tiles  # noqa: E402


class Versions(unittest.TestCase):
    def test_runtime_order_not_size(self):
        out = lokal.group_versions([row(1, 'Langfilm (2001) 2160p.mkv', 'Langfilm', 2001, ref='tt1', minutes=240, gb=40),
                                    row(2, 'Langfilm (2001) Extended.mkv', 'Langfilm', 2001, ref='tt1', minutes=178, gb=20),
                                    row(3, 'Langfilm (2001).mkv', 'Langfilm', 2001, ref='tt1', minutes=160, gb=5)])
        groups = sorted(sorted(round(v['duration'] / 60) for v in (r.get('versions') or [{'duration': r['duration']}])) for r in out)
        self.assertEqual(groups, [[160, 178], [240]])
        main = next(r for r in out if r.get('versions'))
        self.assertEqual(main['id'], 'f%020d' % 2)                          # die beste (größte) Fassung führt die Kachel

    def test_file_without_year_joins_the_one_reference(self):
        self.assertEqual(tiles([row(1, '2 Fast 2 Furious (2003).mkv', '2 Fast 2 Furious', 2003, ref='tt0322259'),
                                row(2, '2 Fast 2 Furious.mp4', '2 Fast 2 Furious', None)]), [('2 Fast 2 Furious', 2)])
        # zwei Kennungen gleichen Titels: die Datei ohne Jahr bleibt allein
        self.assertEqual(len(tiles([row(1, 'Heimat (1984).mkv', 'Heimat', 1984, ref='tt0087408'),
                                    row(2, 'Heimat (2004).mkv', 'Heimat', 2004, ref='tt0400000'),
                                    row(3, 'Heimat.mkv', 'Heimat', None)])), 3)


class Rescan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'data';self.root.mkdir()
        self.share = Path(tmp.name) / 'share';self.share.mkdir()
        patch = mock.patch.object(lokal, 'MIN_SIZE', 4);patch.start();self.addCleanup(patch.stop)
        self.addCleanup(local_titles.invalidate)

    def test_changed_nfo_is_read_again(self):
        film = self.share / 'Film (2001)' / 'Film (2001).mkv';film.parent.mkdir();film.write_bytes(b'video')
        nfo = film.with_suffix('.nfo');nfo.write_text('<movie><title>Alt</title><year>2001</year></movie>', encoding='utf-8')
        old = time.time() - 100
        os.utime(nfo, (old, old))
        lokal.set_dirs(str(self.root), str(self.share))
        lokal.scan(str(self.root))
        nfo.write_text('<movie><title>Neu</title><year>2001</year><runtime>160</runtime></movie>', encoding='utf-8')
        later = time.time() + 5
        os.utime(nfo, (later, later))
        summary = lokal.scan(str(self.root))
        self.assertEqual(summary[0]['changed'], 1)
        db = lokal._connect(str(self.root))
        try:
            self.assertEqual(db.execute("SELECT title,duration FROM lokal_items WHERE kind='movie'").fetchone()[:], ('Neu', 9600))
        finally:
            db.close()
        self.assertEqual(lokal.scan(str(self.root))[0]['changed'], 0)          # danach wieder unverändert

    def test_year_is_no_episode_title(self):
        self.assertEqual(lokal.parse_name('/x/Testserie S01E01 (2010).mkv')['title'], '')
        self.assertEqual(lokal.parse_name('/x/Testserie S01E02 Der Anfang.mkv')['title'], 'Der Anfang')


if __name__ == '__main__':
    unittest.main()
