"""0.6.277 – BEFUND-06276 P1: Schutzfall Informationssender nach Anteil; ein fremder Kurzspot (ORF „Information im
öffentlichen Interesse“, 1 min) hebt den Schutz nicht mehr auf."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
from test_v06263 import Base as CatalogBase, offer  # noqa: E402


def recht(n, channel='PHOENIX', duration=2700, topic='Alles, was Recht ist'):
    return [offer('Recht %d' % i, topic, channel, 'r%d%s' % (i, channel), duration) for i in n]


class InfoShare(CatalogBase):
    def show_key(self, title):
        return self.c.execute('SELECT show_key FROM works WHERE title=?', (title,)).fetchone()[0]

    def test_foreign_short_spot_ignored(self):
        catalog.ingest(self.c, recht(range(1, 21)) + [offer('Information im öffentlichen Interesse', 'Alles was Recht ist',
                                                              'ORF', 'orf1', 60)])
        self.assertEqual(self.show_key('Recht 1'), self.show_key('Information im öffentlichen Interesse'))
        self.assertTrue(catalog.few_info_only(self.c, self.show_key('Recht 1')))
        self.as_series('identified')
        self.give('Recht 1', ['Drama', 'Komödie'], 'IMDb Offline')
        self.give('Recht 2', ['Drama', 'Komödie'], catalog.FEW_SOURCE)          # Stand 0.6.276 auf Björns Kopie
        stats = {}
        catalog.backfill_genres(self.c, None, stats=stats)
        self.assertEqual(stats.get('few_fiction_info_undo'), 1)
        self.assertEqual(self.genres('Recht 2'), set())
        self.assertEqual(self.genres('Recht 5'), set())
        self.assertEqual(self.genres('Recht 1'), {'Drama', 'Komödie'})

    def test_foreign_full_episodes_keep_rule(self):
        catalog.ingest(self.c, recht(range(1, 7)) + recht(range(7, 10), channel='ORF'))   # 3 von 9 lange ORF-Folgen
        self.assertFalse(catalog.few_info_only(self.c, self.show_key('Recht 1')))

    def test_share_threshold(self):
        catalog.ingest(self.c, recht(range(1, 20)) + recht([20], channel='ARD'))          # 19 von 20 = 95 %
        self.assertTrue(catalog.few_info_only(self.c, self.show_key('Recht 1')))

    def test_only_short_offers_count_all(self):
        catalog.ingest(self.c, recht(range(1, 3), duration=60) + recht([3], channel='ORF', duration=60))
        self.assertFalse(catalog.few_info_only(self.c, self.show_key('Recht 1')))


if __name__ == '__main__':
    unittest.main()
