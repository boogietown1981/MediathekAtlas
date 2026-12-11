"""0.6.388 (Verbund Stufe 2, Björn 11.12.2026 Variante A): Rollen, Leitgerät für die Tagesläufe und geteilte Funde.

- „übernimmt nur“: sucht weder Werke noch Folgen selbst, solange ein rechnendes Gerät seit höchstens 24 h lebt; sonst Rückfall.
- Leitgerät: nur es fährt fernsehserien.de, Folgenlisten und den Genre-Nachtrag über Netzquellen; Tagesbudgets gelten für den
  ganzen Verbund (auch wenn sich zwei Geräte kurz beide für das Leitgerät halten).
- Folgen des Leitgeräts werden mit denselben Schutzprüfungen und demselben Vorher-Stand übernommen (Rücknahme wirkt auch dort).
- genre.result: nur für Werke ohne Genre, nichts Lokales überschrieben, eigene Rücknahme.
"""
import json
import time
import unittest
from unittest.mock import patch

import catalog
import catalog_service
import meshjournal
import metadata
from tests.test_v0656_mesh_share import ServiceTests


def info(**kw):
    return dict({'time': time.time(), 'recognizing': True, 'role': 'compute', 'rules': '0.6.388', 'providers': ['TMDB']}, **kw)


class LeaderTests(unittest.TestCase):
    def test_leader_is_fresh_computing_with_highest_rules_and_providers(self):
        nodes = {'a' * 32: info(), 'b' * 32: info(providers=['TMDB', 'TVDB']), 'c' * 32: info(role='follow', recognizing=False, providers=['TMDB', 'TVDB', 'OMDb']),
                 'd' * 32: info(time=time.time() - 25 * 3600, rules='9.9.999'), 'e' * 32: info(recognizing=False, rules='9.9.999')}
        self.assertEqual(meshjournal.leader(nodes), 'b' * 32)
        nodes['a' * 32]['rules'] = '0.6.389'
        self.assertEqual(meshjournal.leader(nodes), 'a' * 32)
        self.assertIsNone(meshjournal.leader({'c' * 32: info(role='follow', recognizing=False)}))
        # „übernimmt nur“ im Rückfall rechnet und kann Leitgerät sein
        self.assertEqual(meshjournal.leader({'c' * 32: info(role='follow')}), 'c' * 32)

    def test_budget_of_other_fresh_systems(self):
        nodes = {'a' * 32: info(budget={'fs': {'2026-12-11': 30}}), 'b' * 32: info(budget={'fs': {'2026-12-11': 5}, 'db': {'2026-12-11': 2}}),
                 'c' * 32: info(time=0, budget={'fs': {'2026-12-11': 40}}), 'd' * 32: info(budget={'fs': {'2026-12-11': True}})}
        self.assertEqual(meshjournal.budget_others(nodes, 'a' * 32), {'fs': {'2026-12-11': 5}, 'db': {'2026-12-11': 2}})

    def test_genre_event_validation(self):
        good = {'items': [{'work': 'w1', 'genres': ['Krimi'], 'source': 'TMDB'}], 'rules': '0.6.388'}
        e = {'v': 1, 'node': 'n', 'seq': 1, 'hlc': 1, 'type': meshjournal.GENRE, 'data': good}
        self.assertTrue(meshjournal.valid_event(e, 'n'))
        for bad in ({'items': []}, {'items': [{'work': 'w', 'genres': []}]}, {'items': [{'work': 'w', 'genres': ['x' * 41]}]},
                    {'items': [{'work': 'w', 'genres': ['Krimi']}] * 51}):
            e['data'] = bad; self.assertFalse(meshjournal.valid_event(e, 'n'), bad)


