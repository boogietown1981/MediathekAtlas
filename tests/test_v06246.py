"""0.6.246 – probe_06245_erkennung: DW-Beiträge „Deutschland“ (7–17 min) standen als IMDb tt4445154 „Deutschland 83“ (Folgen
42 min), weil das Archiv „Deutschland“ als Kurznamen führt. Ein Sendername, der nur der Anfang des IMDb-Titels ist, gilt nur bei
passender Laufzeit; vorhandene Fehlzuordnungen werden einmal neu erkannt."""
# 0.6.257: Einzelaufruf ohne echten Startordner
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import sqlite3
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import test_v0675 as base  # noqa: E402

STAMP = 1782086400
D83 = {'primaryTitle': 'Deutschland 83', 'originalTitle': 'Deutschland 83', 'runtimeMinutes': 42}


class Rule(unittest.TestCase):
    def test_short_name_needs_fitting_runtime(self):
        f = imdb_archive.short_name_contradiction
        self.assertTrue(f('Deutschland', D83, 994))                 # DW-Beitrag 16 min
        self.assertTrue(f('Deutschland', D83, 7164))                # SRF-Reise 2 h
        self.assertFalse(f('Deutschland', D83, 2600))               # Laufzeit passt – bleibt
        self.assertFalse(f('Deutschland 83', D83, 994))             # voller Titel – andere Regeln
        self.assertFalse(f('Deutsch', D83, 994))                    # kein Wortanfang
        self.assertFalse(f('Deutschland', dict(D83, runtimeMinutes=None), 994))   # ohne Laufzeit nichts
        self.assertFalse(f('Deutschland', D83, 0))
        self.assertFalse(f('Die Dasslers', {'primaryTitle': 'Rivals Forever - The Sneaker Battle', 'originalTitle': 'Die Dasslers',
                                            'runtimeMinutes': 174}, 5326))          # Originaltitel gleich
        # 0.6.247 (BEFUND-06246): Untertitel derselben Sendung bleiben – nur ein Nummern-Zusatz ist ein anderes Werk
        for name, title, minutes, dur in (('Terra X', 'Terra X - Rätsel alter Weltkulturen', 43, 21),
                                          ('Deville', 'Deville Late Night', 30, 105),
                                          ('Einsame Herzen', 'Einsame Herzen (Lonely Hearts)', 25, 60),
                                          ('krass nass!', 'krass nass! Die Tigerenten-Club-Sommerspiele', 25, 39)):
            self.assertFalse(f(name, {'primaryTitle': title, 'originalTitle': title, 'runtimeMinutes': minutes}, dur), name)


