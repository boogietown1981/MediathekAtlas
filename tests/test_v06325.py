"""0.6.325 – Björns Nachtauftrag 8.12.2026. Mac-Probe PROBE-06325-SENDER-ZAEHLUNG (+ Handprüfung): 2.307 Serienwerke in
„prüfen“ tragen eine Staffel-/Folgenangabe des Senders, die keine Filmdatenbank kennt. Mit der Einstellung sender_count
(Standard aus) werden sie mit der Zählung des Senders unter ihrer Sendung abgelegt; die vier von Hand gefundenen
Fehlmuster bleiben offen. Alles ist zurücknehmbar."""
import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402
import catalog_service  # noqa: E402


def connect(path=':memory:'):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    catalog.initialize(c)
    return c


def add(c, wid, topic, title, state='review', channel='SRF', meta=None, active=1, duration=2500):
    m = {'title': topic, 'kind': 'series', 'provider': 'MediathekViewWeb', 'episode_title': title,
         'reason': 'Senderangaben; Identität vor Download prüfen.'}
    m.update(meta or {})
    c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,?,?)",
              (wid, topic, 'series', None, catalog.key(topic), json.dumps(m), state, topic))
    c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,?)', ('o-' + wid, wid, json.dumps(
        {'title': title, 'channel': channel, 'topic': topic, 'duration': duration, 'timestamp': 1700000000}), None, 1, 0, active))


def fill(c):
    for i in (1, 2, 3, 4):
        add(c, 'a%d' % i, 'DOK - Auf und davon', 'Schweizer Auswanderer: Teil %d (Staffel 6, Folge %d)' % (i, i))
    for i in (1, 2, 3):
        add(c, 'n%d' % i, 'naber? Was geht!', 'Thema %d (S01/E%02d)' % (i, i), channel='ARD')
    # dieselbe Folge als Hörfassung ist keine doppelte Zählung
    add(c, 'n3ad', 'naber? Was geht!', 'Thema 3 (S01/E03) (Audiodeskription)', channel='ARD')
    for i in (1, 2, 3):
        add(c, 'j%d' % i, 'Jahresrückblick', 'Ereignis %d (Staffel 2025, Folge %d)' % (i, i))           # Jahreszahl als Staffel
    for i in (1, 2, 3):
        add(c, 's%d' % i, 'Leichtathletik', 'Diamond League %d (S03/E%02d)' % (i, i), channel='ZDF')    # Sport-Clipnummern
    add(c, 'd1', 'DOK', 'Abenteuer Mexiko (Folge 2)')
    add(c, 'd2', 'DOK', 'Old Burma Road (Folge 2)')                                                     # Teil-Zähler: doppelt
    add(c, 'd3', 'DOK', 'Kairo-Kapstadt (Folge 3)')
    add(c, 'd4', 'DOK', 'Noch eine (Folge 4)')
    add(c, 'k1', 'Kleine Sendung', 'Eins (Staffel 1, Folge 1)')
    add(c, 'k2', 'Kleine Sendung', 'Zwei (Staffel 1, Folge 2)')                                         # weniger als drei
    for i in (1, 2, 3):
        add(c, 'v%d' % i, 'Mit Vorschlag', 'Teil %d (Staffel 1, Folge %d)' % (i, i),
            meta={'suggestions': [{'provider': 'TVDB', 'title': 'Mit Vorschlag', 'kind': 'series', 'plausibility_issues': []}]})
    for i in (1, 2, 3):
        add(c, 'r%d' % i, 'Später erneut', 'Teil %d (Staffel 1, Folge %d)' % (i, i), state='retry')       # Suche läuft noch
    for i in (1, 2, 3):
        add(c, 'x%d' % i, 'Dokumentationen', 'Teil %d (Staffel 1, Folge %d)' % (i, i))                   # Rubrik, keine Sendung
    for i in (1, 2, 3):
        add(c, 'p%d' % i, 'Teile', 'Zweiteiler (%d/3)' % i)                                              # Teil-Zähler zählt nie
    # 0.6.327 (BEFUND-06325 H1): Sammelreihen
    for i, name in enumerate(('Kater Miro – Im Garten', 'Kater Miro – Am See', 'Giggelibug – Der Sprung', 'Giggelibug – Das Fest'), 1):
        add(c, 'g%d' % i, 'Gutenachtgeschichte', '%s (Staffel 1, Folge %d)' % (name, i))
    add(c, 'km', 'Kater Miro', 'Kater Miro und die Maus', state='identified')                           # der Vorsatz ist selbst eine Serie
    # 0.6.328 (BEFUND-06327 H1): Thema als Vorsatz ist KEINE Sammelreihe; die Hörfassung einer Folge bleibt offen
    for i, name in enumerate(('Essen: Vegan', 'Essen: Fleisch', 'Politik: Wahl', 'Politik: Jugend'), 1):
        add(c, 't%d' % i, 'Talkabout', '%s (Staffel 1, Folge %d)' % (name, i))
    add(c, 't4ad', 'Talkabout', 'Politik: Jugend (Staffel 1, Folge 4) (Audiodeskription)')
    for i in (1, 2, 3):
        add(c, 'u%d' % i, 'Außenperspektiven', 'Unbekanntes Italien: Teil %d (Staffel 1, Folge %d)' % (i, i))   # von Hand bestätigt
    for i, name in enumerate(('Pippi geht an Bord der Hoppetosse', 'Lasse fällt in den See', 'Michel muss mehr Männchen machen'), 1):
        add(c, 'l%d' % i, 'Astrid Lindgren', '%s (S01/E%02d)' % (name, i), channel='ZDF')
    add(c, 'i1', 'Schon erkannt', 'Eins (Staffel 1, Folge 1)', meta={'provider': 'TVDB', 'reference_id': '7'})


