"""0.6.304 – BEFUND-06303 (Mac 8.12.): H1 Teil 1 und Teil 2 galten in 0.6.303 als gleicher Titel (Sperre schwächer); Trenn-Vorschau
zerlegte dieselbe Folge bei „&“/„und“, Apostroph und „Sendungsname: Titel“/„Sendungsname (7) – Titel“; H2 der TMDB/TVDB-Lauf brach beim
ersten Netzfehler ganz ab."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import http.client
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import metadata  # noqa: E402
import tvdb  # noqa: E402
import test_v06282  # noqa: E402


def same(a, b, show):
    return catalog._offer_titles_same(metadata.episode_title(a, show), metadata.episode_title(b, show), show)


class TitlesSame(unittest.TestCase):
    def test_parts_differ(self):
        for a, b, show in [('Abenteuer Neuseeland - Teil 1', 'Abenteuer Neuseeland - Teil 2', 'Expedition'),
                           ('Mord am See (1/2)', 'Mord am See (2/2)', 'Der Krimi'),
                           ('Wer wir sind (1) (S16/E04)', 'Wer wir sind (2) (S16/E04)', 'Der Bergdoktor')]:
            self.assertFalse(same(a, b, show), (a, b))

    def test_part_against_unnumbered_or_counter(self):
        for a, b, show in [('Mord am See (1/2)', 'Mord am See', 'Der Krimi'), ('Canasta (19) – AD', 'Canasta (20)', 'Nord bei Nordwest'),
                           ('Stagione 1 (2/6) - Trigger', 'Staffel 1 (2/6) - Trigger', 'Hungry'),
                           ('Sperma (12/12) - Staffel 2', 'Sperma - Staffel 2 (S02/E12)', 'BLOCKBUSTAZ')]:
            self.assertTrue(same(a, b, show), (a, b))

    def test_spellings(self):
        for a, b, show in [('Welterbe zwischen Albula & Bernina', 'Welterbe zwischen Albula und Bernina', 'Eisenbahn-Romantik'),
                           ('Maschinen, Modelle & Module', 'Maschinen, Modelle und Module', 'Eisenbahn-Romantik'),
                           ("Mach's gut, Eliane", 'Machs gut Eliane', 'Fertig lustig'),
                           ('Daheim in den Bergen: Brüder', 'Daheim in den Bergen (7) – Brüder', 'Daheim in den Bergen')]:
            self.assertTrue(same(a, b, show), (a, b))
        self.assertFalse(same('Albula & Bernina', 'Albula und Gotthard', 'Eisenbahn-Romantik'))


class NetworkErrors(test_v06282.DbEpisodes):
    def setUp(self):
        super().setUp()
        self.svc.DB_RETRY_WAIT = 0

    def test_single_error_retried(self):
        fails = {'n': 0}

        def flaky(provider, ref):
            if provider == 'TVDB' and not fails['n']:
                fails['n'] += 1
                raise http.client.RemoteDisconnected('Remote end closed connection without response')
            return self.fetch(provider, ref)
        out = self.svc.db_episodes_hourly(force=True, fetch=flaky, find=self.find)
        self.assertNotIn('stopped', out)
        self.assertEqual(out['shows'], 2)
        self.assertNotIn('network_skipped', out)

    def test_persistent_error_skips_show(self):
        def tvdb_down(provider, ref):
            if provider == 'TVDB':
                raise ConnectionResetError('Verbindung zurückgesetzt')
            return self.fetch(provider, ref)
        out = self.svc.db_episodes_hourly(force=True, fetch=tvdb_down, find=self.find)
        self.assertNotIn('stopped', out)
        self.assertEqual((out['shows'], out['network_skipped']), (1, 1))
        with self.db() as c:
            self.assertNotIn('TVDB:4711', catalog.get_state(c, 'db_episode_checked', {}))

    def test_network_gone_ends_run(self):
        self.svc.DB_NET_FAILS = 2
        def down(provider, ref):
            raise TimeoutError('timed out')
        out = self.svc.db_episodes_hourly(force=True, fetch=down, find=self.find)
        self.assertIn('stopped', out)
        self.assertEqual(out['shows'], 0)

    def test_quota_not_retried(self):
        calls = []
        def fetch429(provider, ref):
            calls.append(provider)
            raise tvdb.TVDBError(429)
        out = self.svc.db_episodes_hourly(force=True, fetch=fetch429, find=self.find)
        self.assertIn('stopped', out)
        self.assertEqual(len(calls), 1)

    def test_transient_classification(self):
        self.assertTrue(catalog_service._transient(TimeoutError()))
        self.assertTrue(catalog_service._transient(ValueError('Dienst antwortet mit HTTP 503')))
        self.assertFalse(catalog_service._transient(tvdb.TVDBError(429)))
        self.assertFalse(catalog_service._transient(ValueError('HTTP 401')))


if __name__ == '__main__':
    unittest.main()
