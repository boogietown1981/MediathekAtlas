"""0.6.319 – BEFUND-06317 (Mac, 8.12.2026): H1 Teile ohne Kennung und ohne Jahr eine Kachel, H1b/H1c Titel ohne „CD2“ und ohne
Gruppenkürzel, H2 „Dateiname passt nicht“ prüft auch den Dateistamm, H3 Wiederholen + Adress-Auffrischung in einer Transaktion
mit ehrlichem Hinweis. Dazu: Quote weist Einzelbeiträge ohne Folgenliste getrennt aus (Analyse 8.12.)."""
import json
import sqlite3
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import job_queue  # noqa: E402
import lokal  # noqa: E402
import lokal_tidy  # noqa: E402
from test_v06316 import Base, report  # noqa: E402
from test_v06318 import cat, work  # noqa: E402

BARE = '<episodedetails><title>%s</title><showtitle>ANIME MANGA EXPLOSION</showtitle></episodedetails>'
MOVIE = '<movie><title>%s</title></movie>'


class PartTitles(Base):
    def test_clean_part_title(self):
        f = lokal.clean_part_title
        self.assertEqual(f("Terry.Pratchett's.Hogfather.CD2"), "Terry Pratchett's Hogfather")
        self.assertEqual(f('[a4e]Chinese Ghost Story'), 'Chinese Ghost Story')
        self.assertEqual(f('[Anime-4ever] Porco Rosso'), 'Porco Rosso')
        self.assertEqual(f('Blue Gender - The Warrior CD2'), 'Blue Gender - The Warrior')
        self.assertEqual(f('Urotsukidoji I - Legend of the Overfiend Disk2'), 'Urotsukidoji I - Legend of the Overfiend')
        # „Teil 1“/„Part 2“ kann zum Filmtitel gehören – bleibt, außer der Titel kommt aus der NFO eines anderen Teils
        self.assertEqual(f('Harry Potter und die Heiligtümer des Todes – Teil 1'), 'Harry Potter und die Heiligtümer des Todes – Teil 1')
        self.assertEqual(f('Urotsukidoji II Part2', any_word=True), 'Urotsukidoji II')
        self.assertEqual(f('CD2'), 'CD2')                               # bleibt nichts übrig: unverändert
        self.assertEqual(f('Dr. Dolittle 2'), 'Dr. Dolittle 2')

    def test_parts_without_id_and_year_are_one_tile(self):
        a = self.film('Sammlung/[a4e]Chinese Ghost Story CD1.avi', BARE % 'Chinese Ghost Story CD1')
        b = self.film('Sammlung/[a4e]Chinese Ghost Story CD2.avi', MOVIE % '[a4e]Chinese Ghost Story CD2')
        self.film("Sammlung/Terry.Pratchett's.Hogfather.cD1.avi", BARE % 'Hogfather')
        self.film("Sammlung/Terry.Pratchett's.Hogfather.CD2.avi", MOVIE % "Terry.Pratchett's.Hogfather.CD2")
        self.assertEqual(lokal.describe(str(a), False)['title'], 'Chinese Ghost Story')
        self.assertEqual(lokal.describe(str(b), False)['title'], 'Chinese Ghost Story')
        self.scan()
        tiles = lokal.listing(str(self.root), 'movies', limit='all')
        self.assertEqual(sorted((t['title'], len(t.get('parts') or [])) for t in tiles['items']),
                         [('Chinese Ghost Story', 2), ("Terry Pratchett's Hogfather", 2)])

    def test_real_part_titles_keep_their_name(self):
        a = self.film('Filme/Saga Teil 1 (2010).mkv', MOVIE % 'Saga – Teil 1')
        self.assertEqual(lokal.describe(str(a), False)['title'], 'Saga – Teil 1')


class FileStemFits(Base):
    def test_german_file_in_english_folder_is_not_skipped(self):
        nfo = '<movie><title>Illuminati</title><year>2009</year><uniqueid type="imdb">tt0808151</uniqueid></movie>'
        p = self.film('Angels & Demons (2009) [1080p]/Illuminati.mp4', nfo)
        q = self.film('Peter Pan (2015)/Peter Pan und Wendy.mp4',
                      '<movie><title>Peter &amp; Wendy</title><year>2015</year><uniqueid type="imdb">tt4567486</uniqueid></movie>')
        self.scan()
        self.match(p, report('Illuminati', 2009, 'tt0808151'))
        self.match(q, report('Peter & Wendy', 2015, 'tt4567486'))
        plan = lokal_tidy.plan(str(self.root))
        self.assertNotIn('Dateiname passt nicht sicher zur NFO-Kennung', {k for k, v in plan['skipped'].items() if v > 1})
        self.assertEqual(plan['skipped'].get('Dateiname passt nicht sicher zur NFO-Kennung'), 1)          # Peter Pan und Wendy bleibt übergangen


