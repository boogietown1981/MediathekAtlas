"""0.6.197 – Mac-Prüfung 0.6.196 (BEFUND-06196): Kachel mit Datei ohne Jahr zeigt Jahr/Kennung der erkannten Datei; Folgen,
die vor 0.6.196 „2010“ hießen, werden einmal neu gelesen."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import local_titles  # noqa: E402
import lokal  # noqa: E402
from test_v06195 import row  # noqa: E402


class LeadingFile(unittest.TestCase):
    def test_file_with_reference_leads(self):
        out = lokal.group_versions([row(1, '2 Fast 2 Furious.mp4', '2 Fast 2 Furious', None, gb=9),
                                    row(2, '2 Fast 2 Furious (2003).mkv', '2 Fast 2 Furious', 2003, ref='tt0322259', gb=2)])
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]['year'], len(out[0]['versions'])), (2003, 2))


class OldEpisodeTitles(unittest.TestCase):
    def test_year_titles_are_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data';root.mkdir();share = Path(tmp) / 'share'
            ep = share / 'Testserie' / 'Testserie S01E01 (2010).mkv';ep.parent.mkdir(parents=True);ep.write_bytes(b'video')
            with mock.patch.object(lokal, 'MIN_SIZE', 4):
                lokal.set_dirs(str(root), str(share))
                lokal.scan(str(root))
                db = lokal._connect(str(root))
                with db:
                    db.execute("UPDATE lokal_items SET title='2010' WHERE kind='episode'")     # Stand vor 0.6.196
                db.close()
                self.assertEqual(lokal.scan(str(root))[0]['changed'], 1)
                self.assertEqual(lokal.scan(str(root))[0]['changed'], 0)
                db = lokal._connect(str(root))
                self.assertEqual(db.execute("SELECT title FROM lokal_items WHERE kind='episode'").fetchone()[0], 'Folge 1')
                db.close()
            local_titles.invalidate()


if __name__ == '__main__':
    unittest.main()