class Count(unittest.TestCase):
    def test_patterns(self):
        self.assertEqual(catalog.sender_count('Costa Rica (Staffel 6, Folge 3)'), (6, 3))
        self.assertEqual(catalog.sender_count('Suna (S01/E22)'), (1, 22))
        self.assertEqual(catalog.sender_count('Cannabis (Folge 3)'), (1, 3))
        self.assertEqual(catalog.sender_count('Kick (Folge 4) (Audiodeskription)'), (1, 4))
        for raw in ('Forum (Staffel 2026, Folge 2)', 'Zweiteiler (2/6)', 'Ohne Zählung', 'Folge 3 ohne Klammer', 'Breaking (S2024/E08)'):
            self.assertIsNone(catalog.sender_count(raw), raw)

    def test_same_episode_in_another_version(self):
        self.assertEqual(catalog._sender_count_name('Thema 3 (S01/E03) (Audiodeskription)'), catalog._sender_count_name('Thema 3 (S01/E03)'))
        self.assertNotEqual(catalog._sender_count_name('Abenteuer Mexiko (Folge 2)'), catalog._sender_count_name('Old Burma Road (Folge 2)'))


class Plan(unittest.TestCase):
    def setUp(self):
        self.c = connect()
        self.addCleanup(self.c.close)
        fill(self.c)

    def test_preview_changes_nothing_and_lists_only_credible_shows(self):
        before = [tuple(r) for r in self.c.execute('SELECT id,title,state,meta FROM works ORDER BY id')]
        plan = catalog.sender_count_plan(self.c)
        self.assertEqual([tuple(r) for r in self.c.execute('SELECT id,title,state,meta FROM works ORDER BY id')], before)
        self.assertEqual({s['title']: [w[0] for w in s['works']] for s in plan['shows']},
                         {'DOK - Auf und davon': ['a1', 'a2', 'a3', 'a4'], 'naber? Was geht!': ['n1', 'n2', 'n3'],
                          'Talkabout': ['t1', 't2', 't3', 't4']})
        self.assertEqual(plan['works'], 11)
        self.assertEqual(plan['skipped'], {'Jahreszahl als Staffel': 3, 'Sport-Rubrik (Clip-Nummern)': 3,
                                           'doppelte Zählung in der Sendung (Teil-Zähler)': 4, 'weniger als 3 gezählte Folgen der Sendung': 2,
                                           'Vorschlag ohne Einwand – bleibt zur Prüfung': 3, 'Thema ist keine Sendung': 3,
                                           'Sammelreihe (mehrere Reihen unter einer Zählung)': 10,
                                           'andere Fassung derselben Folge (Hörfassung, Gebärdensprache)': 2})

    def test_apply_files_with_sender_numbers_and_undo_restores(self):
        before = {r['id']: tuple(r) for r in self.c.execute('SELECT id,title,kind,year,show_key,meta,state FROM works')}
        self.assertEqual(catalog.sender_count_apply(self.c), 11)
        row = self.c.execute("SELECT * FROM works WHERE id='a3'").fetchone()
        m = json.loads(row['meta'])
        self.assertEqual((row['state'], m['season'], m['episode'], m['provider'], m['format_grouping']), ('format', 6, 3, 'Sendung', 'contribution'))
        self.assertIn('Zählung des Senders (Staffel 6, Folge 3)', m['reason'])
        self.assertEqual(self.c.execute("SELECT state FROM works WHERE id='n3ad'").fetchone()[0], 'review')   # 0.6.327: Hörfassung bleibt offen
        untouched = [i for i in before if i[0] not in 'ant' or i in ('n3ad', 't4ad')]
        for wid in untouched:
            self.assertEqual(tuple(self.c.execute('SELECT id,title,kind,year,show_key,meta,state FROM works WHERE id=?', (wid,)).fetchone()), before[wid], wid)
        self.assertEqual(catalog.sender_count_apply(self.c), 0)                # zweiter Lauf: nichts mehr
        self.assertEqual(catalog.sender_count_overview(self.c)['works_now'], 11)
        self.assertEqual(catalog.sender_count_undo(self.c), 11)
        after = {r['id']: tuple(r) for r in self.c.execute('SELECT id,title,kind,year,show_key,meta,state FROM works')}
        self.assertEqual(after, before)
        self.assertEqual(catalog.sender_count_overview(self.c)['works_now'], 0)

    def test_version_alone_is_filed(self):
        # gibt es die Folge nur als Hörfassung, wird sie abgelegt
        self.c.execute("DELETE FROM works WHERE id='n3'")
        self.c.execute("DELETE FROM offers WHERE work_id='n3'")
        self.assertIn('n3ad', [w[0] for s in catalog.sender_count_plan(self.c)['shows'] for w in s['works']])

    def test_one_prefix_is_no_collection(self):
        # „Schweizer Auswanderer: …“ in jeder Folge ist ein Vorsatz, keine Sammelreihe
        self.assertEqual(catalog._sender_count_prefix('Schweizer Auswanderer: Teil 1 (Staffel 6, Folge 1)'), 'schweizer auswanderer')
        self.assertIn('DOK - Auf und davon', [s['title'] for s in catalog.sender_count_plan(self.c)['shows']])

    def test_inactive_offer_stays(self):
        self.c.execute("UPDATE offers SET active=0 WHERE work_id='a4'")
        self.assertNotIn('a4', [w[0] for s in catalog.sender_count_plan(self.c)['shows'] for w in s['works']])


