"""0.6.385 (Björn 11.12.2026, Vorschlag Verbund Variante A, Stufe 1): Verbund sicher machen, bevor er auf allen Geräten läuft.

- Regel-Stand: jedes Ergebnis trägt die App-Version, die es berechnet hat. Ein Gerät mit älterer Version überstimmt kein
  Ergebnis einer neueren mehr, und dieses System übernimmt Ergebnisse älterer Versionen nicht, sondern sucht selbst.
- Eine hier als fremd bekannte (zurückgenommene) Kennung kommt über den Verbund nicht zurück – auch nicht über ein
  gespeichertes Ergebnis vor der eigenen Suche (mesh_adopt_stored).
- Verschlüsselung: Ereignisdateien mit gemeinsamem Verbund-Schlüssel, erst wenn alle Systeme denselben Schlüssel melden;
  ohne Schlüssel wartet das Lesen, nichts wird übersprungen.
"""
import gzip
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import catalog
import meshjournal
import metadata
import version
from tests.test_v0656_mesh_share import Node, ServiceTests, event_data


class SealTests(unittest.TestCase):
    def tearDown(self):
        meshjournal.set_secrets([])

    def test_roundtrip_wrong_key_and_tampering(self):
        key = meshjournal.new_secret(); other = meshjournal.new_secret()
        data = b'{"a":1}\n' * 1000
        sealed = meshjournal.seal(key, data)
        self.assertTrue(sealed.startswith(meshjournal.SEALED)); self.assertNotIn(b'"a"', sealed)
        self.assertEqual(meshjournal.unseal(sealed, {meshjournal.fingerprint(key): key}), data)
        with self.assertRaises(meshjournal.Locked): meshjournal.unseal(sealed, {meshjournal.fingerprint(other): other})
        broken = bytearray(sealed); broken[60] ^= 1
        with self.assertRaises(ValueError): meshjournal.unseal(bytes(broken), {meshjournal.fingerprint(key): key})
        self.assertEqual(meshjournal.seal(key, b'')[-32:] != b'', True)
        self.assertEqual(meshjournal.unseal(meshjournal.seal(key, b''), {meshjournal.fingerprint(key): key}), b'')

    def test_code_roundtrip(self):
        key = meshjournal.new_secret(); code = meshjournal.show_secret(key)
        self.assertTrue(code.startswith('MAV1-'))
        self.assertEqual(meshjournal.parse_secret(code), key)
        self.assertEqual(meshjournal.parse_secret(' ' + code.lower().replace('-', ' ') + ' '), key)
        self.assertEqual(meshjournal.parse_secret(key.hex()), key)
        for bad in ('', 'MAV1-1234', 'x' * 64, None):self.assertIsNone(meshjournal.parse_secret(bad))


class EncryptedJournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup); self.addCleanup(meshjournal.set_secrets, [])
        self.root = Path(tmp.name) / 'v'; self.root.mkdir(); meshjournal.check_folder(self.root, create=True)
        self.key = meshjournal.new_secret()

    def test_sealed_segment_waits_without_key_and_is_read_with_it(self):
        a = meshjournal.Journal(self.root, 'a' * 32); a.secret = self.key; a.encrypt = True
        a.append('match.result', event_data('01')); a.flush(force=True)
        path = a.dir / 'events-000001.jsonl.gz'
        raw = path.read_bytes()
        self.assertTrue(raw.startswith(meshjournal.SEALED)); self.assertNotIn(b'Film', raw)
        b = meshjournal.Journal(self.root, 'b' * 32)
        meshjournal.set_secrets([])
        events, cursors, invalid = b.read({})
        self.assertEqual((events, invalid), ([], 0)); self.assertEqual(b.waiting, {'a' * 32: 1}); self.assertEqual(b.locked, {'a' * 32: 1})
        self.assertEqual(cursors, {})
        meshjournal.set_secrets([self.key])
        events, cursors, _ = b.read(cursors)
        self.assertEqual([e['data']['work'] for e in events], ['01']); self.assertEqual(b.locked, {})
        # Neustart des Schreibers ohne Schlüssel: Zählung läuft weiter (aus node.json), kein Absturz
        a.heartbeat({}); meshjournal.set_secrets([])
        again = meshjournal.Journal(self.root, 'a' * 32)
        self.assertEqual((again.seq, again.segment), (1, 2))

    def test_plain_journal_unchanged(self):
        a = meshjournal.Journal(self.root, 'a' * 32); a.secret = self.key   # Schlüssel da, aber noch nicht alle Systeme
        a.compress = True; a.append('match.result', event_data('01')); a.flush(force=True)
        raw = (a.dir / 'events-000001.jsonl.gz').read_bytes()
        self.assertIn(b'Film', gzip.decompress(raw))


