"""0.6.324 – BEFUND-06321 Hinweis 2: „HUNDERTZEHN“ (Folgen 466–1.230 s, IMDb 13 min) wurde von der Nachprüfung zurückgenommen
und vom Nachtrag im selben Lauf wieder gefüllt, weil beide eine andere Probefolge nahmen. Jetzt urteilen beide über die
mittlere Folgenlänge der Reihe."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
from test_v06318 import cat, work  # noqa: E402

LENGTHS = (1222, 801, 466, 790, 1230, 760, 812)      # Median 801


def fill(c, filled_first=True):
    for i, seconds in enumerate(LENGTHS):
        wid = 'h%d' % i
        has = filled_first and i == 0
        work(c, wid, 'series', 'matched', ['Drama'] if has else [], title='HUNDERTZEHN', show='hundertzehn')
        meta = {'title': 'HUNDERTZEHN', 'kind': 'series', 'provider': 'ARD Mediathek', 'reference_id': 'x' + wid, 'season': 1, 'episode': i + 1}
        if has:
            meta.update(genres=['Drama'], genre_source=catalog.SERIES_REF_SOURCE, sender_series_ref='tt37658807')
        c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(meta), wid))
        c.execute('UPDATE offers SET payload=? WHERE work_id=?', (json.dumps({'channel': 'ARD', 'title': 'Folge', 'topic': 'HUNDERTZEHN', 'duration': seconds}), wid))


class MedianProbe(unittest.TestCase):
    def test_median(self):
        c = cat()
        fill(c)
        self.assertEqual(catalog.show_median_duration(c, 'hundertzehn'), 801)
        self.assertIsNone(catalog.show_median_duration(c, 'gibt es nicht'))

    def test_recheck_and_backfill_judge_the_same_length(self):
        c = cat()
        fill(c)
        (_, _, _, row, ref), = catalog.sender_series_filled(c)
        (_, _, _, probe), = catalog.sender_series_candidates(c, 'stand')
        self.assertEqual(ref, 'tt37658807')
        self.assertEqual(row['duration'], 801)        # vorher 1.222 (erstes Werk mit Eintrag)
        self.assertEqual(probe['duration'], 801)      # vorher 801 nur zufällig (erstes Werk ohne Genre)

    def test_inactive_offers_do_not_count_and_missing_length_keeps_row(self):
        c = cat()
        fill(c, filled_first=False)
        c.execute("UPDATE offers SET active=0 WHERE work_id IN ('h0','h4')")
        self.assertEqual(catalog.show_median_duration(c, 'hundertzehn'), 790)
        c.execute("UPDATE offers SET payload=?", (json.dumps({'channel': 'ARD', 'title': 'Folge', 'topic': 'HUNDERTZEHN'}),))
        self.assertIsNone(catalog.show_median_duration(c, 'hundertzehn'))
        self.assertIsNone(catalog.sender_series_candidates(c, 'stand')[0][3].get('duration'))


if __name__ == '__main__':
    unittest.main()