class ServiceSwitch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / 'catalog.db'
        c = connect(self.path)
        fill(c)
        c.commit()
        c.close()
        self.config = {}
        self.svc = catalog_service.Service(self.db, lambda: self.config, threading.Event(), self.root)

    def db(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        return c

    def formats(self):
        with self.db() as c:
            return c.execute("SELECT COUNT(*) FROM works WHERE state='format'").fetchone()[0]

    def test_off_by_default_then_on_then_undo(self):
        self.assertIsNone(self.svc.sender_count_hourly(force=True))
        self.assertEqual(self.formats(), 0)
        preview = self.svc.sender_count_preview()
        self.assertEqual((preview['works'], preview['shows'], preview['filed_now']), (11, 3, 0))
        self.assertEqual(self.formats(), 0)                                    # Vorschau ändert nichts
        self.config['sender_count'] = True
        self.assertEqual(self.svc.sender_count_hourly(force=True), 11)
        self.assertEqual(self.svc.sender_count_hourly(force=True), 0)
        self.assertEqual(self.svc.sender_count_preview()['filed_now'], 11)
        self.assertEqual(self.svc.sender_count_undo(), 11)
        self.assertEqual(self.formats(), 0)

    def test_wiring(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'sender_count':False,'library_dirs':[]", server)
        self.assertIn("@ROUTES.get('/api/sender-count')", server)
        self.assertIn("@ROUTES.post('/api/sender-count-undo')", server)
        self.assertIn("'fs_episodes','db_episodes','sender_count'):", server)
        service = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if (self.settings() or {}).get('sender_count',False) is not True:return None", service)
        self.assertIn('self.sender_count_hourly()', service)
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<input type="checkbox" id="sender_count">', html)       # nicht vorbelegt
        js = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("$('sender_count').checked=d.settings.sender_count===true", js)
        self.assertIn("api('sender-count-undo',{})", js)


if __name__ == '__main__':
    unittest.main()
