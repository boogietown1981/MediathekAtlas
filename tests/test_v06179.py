"""0.6.179 – Korrekturen nach der Mac-Prüfung 0.6.176 (BEFUND-06176).

* Kinderecke: eine nur nach TTL veraltete Index-Liste zählt nicht als „wird neu gebaut“ – die Kinderecke stieß die
  Erneuerung mit ihrer eigenen Abfrage an und baute deshalb alle 2 min 08 s neu (kept_before immer 0).
* Gleichnamige Sendungen: nur ein Werk ab 60 min weit über dem Themen-Median bleibt offen (DW „Made in Germany“
  118 → 4, „Shift“ 74 → 0, ARTE-Serien-Rubriken → 0 mit der Regel 0.6.176)."""
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import kids_catalog as kc  # noqa: E402
import unified_index  # noqa: E402
from test_v06175 import ARENA  # noqa: E402


def key(kind):
    return ('/r', kind, '', kc.CATEGORY.casefold(), 'title')


class RenewingTests(unittest.TestCase):
    def setUp(self):
        unified_index.invalidate()
        self.addCleanup(unified_index.invalidate)

    def test_ttl_renewal_is_not_a_content_change(self):
        unified_index._CACHE[key('movies')] = (time.monotonic() - 999, {'entries': []})
        unified_index._BUSY.add(key('movies'))
        self.assertFalse(unified_index.renewing('/r', 'movies', kc.CATEGORY))

    def test_soft_invalidate_counts_until_rebuilt(self):
        unified_index._CACHE[key('movies')] = (time.monotonic(), {'entries': []})
        unified_index.invalidate(soft=True)
        self.assertTrue(unified_index.renewing('/r', 'movies', kc.CATEGORY))
        unified_index._BUSY.add(key('movies'))
        self.assertTrue(unified_index.renewing('/r', 'movies', kc.CATEGORY))
        unified_index._CACHE[key('movies')] = (time.monotonic(), {'entries': []})
        unified_index._BUSY.discard(key('movies'))
        self.assertFalse(unified_index.renewing('/r', 'movies', kc.CATEGORY))


class KeepWithRealIndexTests(unittest.TestCase):
    """Wie am Mac: die Index-TTL (45 s) ist kürzer als die der Kinderecke (120 s), jede Prüfung trifft einen veralteten Index."""
    def setUp(self):
        unified_index.invalidate(); kc.invalidate()
        self.addCleanup(unified_index.invalidate); self.addCleanup(kc.invalidate); self.addCleanup(kc._BUILDING.clear)
        self.builds = 0

    def page(self, root, db, kind, **kw):
        def builder():
            self.builds += 1
            return {'entries': [{'title': 'Bluey', 'year': 2018, 'offers': [{'source': 'mediatheken', 'id': 'w1'}]}], 'pending': []}
        return unified_index._cached(key(kind), builder)

    def refresh(self):
        value = {'movies': [], 'series': [], 'pending': False}
        with mock.patch.object(kc, 'build', return_value=value) as build, mock.patch('diagnostics.event'):
            kc._refresh('/r', None, None, True, self.page)
        return build.call_count

    def test_unchanged_list_is_kept_while_the_index_renews(self):
        with mock.patch.object(unified_index, 'TTL', 0.0):
            self.assertEqual(self.refresh(), 1)
            for _ in range(3):
                kc._CACHE['/r'] = (time.monotonic() - 500, kc._CACHE['/r'][1])
                time.sleep(0.05)
                self.assertEqual(self.refresh(), 0)
        self.assertEqual(kc.KEPT['/r'], 3)
        self.assertGreater(self.builds, 2)          # der Index wurde dabei wirklich erneuert

    def test_show_memo_outlives_keep(self):
        self.assertGreater(kc.SHOW_MEMO_TTL, kc.KEEP_MAX)


class NamesakeLengthTests(unittest.TestCase):
    def src(self, minutes):
        return {'duration': minutes * 60, 'timestamp': 1795100000, 'title': 'x', 'topic': 'Arena'}

    def test_episodes_longer_or_shorter_than_clips_stay_namesake(self):
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, self.src(26), 'Arena', 12, median=300))   # Made in Germany
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, self.src(5), 'Arena', 12, median=2700))   # Happiness
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, self.src(46), 'Arena', 12, median=400))   # Blood

    def test_long_documentary_far_above_the_median_stays_open(self):
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA}, self.src(95), 'Arena', 12, median=600))  # Panorama
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA}, self.src(89), 'Arena', 12, median=1500))  # History
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, self.src(78), 'Arena', 12, median=4200))   # Arena selbst


if __name__ == '__main__':
    unittest.main()