class Archive(base.Base):
    def setUp(self):
        extra = ['tt4445154\ttvMiniSeries\tDeutschland 83\tDeutschland 83\t0\t2015\t2015\t42\tDrama',
                 'tt4445155\ttvEpisode\tQuantum Jump\tQuantum Jump\t0\t2015\t\\N\t42\tDrama']
        original = base.rows

        def rows():
            data = original()
            data['basics'] = data['basics'] + extra
            data['episode'] = data['episode'] + ['tt4445155\ttt4445154\t1\t1']
            data['akas'] = data['akas'] + ['tt4445154\t2\tDeutschland\tXWW\ten\t\\N\t\\N\t0']
            return data
        with mock.patch.object(base, 'rows', rows):
            super().setUp()

    def cands(self, duration):
        src = {'title': 'Nazi-Kartei mit dunklen Familiengeheimnissen', 'topic': 'Deutschland', 'duration': duration,
               'timestamp': STAMP, 'channel': 'DW'}
        meta = {**catalog.seed(src), 'kind': 'series', 'title': 'Deutschland'}
        return meta, [x for x in self.archive.candidates(src, meta) if x['reference_id'] == 'tt4445154']

    def test_dw_clip_not_deutschland_83(self):
        meta, cands = self.cands(1023)
        self.assertEqual(len(cands), 1)                               # Kurzname gefunden …
        self.assertTrue(cands[0]['identity_contradicted'])            # … aber nicht genommen
        self.assertIsNone(matching.choose(meta, cands, work_only=True))

    def test_fitting_runtime_unchanged(self):
        meta, cands = self.cands(2540)
        self.assertFalse(cands[0].get('identity_contradicted'))

    def test_existing_reseeded_once(self):
        c = sqlite3.connect(':memory:', check_same_thread=False);c.row_factory = sqlite3.Row;catalog.initialize(c)
        catalog.ingest(c, [{'title': 'Beitrag %d' % i, 'topic': 'Deutschland', 'duration': d, 'channel': 'DW',
                            'description': 'x' * 60 + str(i), 'url_video': 'https://example.org/dw%d.mp4' % i, 'timestamp': STAMP}
                           for i, d in enumerate((994, 843, 2600))])
        ids = [r[0] for r in c.execute('SELECT id FROM works ORDER BY id')]
        for wid in ids:
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
            m.update(kind='series', title='Deutschland', provider='IMDb Offline', reference_id='tt4445154', year=2015, episode_verified=False)
            c.execute("UPDATE works SET kind='series',state='identified',meta=? WHERE id=?", (json.dumps(m), wid))

        class Ctx:
            def __enter__(self_):return c
            def __exit__(self_, *a):c.commit()
        svc = catalog_service.Service(lambda: Ctx(), lambda: {}, threading.Event(), None)
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertEqual(svc.reseed_short_name_series(), 2)
            self.assertIsNone(svc.reseed_short_name_series())            # nur einmal
        rows = {r['id']: r for r in c.execute("SELECT id,state,json_extract(meta,'$.reference_id') ref,json_extract(meta,'$.reason') why FROM works")}
        by_dur = {json.loads(c.execute('SELECT payload FROM offers WHERE work_id=?', (w,)).fetchone()[0])['duration']: rows[w] for w in ids}
        self.assertEqual(by_dur[994]['state'], 'pending')
        self.assertEqual((by_dur[843]['state'], by_dur[843]['ref']), ('pending', None))
        self.assertIn('Kurzname', by_dur[843]['why'])
        self.assertEqual(by_dur[2600]['state'], 'identified')               # Laufzeit passt
        self.assertTrue(catalog.get_state(c, 'short_name_v06248', False))
        c.close()

    def test_identity_with_confirmed_episode_untouched(self):
        """Terra X: 29 bestätigte Folgen unter tt0382491 – die Kennung bleibt für alle Werke."""
        c = sqlite3.connect(':memory:', check_same_thread=False);c.row_factory = sqlite3.Row;catalog.initialize(c)
        catalog.ingest(c, [{'title': 'Beitrag %d' % i, 'topic': 'Deutschland', 'duration': 900, 'channel': 'DW',
                            'description': 'x' * 60 + str(i), 'url_video': 'https://example.org/k%d.mp4' % i, 'timestamp': STAMP}
                           for i in range(3)])
        for n, (wid,) in enumerate(c.execute('SELECT id FROM works ORDER BY id').fetchall()):
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
            m.update(kind='series', title='Deutschland', provider='IMDb Offline', reference_id='tt4445154', episode_verified=(n == 0))
            c.execute("UPDATE works SET kind='series',state='identified',meta=? WHERE id=?", (json.dumps(m), wid))
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            self.assertEqual(catalog.reseed_short_name_series(c)[0], 0)
        c.close()

    def test_without_archive_nothing(self):
        c = sqlite3.connect(':memory:');catalog.initialize(c)
        with mock.patch.object(imdb_archive, 'ACTIVE', None):
            self.assertEqual(catalog.reseed_short_name_series(c), (0, [], None))
        c.close()


