"""0.6.347. (1) Björn 9.12.2026 17:43 „Ja, die drei zurücknehmen“: Monument (3sat), Im Krieg und Sie sind unter uns (BR)
tragen die Kennung eines fremden Films – zurücknehmen, neu suchen, für diese Sender nicht wieder annehmen, zurücknehmbar.
(2) Air-Diagnose 0.6.337, E2: auf Geräten mit dem Merker query_noise_v06175 lief die Kette der späteren einmaligen
Neu-Suchen nie (requeue_query_noise endete mit return 0)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06175 import Sweep, offer  # noqa: E402

STAMP = 1782086400
# Kürzel: (Titel, Sender der Angebote, IMDb-Nummer, Zustand, Meta-Zusatz)
CASES = {
    'monument': ('Monument', ['3Sat'], 'tt37775442', 'identified', {}),
    'krieg': ('Im Krieg', ['BR'], 'tt4092584', 'matched', {}),
    'unter': ('Sie sind unter uns', ['BR', 'BR'], 'tt0289361', 'matched', {}),
    'anderer_sender': ('Monument', ['ARTE.DE'], 'tt37775442', 'matched', {}),               # dort kann es der echte Film sein
    'gemischt': ('Im Krieg', ['BR', 'ZDF'], 'tt4092584', 'matched', {}),                     # zwei Sender in einem Werk: bleibt
    'bestaetigt': ('Im Krieg', ['BR'], 'tt4092584', 'matched', {'state': 'user_confirmed'}),
    'von_hand': ('Monument', ['3Sat'], 'tt37775442', 'manual', {}),
    'fremd': ('Anderer Film', ['BR'], 'tt0000001', 'matched', {}),
}


def fill(c):
    ids = {}
    for n, (name, (title, channels, ref, state, extra)) in enumerate(CASES.items()):
        wid = None
        for k, channel in enumerate(channels):
            url = 'https://example.org/%s-%d.mp4' % (name, k)
            catalog.ingest(c, [{'title': '%s %s' % (title, name), 'topic': 'Kurzfilmnacht', 'duration': 5000, 'channel': channel,
                                'description': 'Film von Erika Mustermann ' + 'x' * 60 + name, 'url_video': url, 'timestamp': STAMP + n}])
            own = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
            if wid is None:wid = own
            else:c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (wid, own))
        m = dict({'title': title, 'kind': 'movie', 'year': 2001, 'provider': 'IMDb Offline', 'reference_id': ref, 'genres': ['Drama']}, **extra)
        c.execute('UPDATE works SET title=?,kind=?,year=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?', (title, 'movie', 2001, json.dumps(m), state, wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,));c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, 'Drama'))
        ids[name] = wid
    return ids


class Films(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)

    def state(self, c, name):
        row = c.execute('SELECT meta,state FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(row[0]).get('reference_id'), row[1]

    def test_rule_is_bound_to_film_and_channel(self):
        film = {'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt4092584'}
        self.assertEqual(catalog.foreign_identity(film, 'BR')['name'], 'Im Krieg')
        self.assertEqual(catalog.foreign_identity(dict(film, provider='TMDB', reference_id='9', imdb_id='tt4092584'), 'br fernsehen')['name'], 'Im Krieg')
        self.assertIsNone(catalog.foreign_identity(film, 'ZDF'))
        self.assertIsNone(catalog.foreign_identity(film, ''))
        self.assertIsNone(catalog.foreign_identity(dict(film, kind='series'), 'BR'))
        self.assertIsNone(catalog.foreign_identity(dict(film, reference_id='tt2164979'), 'KiKA'))        # Serien-Kennung an einem Film
        self.assertEqual(catalog.foreign_identity({'kind': 'series', 'reference_id': 'tt2164979'}, 'KiKA')['name'], 'Starting Point')

    def test_run_retracts_exactly_the_three_and_only_once(self):
        events = []
        with self.db() as c:
            plan, skipped = catalog.foreign_film_plan(c)
            self.assertEqual((sorted(w for w, _ in plan), skipped), (sorted(self.ids[k] for k in ('monument', 'krieg', 'unter')), 1))
            self.assertEqual(catalog.retract_foreign_films(c, lambda name, **kw: events.append((name, kw)), now=5.0), 3)
            for name in ('monument', 'krieg', 'unter'):
                ref, state = self.state(c, name)
                self.assertEqual((ref, state), (None, 'pending'), name)
                self.assertEqual(c.execute('SELECT COUNT(*) FROM work_genres WHERE work_id=?', (self.ids[name],)).fetchone()[0], 0)
            for name, want in (('anderer_sender', 'tt37775442'), ('gemischt', 'tt4092584'), ('bestaetigt', 'tt4092584'),
                               ('von_hand', 'tt37775442'), ('fremd', 'tt0000001')):
                self.assertEqual(self.state(c, name)[0], want, name)
            self.assertEqual(catalog.retract_foreign_films(c, lambda *a, **k: events.append(a)), 0)
            self.assertEqual(catalog.get_state(c, 'foreign_films_v06347')['by_name'], {'Monument': 1, 'Im Krieg': 1, 'Sie sind unter uns': 1})
        self.assertEqual([(n, k['works'], k['skipped']) for n, k in events], [('catalog_foreign_films_retracted', 3, 1)])

    def test_identity_does_not_come_back_and_undo_restores(self):
        with self.db() as c:
            before = {k: tuple(c.execute('SELECT title,kind,year,meta,state FROM works WHERE id=?', (self.ids[k],)).fetchone()) for k in self.ids}
            catalog.retract_foreign_films(c)
            wrong = {'title': 'Im Krieg', 'kind': 'movie', 'year': 2014, 'provider': 'IMDb Offline', 'reference_id': 'tt4092584', 'state': 'auto_matched'}
            self.assertIsNone(catalog.save_metadata(c, self.ids['krieg'], dict(wrong), 'matched'))                 # Sperre für BR
            self.assertEqual(self.state(c, 'krieg'), (None, 'pending'))
            right = dict(wrong, reference_id='tt7777777', title='Im Krieg', year=2019)
            catalog.save_metadata(c, self.ids['krieg'], right, 'matched')                                        # anderer Film: erlaubt
            self.assertEqual(c.execute("SELECT COUNT(*) FROM works WHERE json_extract(meta,'$.reference_id')='tt7777777'").fetchone()[0], 1)
            # von Hand gewählt bleibt erlaubt
            catalog.save_metadata(c, self.ids['monument'], {'title': 'Monument', 'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt37775442'}, 'manual')
            self.assertEqual(catalog.foreign_identities_overview(c).get('films'), None)   # Übersicht erst nach dem Serien-Lauf
            # „monument“ ist jetzt von Hand und bleibt; „krieg“ wurde neu erkannt und ist unter die neue Kennung umgezogen (bleibt,
            # wie seit 0.6.339 für umgezogene Werke); „unter“ bekommt den Stand von davor
            self.assertEqual(catalog.undo_foreign_identities(c), 1)
            self.assertEqual(tuple(c.execute('SELECT title,kind,year,meta,state FROM works WHERE id=?', (self.ids['unter'],)).fetchone()), before['unter'])

    def test_overview_names_the_films_and_run_is_wired(self):
        with self.db() as c:
            catalog.retract_foreign_identities(c)
            catalog.retract_foreign_films(c)
            over = catalog.foreign_identities_overview(c)
        # 0.6.348 (BEFUND-06347 H3): die Filme zählen getrennt von den Serien
        self.assertEqual((over['films'], over['films_done'], over['restorable'], over['films_restorable']), (3, True, 0, 3))
        src = (Path(__file__).resolve().parents[1] / 'catalog.py').read_text(encoding='utf-8')
        self.assertIn('bool(retract_foreign_films(c,event))', src)
        self.assertIn('r.films_done', (Path(__file__).resolve().parents[1] / 'web' / 'app.js').read_text(encoding='utf-8'))


class OldDeviceChain(Sweep):
    """E2: der Merker von 0.6.175 ist gesetzt (jedes Bestandsgerät) – die späteren Neu-Suchen müssen trotzdem laufen."""

    MARKERS = ('query_noise_v06322', 'query_noise_v06323', 'duplicate_provider_v06326', 'query_noise_v06330', 'sender_reihe_v06331')

    def test_chain_runs_behind_the_old_marker(self):
        self.load([offer('Ein ganz normaler Film', 'Filme', channel='ZDF', n=1, duration=5400)], {})
        with self.db() as c:
            catalog.set_state(c, 'query_noise_v06175', {'requeued': 0, 'at': 1})
            self.assertTrue(all(not catalog.get_state(c, m, False) for m in self.MARKERS))
        with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1, candidates=lambda *a, **k: [])):
            self.service.requeue_query_noise()
        with self.db() as c:
            self.assertEqual([m for m in self.MARKERS if not catalog.get_state(c, m, False)], [])


if __name__ == '__main__':
    unittest.main()
