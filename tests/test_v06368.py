"""0.6.368. (1) Björn 10.12.2026 9:48 „Ja, alle sechs zurücknehmen“: Countdown und Die Assistenzärzte (SRF), Olympia und
Hanni und Nanni (ZDF), Wölfe (KiKA), Film Immigration Game (PHOENIX) – eigener Lauf, eigene Rücknahme. (2) Björn 10.12.2026
9:48 „Ja, Klammern ergänzen“: Folgetitel ohne Schlussklammer. (3) Air-Diagnose 0.6.344 B1: Sperre auch für die TVDB-Kennung
derselben fremden Reihe."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

STAMP = 1782086400
# Kürzel: (Titel, Sender, Art, Anbieter, Kennung, IMDb, Zustand, Meta-Zusatz)
CASES = {
    'countdown': ('Countdown', ['SRF'], 'series', 'IMDb Offline', 'tt0138228', '', 'identified', {}),
    'countdown_tmdb': ('Countdown', ['SRF'], 'series', 'TMDB', '3863', '', 'matched', {'season': 1, 'episode': 2, 'episode_verified': True}),
    'aerzte': ('Die Assistenzärzte', ['SRF'], 'series', 'IMDb Offline', 'tt0065305', '', 'identified', {}),
    'olympia': ('Olympia', ['ZDF'], 'series', 'IMDb Offline', 'tt2379365', '', 'identified', {}),
    'hanni': ('Hanni und Nanni', ['ZDF'], 'series', 'TMDB', '999', 'tt0493192', 'identified', {}),
    'woelfe': ('Wölfe', ['KiKA'], 'series', 'IMDb Offline', 'tt3556920', '', 'identified', {}),
    'game': ('Immigration Game', ['PHOENIX'], 'movie', 'IMDb Offline', 'tt7966706', '', 'matched', {}),
    'countdown_bbc': ('Countdown', ['BBC'], 'series', 'IMDb Offline', 'tt0138228', '', 'identified', {}),          # anderer Sender: bleibt
    'game_gemischt': ('Immigration Game', ['PHOENIX', 'ZDF'], 'movie', 'IMDb Offline', 'tt7966706', '', 'matched', {}),   # bleibt
    'von_hand': ('Countdown', ['SRF'], 'series', 'IMDb Offline', 'tt0138228', '', 'manual', {}),
    'advent': ('Adventskalender', ['KiKA'], 'series', 'IMDb Offline', 'tt14078262', '', 'identified', {}),         # nicht Teil der Karte
    'tmdb_film_3863': ('Countdown', ['SRF'], 'movie', 'TMDB', '3863', '', 'matched', {}),                          # Film-Nummer, keine Serie
}


def fill(c):
    ids = {}
    for n, (name, (title, channels, kind, provider, ref, imdb, state, extra)) in enumerate(CASES.items()):
        wid = None
        for k, channel in enumerate(channels):
            url = 'https://example.org/r368-%s-%d.mp4' % (name, k)      # eigene Adressen (test_v06347 nutzt dieselben Kürzel)
            catalog.ingest(c, [{'title': '%s %s' % (title, name), 'topic': 'Dok', 'duration': 2500, 'channel': channel,
                                'description': 'x' * 70 + name, 'url_video': url, 'timestamp': STAMP + n}])
            own = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
            if wid is None:wid = own
            else:c.execute('UPDATE offers SET work_id=? WHERE work_id=?', (wid, own))
        m = dict({'title': title, 'kind': kind, 'provider': provider, 'reference_id': ref, 'imdb_id': imdb, 'genres': ['Drama']}, **extra)
        c.execute('UPDATE works SET title=?,kind=?,meta=?,state=?,attempts=3,next_try=9e9 WHERE id=?', (title, kind, json.dumps(m), state, wid))
        c.execute('DELETE FROM work_genres WHERE work_id=?', (wid,));c.execute('INSERT OR IGNORE INTO work_genres VALUES(?,?)', (wid, 'Drama'))
        ids[name] = wid
    return ids


def episode(c, n, ep_title, offer_title):
    url = 'https://example.org/ep%d.mp4' % n
    catalog.ingest(c, [{'title': offer_title, 'topic': 'In aller Freundschaft', 'duration': 2700, 'channel': 'MDR',
                        'description': 'y' * 70 + str(n), 'url_video': url, 'timestamp': STAMP + 100 + n}])
    wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
    m = {'title': 'In aller Freundschaft', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '77', 'episode_title': ep_title, 'season': 1, 'episode': n}
    c.execute("UPDATE works SET kind='series',meta=?,state='matched' WHERE id=?", (json.dumps(m), wid))
    return wid


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.db = database(tmp.name)
        with self.db() as c:
            catalog.initialize(c)
            self.ids = fill(c)

    def ref(self, c, name):
        meta, state = c.execute('SELECT meta,state FROM works WHERE id=?', (self.ids[name],)).fetchone()
        return json.loads(meta).get('reference_id'), state


class Round(Base):
    RETRACTED = ('countdown', 'countdown_tmdb', 'aerzte', 'olympia', 'hanni', 'woelfe', 'game')
    KEPT = ('countdown_bbc', 'game_gemischt', 'von_hand', 'advent', 'tmdb_film_3863')

    def test_only_the_named_works_are_retracted_once_and_come_back_on_undo(self):
        events = []
        with self.db() as c:
            before = {k: self.ref(c, k) for k in CASES}
            self.assertEqual(catalog.retract_foreign_round(c, lambda *a, **k: events.append((a, k))), 7)
            for k in self.RETRACTED:
                self.assertEqual(self.ref(c, k), (None, 'pending'), k)
            for k in self.KEPT:
                self.assertEqual(self.ref(c, k), before[k], k)
            self.assertEqual(catalog.retract_foreign_round(c), 0)
            state = catalog.get_state(c, 'foreign_round_v06368')
            self.assertEqual((state['retracted'], state['skipped'], state['by_name']['Countdown']), (7, 1, 2))
            self.assertEqual(events[0][0], ('catalog_foreign_round_retracted',))
            rules = {r for (r,) in c.execute('SELECT rule FROM identity_retractions')}
            self.assertEqual(rules, {'foreign_v06368'})
            # die Rücknahme der früheren Läufe berührt diesen Lauf nicht
            self.assertEqual(catalog.undo_foreign_identities(c, part='series'), 0)
            self.assertEqual(catalog.undo_foreign_identities(c, part='films'), 0)
            self.assertEqual(catalog.undo_foreign_identities(c, part='round'), 7)
            for k in CASES:
                self.assertEqual(self.ref(c, k), before[k], k)
            self.assertEqual(catalog.get_state(c, 'foreign_round_v06368')['undone'], 7)
            self.assertEqual(catalog.retract_foreign_round(c), 0)      # der Merker bleibt

    def test_first_run_of_0_6_338_leaves_the_round_entries_alone(self):
        with self.db() as c:
            self.assertEqual(catalog.foreign_identity_plan(c), [(self.ids['advent'], 'Adventskalender')])   # Bestandsverhalten wie zuvor
            self.assertEqual(catalog.foreign_film_plan(c), ([], 0))
            self.assertEqual(sorted(n for _, n in catalog.foreign_identity_plan(c, 'v06368')),
                             ['Countdown', 'Countdown', 'Die Assistenzärzte', 'Hanni und Nanni', 'Olympia', 'Wölfe'])

    def test_templates_of_the_round_go_and_return(self):
        with self.db() as c:
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)', ('countdown', 'IMDb Offline', 'tt0138228', json.dumps({'title': 'Countdown'})))
            c.execute('INSERT OR REPLACE INTO series_templates VALUES(?,?,?,?)', ('andere', 'IMDb Offline', 'tt0000009', json.dumps({'title': 'Andere'})))
            catalog.retract_foreign_round(c)
            self.assertEqual([r[0] for r in c.execute('SELECT topic FROM series_templates')], ['andere'])
            catalog.undo_foreign_identities(c, part='round')
            self.assertEqual(sorted(r[0] for r in c.execute('SELECT topic FROM series_templates')), ['andere', 'countdown'])

    def test_lock_for_search_and_overview(self):
        self.assertTrue(catalog.foreign_identity({'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt0138228'}, 'srf'))
        self.assertTrue(catalog.foreign_identity({'kind': 'series', 'provider': 'TMDB', 'reference_id': '3863'}, 'SRF'.lower()))
        self.assertIsNone(catalog.foreign_identity({'kind': 'series', 'provider': 'TVDB', 'reference_id': '3863'}, 'srf'))
        self.assertIsNone(catalog.foreign_identity({'kind': 'series', 'provider': 'IMDb Offline', 'reference_id': 'tt0138228'}, 'bbc'))
        self.assertTrue(catalog.foreign_identity({'kind': 'movie', 'provider': 'IMDb Offline', 'reference_id': 'tt7966706'}, 'phoenix'))
        with self.db() as c:
            catalog.set_state(c, 'foreign_identities_v06338', {'retracted': 0, 'musical': 0})
            catalog.retract_foreign_round(c)
            over = catalog.foreign_identities_overview(c)
            self.assertEqual((over['round']['done'], over['round']['retracted'], over['round']['restorable'], over['restorable'], over['films_restorable']), (True, 7, 7, 0, 0))
            self.assertEqual(over['brackets'], {'done': False, 'restorable': 0})


class TvdbTwin(unittest.TestCase):
    def test_tvdb_number_of_the_same_foreign_series_is_locked(self):
        # Air-Diagnose 0.6.344 B1: „Rev.“ kam für DW über TVDB 172361 zurück, „Starting Point“ für KiKA über TVDB 376291
        self.assertEqual(catalog.foreign_identity({'kind': 'series', 'provider': 'TVDB', 'reference_id': '172361'}, 'dw')['name'], 'REV')
        self.assertEqual(catalog.foreign_identity({'kind': 'series', 'provider': 'TVDB', 'reference_id': '376291'}, 'kika')['name'], 'Starting Point')
        self.assertIsNone(catalog.foreign_identity({'kind': 'series', 'provider': 'TVDB', 'reference_id': '172361'}, 'bbc'))
        self.assertIsNone(catalog.foreign_identity({'kind': 'series', 'provider': 'TMDB', 'reference_id': '172361'}, 'dw'))
        self.assertEqual(catalog.foreign_identity({'kind': 'series', 'provider': 'TMDB', 'reference_id': '32539'}, 'dw')['name'], 'REV')
        kept = catalog.without_foreign([{'kind': 'series', 'provider': 'TVDB', 'reference_id': '172361'}, {'kind': 'series', 'provider': 'TVDB', 'reference_id': '5'}], 'dw')
        self.assertEqual([x['reference_id'] for x in kept], ['5'])

    def test_the_twin_is_only_a_lock_not_a_retraction(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        db = database(tmp.name)
        with db() as c:
            catalog.initialize(c)
            catalog.ingest(c, [{'title': 'REV: Elektroautos', 'topic': 'REV', 'duration': 1500, 'channel': 'DW', 'description': 'z' * 80,
                                'url_video': 'https://example.org/rev.mp4', 'timestamp': STAMP}])
            wid = c.execute('SELECT work_id FROM offers').fetchone()[0]
            c.execute("UPDATE works SET kind='series',state='identified',meta=? WHERE id=?",
                      (json.dumps({'title': 'Rev.', 'kind': 'series', 'provider': 'TVDB', 'reference_id': '172361'}), wid))
            self.assertEqual(catalog.foreign_identity_plan(c), [])
            self.assertEqual(catalog.retract_foreign_round(c), 0)


class Brackets(Base):
    def test_only_the_closing_bracket_is_added_where_the_offer_shows_it(self):
        with self.db() as c:
            a = episode(c, 1, 'Der geheimnisvolle Bungalow (6/30', 'Der geheimnisvolle Bungalow (6/30)')
            b = episode(c, 2, 'Frühlingserwachen (45', 'Folge 45: Frühlingserwachen (45) (Audiodeskription)')
            cut = episode(c, 3, 'Das Beste (der vergangenen Monate', 'Extra: Das Beste (der vergangenen Monate')      # vom Sender abgeschnitten
            smile = episode(c, 4, 'Traurig :(', 'Traurig :( und dann')
            whole = episode(c, 5, 'Schon gut (1/2)', 'Schon gut (1/2)')
            other = episode(c, 6, 'Anders (3/4', 'Ganz anderer Angebotstitel')
            title = lambda w: json.loads(c.execute('SELECT meta FROM works WHERE id=?', (w,)).fetchone()[0])['episode_title']
            before = {w: c.execute('SELECT meta,state,title FROM works WHERE id=?', (w,)).fetchone()[:] for w in (cut, smile, whole, other)}
            self.assertEqual(sorted(p[2] for p in catalog.episode_bracket_plan(c)), ['Der geheimnisvolle Bungalow (6/30)', 'Frühlingserwachen (45)'])
            self.assertEqual(catalog.heal_episode_brackets(c), 2)
            self.assertEqual((title(a), title(b)), ('Der geheimnisvolle Bungalow (6/30)', 'Frühlingserwachen (45)'))
            for w, row in before.items():
                self.assertEqual(c.execute('SELECT meta,state,title FROM works WHERE id=?', (w,)).fetchone()[:], row)
            meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (a,)).fetchone()[0])
            self.assertEqual((meta['reference_id'], meta['season'], meta['episode']), ('77', 1, 1))
            self.assertEqual(catalog.heal_episode_brackets(c), 0)                      # einmal
            over_state = catalog.get_state(c, 'episode_brackets_v06368')
            self.assertEqual(over_state['healed'], 2)
            # ein seither anders geschriebener Titel bleibt bei der Rücknahme stehen
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (b,)).fetchone()[0]);m['episode_title'] = 'Neu geschrieben'
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), b))
            self.assertEqual(catalog.undo_episode_brackets(c), 1)
            self.assertEqual((title(a), title(b)), ('Der geheimnisvolle Bungalow (6/30', 'Neu geschrieben'))
            self.assertEqual(catalog.undo_episode_brackets(c), 0)
            self.assertEqual(catalog.heal_episode_brackets(c), 0)                      # der Merker bleibt

    def test_wiring(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIn('bool(retract_foreign_round(c,event)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND2)) | bool(retract_foreign_round(c,event,round=FOREIGN_ROUND3)) | bool(heal_episode_brackets(c,event))', (root / 'catalog.py').read_text(encoding='utf-8'))
        self.assertIn("part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'", (root / 'catalog_service.py').read_text(encoding='utf-8'))
        self.assertIn("part if part in ('films','round','round2','round3','brackets','merged','round4','pairs') else 'series'", (root / 'server.py').read_text(encoding='utf-8'))
        for name in ('foreign-round-undo', 'episode-brackets-undo', 'foreign-round-status'):
            self.assertIn('id="%s"' % name, (root / 'web' / 'index.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