class OrderTests(unittest.TestCase):
    def test_newer_rules_win_within_tier(self):
        old_matched = meshjournal.order(3, ['TMDB', 'TVDB'], 900, 'b', '0.6.300')
        new_identified = meshjournal.order(2, [], 100, 'a', '0.6.385')
        self.assertGreater(new_identified, old_matched)
        self.assertGreater(meshjournal.order(2, [], 1, 'a', '0.6.300'), meshjournal.order(3, ['TMDB'], 9, 'b', None))
        # Stufen bleiben: manuell vor automatisch, „nichts gefunden“ schlägt kein Ergebnis
        self.assertGreater(meshjournal.order(4, [], 1, 'a', None), meshjournal.order(3, [], 1, 'b', '9.9.999'))
        self.assertLess(meshjournal.order(1, ['TMDB', 'TVDB', 'OMDb'], 9, 'a', '9.9.999'), meshjournal.order(2, [], 1, 'b', None))
        # gleiche Version: wie bisher Rang, Anbieter, Zeit
        self.assertGreater(meshjournal.order(3, [], 1, 'a', '0.6.385'), meshjournal.order(2, ['TMDB'], 9, 'b', '0.6.385'))

    def test_stored_rows_before_0385(self):
        self.assertEqual(meshjournal.stored_order((3, 1, 5, 'n')), meshjournal.order(3, ['x'], 5, 'n', None))
        new = meshjournal.order(2, [], 1, 'a', '0.6.385')
        self.assertEqual(meshjournal.stored_order(new), new)
        self.assertGreater(new, meshjournal.stored_order((3, 3, 99, 'z')))

    def test_rules_validation(self):
        e = {'v': 1, 'node': 'n', 'seq': 1, 'hlc': 1, 'type': 'match.result', 'data': dict(event_data(), rules='0.6.385')}
        self.assertTrue(meshjournal.valid_event(e, 'n'))
        e['data']['rules'] = 5; self.assertFalse(meshjournal.valid_event(e, 'n'))
        self.assertEqual(meshjournal.rules_number('kaputt'), 0)


def titles(node):
    with node.db() as c: return {json.loads(r[0]).get('title') for r in c.execute('SELECT meta FROM works')}


def film_offer(url, channel='ARD', title='Spielfilm'):
    return {'title': title, 'channel': channel, 'topic': title, 'description': 'Spielfilm Deutschland, lange Beschreibung',
            'duration': 5400, 'url_video': url}


