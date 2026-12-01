"""0.6.211 – Kinderecke nach Neustart (BEFUND-06210: Aufbau 10–14 s, reused 0; Air-Diagnose 1.12., K6: der Lokal-Nachlauf
löste einen zweiten vollen Aufbau aus).

* Das Ergebnis je Reihe wird im Datenordner gemerkt und nach einem Neustart weiterverwendet, solange Programmstand, Regeln,
  Altersgrenze, Wahl der Eltern und die Reihe selbst gleich sind.
* „lokal_neu“ (neue lokale Dateien) verwirft das Gedächtnis der Mediatheken-Reihen nicht mehr; jede andere Invalidierung
  (Sperre, Freigabe, Altersgrenze, Katalog) schon – samt Datei."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kids_catalog as kc  # noqa: E402
from test_v06109_kinder_senderweg import Mixed  # noqa: E402
from test_v06176 import ShowMemoTests  # noqa: E402


class PersistentShowMemo(Mixed):
    SHOWS = ShowMemoTests.SHOWS
    fill = ShowMemoTests.fill
    tiles = ShowMemoTests.tiles

    def setUp(self):
        super().setUp()
        kc.invalidate()
        self.addCleanup(kc.invalidate)
        self.fill()

    def restart(self):
        kc._SHOW_MEMO.clear()            # Prozessende: nur das Gedächtnis im Speicher ist weg

    def run_shows(self):
        t = {}
        out = kc._kids_shows(self.db, self.tiles(), t, root=self.root)
        return out, t

    def memo_file(self):
        return Path(self.root) / kc.MEMO_FILE

    def test_survives_restart(self):
        first, t1 = self.run_shows()
        self.assertEqual(t1['kids_shows_reused'], 0)
        self.assertTrue(self.memo_file().exists())
        self.restart()
        second, t2 = self.run_shows()
        self.assertEqual(t2['kids_shows_reused'], 3)
        self.assertEqual([(t['id'], t.get('basis')) for t in first], [(t['id'], t.get('basis')) for t in second])

    def test_changed_show_is_rechecked_after_restart(self):
        self.run_shows()
        self.restart()
        self.add('show:news-9', 'Kindernachrichten', ['Kinder'], kind='series', show='show:news', state='format', channel='KiKA',
                 topic='Tagesschau', episode=9)
        _, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 2)

    def test_other_rules_ignore_the_file(self):
        self.run_shows()
        self.restart()
        with mock.patch.object(kc, '_memo_signature', lambda c, q: 'andere-regeln'):
            _, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 0)

    def test_parent_choice_changes_signature(self):
        self.run_shows()
        stored = json.loads(self.memo_file().read_text(encoding='utf-8'))['signature']
        with self.db() as c:
            c.execute("INSERT INTO kids_choices(key, choice) VALUES ('show:kika', 'block')")
            self.assertNotEqual(kc._memo_signature(c, kc._work_query(c)), stored)

    def test_old_file_is_ignored(self):
        self.run_shows()
        self.restart()
        with mock.patch.object(kc, 'MEMO_FILE_MAX_AGE', -1):
            _, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 0)

    def test_invalidate_drops_memory_and_file(self):
        self.run_shows()
        kc.invalidate()
        self.assertFalse(self.memo_file().exists())
        _, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 0)

    def test_lokal_neu_keeps_show_results(self):
        self.run_shows()
        kc.invalidate(reason='lokal_neu')
        self.assertTrue(self.memo_file().exists())
        _, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 3)

    def test_broken_file_builds_normally(self):
        self.run_shows()
        self.memo_file().write_text('{kaputt', encoding='utf-8')
        self.restart()
        out, t = self.run_shows()
        self.assertEqual(t['kids_shows_reused'], 0)
        self.assertNotIn('show:news', [x['series']['show'] for x in out])


if __name__ == '__main__':
    unittest.main()
