"""0.6.373 (Air-Diagnose 0.6.366 B1c, Mac BEFUND-06372): „Découverte“ (ARTE) kam über TVDB 266730 zurück und ging über die
ARTE-Geschwister weiter. Sperre auch für diese Kennung – nur Sperre, kein Lauf am Bestand."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import test_v06350  # noqa: E402

TVDB = {'title': 'Découverte', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '266730'}


class Lock(unittest.TestCase):
    def test_tvdb_identity_is_foreign_for_arte_only(self):
        for channel in ('ARTE.DE', 'ARTE.FR', 'arte'):
            self.assertEqual(catalog.foreign_identity(TVDB, channel)['name'], 'Découverte', channel)
        self.assertIsNone(catalog.foreign_identity(TVDB, 'ZDF'))
        self.assertIsNone(catalog.foreign_identity(dict(TVDB, reference_id='2667300'), 'ARTE.DE'))
        self.assertEqual(catalog.without_foreign([TVDB, dict(TVDB, reference_id='1')], 'ARTE.FR'), [dict(TVDB, reference_id='1')])

    def test_no_run_takes_works_with_the_extra_identity(self):
        """Nur Sperre: kein Rücknahme-Lauf fasst Werke über FOREIGN_ALSO an."""
        self.assertFalse(any(catalog.foreign_own(f, TVDB, 'ARTE.DE') for f in catalog.FOREIGN_IDENTITIES))


class Siblings(test_v06350.ArteSiblings):
    def test_tvdb_donor_does_not_pass_the_foreign_identity_on(self):
        with self.db() as c:
            bad = dict(TVDB, season=1, episode=2, episode_verified=True)
            self.add(c, 'Entdeckung', 'ARTE.DE', '888888-002', minutes=40, state='matched', meta=bad, topic='Découverte')
            self.add(c, 'Découverte', 'ARTE.FR', '888888-002', minutes=40, topic='Découverte')
            self.assertEqual(catalog.arte_sibling_plan(c)['adopt'], [])


if __name__ == '__main__':
    unittest.main()