class ServiceRulesTests(ServiceTests):
    def _shared_film(self, url='https://example.org/r.mp4'):
        for n in (self.a, self.b):
            with n.db() as c: catalog.ingest(c, [film_offer(url)])
        self.join()
        return self._ids(self.a)[0]

    def _publish(self, node, wid, meta, rules):
        with node.db() as c:
            dest = catalog.save_metadata(c, wid, dict(meta, state='auto_matched'), 'matched') or wid
            with patch.object(metadata, 'RULES_REV', rules):
                node.service.mesh_publish(c, 'match.result', wid, dest, 'matched', meta, ['TMDB'])
        node.sync()

    def test_event_carries_rules(self):
        wid = self._shared_film()
        self._publish(self.a, wid, {'title': 'Der Film', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '9'}, metadata.RULES_REV)
        with self.a.db() as c: event = json.loads(c.execute('SELECT payload FROM mesh_results').fetchone()[0])
        self.assertEqual(event['data']['rules'], metadata.RULES_REV)

    def test_result_of_older_version_is_not_adopted(self):
        wid = self._shared_film()
        self._publish(self.a, wid, {'title': 'Alter Treffer', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '9'}, '0.6.300')
        self.b.sync()
        self.assertNotIn('Alter Treffer', titles(self.b))
        self.assertEqual(self.b.service.mesh_saved.get('older_rules'), 1)
        # gemerkt ist es trotzdem – und vor der eigenen Suche wird es nicht übernommen
        with self.b.db() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM mesh_results WHERE work_id=?', (wid,)).fetchone()[0], 1)
            row = c.execute('SELECT * FROM works WHERE id=?', (wid,)).fetchone()
            self.assertFalse(self.b.service.mesh_adopt_stored(c, row))
        # gleiche Version: wird übernommen (bisheriges Verhalten)
        self._publish(self.a, wid, {'title': 'Neuer Treffer', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '10'}, metadata.RULES_REV)
        self.b.sync()
        self.assertIn('Neuer Treffer', titles(self.b))

    def test_older_version_does_not_replace_newer_result(self):
        wid = self._shared_film()
        self._publish(self.a, wid, {'title': 'Neu', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '10'}, metadata.RULES_REV)
        self.b.sync()
        self._publish(self.b, wid, {'title': 'Alt', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '9'}, '0.6.300')
        self.a.sync()
        with self.a.db() as c:
            best = json.loads(c.execute('SELECT payload FROM mesh_results WHERE work_id=?', (wid,)).fetchone()[0])
        self.assertEqual(best['data']['meta']['title'], 'Neu')

    def test_foreign_identity_does_not_come_back_over_the_mesh(self):
        url = 'https://example.org/rev.mp4'
        src = dict(film_offer(url, channel='DW', title='REV'), topic='REV', description='Magazin über Technik, lang genug')
        for n in (self.a, self.b):
            with n.db() as c: catalog.ingest(c, [src])
        self.join(); wid = self._ids(self.a)[0]
        foreign = {'title': 'Rev.', 'kind': 'series', 'year': 2010, 'provider': 'IMDb Offline', 'reference_id': 'tt1588221', 'imdb_id': 'tt1588221'}
        with self.a.db() as c:
            self.assertTrue(catalog.work_foreign_identity(c, wid, foreign))
            with patch.object(metadata, 'RULES_REV', metadata.RULES_REV):
                self.a.service.mesh_publish(c, 'match.result', wid, wid, 'identified', foreign, ['TMDB'])
        self.a.sync(); self.b.sync()
        state, meta = self.b.work(wid)
        self.assertNotEqual(meta.get('reference_id'), 'tt1588221')
        self.assertEqual(self.b.service.mesh_saved.get('foreign_blocked'), 1)
        with self.b.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', (wid,)).fetchone()
            # vor der eigenen Suche: kein „übernommen“ (sonst würde das Werk nie selbst gesucht)
            self.assertFalse(self.b.service.mesh_adopt_stored(c, row))


class ServiceEncryptionTests(ServiceTests):
    def setUp(self):
        super().setUp(); self.addCleanup(meshjournal.set_secrets, [])

    def test_encrypts_only_when_every_system_has_the_key(self):
        key = meshjournal.new_secret().hex()
        self.a.config['mesh_secret'] = key
        self.join()
        st = self.a.service.mesh_status['encryption']
        self.assertTrue(st['key']); self.assertFalse(st['on']); self.assertEqual(len(st['missing']), 1)
        self.b.config['mesh_secret'] = key
        self.join()
        self.assertTrue(self.a.service.mesh_status['encryption']['on']); self.assertTrue(self.b.service.mesh.encrypt)
        wid = None
        for n in (self.a, self.b):
            with n.db() as c: catalog.ingest(c, [film_offer('https://example.org/e.mp4')])
        wid = self._ids(self.a)[0]
        with self.a.db() as c:
            meta = {'title': 'Geheimer Film', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '9'}
            dest = catalog.save_metadata(c, wid, dict(meta, state='auto_matched'), 'matched') or wid
            self.a.service.mesh_publish(c, 'match.result', wid, dest, 'matched', meta, ['TMDB'])
        self.a.sync()
        files = list(self.a.service.mesh.dir.glob('events-*'))
        self.assertTrue(files)
        for f in files: self.assertTrue(f.read_bytes().startswith(meshjournal.SEALED), f.name)
        self.b.sync()
        self.assertIn('Geheimer Film', titles(self.b))


