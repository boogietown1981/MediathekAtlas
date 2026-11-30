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


class HenkesCorner(unittest.TestCase):
    """Mac-Probe: 159 Werke unter funk (ARD Mediathek), 3 unter IMDb tt31307530 (Talk-Show ohne IMDb-Folgen)."""

    def test_imdb_series_without_episodes_joins_the_sender_series(self):
        import json
        import types
        import catalog
        import imdb_archive
        from test_diagnosis_fixes import database
        funk = {'kind': 'series', 'title': "Henke's Corner", 'year': 2024, 'provider': 'ARD Mediathek', 'reference_id': 'Y3JpZDovL2Z1bmsubmV0LzEyMzMx'}
        imdb = {'kind': 'series', 'title': "Henke's Corner", 'year': 2024, 'provider': 'IMDb Offline', 'reference_id': 'tt31307530',
                'episode_verified': False, 'episode_title': 'Reeze #117'}
        archive = types.SimpleNamespace(updated=1, has_episodes=lambda ref: ref != 'tt31307530')
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(imdb_archive, 'ACTIVE', archive):
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i in range(6):
                    c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                              ('f%d' % i, "Henke's Corner", 'series', json.dumps(dict(funk, episode_title='#%d' % i)), 'identified', '', "Henke's Corner"))
                for i in range(2):
                    c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                              ('i%d' % i, "Henke's Corner", 'series', json.dumps(imdb), 'identified', '', "Henke's Corner"))
                kept = catalog.prefer_sender_series(c, imdb, {'topic': "Henke's Corner"})
                self.assertEqual((kept['provider'], kept['reference_id'], kept['episode_verified']), ('ARD Mediathek', funk['reference_id'], False))
                self.assertEqual(sorted(catalog.sender_majority_works(c)), ['i0', 'i1'])
                # IMDb-Reihe mit Folgen, anderes Thema, bestätigte Folge: nichts
                self.assertIsNone(catalog.prefer_sender_series(c, dict(imdb, reference_id='tt1'), {'topic': "Henke's Corner"}))
                self.assertIsNone(catalog.prefer_sender_series(c, imdb, {'topic': 'Anderes'}))
                self.assertIsNone(catalog.prefer_sender_series(c, dict(imdb, episode_verified=True), {'topic': "Henke's Corner"}))

    def test_wired(self):
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('kept=catalog.prefer_sender_series(c,recognized,entry[\'source\'])', src)
        self.assertEqual(src.count('self.requeue_sender_majority()'), 2)


if __name__ == '__main__':
    unittest.main()


class LokalMigrationRaceTest(unittest.TestCase):
    """CI-Klicktest 30.11.: zwei gleichzeitige Anfragen an eine frische lokal.sqlite3 → „duplicate column name“."""

    def test_parallel_connect_on_fresh_db(self):
        import tempfile, threading
        from pathlib import Path
        import lokal
        root = Path(tempfile.mkdtemp())
        errors = []
        def hit():
            try:
                lokal._connect(root).close()
            except Exception as e:  # pragma: no cover - Fehlerfall
                errors.append(e)
        threads = [threading.Thread(target=hit) for _ in range(8)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(errors, [])

    def test_existing_column_is_no_error(self):
        import tempfile
        from pathlib import Path
        import lokal
        root = Path(tempfile.mkdtemp())
        lokal._connect(root).close()
        lokal._MIGRATED.discard(str(root))
        lokal._connect(root).close()     # Spalten schon da: kein Fehler
