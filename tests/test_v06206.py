"""0.6.206 – Mac-Prüfung 0.6.205 (BEFUND-06205): ZDFzeit, hallo deutschland, TRU DOKU, heute journal update, das aktuelle
sportstudio weiter mit zwei Kacheln – die Sendungseinträge (Zustand „format“) blieben unter der alten ZDF-Kachel. Die Zählung
„Doppelkacheln“ misst jetzt, was die Oberfläche zeigt (alle Zustände mit aktivem Angebot), und der Einmal-Lauf beim ersten
Leerlauf gilt je Version."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
from test_v06205 import SizeHost  # noqa: E402


class FormatWorksFollow(SizeHost):
    def offers(self, c):
        for (wid,) in c.execute('SELECT id FROM works').fetchall():
            c.execute("INSERT OR IGNORE INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,1)",
                      ('o' + wid, wid, '{}', '', 1, 1.0))

    def formats(self, c, meta, count, topic, prefix='f'):
        ids = []
        for i in range(count):
            wid = '%s%d' % (prefix, i)
            m = dict(meta, episode_title='Ausgabe %d' % i, state='format', format_grouping='edition')
            c.execute('INSERT INTO works(id,title,kind,year,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?,?)',
                      (wid, m['title'], 'series', m.get('year'), json.dumps(m), 'format', catalog.showkey(m), topic))
            ids.append(wid)
        return ids

    def test_format_and_unknown_works_of_the_old_tile_follow(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'heute journal update', 2020)
        zdf = self.ident('ZDF Mediathek', 'hju-104', 'heute journal update')
        with self.db() as c:
            host = self.add(c, imdb, 40, 'heute journal update')
            guests = self.add(c, zdf, 9, 'heute journal update', state='matched', verified=True)
            fmt = self.formats(c, zdf, 5, 'heute journal update')
            c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES('p0','heute journal update','series','{}','pending',?,?)",
                      (catalog.showkey(zdf), 'heute journal update'))
            self.offers(c)
            self.assertEqual(catalog.ui_double_tiles(c), {catalog.key('heute journal update'): 2})
            self.run_pass(c)
            self.assertEqual(self.shows(c, host + guests + fmt + ['p0']), {catalog.showkey(imdb)})
            self.assertEqual(self.idents(c, guests + fmt), {('ZDF Mediathek', 'hju-104')})     # Kennungen bleiben
            self.assertEqual(catalog.ui_double_tiles(c), {})
            self.assertEqual(self.run_pass(c), (0, 0, 0))                                       # zweiter Lauf still
            catalog.propagate_series(c, catalog.showkey(imdb), dict(imdb, poster='x'))
            self.assertEqual(self.idents(c, guests + fmt), {('ZDF Mediathek', 'hju-104')})     # Erkennung der Reihe lässt Gäste
            self.assertNotIn('provider', json.loads(c.execute("SELECT meta FROM works WHERE id='p0'").fetchone()[0]))

    def test_after_0_6_205_guests_already_in_tile(self):
        """Weg nach 0.6.205: die bestätigten ZDF-Folgen stehen schon als Gäste in der IMDb-Kachel, nur die Einträge fehlen."""
        imdb = self.ident('IMDb Offline', 'tt700', 'das aktuelle sportstudio', 2020)
        zdf = self.ident('ZDF Mediathek', 'sport-100', 'das aktuelle sportstudio')
        with self.db() as c:
            self.add(c, imdb, 40, 'das aktuelle sportstudio')
            guests = self.add(c, zdf, 9, 'das aktuelle sportstudio', state='matched', verified=True)
            fmt = self.formats(c, zdf, 4, 'das aktuelle sportstudio')
            c.execute("UPDATE works SET show_key=?,meta=json_set(meta,'$.tile_guest',1) WHERE id IN (%s)" % ','.join('?' * len(guests)),
                      [catalog.showkey(imdb)] + guests)
            self.offers(c)
            self.assertEqual(len(catalog.ui_double_tiles(c)), 1)
            self.run_pass(c)
            self.assertEqual(self.shows(c, guests + fmt), {catalog.showkey(imdb)})
            self.assertEqual(catalog.ui_double_tiles(c), {})

    def test_old_tile_with_foreign_identity_stays(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'ZDFzeit', 2020)
        zdf = self.ident('ZDF Mediathek', 'zdfzeit-100', 'ZDFzeit')
        with self.db() as c:
            self.add(c, imdb, 40, 'ZDFzeit')
            self.add(c, zdf, 9, 'ZDFzeit', state='matched', verified=True)
            fmt = self.formats(c, zdf, 3, 'ZDFzeit')
            other = dict(zdf, provider='TMDB', reference_id='999', year=2010)                 # fremde Kennung in derselben alten Kachel
            c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                      ('x0', 'ZDFzeit', 'series', json.dumps(other), 'manual', catalog.showkey(zdf), 'ZDFzeit'))
            self.run_pass(c)
            self.assertEqual(self.shows(c, fmt + ['x0']), {catalog.showkey(zdf)})

    def test_format_of_other_topic_not_touched(self):
        imdb = self.ident('IMDb Offline', 'tt700', 'hallo deutschland', 2020)
        zdf = self.ident('ZDF Mediathek', 'hallo-104', 'hallo deutschland')
        with self.db() as c:
            self.add(c, imdb, 30, 'hallo deutschland')
            self.add(c, zdf, 7, 'hallo deutschland', state='matched', verified=True)
            fmt = self.formats(c, dict(zdf, reference_id='hallo-other'), 3, 'hallo deutschland')   # andere Senderkennung
            self.run_pass(c)
            self.assertEqual(self.shows(c, fmt), {catalog.showkey(dict(zdf, reference_id='hallo-other'))})


class UiDoubleTiles(SizeHost):
    def test_counts_all_states_with_active_offer(self):
        a = self.ident('IMDb Offline', 'tt1', 'Sendung', 2020)
        b = self.ident('ZDF Mediathek', 'z', 'Sendung')
        with self.db() as c:
            for wid, m, state, active in (('a', a, 'identified', 1), ('b', b, 'format', 1), ('c', dict(b, title='Andere'), 'pending', 0)):
                c.execute('INSERT INTO works(id,title,kind,meta,state,show_key,topic) VALUES(?,?,?,?,?,?,?)',
                          (wid, m['title'], 'series', json.dumps(m), state, catalog.showkey(m), 'Sendung'))
                c.execute("INSERT INTO offers(id,work_id,payload,special,rank,seen,active) VALUES(?,?,?,?,?,?,?)",
                          ('o' + wid, wid, '{}', '', 1, 1.0, active))
            self.assertEqual(catalog.ui_double_tiles(c), {catalog.key('Sendung'): 2})
            c.execute("UPDATE offers SET active=0 WHERE work_id='b'")
            self.assertEqual(catalog.ui_double_tiles(c), {})


class FirstIdleKeyPerVersion(unittest.TestCase):
    def test_key_contains_version(self):
        import inspect, catalog_service
        src = inspect.getsource(catalog_service.Service.topic_majority_idle)
        self.assertIn("'topic_tiles_'+version.VERSION", src)


if __name__ == '__main__':
    unittest.main()
