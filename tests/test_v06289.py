"""0.6.289 – BEFUND-06288 H1: ein Werk mit Angeboten verschiedener Folgentitel (ZDF.reportage: vier Reportagen in einem Werk) wird
nicht über das beste Angebot bestätigt; Fassungen und Angebote ohne eigenen Folgentitel stehen nicht im Weg."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_v06282 import DbEpisodes  # noqa: E402


class MixedOffers(DbEpisodes):
    def extra(self, wid, oid, title, rank=0):
        with self.db() as c:
            c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', (oid, wid, json.dumps(
                {'title': title, 'channel': 'ZDF', 'timestamp': 1700000000, 'duration': 2700, 'topic': 'Die Serie'}), None, rank, 0))

    def test_other_title_blocks(self):
        self.extra('a1', 'o-a1x', 'Eine ganz andere Reportage')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out.get(catalog.MIXED_OFFERS_REASON), 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')
        self.assertEqual(self.state('o-a2')[0], 'matched')

    def test_versions_and_untitled_pass(self):
        self.extra('a1', 'o-a1g', 'Eins (Gebärdensprache)')
        self.extra('a1', 'o-a1n', 'Die Serie')
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertIsNone(out.get(catalog.MIXED_OFFERS_REASON))
        self.assertEqual(self.state('o-a1')[0], 'matched')

    def test_other_episode_title_blocks(self):
        self.extra('a1', 'o-a1z', 'Zwei')                 # andere Folge derselben Liste
        out = self.svc.db_episodes_hourly(force=True, fetch=self.fetch, find=self.find)
        self.assertEqual(out.get(catalog.MIXED_OFFERS_REASON), 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')


if __name__ == '__main__':
    unittest.main()
