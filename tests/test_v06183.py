"""0.6.183 – Befunde Mac-Prüfung 0.6.181 (BEFUND-06181) und Diagnose Pro 0.6.180 (G1).

* „Hallo Niedersachsen“ u. a. Regionalmagazine sind Nachrichten; aus der Reihe nachgetragenes „Kultur“ wird geheilt.
* Kurzform „Spuren der Rache (1)“: Teil eines Mehrteilers, Teilezahl aus der IMDb-Gesamtlänge; gleiche Werk-Identität
  wie „(1/2)“.
* „Die Giacomettis – … – Dokumentarfilm von …, Schweiz 2023“: Titelteil-Treffer + Senderjahr erklärt die TV-Fassung.
* Kinderecke: nach einer Sperre die bisherige Liste ohne den gesperrten Titel statt ~20 s „14 Serien“."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import broadcaster  # noqa: E402
import catalog  # noqa: E402
import kids_catalog as kc  # noqa: E402
import matching  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402
from test_v06181_runtime import film, run  # noqa: E402


class RegionalNewsTests(unittest.TestCase):
    def test_names(self):
        for name in ('Hallo Niedersachsen', 'Schleswig-Holstein Magazin', 'Hamburg Journal', 'Thüringen Journal',
                     'MDR SACHSEN-ANHALT HEUTE', 'Aktuelle Stunde', 'SWR Aktuell Rheinland-Pfalz'):
            self.assertTrue(broadcaster.NEWS_NAMES.search(name), name)
        for name in ('Kulturzeit', 'Rundschau-Talk Kunst', 'BR24 Zeitreise', 'Hallo Deutschland'):
            self.assertFalse(broadcaster.NEWS_NAMES.search(name), name)

    def test_backfilled_culture_becomes_news(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                rows = [('w1', 'Hallo Niedersachsen', ['Kultur'], catalog.BACKFILL_SOURCE),
                        ('w2', 'Kunst + Krempel', ['Kultur'], catalog.BACKFILL_SOURCE),
                        ('w3', 'Hallo Niedersachsen', ['Kultur'], 'IMDb Offline')]
                for wid, title, genres, source in rows:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key) VALUES(?,?,?,?,?,?)",
                              (wid, title, 'series', json.dumps({'title': title, 'genres': genres, 'genre_source': source}), 'format', 'k'))
                    c.executemany('INSERT INTO work_genres VALUES(?,?)', [(wid, g) for g in genres])
                changed, samples, last = catalog.news_backfill_heal(c)
                self.assertEqual((changed, last), (1, 'w2'))
                got = {w: sorted(g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (w,))) for w in ('w1', 'w2', 'w3')}
            self.assertEqual(got, {'w1': ['Nachrichten'], 'w2': ['Kultur'], 'w3': ['Kultur']})

    def test_heal_runs_once_more(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("'derived_genres_v06183'", src)
        self.assertIn('catalog.news_backfill_heal', src)


class ShortPartTests(unittest.TestCase):
    def test_short_form_is_a_part(self):
        _, rows, chosen = run('Spuren der Rache (1)', 87, [film('Spuren der Rache', 2016, 176, 87 * 60)])
        self.assertEqual((chosen['title'], chosen['film_part'], chosen['film_parts']), ('Spuren der Rache (1/2)', 1, 2))
        long = run('Spuren der Rache (1/2)', 88, [film('Spuren der Rache', 2016, 176, 88 * 60)])[2]
        self.assertEqual(catalog.canonical(chosen), catalog.canonical(long))     # eine Werk-Identität für (1) und (1/2)

    def test_short_form_year_one_off_and_ambiguity(self):
        chosen = run('Das Konto (2)', 89, [film('Das Konto', 2004, 180, 89 * 60)], year=2003)[2]
        self.assertEqual(chosen['film_part'], 2)
        self.assertIsNone(run('Opfer (1)', 30, [film('Opfer', 1986, 149, 30 * 60)])[2])           # unter 40 min
        self.assertIsNone(run('Opfer (1)', 60, [film('Opfer', 1986, 100, 60 * 60)])[2])           # 120/180/240 ≠ 100 ±15 %
        self.assertIsNone(run('Weit (1)', 50, [film('Weit', 1990, 125, 50 * 60)])[2])            # 100 / 150: keins passt
        self.assertEqual(run('Weit (3)', 45, [film('Weit', 1990, 135, 45 * 60)])[2]['film_parts'], 3)   # nur n ≥ Teilnummer
        self.assertIsNone(run('Weit (1)', 45, [film('Weit', 1990, 135, 45 * 60), film('Weit', 1990, 136, 45 * 60, ref='tt2')])[2])

    def test_requeue_selects_short_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i, title in enumerate(['Spuren der Rache (1)', 'Spuren der Rache (1/2)', 'Altlasten (9)', 'Film']):
                    c.execute("INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)", ('w%d' % i, title, 'movie', '{}', 'review'))
                self.assertEqual(catalog.runtime_short_works(c), ['w0'])


class TitlePartFassungTests(unittest.TestCase):
    def test_giacomettis(self):
        title = 'Die Giacomettis – Eine außergewöhnliche Künstlerfamilie – Dokumentarfilm von Susanna Fanzun, Schweiz 2023'
        hit = film('Die Giacomettis', 2023, 104, 52 * 60, ref='tt12671456', similarity=.9, confidence='possible', title_part='Die Giacomettis')
        chosen = run(title, 52, [hit])[2]
        self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt12671456', 'fassung'))
        other = dict(hit, year=2022)
        self.assertIsNone(run(title, 52, [other])[2])                                             # Jahr muss stimmen
        self.assertIsNone(run('Die Giacomettis – Eine Künstlerfamilie', 52, [hit])[2])             # ohne Senderjahr nicht


class SenderSeriesTests(unittest.TestCase):
    def test_sender_identity_joins_the_database_series(self):
        imdb = {'kind': 'series', 'title': 'Der Usedom-Krimi', 'year': 2014, 'provider': 'IMDb Offline', 'reference_id': 'tt7845932'}
        ard = {'kind': 'series', 'title': 'Der Usedom-Krimi', 'year': 2025, 'provider': 'ARD Mediathek', 'reference_id': 'Y3JpZA',
               'episode_title': 'Engelmacher (3) – Der Usedom-Krimi', 'season': 1, 'episode': 3, 'episode_verified': False}
        # 0.6.192: nur ungeprüfte Senderfolgen treten bei; vom Sender bestätigte (episode_verified) behalten ihren Stand (BEFUND-06191)
        verified = dict(ard, reference_id='Y3JpZB', episode_verified=True)
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i in range(3):
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                              ('i%d' % i, 'Der Usedom-Krimi', 'series', json.dumps(dict(imdb, episode_title='F%d' % i)), 'matched', catalog.showkey(imdb), 'Der Usedom-Krimi'))
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                          ('a1', 'Der Usedom-Krimi', 'series', json.dumps(ard), 'identified', catalog.showkey(ard), 'Der Usedom-Krimi'))
                c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)",
                          ('a2', 'Der Usedom-Krimi', 'series', json.dumps(verified), 'matched', catalog.showkey(verified), 'Der Usedom-Krimi'))
                self.assertIsNone(catalog.prefer_database_series(c, verified, {'topic': 'Der Usedom-Krimi'}))
                joined = catalog.prefer_database_series(c, ard, {'topic': 'Der Usedom-Krimi'})
                self.assertEqual((joined['reference_id'], joined['year'], joined['episode_verified'], joined['season']), ('tt7845932', 2014, False, None))
                self.assertEqual(catalog.showkey(joined), catalog.showkey(imdb))                  # eine Serienkachel
                self.assertIsNone(catalog.prefer_database_series(c, ard, {'topic': 'Andere Reihe'}))
                self.assertIsNone(catalog.prefer_database_series(c, imdb, {'topic': 'Der Usedom-Krimi'}))
                self.assertIsNone(catalog.prefer_database_series(c, dict(ard, title='Usedom extra'), {'topic': 'Der Usedom-Krimi'}))
                self.assertEqual(catalog.sender_series_works(c), ['a1'])

    def test_wired(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("joined=catalog.prefer_database_series(c,recognized,entry['source'],verified_ok=True)", src)
        self.assertIn('self.requeue_sender_series();', src)


class LocalFollowUpTests(unittest.TestCase):
    """Befunde Mac-Prüfung 0.6.182 (BEFUND-06182)."""
    def test_extra_subtitle_in_one_file_is_another_film(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_v06182 import row
        import lokal
        out = lokal.group_versions([row(1, 'Barbie Dreamtopia - Chelsea im Traumland.mp4', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=45),
                                    row(2, 'Barbie  Dreamtopia - (2016) - 720p - H264 AAC.mp4', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=41)])
        self.assertEqual(len(out), 2)
        same = lokal.group_versions([row(1, 'Merida_ Legende der Highlands.mp4', ref_title='Merida - Legende der Highlands', ref_year=2012, minutes=94),
                                     row(2, 'Merida - Legende der Highlands - (2012) - 1080p.mp4', ref_title='Merida - Legende der Highlands', ref_year=2012, minutes=94)])
        self.assertEqual(len(same), 1)

    def test_offline_titles_do_not_wait(self):
        class Mod:
            @staticmethod
            def listing(root, view, limit=None):
                items = [{'id': 'f' + '1' * 20, 'kind': 'movie', 'title': '102 Dalmatiner', 'categories': ['Familie'], 'genre': 'Familie',
                          'offline_share': True, 'playable': 0}]
                return {'items': items if view == 'movies' else []}
        import sqlite3
        c = sqlite3.connect(':memory:')
        self.assertEqual(kc.local_waiting('/r', c, {'lokal': Mod}), [])

    def test_scan_refreshes_kids_and_clears_note(self):
        import lokal
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lokal, 'scan', return_value=[{'new': 2}]), \
                mock.patch.object(kc, 'invalidate') as inv, mock.patch('task_control.note') as note:
            lokal._ACTIVE = True
            lokal._run(tmp)
        inv.assert_called_once_with(widen=True, reason='lokal_neu')   # 0.6.188: mit Anlass
        self.assertEqual(note.call_args_list[-1][0], ('catalog:lokal', ''))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lokal, 'scan', return_value=[{'new': 0, 'files': 3}]), \
                mock.patch.object(kc, 'invalidate') as inv:
            lokal._run(tmp)
        inv.assert_not_called()                                                 # nichts geändert: kein Neuaufbau

    def test_task_shows_last_run(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'last_success':st.get('last_attempt') or 0", src)


FULL = {'movies': [{'id': 'm1', 'block': {'kind': 'work', 'id': 'w1'}}],
        'series': [{'id': 'mediatheken:s%d' % i, 'block': {'kind': 'show', 'id': 'k%d' % i}} for i in range(555)],
        'pending': False, 'stamp': 'a'}
PENDING = {'movies': [], 'series': [{'id': 's%d' % i} for i in range(14)], 'pending': True, 'stamp': 'p'}


class BlockKeepsListTests(unittest.TestCase):
    def setUp(self):
        kc.invalidate(); kc._LAST.clear()
        self.addCleanup(kc.invalidate); self.addCleanup(kc._LAST.clear); self.addCleanup(kc._BUILDING.clear)

    def shelf(self, value):
        # 0.6.188: nach einer Sperre antwortet die bisherige Liste sofort; der Hintergrund-Aufbau bleibt hier aus
        with mock.patch.object(kc, 'build', return_value=value), mock.patch.object(kc, '_follow_up'), mock.patch('diagnostics.event'), \
                mock.patch.object(kc, '_refresh'):
            return kc.shelf('/r', None, page=lambda *a, **k: {})

    def test_block_shows_old_list_without_the_title(self):
        self.shelf(FULL)
        kc.invalidate(narrow=[{'kind': 'show', 'id': 'k7'}])
        out = self.shelf(PENDING)
        self.assertFalse(out['pending'])
        self.assertEqual(len(out['series']), 554)
        self.assertNotIn('mediatheken:s7', [t['id'] for t in out['series']])
        kc._CACHE.clear()
        kc.invalidate(narrow=[{'kind': 'work', 'id': 'w1'}])                  # zweite Sperre: beide bleiben weg
        out = self.shelf(PENDING)
        self.assertEqual((len(out['series']), out['movies']), (554, []))

    def test_age_limit_still_hard(self):
        self.shelf(FULL)
        kc.invalidate()
        self.assertTrue(self.shelf(PENDING)['pending'])

    def test_server_narrows_on_block(self):
        src = (Path(__file__).resolve().parents[1] / 'server.py').read_text(encoding='utf-8')
        self.assertIn('kids_catalog.invalidate(widen=widen,narrow=narrow', src)


if __name__ == '__main__':
    unittest.main()
