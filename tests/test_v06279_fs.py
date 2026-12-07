"""0.6.279 (gesammelt) – Folgen echter Serien über den Episodenführer von fernsehserien.de bestätigen: Titel eindeutig plus
Erstausstrahlung ±1 Tag, mit Staffel/Nummer; Auswahl nur echter episodischer Serien im Zustand „Folgen passen nicht“;
Tagesobergrenze; aus, bis Björn zustimmt (Einstellung fs_episodes)."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import datetime
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import fernsehserien as fs  # noqa: E402
from test_v06265 import Opener, _db, series_html  # noqa: E402

D = datetime.date
GUIDE = [{'season': 27, 'episode': 5, 'title': 'Der Unfall', 'date': '04.03.2025'},
         {'season': 27, 'episode': 6, 'title': 'Neue Wege', 'date': '11.03.2025'},
         {'season': 26, 'episode': 1, 'title': 'Zweimal da', 'date': '01.01.2024'},
         {'season': 27, 'episode': 1, 'title': 'Zweimal da', 'date': '01.01.2025'},
         {'season': None, 'episode': None, 'title': 'Sonderfolge', 'date': '24.12.2024'}]


class Rule(unittest.TestCase):
    def check(self, title, day):
        return fs.confirm_episode(GUIDE, title, 'In aller Freundschaft', day)

    def test_title_and_first_airing(self):
        e, why = self.check('In aller Freundschaft - Der Unfall', D(2025, 3, 4))
        self.assertEqual((e['season'], e['episode']), (27, 5), why)
        self.assertIsNotNone(self.check('Der Unfall', D(2025, 3, 5))[0])            # Mediathek am Folgetag

    def test_doubtful_stays_open(self):
        self.assertEqual(self.check('Der Unfall', D(2025, 6, 1)), (None, 'Datum weicht ab (Wiederholung?)'))
        self.assertEqual(self.check('Der Unfall', D(2025, 3, 1)), (None, 'Angebot vor der Erstausstrahlung'))
        self.assertEqual(self.check('Zweimal da', D(2025, 1, 1)), (None, 'Titel mehrdeutig'))
        self.assertEqual(self.check('Sonderfolge', D(2024, 12, 24)), (None, 'ohne Staffel/Folgennummer'))
        self.assertEqual(self.check('Ganz anders', D(2025, 3, 4)), (None, 'Titel nicht im Episodenführer'))
        self.assertEqual(self.check('Folge 12', D(2025, 3, 4))[1], 'kein eigener Folgentitel')
        self.assertEqual(self.check('In aller Freundschaft', D(2025, 3, 4))[1], 'kein eigener Folgentitel')
        self.assertEqual(self.check('Der Unfall', None), (None, 'ohne Datum'))


# Bergdoktor-Fall (Mac-Probe 2.12.): Staffel 3 zählt im Führer um eins versetzt (Katalog S3E14–17 = Führer S3E15–18)
SHIFTED = [{'season': 3, 'episode': n + 1, 'title': 'Titel %d' % n, 'date': '%02d.01.2010' % n} for n in range(10, 20)]
SHIFTED += [{'season': 4, 'episode': n, 'title': 'Vier %d' % n, 'date': '%02d.01.2011' % n} for n in range(1, 10)]


class RepeatRule(unittest.TestCase):
    """Wiederholung nur mit zweitem Beleg: ≥ ALIGN_MIN schon bestätigte Folgen der Staffel stimmen mit dem Führer, keine nicht."""
    def test_alignment_counts(self):
        confirmed = [('Titel 14', 3, 14), ('Titel 15', 3, 15), ('Vier 1', 4, 1), ('Vier 2', 4, 2), ('Vier 3', 4, 3), ('Fremd', 4, 9)]
        al = fs.season_alignment(SHIFTED, confirmed, 'Der Bergdoktor')
        self.assertEqual(al, {3: [0, 2], 4: [3, 0]})
        self.assertEqual(fs.aligned_seasons(al), {4})

    def test_repeat_needs_aligned_season(self):
        late = D(2024, 7, 1)
        self.assertEqual(fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', late), (None, 'Datum weicht ab (Wiederholung?)'))
        e, why = fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', late, aligned={4})
        self.assertEqual(((e or {}).get('episode'), why), (5, fs.REPEAT_REASON))
        # versetzte Staffel: nie übernommen
        self.assertIsNone(fs.confirm_episode(SHIFTED, 'Titel 16', 'Der Bergdoktor', late, aligned={4})[0])
        # vor der Erstausstrahlung bleibt offen, auch in bestätigter Staffel
        self.assertEqual(fs.confirm_episode(SHIFTED, 'Vier 5', 'Der Bergdoktor', D(2010, 1, 1), aligned={4})[1],
                         'Angebot vor der Erstausstrahlung')

    def test_one_contradiction_blocks_season(self):
        confirmed = [('Vier %d' % n, 4, n) for n in range(1, 6)] + [('Vier 7', 4, 8)]
        self.assertEqual(fs.aligned_seasons(fs.season_alignment(SHIFTED, confirmed, 'Der Bergdoktor')), set())

    def test_too_few_confirmed(self):
        confirmed = [('Vier 1', 4, 1), ('Vier 2', 4, 2)]
        self.assertEqual(fs.aligned_seasons(fs.season_alignment(SHIFTED, confirmed, 'Der Bergdoktor')), set())

    def test_wrong_season_counts_against_both(self):
        al = fs.season_alignment(SHIFTED, [('Vier 1', 3, 1)], 'Der Bergdoktor')
        self.assertEqual(al, {4: [0, 1], 3: [0, 1]})


def stamp(day):
    return int(time.mktime((day.year, day.month, day.day, 20, 15, 0, 0, 0, -1)))


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        self.settings = {'fs_episodes': True}
        with _db(self.path) as c:
            catalog.initialize(c)
            self.work(c, 'iaf1', 'In aller Freundschaft', 'Der Unfall', D(2025, 3, 4), 'Das Erste')
            self.work(c, 'iaf2', 'In aller Freundschaft', 'Neue Wege', D(2025, 9, 1), 'Das Erste')     # Wiederholung
            for i in range(3, 6):
                self.work(c, 'iaf%d' % i, 'In aller Freundschaft', 'Unbekannt %d' % i, D(2025, 3, 4), 'Das Erste')
            for i in range(5):     # Nachrichtenformat: nie ausgewählt
                self.work(c, 'news%d' % i, 'Tagesthemen', 'Ausgabe %d' % i, D(2025, 3, 4), 'Das Erste', genres=['Nachrichten'])
            for i in range(5):     # nur Informationssender
                self.work(c, 'phx%d' % i, 'phoenix plus', 'Thema %d' % i, D(2025, 3, 4), 'phoenix')
        self.svc = catalog_service.Service(self.db, lambda: self.settings, threading.Event(), self.root)

    def db(self):
        return _db(self.path)

    def work(self, c, wid, show, title, day, channel, genres=('Drama',)):
        meta = {'title': show, 'kind': 'series', 'provider': 'TVDB', 'reference_id': '7%d' % len(show), 'episode_verified': False,
                'genres': list(genres)}
        c.execute("INSERT INTO works(id,title,kind,year,show_key,meta,updated,state,topic) VALUES(?,?,?,?,?,?,0,'identified',?)",
                  (wid, show, 'series', None, show.lower(), json.dumps(meta), show))
        for g in genres:
            c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))
        c.execute('INSERT INTO offers VALUES(?,?,?,?,?,?,1)', ('o-' + wid, wid, json.dumps(
            {'title': title, 'channel': channel, 'timestamp': stamp(day), 'duration': 2700, 'topic': show}), None, 1, 0))
        c.execute("INSERT OR REPLACE INTO episode_queue VALUES(?,?,?,?,?)", (wid, time.time() + 80 * 86400, 4, 'episodes_mismatch', 1))

    def opener(self):
        guide = ('<div itemscope itemtype="http://schema.org/TVSeason"><meta itemprop="seasonNumber" content="27">'
                 '<div itemscope itemtype="http://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="5">'
                 '<span itemprop="name">Der Unfall</span> <time>04.03.2025</time></div>'
                 '<div itemscope itemtype="http://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="6">'
                 '<span itemprop="name">Neue Wege</span> <time>11.03.2025</time></div></div>')
        return Opener({'/in-aller-freundschaft': series_html('In aller Freundschaft', ['Arztserie'], 1998, 'Das Erste'),
                       '/in-aller-freundschaft/episodenguide': guide})

    def test_selection_only_real_series(self):
        with self.db() as c:
            shows = [x['show_key'] for x in catalog.fs_episode_candidates(c, 10)]
        self.assertEqual(shows, ['in aller freundschaft'])

    def test_off_when_switched_off(self):
        # 0.6.281: Björn hat am 7.12. zugestimmt – Testlauf ist an, bis „fs_episodes“ ausdrücklich aus ist
        self.settings = {'fs_episodes': False}
        opener = self.opener()
        self.assertIsNone(self.svc.fs_episodes_hourly(force=True, opener=opener))
        self.assertEqual(opener.calls, [])

    def test_confirms_only_title_and_date(self):
        opener = self.opener()
        out = self.svc.fs_episodes_hourly(force=True, opener=opener)
        self.assertEqual((out['shows'], out['confirmed'], out['checked']), (1, 1, 5))
        self.assertEqual(out.get('Datum weicht ab (Wiederholung?)'), 1)
        with self.db() as c:
            rows = {r[0]: (r[1], json.loads(r[2])) for r in c.execute('SELECT id,state,meta FROM works')}
            queue = {r[0] for r in c.execute('SELECT work_id FROM episode_queue')}
        matched = [m for wid, (st, m) in rows.items() if st == 'matched']
        self.assertEqual(len(matched), 1)
        m = matched[0]
        self.assertEqual((m['season'], m['episode'], m['episode_match'], m['reason']), (27, 5, 'fernsehserien', catalog.FS_EPISODE_SOURCE))
        self.assertTrue(m['episode_verified'])
        self.assertEqual(rows['iaf2'][0], 'identified')                      # Wiederholung bleibt offen
        self.assertIn('iaf2', queue)
        # zweiter Lauf am selben Tag: Sendung in der Frist geprüft, kein neuer Abruf
        calls = len(opener.calls)
        self.assertIsNone(self.svc.fs_episodes_hourly(force=True, opener=opener))
        self.assertEqual(len(opener.calls), calls)

    def test_daily_cap(self):
        with self.db() as c:
            catalog.set_state(c, 'fs_episode_day', {time.strftime('%Y-%m-%d'): catalog.FS_EPISODE_SHOWS_PER_DAY})
        opener = self.opener()
        self.assertIsNone(self.svc.fs_episodes_hourly(force=True, opener=opener))
        self.assertEqual(opener.calls, [])

    def test_conflict_with_other_episode_under_same_number(self):
        with self.db() as c:
            self.work(c, 'iaf6', 'In aller Freundschaft', 'Unbekannt 6', D(2025, 3, 4), 'Das Erste')   # bleibt ≥ 5 ruhende
            meta = json.loads(c.execute("SELECT meta FROM works WHERE id='iaf3'").fetchone()[0])
            other = dict(meta, season=27, episode=5, episode_verified=True, episode_title='Etwas ganz anderes', state='auto_matched')
            catalog.save_metadata(c, 'iaf3', other, 'matched')
        out = self.svc.fs_episodes_hourly(force=True, opener=self.opener())
        self.assertEqual(out['confirmed'], 0)
        self.assertEqual(out.get('andere Folge unter dieser Nummer'), 1)

    def guide_opener(self):
        eps = [(5, 'Der Unfall', '04.03.2025'), (6, 'Neue Wege', '11.03.2025'), (1, 'Eins', '07.01.2025'),
               (2, 'Zwei', '14.01.2025'), (3, 'Drei', '21.01.2025')]
        body = ''.join('<div itemscope itemtype="http://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="%d">'
                       '<span itemprop="name">%s</span> <time>%s</time></div>' % e for e in eps)
        guide = '<div itemscope itemtype="http://schema.org/TVSeason"><meta itemprop="seasonNumber" content="27">%s</div>' % body
        return Opener({'/in-aller-freundschaft': series_html('In aller Freundschaft', ['Arztserie'], 1998, 'Das Erste'),
                       '/in-aller-freundschaft/episodenguide': guide})

    def verified(self, c, wid, title, episode, match='tvdb', shift=0):
        self.work(c, wid, 'In aller Freundschaft', title, D(2025, 8, 1), 'Das Erste')
        meta = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        catalog.save_metadata(c, wid, dict(meta, season=27, episode=episode + shift, episode_verified=True, episode_title=title,
                                           episode_match=match, state='auto_matched'), 'matched')
        # im echten Bestand tragen alle Werke derselben Reihe showkey(meta); die Hilfsfunktion work() kürzt das ab
        c.execute("UPDATE works SET show_key='in aller freundschaft' WHERE kind='series' AND meta LIKE ?", ('%"' + title + '"%',))

    def test_repeat_with_aligned_season(self):
        with self.db() as c:
            for n, t in ((1, 'Eins'), (2, 'Zwei'), (3, 'Drei')):
                self.verified(c, 'ok%d' % n, t, n)
        out = self.svc.fs_episodes_hourly(force=True, opener=self.guide_opener())
        self.assertEqual(out['confirmed'], 2, out)
        self.assertEqual(out.get(fs.REPEAT_REASON), 1)
        with self.db() as c:
            st, meta = c.execute("SELECT w.state,w.meta FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id='o-iaf2'").fetchone()
        m = json.loads(meta)
        self.assertEqual((st, m['season'], m['episode'], m['reason']), ('matched', 27, 6, catalog.FS_EPISODE_REPEAT_SOURCE))

    def test_repeat_not_with_shifted_season(self):
        with self.db() as c:
            for n, t in ((1, 'Eins'), (2, 'Zwei'), (3, 'Drei')):
                self.verified(c, 'ok%d' % n, t, n, shift=1)          # Katalog zählt anders als der Führer
        out = self.svc.fs_episodes_hourly(force=True, opener=self.guide_opener())
        self.assertEqual(out.get(fs.REPEAT_REASON), None, out)
        with self.db() as c:
            self.assertEqual(c.execute("SELECT w.state FROM works w JOIN offers o ON o.work_id=w.id WHERE o.id='o-iaf2'").fetchone()[0],
                             'identified')

    def test_fs_confirmed_do_not_count_as_evidence(self):
        with self.db() as c:
            for n, t in ((1, 'Eins'), (2, 'Zwei'), (3, 'Drei')):
                self.verified(c, 'ok%d' % n, t, n, match='fernsehserien')
        out = self.svc.fs_episodes_hourly(force=True, opener=self.guide_opener())
        self.assertEqual(out.get(fs.REPEAT_REASON), None, out)


if __name__ == '__main__':
    unittest.main()