class RoleTests(ServiceTests):
    def test_follower_does_not_search_while_a_computing_system_lives(self):
        self.b.config['mesh_role'] = 'follow'
        self.join(); self.a.sync()
        self.assertTrue(self.b.service.mesh_follow); self.assertFalse(self.a.service.mesh_follow)
        self.assertEqual(self.a.service.mesh_status['partitions'], 256)
        self.assertEqual(self.a.service.mesh_leader, self.a.service.mesh.node)
        self.assertEqual(self.b.service.mesh_leader, self.a.service.mesh.node)
        self.assertTrue(self.a.service.mesh_leads()); self.assertFalse(self.b.service.mesh_leads())
        self.assertEqual(self.b.service.mesh_status['leader'], self.a.service.mesh_status['name'])
        src = {'title': 'Spielfilm', 'channel': 'ARD', 'topic': 'Spielfilm', 'description': 'Spielfilm Deutschland, lange Beschreibung', 'duration': 5400, 'url_video': 'https://example.org/z.mp4'}
        with self.b.db() as c:
            catalog.ingest(c, [src])
            self.assertIsNone(self.b.service.pick(c))
        # Tagesläufe mit Netzquellen: nur das Leitgerät
        with patch.object(self.b.service, 'backfill_fs_episodes', side_effect=AssertionError('follower')), \
             patch.object(self.b.service, 'backfill_db_episodes', side_effect=AssertionError('follower')), \
             patch.object(self.b.service, 'backfill_fernsehserien', side_effect=AssertionError('follower')):
            self.assertIsNone(self.b.service.fs_episodes_hourly()); self.assertIsNone(self.b.service.db_episodes_hourly())
            self.assertIsNone(self.b.service.fernsehserien_hourly())

    def test_follower_computes_again_without_living_computing_system(self):
        self.b.config['mesh_role'] = 'follow'
        self.join()
        node = self.a.service.mesh.dir / 'node.json'
        data = json.loads(node.read_text()); data['time'] = int(time.time()) - 25 * 3600; node.write_text(json.dumps(data))
        self.b.sync()
        self.assertFalse(self.b.service.mesh_follow); self.assertTrue(self.b.service.mesh_leads())
        self.assertEqual(self.b.service.mesh_status['role'], 'follow')

    def test_two_followers_do_not_switch_each_other_off(self):
        self.a.config['mesh_role'] = 'follow'; self.b.config['mesh_role'] = 'follow'
        for _ in range(3): self.join()
        self.assertFalse(self.a.service.mesh_follow); self.assertFalse(self.b.service.mesh_follow)
        self.assertEqual(self.a.service.mesh_status['partitions'] + self.b.service.mesh_status['partitions'], 256)

    def test_budget_counts_for_the_whole_verbund(self):
        today = time.strftime('%Y-%m-%d')
        with self.a.db() as c: catalog.set_state(c, 'fs_episode_day', {today: 30})
        self.join()
        self.assertEqual(catalog_service.mesh_budget_used(self.b.service, 'fs', today), 30)
        seen = {}
        def candidates(c, limit, *a, **k):
            seen['limit'] = limit; return []
        with patch.object(catalog, 'fs_episode_candidates', side_effect=candidates):
            with self.b.db() as c: catalog.set_state(c, 'fs_episode_day', {today: 5})
            self.b.service.backfill_fs_episodes()
        self.assertEqual(seen['limit'], min(catalog.FS_EPISODE_SHOWS_PER_DAY - 35, self.b.service.FS_SHOWS))