class RetryFresh(unittest.TestCase):
    def db(self):
        c = sqlite3.connect(':memory:')
        c.row_factory = sqlite3.Row
        job_queue.initialize(c) if hasattr(job_queue, 'initialize') else c.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,payload TEXT,state TEXT,created REAL)')
        return c

    def put(self, c, error, source):
        job = {'id': 'j1', 'state': 'error', 'error': error, 'source': source, 'created': time.time()}
        cols = [r[1] for r in c.execute('PRAGMA table_info(jobs)')]
        values = {'id': 'j1', 'payload': json.dumps(job), 'state': 'error', 'created': job['created']}
        use = [k for k in cols if k in values]
        c.execute('INSERT INTO jobs(%s) VALUES(%s)' % (','.join(use), ','.join('?' * len(use))), [values[k] for k in use])

    def test_same_address_after_403_gets_honest_hint(self):
        c = self.db()
        src = {'_id': 'o1', 'url_video': 'https://alt.example/f.mp4'}
        self.put(c, 'HTTP Error 403: Forbidden', src)
        job, fresh, hint = job_queue.retry_fresh(c, 'j1', lambda i: dict(src))
        self.assertEqual((job['state'], fresh, hint), ('queued', False, job_queue.SAME_ADDRESS_HINT))

    def test_new_address_is_stored_with_the_retry(self):
        c = self.db()
        self.put(c, 'HTTP Error 403: Forbidden', {'_id': 'o1', 'url_video': 'https://alt.example/f.mp4'})
        job, fresh, hint = job_queue.retry_fresh(c, 'j1', lambda i: {'url_video': 'https://neu.example/f.mp4'})
        stored = json.loads(c.execute("SELECT payload FROM jobs WHERE id='j1'").fetchone()[0])
        self.assertEqual((fresh, hint, stored['source']['url_video'], stored['state']), (True, '', 'https://neu.example/f.mp4', 'queued'))

    def test_other_errors_and_own_resolvers_get_no_hint(self):
        c = self.db()
        self.put(c, 'Zeitüberschreitung', {'_id': 'o1', 'url_video': 'x'})
        self.assertEqual(job_queue.retry_fresh(c, 'j1', lambda i: {'url_video': 'x'})[1:], (False, ''))
        c = self.db()
        self.put(c, 'HTTP Error 403', {'_id': 'y', '_resolver': 'youtube', 'url_video': 'x'})
        asked = []
        self.assertEqual(job_queue.retry_fresh(c, 'j1', lambda i: asked.append(i))[1:], (False, ''))
        self.assertEqual(asked, [])

    def test_route_uses_one_transaction(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn('with db() as c:job,fresh,hint=job_queue.retry_fresh(c,', server)
        self.assertNotIn('job_queue.retry(c,str(d.get', server)
        self.assertIn('r.hint', (ROOT / 'web' / 'app.js').read_text(encoding='utf-8'))


class QuotaSingles(unittest.TestCase):
    def test_single_contributions_leave_the_denominator(self):
        c = cat()
        work(c, 'a', 'series', 'matched', ['Krimi'], title='Reihe', show='reihe')
        work(c, 'b', 'series', 'identified', ['Krimi'], title='Reihe', show='reihe')
        work(c, 'e', 'series', 'identified', ['Krimi'], title='Einzel', show='einzel')
        work(c, 'm', 'movie', 'identified', ['Krimi'])
        for wid, outcome in (('b', 'no_imdb_episodes'), ('e', 'sendung_only'), ('m', 'sendung_only')):
            c.execute('INSERT INTO episode_queue(work_id,last_outcome) VALUES(?,?)', (wid, outcome))
        q = catalog.assignable_quota(c)
        self.assertEqual(q['kinds']['series'], {'assignable': 3, 'full': 1, 'partial': 1, 'single': 1, 'review': 0, 'open': 0})
        self.assertEqual(q['kinds']['movie']['single'], 0)
        self.assertEqual(q['channels'][0]['series']['single'], 1)
        self.assertEqual([r['title'] for r in q['worklist']['episode_open']], ['Reihe'])
        self.assertIn('Einzelbeitrag ohne Folgenliste', q['rules'])


if __name__ == '__main__':
    unittest.main()