class KeychainPrompt(unittest.TestCase):
    """Björn 1.12. 19:04 (0.6.245): „security möchte die Zugriffsrechte des Objekts ‚192.168.1.14 (MediathekAtlas)‘ ändern“ –
    danach „Zugangsdaten konnten nicht im Schlüsselbund gespeichert werden“."""
    def setUp(self):
        import netshares
        self.ns = netshares
        for p in (mock.patch.object(netshares, 'PLATFORM', 'darwin'), mock.patch('diagnostics.register_secrets')):
            p.start();self.addCleanup(p.stop)
        netshares.trace_reset()

    def runner(self, present=True, delete=0, add=(1, 'quit: returned 1'), stored=True, smb=(0, 'Share  Type\n-----\nMovie  Disk\n')):
        """Schlüsselbund mit Zustand: find 0/44 je nach Eintrag, delete löscht (rc 0) oder nicht, „security -i“ legt an
        (stored) und antwortet wie macOS mit „quit: returned 1“ (0.6.248, Diagnose Björn 0.6.247)."""
        calls = []
        box = {'present': present}

        def run(args, input=None, capture_output=True, text=True, timeout=None):
            calls.append((args, input, timeout))
            from types import SimpleNamespace as NS
            if args[0] == 'smbutil':return NS(returncode=smb[0], stdout=smb[1] if not smb[0] else '', stderr=smb[1] if smb[0] else '')
            if args[1] == 'find-internet-password':return NS(returncode=0 if box['present'] else 44, stdout='', stderr='')
            if args[1] == 'delete-internet-password':
                if not delete:box['present'] = False
                return NS(returncode=delete, stdout='', stderr='')
            if stored:box['present'] = True
            return NS(returncode=add[0], stdout='', stderr=add[1])
        run.calls = calls
        return run

    def test_new_entry_without_update_flag(self):
        run = self.runner(present=False)
        self.assertTrue(self.ns.save_login('192.168.1.14', 'itso-adm', 'geheim', runner=run))
        self.assertEqual([c[0][1] for c in run.calls], ['find-internet-password', '-i', 'find-internet-password'])
        stdin = run.calls[1][1]
        self.assertNotIn('"-U"', stdin)
        self.assertEqual(run.calls[1][2], self.ns.KEYCHAIN_SECONDS)          # Zeit für die macOS-Abfrage
        self.assertFalse(any('geheim' in ' '.join(c[0]) for c in run.calls))

    def test_existing_entry_replaced_not_rewritten(self):
        run = self.runner()
        self.assertTrue(self.ns.save_login('192.168.1.14', 'itso-adm', 'geheim', runner=run))
        self.assertEqual([c[0][1] for c in run.calls], ['find-internet-password', 'delete-internet-password', '-i', 'find-internet-password'])
        self.assertEqual(run.calls[1][0][2:], ['-a', 'itso-adm', '-s', '192.168.1.14', '-r', 'smb '])
        self.assertEqual(self.ns.trace()['keychain']['replaced'], True)
        self.assertEqual(self.ns.trace()['keychain']['message'], '')          # „quit: returned 1“ ist kein Fehler

    def test_bjoern_quit_returned_1_counts_as_saved(self):
        """0.6.248: Diagnose 0.6.247 – 8 × saved false, „quit: returned 1“, obwohl der Eintrag gespeichert war."""
        run = self.runner(add=(1, 'quit: returned 1'))
        self.assertTrue(self.ns.save_login('ITSO-Home.local', 'itso-adm', 'geheim', runner=run))
        self.assertTrue(self.ns.trace()['keychain']['saved'])

    def test_old_entry_kept_when_replacing_fails(self):
        run = self.runner(delete=1, stored=False, add=(0, 'SecKeychainItemCreateFromContent: The specified item already exists in the keychain.'))
        self.assertFalse(self.ns.save_login('192.168.1.14', 'itso-adm', 'geheim', runner=run))     # weiter mit altem Eintrag
        self.assertTrue(self.ns.trace()['keychain']['kept_old'])

    def test_nothing_stored_is_an_error_with_hint(self):
        run = self.runner(present=False, stored=False, add=(0, 'security: SecKeychainItemCreateFromContent: User interaction is not allowed.'))
        with self.assertRaisesRegex(self.ns.ShareError, 'Anmeldepasswort des Macs'):
            self.ns.save_login('192.168.1.14', 'itso-adm', 'geheim', runner=run)
        self.assertFalse(self.ns.trace()['keychain']['saved'])

    def test_dns_sd_address(self):
        text = ('DATE: ---Tue 01 Dec 2026---\n19:00:00.000  ...STARTING...\nTimestamp     A/R  Flags         IF  Hostname   Address   TTL\n'
                '19:00:00.100  Add  40000002      14  ITSO-Home.local.  FE80:0000:0000:0000:0211:32FF:FE00:0001%en0  120\n'
                '19:00:00.101  Add  40000002      14  ITSO-Home.local.  192.168.1.14                           120\n')
        self.assertEqual(self.ns.parse_addr(text, 'ITSO-Home.local'), '192.168.1.14')
        self.assertEqual(self.ns.parse_addr('', 'ITSO-Home.local'), '')

    def post_list(self, run, body):
        import server
        import diagnostics
        events, sent = [], []
        with mock.patch.object(self.ns, 'reachable', return_value=True), mock.patch.object(self.ns, '_check_reachable', return_value=None), \
                mock.patch.object(self.ns.subprocess, 'run', side_effect=run), \
                mock.patch.object(diagnostics, 'event', side_effect=lambda name, **f: events.append((name, f))):
            handler = mock.Mock(send=lambda body, status=200: sent.append((status, body)))
            server.post_netshares_list(handler, '/api/netshares-list', body)
        return sent[0], [e for e in events if e[0].startswith('netshare_')][0]

    def test_failure_is_logged_with_steps(self):
        (status, body), (name, fields) = self.post_list(self.runner(present=False, stored=False, smb=(77, 'Authentication error')),
                                                         {'host': '192.168.1.14', 'user': 'itso-adm', 'password': 'pw'})
        self.assertEqual(status, 400)
        self.assertEqual(name, 'netshare_list_failed')
        self.assertIn('Anmeldung abgelehnt', body['error'])
        self.assertIn('Schlüsselbund', body['error'])
        self.assertIn('keychain', fields['steps'])
        self.assertNotIn('pw', json.dumps(fields))

    def test_keychain_failure_does_not_block_listing(self):
        """0.6.248 (Björn 1.12. 19:36, Koordinator): ein gescheitertes Speichern verhindert das Auflisten nie."""
        (status, body), (name, fields) = self.post_list(self.runner(present=False, stored=False),
                                                         {'host': '192.168.1.14', 'user': 'itso-adm', 'password': 'pw'})
        self.assertEqual((status, name, body['shares']), (200, 'netshare_listed', ['Movie']))
        self.assertIn('Schlüsselbund', body['keychain_note'])
        self.assertTrue(fields['keychain_failed'])