class SharedFindingsTests(ServiceTests):
    def test_fs_episode_is_adopted_with_undo(self):
        wa = self.a.series('Folge 12: Das Vorsprechen', 'Find me in Paris', 'x9')
        wb = self.b.series('Folge 12: Das Vorsprechen', 'Find me in Paris', 'x9')
        self.join()
        with self.a.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', (wa,)).fetchone(); m = json.loads(row['meta'])
            before = {k: m.get(k) for k in catalog.FS_EPISODE_BEFORE_FIELDS if k in m}
            verified = dict(m, season=1, episode=12, episode_verified=True, state='auto_matched', episode_title='Das Vorsprechen',
                            episode_match='fernsehserien', fs_before=before, fs_path='/serien/find-me-in-paris',
                            fs_episode={'season': 1, 'episode': 12, 'title': 'Das Vorsprechen', 'date': '2018-04-01'})
            dest = catalog.save_metadata(c, wa, verified, 'matched') or wa
            self.assertEqual(catalog_service.mesh_publish_confirmed(self.a.service, c, [(wa, dest)]) >= 1, True)
        self.a.sync(); self.b.sync()
        with self.b.db() as c:
            rows = [json.loads(r['meta']) for r in c.execute("SELECT * FROM works WHERE state='matched'")]
        self.assertEqual(len(rows), 1)
        got = rows[0]
        self.assertEqual((got['season'], got['episode'], got['episode_match']), (1, 12, 'fernsehserien'))
        self.assertIn('fs_before', got); self.assertEqual(got['fs_path'], '/serien/find-me-in-paris')
        self.assertEqual(self.b.service.mesh_saved['episodes'], 1)
        # die Rücknahme des Testlaufs wirkt auch auf dem übernehmenden Gerät
        with self.b.db() as c: self.assertEqual(catalog.fs_episode_undo(c), 1)
        with self.b.db() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE state='matched'").fetchone()[0], 0)

    def test_conflicting_fs_episode_is_refused(self):
        wb = self.b.series('Folge 12: Das Vorsprechen', 'Find me in Paris', 'x8')
        self.join()
        shared = {'title': 'Find me in Paris', 'kind': 'series', 'provider': 'TMDB', 'reference_id': '77', 'season': 1, 'episode': 12,
                  'episode_verified': True, 'episode_match': 'fernsehserien', 'episode_title': 'Das Vorsprechen'}
        with self.b.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', (wb,)).fetchone()
            with patch.object(catalog, '_fs_episode_conflict', return_value='andere Folge unter dieser Nummer'):
                self.assertEqual(catalog.mesh_episode_adopt(c, row, shared), (False, 'andere Folge unter dieser Nummer'))
            self.assertEqual(c.execute('SELECT state FROM works WHERE id=?', (wb,)).fetchone()[0], 'identified')
            self.assertEqual(catalog.mesh_episode_adopt(c, row, dict(shared, episode_match='imdb'))[0], False)

    def test_db_episode_checked_with_the_list_title(self):
        # BEFUND-06388 H1: „12. Das Johannisfest“ im Folgentitel, „Das Johannisfest“ in der Folgenliste
        wb = self.b.series('Folge 12: Das Johannisfest', 'Die Pfefferkörner', 'x7')
        self.join()
        shared = {'title': 'Die Pfefferkörner', 'kind': 'series', 'provider': 'TMDB', 'reference_id': '77', 'season': 1, 'episode': 12,
                  'episode_verified': True, 'episode_match': 'tmdb_find', 'episode_title': '12. Das Johannisfest', 'episode_list_ref': '77',
                  'db_episode': {'season': 1, 'episode': 12, 'title': 'Das Johannisfest'}}
        if 'tmdb_find' not in catalog.DB_EPISODE_SOURCE: shared['episode_match'] = sorted(catalog.DB_EPISODE_SOURCE)[0]
        seen = []
        real = catalog._fs_episode_conflict
        def spy(c, wid, m, e, *a, **k):
            seen.append(e['title']); return real(c, wid, m, e, *a, **k)
        with self.b.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', (wb,)).fetchone()
            with patch.object(catalog, '_fs_episode_conflict', side_effect=spy):
                ok, dest = catalog.mesh_episode_adopt(c, row, shared)
            self.assertTrue(ok, dest)
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (dest,)).fetchone()[0])
        self.assertEqual(seen, ['Das Johannisfest'])
        self.assertEqual(m['db_episode']['title'], 'Das Johannisfest'); self.assertIn('db_before', m)
        with self.b.db() as c: self.assertEqual(catalog.db_episode_undo(c), 1)
        with self.b.db() as c:
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (dest,)).fetchone()[0])
        self.assertNotIn('db_episode', m); self.assertNotIn('db_before', m)
        # ohne Listen-Eintrag (Ereignis von 0.6.388): wie bisher mit dem Folgentitel, kein freies Abschneiden
        shared.pop('db_episode'); seen.clear()
        with self.b.db() as c:
            row = c.execute('SELECT * FROM works WHERE id=?', (dest,)).fetchone()
            with patch.object(catalog, '_fs_episode_conflict', side_effect=spy):catalog.mesh_episode_adopt(c, row, shared)
        self.assertEqual(seen, ['12. Das Johannisfest'])

    def test_only_the_confirmed_work_is_published(self):
        # BEFUND-06388 B1: frühere Ursprungs-Werke des Ziels gehen nicht mit (B legte sonst getrennte Fassungen zusammen)
        wa = self.a.series('Folge 3: Gebärdensprache', 'Find me in Paris', 'x6')
        self.join()
        with self.a.db() as c:
            with patch.object(catalog, 'origin_ids', return_value=['f' * 28, 'e' * 28]):
                c.execute("UPDATE works SET state='matched' WHERE id=?", (wa,))
                published = []
                with patch.object(self.a.service, 'mesh_publish', side_effect=lambda c, kind, wid, *a: published.append(wid) or {'ok': 1}):
                    self.assertEqual(catalog_service.mesh_publish_confirmed(self.a.service, c, [(wa, wa)]), 1)
        self.assertEqual(published, [wa])

    def _film(self, url):
        src = {'title': 'Spielfilm', 'channel': 'ARD', 'topic': 'Spielfilm', 'description': 'Spielfilm Deutschland, lange Beschreibung', 'duration': 5400, 'url_video': url}
        for n in (self.a, self.b):
            with n.db() as c:
                catalog.ingest(c, [src])
                wid = c.execute('SELECT id FROM works').fetchone()[0]
                catalog.save_metadata(c, wid, {'title': 'Der Film', 'kind': 'movie', 'year': 2001, 'provider': 'TMDB', 'reference_id': '9', 'state': 'auto_matched'}, 'matched')
                c.execute('DELETE FROM work_genres')
        with self.a.db() as c: return c.execute('SELECT id FROM works').fetchone()[0]

    def test_genres_of_the_leader_fill_only_works_without_genre(self):
        wid = self._film('https://example.org/g1.mp4')
        self.join()
        with self.b.db() as c:
            wid_b = c.execute('SELECT id FROM works').fetchone()[0]
        before = catalog_service.mesh_genre_watch(self.a.service)
        self.assertIn(wid, before)
        with self.a.db() as c:
            c.execute("INSERT INTO work_genres VALUES(?,'Drama')", (wid,))
            c.execute("UPDATE works SET meta=json_set(meta,'$.genre_source','TMDB') WHERE id=?", (wid,))
        self.assertEqual(catalog_service.mesh_genre_publish(self.a.service, before), 1)
        self.a.sync(); self.b.sync()
        with self.b.db() as c:
            self.assertEqual([r[0] for r in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid_b,))], ['Drama'])
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid_b,)).fetchone()[0])
        self.assertEqual((m['genre_source'], m['genre_via']), ('TMDB', 'verbund'))
        self.assertEqual(self.b.service.mesh_saved['genres'], 1)
        with self.b.db() as c:
            self.assertEqual(catalog.mesh_genres_undo(c), 1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM work_genres').fetchone()[0], 0)

    def test_local_genre_is_never_overwritten_and_older_rules_skipped(self):
        wid = self._film('https://example.org/g2.mp4')
        self.join()
        with self.b.db() as c:
            wid_b = c.execute('SELECT id FROM works').fetchone()[0]
            c.execute("INSERT INTO work_genres VALUES(?,'Komödie')", (wid_b,))
        event = {'data': {'items': [{'work': wid_b, 'genres': ['Drama']}], 'rules': metadata.RULES_REV}}
        with self.b.db() as c:
            self.assertEqual(catalog_service.mesh_genre_store(self.b.service, c, event), 0)
            c.execute('DELETE FROM work_genres')
            self.assertEqual(catalog_service.mesh_genre_store(self.b.service, c, {'data': dict(event['data'], rules='0.6.300')}), 0)
            self.assertEqual(catalog_service.mesh_genre_store(self.b.service, c, event), 1)


if __name__ == '__main__':
    unittest.main()
