"""0.6.175 – Erkennung ARD/ZDF & Co. (Diagnose Pro 29.11.2026, Mac-Abfragen filme-pruefen-laufzeit-0671,
ohne-art-angebot-aktiv-0671, ohne-art-vorschlaege-0675).

* V1/V2: Werke, die nur gleichnamige Serien festhalten (SRF „Arena“: 8 IMDb-Serien), werden Folge ihrer Sendung.
* V3: Sendung vorn im Titel unter einer ARTE-Rubrik („Blow up - …“); Serie, die nur wie die Rubrik heißt („Sport“).
* V4: „ARTE Concert - …“ ist eine Rubrik, ungenaue TMDB-„Filme“ halten ein Konzert nicht fest.
* V5: abgelaufene Werke ohne Art getrennt gezählt.
* Suchtitel: „(Englisch)“, abgeschnittene 3sat-Gattung, „| Märchen“, «…», doppelte Audiodeskription; einmal neu gesucht."""
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import diagnostics  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v0649_unknown_rest import offer, series, movie  # noqa: E402

ARENA = [series('Arena', ref='tt%d' % i, year=y) for i, y in enumerate((2017, 2019, 2023), 1)] + [series('Arena', ref='tt9', year=None)]


class QueryTitleTests(unittest.TestCase):
    def test_new_noise_is_left_out_of_the_search(self):
        cases = {
            'Unaufhaltsam (Englisch)': 'Unaufhaltsam',
            'Jagen auf Französisch (Französisch)': 'Jagen auf Französisch',
            'Gefährlich nah – Wenn Bären töten - Dokumentarfilm von Andreas Pichler und': 'Gefährlich nah – Wenn Bären töten',
            'Taxi für eine Leiche - Fernsehkrimi, Österreich 2002': 'Taxi für eine Leiche',
            'Die Salzprinzessin | Märchen': 'Die Salzprinzessin',
            '«Robust» – Französisches Drama': 'Robust',
            'Von Mauern und Freiheit - Audiodeskription - Audiodeskription': 'Von Mauern und Freiheit',
            'Der Schut - Spielfilm, BRD/Frankreich/Italien 1964': 'Der Schut',
            # unverändert: Teile eines echten Titels
            'Thriller - Drama': 'Thriller - Drama',
            'Krimi': 'Krimi',
            'Bretonisches Gold – Kommissar Dupin': 'Bretonisches Gold – Kommissar Dupin',
        }
        for title, want in cases.items():
            with self.subTest(title):
                self.assertEqual(metadata.query_title(title), want)
        self.assertEqual(metadata.film_suffix_year('Taxi für eine Leiche - Fernsehkrimi, Österreich 2002'), 2002)
        self.assertEqual(metadata.film_title_parts('Das Lied der Tochter | Wolfsland'), ['Das Lied der Tochter', 'Wolfsland'])
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06175')   # 0.6.184: v06184 („, 2. Teil“)

    def test_requeue_selects_only_new_noise(self):
        self.assertTrue(metadata.query_noise_v06175('Tatami (Englisch)'))
        self.assertTrue(metadata.query_noise_v06175('«Der grosse Sommer» – Schweizer Film mit Mathias Gnädinger'))
        self.assertFalse(metadata.query_noise_v06175('Der Schut - Spielfilm, BRD/Frankreich/Italien 1964'))   # schon seit 0.6.97
        self.assertFalse(metadata.query_noise_v06175('AHV-«Arena»: Badran vs. Widmer-Schlumpf'))           # Beitrag, kein Film
        self.assertFalse(metadata.query_noise_v06175('Unschuldig (1/2) - Audiodeskription'))


