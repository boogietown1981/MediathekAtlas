"""0.6.269 – externe Bewertung 2.12.: totes Netzkino-Swift-Fenster entfernt, Modulliste als Pflichtprüfung im Bau,
Netzkino-Abdeckung ehrlich „unbekannt“ mit Zahlen."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class SwiftGone(unittest.TestCase):
    def test_no_helper_no_route_no_build_step(self):
        self.assertFalse((ROOT / 'netzkino_webplayer.swift').exists())
        self.assertNotIn('netzkino-watch', (ROOT / 'server.py').read_text(encoding='utf-8'))
        build = (ROOT / 'build_macos.py').read_text(encoding='utf-8')
        self.assertNotIn('swiftc', build)
        self.assertNotIn('WARNUNG', build)
        self.assertIn("sys.exit('FEHLER: macOS-Modulliste weicht ab", build)

    def test_route_answers_404_now(self):
        import server
        self.assertIsNone(server.ROUTES.find('POST', '/api/netzkino-watch', 'api'))


class Coverage(unittest.TestCase):
    def test_state_and_ui_say_unknown(self):
        src = (ROOT / 'netzkino.py').read_text(encoding='utf-8')
        self.assertIn("'coverage':'unknown'", src)
        js = (ROOT / 'web' / 'netzkino.js').read_text(encoding='utf-8')
        self.assertIn('Abdeckung unbekannt (Netzkino nennt keine Gesamtzahl)', js)
        self.assertIn('id="netzkino-coverage"', (ROOT / 'web' / 'index.html').read_text(encoding='utf-8'))

    def test_state_value(self):
        import tempfile
        import netzkino
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(netzkino.state(Path(d))['coverage'], 'unknown')


class LocalStrongPairs(unittest.TestCase):
    """Mac-Befund D1 (0.6.265 an Kopie von Björns lokal.sqlite3): echte Dateimuster, je zwei Ordner."""
    def row(self, i, path, title, tt, year, minutes, nfo=True):
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v06182 import row
        import lokal
        r = row(i, 'x.mkv', ref=tt, ref_title=title, ref_year=year, minutes=minutes)
        r['_facts'] = lokal._file_facts(path)
        r['imdb_id'] = tt if nfo else ''
        return r

    def tiles(self, rows):
        import lokal
        return [(r['_facts']['file'], len(r.get('versions') or []) or 1, len(r.get('parts') or []))
                for r in lokal.group_versions(rows)]

    def test_star_wars_patterns(self):
        cases = [('Das Imperium schlägt zurück', 'tt0080684', 1980, 128, 'Star Wars_ Das Imperium schlägt zurück (Episode V).mkv'),
                 ('Krieg der Sterne', 'tt0076759', 1977, 125, 'Star Wars_ Eine Neue Hoffnung (Episode IV).mkv'),
                 ('Star Wars: Das Erwachen der Macht', 'tt2488496', 2015, 138, 'Star Wars- Das Erwachen der Macht (Episode VII).mp4')]
        for title, tt, year, minutes, odd in cases:
            rows = [self.row(1, '/share/Movie/%s (%d).mkv' % (title.replace(':', ''), year), title, tt, year, minutes),
                    self.row(2, '/share/Movie/%s (%d) 1080p.mkv' % (title.replace(':', ''), year), title, tt, year, minutes),
                    self.row(3, '/share/Dropbox/Movie-1/' + odd, title, tt, year, minutes)]
            out = self.tiles(rows)
            self.assertEqual(len(out), 1, (title, out))
            self.assertEqual(out[0][1], 3)

    def test_english_name_and_end_numbers(self):
        out = self.tiles([self.row(1, '/a/Die Eiskönigin - Völlig unverfroren (2013).mkv', 'Die Eiskönigin - Völlig unverfroren', 'tt2294629', 2013, 102),
                          self.row(2, '/b/Frozen (2013).mkv', 'Die Eiskönigin - Völlig unverfroren', 'tt2294629', 2013, 102)])
        self.assertEqual(len(out), 1)
        out = self.tiles([self.row(1, '/a/Mad Max 2 - Der Vollstrecker (1981).mkv', 'Mad Max II - Der Vollstrecker', 'tt0082694', 1981, 96),
                          self.row(2, '/b/Mad Max II - Der Vollstrecker (1981).mkv', 'Mad Max II - Der Vollstrecker', 'tt0082694', 1981, 96)])
        self.assertEqual(len(out), 1)

    def test_still_separate(self):
        # ohne NFO-Kennung: weiter getrennt (Dateiname ohne gemeinsames Wort)
        out = self.tiles([self.row(1, '/a/Die Eiskönigin (2013).mkv', 'Die Eiskönigin', 'tt2294629', 2013, 102, nfo=False),
                          self.row(2, '/b/Frozen (2013).mkv', 'Die Eiskönigin', 'tt2294629', 2013, 102, nfo=False)])
        self.assertEqual(len(out), 2)
        # gleiche Kennung, Laufzeit über 2 % verschieden und Zusatztitel (Barbie 45/41): getrennt
        out = self.tiles([self.row(1, '/a/Barbie Dreamtopia - Chelsea im Traumland.mp4', 'Barbie: Dreamtopia', 'tt5788866', 2016, 45),
                          self.row(2, '/a/Barbie  Dreamtopia - (2016) - 720p.mp4', 'Barbie: Dreamtopia', 'tt5788866', 2016, 41)])
        self.assertEqual(len(out), 2)
        # falsche NFO auf einem anderen Film (Terminator 3 mit Kennung von 2): Laufzeit trennt
        out = self.tiles([self.row(1, '/a/Terminator 2 (1991).mkv', 'Terminator 2', 'tt0103064', 1991, 156),
                          self.row(2, '/b/Terminator 3 - Rebellion der Maschinen.mkv', 'Terminator 2', 'tt0103064', 1991, 109)])
        self.assertEqual(len(out), 2)
        # Teile einer Disc mit gleicher Laufzeit im selben Ordner bleiben Teile (Four Seasons 54/62/54/62)
        rows = [self.row(i, '/share/Filme/The Four Seasons (2002)/The Four Seasons - Splendid %s %d.mkv' % (n, i), 'The Four Seasons',
                         'tt4009722', 2002, 54 if i % 2 else 62) for i, n in enumerate(('Spring', 'Summer', 'Autumn', 'Winter'), 1)]
        out = self.tiles(rows)
        self.assertEqual([(o[1], o[2]) for o in out], [(1, 4)])
        # CD1/CD2 gleicher Laufzeit bleiben Teile
        out = self.tiles([self.row(1, '/a/Film CD1.avi', 'Film', 'tt0000011', 2000, 50), self.row(2, '/a/Film CD2.avi', 'Film', 'tt0000011', 2000, 50)])
        self.assertEqual([(o[1], o[2]) for o in out], [(1, 2)])


class FsOrder(unittest.TestCase):
    def test_small_genreless_shows_not_last(self):
        import sqlite3, tempfile, json
        import catalog
        sys.path.insert(0, str(ROOT / 'tests'))
        from test_v06263 import offer
        with tempfile.TemporaryDirectory() as d:
            c = sqlite3.connect(Path(d) / 'c.db');c.row_factory = sqlite3.Row
            catalog.initialize(c)
            rows = [offer('M%d %d' % (k, i), 'Magazin %d' % k, 'ARD', 'm%d_%d' % (k, i)) for k in range(6) for i in range(30 - k)]
            rows += [offer('Black SHEroes %d' % i, 'Celebrate Culture - Black SHEroes', 'ZDF', 'c%d' % i) for i in range(2)]
            catalog.ingest(c, rows)
            for w in c.execute('SELECT id,topic,meta FROM works').fetchall():
                m = json.loads(w['meta']);m.update(kind='series', title=w['topic'])
                c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=? WHERE id=?", (w['topic'], w['topic'].lower(), json.dumps(m), w['id']))
            c.commit()
            keys = [x['show_key'] for x in catalog.fs_candidates(c, 4, 90, 30)]
            self.assertEqual(keys[0], 'magazin 0')                      # größte zuerst
            self.assertEqual(keys[1], 'celebrate culture - black sheroes')   # dann die kleinste ganz ohne Genre
            c.close()


if __name__ == '__main__':
    unittest.main()
