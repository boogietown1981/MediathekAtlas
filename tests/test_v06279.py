"""0.6.279 (gesammelt) – Code-Review 0.6.252 D2: die Weiterleitungen der Anbieter-Abgleichmodule einmal in
portal_enrichment.bind statt 14 wortgleicher Kopien; S3 Seitenschlüssel; Folgen-Warteschlange mit Ruhezuständen
(Probe 2.12.: 78.372 von 122.407 Einträgen kreisten ab 3 Versuchen)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import importlib
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import portal_enrichment  # noqa: E402

MODS = ('crunchyroll', 'dailyme', 'dmax', 'filmfriend', 'joyn', 'justwatch', 'plex', 'pluto', 'rakuten', 'redbulltv',
        'rtlplus', 'servustv', 'toggo', 'youtube')


class EnrichmentBind(unittest.TestCase):
    def test_every_module_has_the_interface(self):
        for name in MODS:
            mod = importlib.import_module(name + '_enrichment')
            self.assertIs(mod.UNCHECKED, portal_enrichment.UNCHECKED)
            for fn in ('cached', 'all_cached', 'enrich', 'pending', 'metrics', 'loop'):
                self.assertEqual(getattr(mod, fn).__module__, mod.__name__, (name, fn))
            self.assertEqual(str(inspect.signature(mod.enrich)), '(root, item_id, settings, *, lookup=None, now=None, force=False)')
            self.assertEqual(str(inspect.signature(mod.loop)), '(root, settings, slots, stop, *, gap=6.0, idle=1800.0)')

    def test_calls_reach_engine_with_own_spec(self):
        for name in MODS:
            mod = importlib.import_module(name + '_enrichment')
            with mock.patch.object(portal_enrichment, 'enrich', return_value='x') as enrich, \
                    mock.patch.object(portal_enrichment, 'pending', return_value=[]) as pending, \
                    mock.patch.object(portal_enrichment, 'loop', return_value=None) as loop:
                self.assertEqual(mod.enrich('/r', 'i', {}, force=True), 'x')
                enrich.assert_called_once_with(mod.SPEC, '/r', 'i', {}, lookup=None, now=None, force=True)
                mod.pending('/r', 5)
                pending.assert_called_once_with(mod.SPEC, '/r', 5, None)
                mod.loop('/r', {}, 1, None, gap=1.0)
                loop.assert_called_once_with(mod.SPEC, '/r', {}, 1, None, gap=1.0, idle=1800.0)

    def test_pluto_keeps_extra_helpers(self):
        import pluto_enrichment
        self.assertTrue(callable(pluto_enrichment._conn) and callable(pluto_enrichment.subject))


class TokenCompare(unittest.TestCase):
    """Code-Review S3: Seitenschlüssel überall zeitkonstant (secrets.compare_digest), kein ==/!= mehr."""
    def test_no_plain_token_compare(self):
        import re
        src = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertFalse(re.search(r"[!=]=\s*TOKEN\b|TOKEN\s*[!=]=", src))
        self.assertIn('def token_ok(value):', src)


sys.path.insert(0, str(ROOT / 'tests'))
import json  # noqa: E402
import time  # noqa: E402
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import test_v0530  # noqa: E402


def fake_archive(with_episodes):
    return type('Offline', (), {'updated': 1, 'episode_evidence':
                                lambda self, *a: {'candidates': [], 'series_with_episodes': with_episodes}})()


class EpisodeRest(test_v0530.EpisodeWorkerTests):
    """„Sendung erkannt, keine DB-Folge“ und „Folgen passen nicht“ statt endlosem Kreisen; das Werk bleibt erkannt."""
    def prepare(self, attempts, provider=None):
        with self.db() as c:
            if provider:
                m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (self.wid,)).fetchone()[0])
                m.update(provider=provider, reference_id='crid://example/1' if provider.endswith('Mediathek') else m['reference_id'])
                c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), self.wid))
            c.execute("UPDATE episode_queue SET attempts=?,last_outcome='unresolved',next_try=0 WHERE work_id=?", (attempts, self.wid))

    def run_once(self, with_episodes):
        with patch.object(imdb_archive, 'ACTIVE', fake_archive(with_episodes)):
            self.assertTrue(self.svc.metadata_once('episode'))
        return self.data()

    def test_first_tries_stay_unresolved(self):
        self.prepare(1)
        state, meta, q = self.run_once(1)
        self.assertEqual(q['last_outcome'], 'unresolved')
        self.assertEqual(state, 'identified')

    def test_db_with_episodes_rests_as_mismatch(self):
        self.prepare(2)
        state, meta, q = self.run_once(1)
        self.assertEqual(q['last_outcome'], 'episodes_mismatch')
        self.assertGreater(q['next_try'], time.time() + 89 * 86400)
        self.assertEqual(state, 'identified');self.assertFalse(meta.get('episode_verified'))
        self.assertEqual(self.svc.episode_unresolved, 1)

    def test_db_without_episodes_is_sendung_only(self):
        self.prepare(2, provider='IMDb Offline')
        state, meta, q = self.run_once(0)
        self.assertEqual(q['last_outcome'], 'sendung_only')
        self.assertGreater(q['next_try'], time.time() + 300 * 86400)
        self.assertEqual(state, 'identified');self.assertFalse(meta.get('episode_verified'))

    def test_tmdb_identity_without_imdb_episodes_is_mismatch(self):
        # 0.6.280 (Mac-Befund 0.6.279 H2): fehlende IMDb-Folgen belegen bei einer TMDB-/TVDB-Kennung nichts
        self.prepare(2)
        state, meta, q = self.run_once(0)
        self.assertEqual(q['last_outcome'], 'episodes_mismatch')

    def test_sender_identity_is_sendung_only_even_if_imdb_has_episodes(self):
        self.prepare(2, provider='ARD Mediathek')
        _, meta, q = self.run_once(1)
        self.assertEqual(q['last_outcome'], 'sendung_only')
        self.assertFalse(meta.get('episode_verified'))


class EpisodeRestRules(unittest.TestCase):
    def setUp(self):
        import sqlite3
        import tempfile
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.c = sqlite3.connect(Path(tmp.name) / 'c.db');self.c.row_factory = sqlite3.Row;self.addCleanup(self.c.close)
        catalog.initialize(self.c)
        self.ids = []

    def work(self, i, provider, ref, outcome, attempts=3, updated=1.0, next_try=None, show='show-a'):
        wid = 'w%02d' % i
        meta = {'title': 'Magazin', 'kind': 'series', 'provider': provider, 'reference_id': ref, 'episode_verified': False}
        self.c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state) VALUES(?,?,?,?,?,?,0,'identified')",
                       (wid, 'Magazin', 'series', None, show, json.dumps(meta)))
        self.c.execute('INSERT OR REPLACE INTO episode_queue(work_id,next_try,attempts,last_outcome,updated) VALUES(?,?,?,?,?)',
                       (wid, time.time() + 300 * 86400 if next_try is None else next_try, attempts, outcome, updated))
        return wid

    def test_new_episode_inherits_rest_of_its_sendung(self):
        for i in range(3):
            self.work(i, 'ARD Mediathek', 'crid://x', 'sendung_only')
        new = self.work(9, 'ARD Mediathek', 'crid://x', 'pending', attempts=0, next_try=0)
        meta = {'provider': 'ARD Mediathek', 'reference_id': 'crid://x'}
        self.assertEqual(catalog.episode_rest(self.c, new, 'show-a', meta, False)[0], 'sendung_only')
        self.assertIsNone(catalog.episode_rest(self.c, new, 'show-b', meta, False))       # andere Sendung: wie bisher

    def test_mismatch_never_inherited(self):
        for i in range(3):
            self.work(i, 'TVDB', '77', 'episodes_mismatch')
        new = self.work(9, 'TVDB', '77', 'pending', attempts=0, next_try=0)
        self.assertIsNone(catalog.episode_rest(self.c, new, 'show-a', {'provider': 'TVDB', 'reference_id': '77'}, False))

    def test_archive_recheck_skips_mismatch_and_sender_rest(self):
        mismatch = self.work(1, 'TVDB', '77', 'episodes_mismatch', show='s1')
        sender = self.work(2, 'ARD Mediathek', 'crid://x', 'sendung_only', show='s2')
        imdb_a = self.work(3, 'IMDb Offline', 'tt5', 'sendung_only', show='s3')
        imdb_b = self.work(4, 'IMDb Offline', 'tt5', 'sendung_only', show='s3')
        ids = catalog.archive_recheck_ids(self.c, 100.0)
        self.assertEqual(ids, [imdb_a])                       # ein Vertreter je IMDb-Sendung
        self.assertNotIn(mismatch, ids);self.assertNotIn(sender, ids);self.assertNotIn(imdb_b, ids)

    def test_release_when_imdb_lists_episodes_but_not_for_sender_identity(self):
        a = self.work(1, 'IMDb Offline', 'tt5', 'sendung_only', show='s3')
        b = self.work(2, 'ARD Mediathek', 'crid://x', 'sendung_only', show='s2')
        self.assertEqual(catalog.release_no_episode_siblings(self.c, 's3', 'IMDb Offline', 'tt5'), 1)
        self.assertEqual(catalog.release_no_episode_siblings(self.c, 's2', 'ARD Mediathek', 'crid://x'), 0)
        due = dict(self.c.execute('SELECT work_id,next_try FROM episode_queue').fetchall())
        self.assertLess(due[a], time.time() + 60);self.assertGreater(due[b], time.time() + 86400)

    def test_counts(self):
        self.work(1, 'TVDB', '77', 'episodes_mismatch');self.work(2, 'ARD Mediathek', 'c', 'sendung_only')
        self.assertEqual(catalog.episode_rest_counts(self.c), {'sendung_only': 1, 'episodes_mismatch': 1})


class NoOfferRest(EpisodeRestRules):
    """N2 (Diagnose 0.6.266 M4): fällige Einträge ohne aktives Angebot ruhen als 'no_offer' und kommen mit dem Angebot zurück."""
    def offer(self, wid, active):
        self.c.execute('INSERT OR REPLACE INTO offers VALUES(?,?,?,?,?,?,?)', ('o-' + wid, wid, '{}', None, 1, 0, active))

    def test_park_and_return(self):
        now = time.time()
        gone = self.work(1, 'TVDB', '1', 'unresolved', next_try=0);self.offer(gone, 0)
        live = self.work(2, 'TVDB', '1', 'pending', next_try=0);self.offer(live, 1)
        rest = self.work(3, 'TVDB', '1', 'sendung_only');self.offer(rest, 0)      # ruht schon: bleibt unberührt
        out = catalog.episode_queue_offers(self.c, now)
        self.assertEqual(out, {'episode_queue_parked': 1, 'episode_queue_back': 0})
        q = {r[0]: (r[1], r[2]) for r in self.c.execute('SELECT work_id,last_outcome,next_try FROM episode_queue')}
        self.assertEqual(q[gone][0], 'no_offer');self.assertGreater(q[gone][1], now + 300 * 86400)
        self.assertEqual(q[live], ('pending', 0));self.assertEqual(q[rest][0], 'sendung_only')
        # nicht mehr in „fällig“ und als Ruhegrund sichtbar
        self.assertEqual(catalog.episode_queue_overview(self.c, now)['waiting'].get('no_offer'), 1)
        # Angebot kommt zurück (Import): wieder fällig
        self.c.execute("UPDATE offers SET active=1 WHERE work_id=?", (gone,))
        self.assertEqual(catalog.episode_queue_offers(self.c, now + 5)['episode_queue_back'], 1)
        self.assertLessEqual(self.c.execute('SELECT next_try FROM episode_queue WHERE work_id=?', (gone,)).fetchone()[0], now + 5)

    def test_ingest_brings_entry_back(self):
        row = {'title': 'Folge 1', 'topic': 'Servicezeit', 'description': '', 'duration': 1800, 'channel': 'WDR',
               'url_video': 'https://example.org/1.mp4'}
        catalog.ingest(self.c, [row], seen=100)
        wid = self.c.execute('SELECT work_id FROM offers').fetchone()[0]
        self.c.execute('UPDATE offers SET active=0')
        far = time.time() + 300 * 86400
        self.c.execute("INSERT OR REPLACE INTO episode_queue VALUES(?,?,0,'no_offer',0)", (wid, far))
        catalog.ingest(self.c, [row], seen=200)                            # Angebot wieder in einer Quelle
        self.assertEqual(self.c.execute('SELECT next_try FROM episode_queue WHERE work_id=?', (wid,)).fetchone()[0], 200)

    def test_finish_snapshot_parks(self):
        gone = self.work(1, 'TVDB', '1', 'pending', next_try=0);self.offer(gone, 1)
        out = catalog.finish_snapshot(self.c, time.time(), {})             # Angebot nicht mehr in der Liste: entfällt
        self.assertEqual((out['removed'], out['episode_queue_parked']), (1, 1))
        self.assertEqual(self.c.execute('SELECT last_outcome FROM episode_queue').fetchone()[0], 'no_offer')


if __name__ == '__main__':
    unittest.main()