class Sweep(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db = database(self.tmp.name)
        self.service = catalog_service.Service(self.db, lambda: {}, threading.Event(), Path(self.tmp.name))

    def load(self, rows, suggestions):
        with self.db() as c:
            catalog.initialize(c); catalog.ingest(c, rows)
            for wid, meta in c.execute('SELECT id, meta FROM works').fetchall():
                m = json.loads(meta)
                for prefix, sug in suggestions.items():
                    if m['title'].startswith(prefix):
                        m['suggestions'] = sug
                c.execute("UPDATE works SET state='review', attempts=2, meta=? WHERE id=?", (json.dumps(m), wid))

    def sweep(self):
        events = []
        archive = SimpleNamespace(updated=1, series_has_episodes=lambda m: True)
        with patch.object(diagnostics, 'event', lambda name, **kw: events.append((name, kw))), patch.object(imdb_archive, 'ACTIVE', archive):
            self.service.unknown_sweep(force=True)
        return [kw for name, kw in events if name == 'unknown_classified'][0]

    def works(self):
        with self.db() as c:
            out = {}
            for r in c.execute('SELECT * FROM works'):
                m = json.loads(r['meta'])
                out[(m.get('unknown_before') or {}).get('title') or m.get('episode_title') or r['title']] = dict(r, meta=m)
            return out


class NamesakeTests(Sweep):
    def test_arena_namesakes_file_under_the_sendung(self):
        rows = [offer('Arena-Thema %02d' % i, 'Arena', n=i, duration=4200) for i in range(12)]
        rows += [offer('Club-Thema %d' % i, 'Club', n=100 + i, duration=3600) for i in range(4)]      # nur 4 Werke
        rows += [offer('Film-Arena', 'Arena', n=50, duration=4200), offer('Folge-Arena', 'Arena', n=51, duration=4200)]
        self.load(rows, {'Arena-Thema': ARENA, 'Club-Thema': [series('Club', ref='tt1', year=2006), series('Club', ref='tt2', year=2011)],
                         'Film-Arena': ARENA + [movie('Film-Arena')],
                         'Folge-Arena': [series('Arena', ref='tt1', year=2017, season=3, episode=4, episode_verified=True), series('Arena', ref='tt2', year=2019)]})
        info = self.sweep()
        w = self.works()
        r = w['Arena-Thema 00']
        self.assertEqual((r['kind'], r['state'], r['title']), ('series', 'format', 'Arena'))
        self.assertEqual(r['meta']['provider'], 'Sendung'); self.assertIsNone(r['meta']['reference_id'])
        self.assertIn('mehrere Sendungen dieses Namens', r['meta']['reason'])
        self.assertEqual(len(r['meta']['unknown_before']['suggestions']), 4)                  # „Erneut prüfen“ bringt sie zurück
        self.assertEqual(catalog.restore_unknown(r['meta'])[1], 'unknown')
        self.assertEqual(sum(1 for k, v in w.items() if k.startswith('Arena-Thema') and v['meta'].get('provider') == 'Sendung'), 12)
        self.assertEqual(w['Club-Thema 0']['kind'], 'unknown')         # unter NAMESAKE_MIN_WORKS: wie bisher offen
        self.assertEqual(w['Film-Arena']['kind'], 'unknown')           # ein gleichnamiger Film hält offen
        self.assertEqual(w['Folge-Arena']['kind'], 'unknown')          # belegte Folge einer der Serien: nicht ohne Kennung
        self.assertEqual(info['unknown_left'], 6)

    def test_longer_name_and_numbered_arte_series(self):
        topic = 'Fernsehfilme und Serien - Serien'
        rows = [offer('The Paradise - Staffel 2 (%d/8)' % i, topic, channel='ARTE.DE', n=i, duration=3100) for i in range(1, 9)]
        rows += [offer('Twin Peaks : The Return (%d/18)' % i, topic, channel='ARTE.DE', n=20 + i, duration=3300) for i in range(1, 4)]
        paradise = [series('The Paradise', ref='tt2391224', year=2012), series('The Paradise', ref='tt9100346', year=2020), movie('The Paradise', year=1974)]
        peaks = [series('Twin Peaks : The Return', ref='tt4093826', year=2017), dict(series('Twin Peaks', ref='70533', year=1990), provider='TVDB')]
        self.load(rows, {'The Paradise': paradise, 'Twin Peaks': peaks})
        self.sweep()
        w = self.works()
        r = w['The Paradise - Staffel 2 (7/8)']
        self.assertEqual((r['kind'], r['title']), ('series', 'The Paradise'))
        self.assertEqual(w['Twin Peaks : The Return (2/18)']['title'], 'Twin Peaks : The Return')

    def test_unit_rule(self):
        src = {'duration': 4200, 'timestamp': 1795100000, 'title': 'Streit um die Rente', 'topic': 'Arena'}
        self.assertTrue(catalog.namesake_sendung({'suggestions': ARENA}, src, 'Arena', 12))
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA}, src, 'Arena', 5))
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA + [series('Arenaball', ref='tt7', year=2020, similarity=.99)]}, src, 'Arena', 12))
        self.assertFalse(catalog.namesake_sendung({'suggestions': []}, src, 'Arena', 12))
        self.assertFalse(catalog.namesake_sendung({'suggestions': ARENA}, dict(src, topic='3sat', channel='3sat'), '3sat', 50))