if __name__ == '__main__':
    unittest.main()


    def test_quiet_old_node_does_not_block_encryption(self):
        # BEFUND-06385 H1: ein alter Knotenordner ohne Lebenszeichen hielt die Verschlüsselung dauerhaft auf
        key = meshjournal.new_secret().hex()
        self.a.config['mesh_secret'] = key; self.b.config['mesh_secret'] = key
        old = self.shared / 'nodes' / ('c' * 32); old.mkdir(parents=True)
        (old / 'node.json').write_text(json.dumps({'format': meshjournal.FORMAT, 'node': 'c' * 32, 'name': 'Altes Gerät',
                                                   'time': int(time.time()) - 40 * 86400, 'shares': ['episodes']}))
        self.join()
        st = self.a.service.mesh_status['encryption']
        self.assertTrue(st['on'], st); self.assertEqual(st['missing'], []); self.assertEqual(st['quiet'], ['Altes Gerät'])
        self.assertTrue(self.a.service.mesh.compress)
        # meldet es sich wieder (ohne Schlüssel), wird wieder unverschlüsselt geschrieben
        info = json.loads((old / 'node.json').read_text()); info['time'] = int(time.time()); (old / 'node.json').write_text(json.dumps(info))
        self.a.sync()
        st = self.a.service.mesh_status['encryption']
        self.assertFalse(st['on']); self.assertEqual(st['missing'], ['Altes Gerät'])

class SecretRouteTests(unittest.TestCase):
    """Echter HTTP-Weg /api/mesh-secret (Lehre 29.11.: Server-Routen nicht nur über Funktionen testen)."""
    def test_create_show_set_remove(self):
        import os, re, subprocess, sys, time
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_nas_packages as nas
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(os.path.realpath(tmp)) / 'h'; home.mkdir(); (home / 'initial-password').write_text('nas-passwort\n')
            port = nas.free_port()
            env = {**nas.NasPackageTests.env, 'MEDIATHEKATLAS_HOME': str(home), 'MEDIATHEKATLAS_LISTEN': '127.0.0.1', 'MEDIATHEKATLAS_LOGIN': '1',
                   'MEDIATHEKATLAS_PORT': str(port), 'MEDIATHEKATLAS_DOWNLOAD_DIR': str(home / 'share')}
            p = subprocess.Popen([sys.executable, 'server.py', '--no-browser'], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                nas.wait_http(port); cookie = nas.call(port, 'POST', '/api/login', {'password': 'nas-passwort'})[2].split(';')[0]
                token = re.search(r'name="atlas-token" content="([^"]+)"', nas.call(port, 'GET', '/', headers={'Cookie': cookie})[1]).group(1)
                h = {'Cookie': cookie, 'X-Atlas-Token': token}
                api = lambda body: nas.call(port, 'POST', '/api/mesh-secret', body, h)
                status, body, _ = api({'action': 'show'}); self.assertEqual(status, 400, body)
                status, body, _ = api({'action': 'create'}); self.assertEqual(status, 200, body)
                code = json.loads(body)['code']; fp = json.loads(body)['fingerprint']
                self.assertEqual(meshjournal.fingerprint(meshjournal.parse_secret(code)), fp)
                status, body, _ = api({'action': 'show'}); self.assertEqual(json.loads(body)['code'], code)
                status, body, _ = api({'action': 'create'}); self.assertEqual(status, 400, body)   # zweiter Schlüssel nur bestätigt
                status, body, _ = api({'action': 'set', 'code': 'MAV1-kaputt'}); self.assertEqual(status, 400, body)
                other = meshjournal.new_secret()
                status, body, _ = api({'action': 'set', 'code': meshjournal.show_secret(other)}); self.assertEqual(status, 200, body)
                self.assertEqual(json.loads(body)['fingerprint'], meshjournal.fingerprint(other))
                state = nas.call(port, 'GET', '/api/state', headers=h)[1]
                self.assertNotIn(other.hex(), state); self.assertNotIn(code.replace('-', '')[4:].lower(), state)
                status, body, _ = api({'action': 'remove'}); self.assertEqual(status, 400, body)
                status, body, _ = api({'action': 'remove', 'confirmed': True}); self.assertEqual(status, 200, body)
                status, body, _ = api({'action': 'show'}); self.assertEqual(status, 400, body)
            finally:
                p.terminate(); p.wait(10)


class RulesRevTests(unittest.TestCase):
    def test_rules_rev_is_a_version_not_newer_than_the_app(self):
        n = meshjournal.rules_number(metadata.RULES_REV)
        self.assertGreater(n, 0)
        self.assertLessEqual(n, meshjournal.rules_number(version.VERSION))