from test_v0607_youtube_abos import Fixture, NOW as YNOW  # noqa: E402
import youtube_abos as ab  # noqa: E402


class AboBudgetBigVideo(Fixture):
    """Björn 1.12. 19:07: „My Little Pony Deutsch“ 14 von 30 bei 5,9 von 10 GB – ein großes neuestes Video blockierte alle kleineren."""
    def test_smaller_videos_load_past_a_too_big_one(self):
        def est(v, q='720'):
            return (800 if int(v.get('duration') or 0) == 457 else 300) * 1000 ** 2
        mock.patch.object(ab, 'estimate', est).start()
        abo = ab.add(self.root, {'url': '@Kinderkanal', 'mode': 'new', 'start_count': 5, 'budget_gb': 1}, now=YNOW)
        ab.check(self.root, abo, now=YNOW, request=self.api)
        rows = [r for r in self.videos(abo).values() if r['state'] != 'old']
        big = [r for r in rows if r['duration'] == 457]
        small_queued = [r for r in rows if r['state'] == 'queued' and r['duration'] != 457]
        self.assertEqual(len(small_queued), 3, rows)                    # 3 × 0,3 GB passen ins Budget von 1 GB
        self.assertEqual((big[0]['state'], big[0]['reason']), ('wanted', ab.BUDGET_REASON))


if __name__ == '__main__':
    unittest.main()