class RubricTests(Sweep):
    def test_title_names_the_sendung_under_an_arte_rubric(self):
        topic = 'Kino - Rund um den Film'
        rows = [offer('Blow up - "Terminator 2" in %d Minuten' % (8 + i), topic, channel='ARTE.DE', n=i, duration=560) for i in range(12)]
        rows += [offer('Blow up - Kurz', 'Kino - Kurzes', channel='ARTE.DE', n=40, duration=300)]
        rows += [offer('Gespräch mit einer Regisseurin', topic, channel='ARTE.DE', n=10, duration=900)]
        blow = [dict(series('Blow Up', ref='101870', year=2014), provider='TMDB'), dict(series('Blow Up', ref='226541', year=2023), provider='TMDB')]
        self.load(rows, {'Blow up': blow, 'Gespräch': [movie('Gespräch mit einer Regisseurin', year=2019)]})
        self.sweep()
        w = self.works()
        r = w['Blow up - "Terminator 2" in 8 Minuten']
        self.assertEqual((r['kind'], r['title'], r['state']), ('series', 'Blow up', 'format'))
        self.assertEqual(w['Gespräch mit einer Regisseurin']['kind'], 'unknown')   # ein Film gleichen Titels: offen
        self.assertEqual(w['Blow up - Kurz']['kind'], 'unknown')                    # einzelner Titel mit dem Namen: offen

    def test_series_named_like_the_rubric_and_concerts(self):
        rows = [offer('Alle Infos zum Tuchel-Deal', 'Sport', channel='ZDF', n=1, duration=475),
                offer('Anna Netrebko singt Verdi', 'ARTE Concert - Klassik', channel='ARTE.DE', n=2, duration=5400),
                offer('Bach in Leipzig', 'ARTE Concert - Klassik', channel='ARTE.DE', n=3, duration=5400)]
        self.load(rows, {'Alle Infos': [series('Sport', ref='tt3031118', year=2001), series('Sport', ref='tt3026172', year=2013)],
                         'Anna Netrebko': [dict(movie('Anna Netrebko chante Verdi', similarity=.91, year=2019), provider='TMDB')],
                         'Bach in Leipzig': [movie('Bach in Leipzig', year=2019)]})
        self.sweep()
        w = self.works()
        self.assertEqual((w['Alle Infos zum Tuchel-Deal']['kind'], w['Alle Infos zum Tuchel-Deal']['meta']['format_grouping']), ('other', 'single'))
        self.assertEqual(w['Anna Netrebko singt Verdi']['kind'], 'other')
        self.assertEqual(w['Bach in Leipzig']['kind'], 'unknown')    # exakter Filmtitel bleibt ein Beleg
        self.assertTrue(metadata.generic_topic('ARTE Concert - Oper'))


class ExpiredTests(Sweep):
    def test_expired_are_counted_apart(self):
        rows = [offer('Eins', 'Irgendwas', n=1), offer('Zwei', 'Irgendwas', n=2)]
        self.load(rows, {'Eins': [movie('Eins', year=2019)], 'Zwei': [movie('Zwei', year=2019)]})
        with self.db() as c:
            wid = c.execute("SELECT id FROM works WHERE title='Zwei'").fetchone()[0]
            c.execute('UPDATE offers SET active=0 WHERE work_id=?', (wid,))
            over = catalog.unknown_overview(c)
        self.assertEqual(over, {'review': 1, 'review · abgelaufen': 1})
        self.assertEqual(catalog.unknown_active(over), 1)
        info = self.sweep()
        self.assertEqual(info['unknown_left'], 1)
        with self.db() as c:
            state = catalog.get_state(c, 'unknown_sweep', {})
        self.assertEqual(state['unknown_expired'], 1)


class RequeueTests(Sweep):
    def test_once_and_only_affected_films(self):
        self.load([offer('Tatami (Englisch)', 'Filme', channel='ZDF', n=1, duration=5980),
                   offer('Die Salzprinzessin | Märchen', 'Filme', channel='WDR', n=2, duration=5200),
                   offer('Ein ganz normaler Film', 'Filme', channel='ZDF', n=3, duration=5400)], {})
        with self.db() as c:
            c.execute("UPDATE works SET kind='movie'")
        self.assertEqual(self.service.requeue_query_noise(), 2)
        self.assertEqual(self.service.requeue_query_noise(), 0)
        with self.db() as c:
            states = {r['title']: (r['state'], r['attempts']) for r in c.execute('SELECT title,state,attempts FROM works')}
        self.assertEqual(states['Ein ganz normaler Film'], ('review', 2))
        self.assertEqual(sum(1 for s in states.values() if s == ('pending', 0)), 2)


class LokalStateTests(unittest.TestCase):
    """0.6.174-Befund (a): nach „Entfernen“ stand der Ordner bis zum nächsten Einlesen weiter in der Liste."""
    def test_removed_folder_leaves_the_list_at_once(self):
        import lokal
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data'; root.mkdir()
            a, b = Path(tmp) / 'A', Path(tmp) / 'B'; a.mkdir(); b.mkdir()
            lokal.set_dirs(root, [str(a), str(b)])
            lokal.scan(root)
            self.assertEqual([f['folder'] for f in lokal.state(root)['folders']], [str(a), str(b)])
            lokal.set_dirs(root, [str(b)])
            self.assertEqual([f['folder'] for f in lokal.state(root)['folders']], [str(b)])
            c = Path(tmp) / 'C'; c.mkdir()
            lokal.set_dirs(root, [str(b), str(c)])
            folders = lokal.state(root)['folders']
            self.assertEqual([f['folder'] for f in folders], [str(b), str(c)])
            self.assertTrue(folders[1]['pending'])


if __name__ == '__main__':
    unittest.main()
