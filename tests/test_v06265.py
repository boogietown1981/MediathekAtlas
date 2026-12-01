"""0.6.265 – fernsehserien.de als Quelle für Reihen-Genre und Folgenliste (Björn 1.12.2026 22:44: freigegeben, rein privat).

Seitenaufbau nach der Mac-Messung (BEFUND-06263): Microdata TVSeries mit <meta itemprop="genre">, startDate; Episodenführer
mit TVSeason/TVEpisode. Testfall Celebrate Culture – Black SHEroes (ZDF, 2 Folgen, 05.05.2023); Namensgleichheit
„Flohmarkt“ (Kinderserie eines anderen Senders) darf nicht übernommen werden."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import catalog  # noqa: E402
import catalog_service  # noqa: E402
import fernsehserien as fs  # noqa: E402
import kids_rules  # noqa: E402

NAV = '<nav><a>Das Erste</a><a>ZDF</a><a>KiKA</a><a>RTL</a></nav>'


def series_html(name, genres, start, channel, guide=True):
    metas = ''.join('<meta itemprop="genre" content="%s">' % g for g in genres)
    return ('<html><head><title>%s – fernsehserien.de</title></head><body>%s<div itemscope itemtype="https://schema.org/TVSeries">'
            '<h1 itemprop="name">%s</h1>%s<meta itemprop="startDate" content="%s-05-05">'
            '<p>Deutsche TV-Premiere 05.05.%s %s</p>%s</div></body></html>'
            % (name, NAV, name, metas, start, start, channel, '<a href="/x/episodenguide">Episodenguide</a>' if guide else ''))


GUIDE = ('<div itemscope itemtype="http://schema.org/TVSeason"><meta itemprop="seasonNumber" content="1">'
         '<div itemscope itemtype="http://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="1">'
         '<span itemprop="name">Rise – Wie alles begann</span> <time>05.05.2023</time></div>'
         '<div itemscope itemtype="http://schema.org/TVEpisode"><meta itemprop="episodeNumber" content="2">'
         '<span itemprop="name">Shine – Der Weg zum Erfolg</span> <time>05.05.2023</time></div></div>')


class Opener:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url):
        path = url.replace(fs.BASE, '')
        self.calls.append(path)
        hit = self.pages.get(path)
        if isinstance(hit, int):
            return hit, ''
        return (200, hit) if hit else (404, '')


@contextmanager
def _db(path):
    c = sqlite3.connect(path, timeout=10);c.row_factory = sqlite3.Row
    try:
        yield c;c.commit()
    finally:
        c.close()


def offer(title, topic, channel, n, stamp=1683300000):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': 1700, 'description': '', 'timestamp': stamp,
            'url_video': 'https://example.org/%s.mp4' % n}


class Parse(unittest.TestCase):
    def test_series_and_guide(self):
        info = fs.parse_series(series_html('Celebrate Culture – Black SHEroes', ['Dokuserien', 'Dokumentation', 'Kunst & Kultur'], 2023, 'ZDF'))
        self.assertEqual(info['name'], 'Celebrate Culture – Black SHEroes')
        self.assertEqual(info['genres'], ['Dokumentation', 'Kultur'])          # Grobgattung nur ohne Feingenre
        self.assertEqual(info['start'], 2023)
        self.assertTrue(info['guide'])
        eps = fs.parse_guide(GUIDE)
        self.assertEqual([(e['season'], e['episode'], e['title'], e['date']) for e in eps],
                         [(1, 1, 'Rise – Wie alles begann', '05.05.2023'), (1, 2, 'Shine – Der Weg zum Erfolg', '05.05.2023')])
        self.assertEqual(fs.genres(['Show-/Talk-/Musikserien']), [])            # zu grob
        self.assertEqual(fs.genres(['Kinderserien', 'Familienserie']), ['Familie'])
        self.assertEqual(fs.slugs('Schwaben + Altbayern'), ['schwaben-altbayern', 'schwaben-und-altbayern'])
        self.assertEqual(fs.slugs('Celebrate Culture - Black SHEroes'), ['celebrate-culture-black-sheroes'])

    def test_judge(self):
        info = fs.parse_series(series_html('Flohmarkt', ['Kinderserien', 'Familienserie'], 1998, 'KiKA'))
        ok, why = fs.judge(info, 'Flohmarkt', ['SWR'], [2025])
        self.assertFalse(ok)
        self.assertIn('Sender', why)                                            # Navigationsleiste zählt nicht
        ok, _ = fs.judge(info, 'Flohmarkt', ['KiKA'], [2025])
        self.assertTrue(ok)
        self.assertFalse(fs.judge(info, 'Flohmarkt live', ['KiKA'], [2025])[0])   # anderer Name
        late = fs.parse_series(series_html('Neu', ['Dokumentation'], 2026, 'ZDF'))
        self.assertFalse(fs.judge(late, 'Neu', ['ZDF'], [2023])[0])               # beginnt nach unseren Sendungen
        self.assertTrue(fs.judge(late, 'Neu', ['ZDF'], [2025])[0])


class Service(unittest.TestCase):
    def setUp(self):
        fs._STATE.update(last=0.0, hour=0.0, used=0, paused_until=0.0)
        self.old_pause, fs.PAUSE = fs.PAUSE, 0
        self.addCleanup(setattr, fs, 'PAUSE', self.old_pause)
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name);self.path = self.root / 'catalog.db'
        with _db(self.path) as c:
            catalog.initialize(c)
            catalog.ingest(c, [offer('Celebrate Culture - Black SHEroes: Rise – Wie alles begann', 'Celebrate Culture - Black SHEroes', 'ZDF', 1),
                               offer('Shine – Der Weg zum Erfolg', 'Celebrate Culture - Black SHEroes', 'ZDF', 2),
                               offer('Flohmarkt vom 3.5.', 'Flohmarkt', 'SWR', 3), offer('Börse am Abend', 'Börse', 'ARD', 4)])
            c.execute('DELETE FROM work_genres')
            for w in c.execute('SELECT id,topic,meta FROM works').fetchall():
                m = json.loads(w['meta']);m.update(kind='series', title=w['topic'], genres=[], genre_source='Unbekannt')
                c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state='format' WHERE id=?",
                          (w['topic'], w['topic'].lower(), json.dumps(m), w['id']))
            # eine Folge trägt schon ein aus dem Namen abgeleitetes „Kultur“ (wie in BEFUND-06263)
            wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title') LIKE 'Shine%'").fetchone()[0]
            m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
            m.update(genres=['Kultur'], genre_source='Sender (abgeleitet)')
            c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
            c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, 'Kultur'))
        self.settings = {}
        self.service = catalog_service.Service(lambda: _db(self.path), lambda: self.settings, threading.Event(), self.root)
        self.pages = {'/celebrate-culture-black-sheroes': series_html('Celebrate Culture – Black SHEroes',
                                                                        ['Dokuserien', 'Dokumentation', 'Kunst & Kultur'], 2023, 'ZDF'),
                      '/celebrate-culture-black-sheroes/episodenguide': GUIDE,
                      '/flohmarkt': series_html('Flohmarkt', ['Kinderserien', 'Familienserie'], 1998, 'KiKA', guide=False)}

    def works(self, c, show):
        out = {}
        for wid, meta in c.execute("SELECT id,meta FROM works WHERE show_key=?", (show,)):
            title = c.execute("SELECT json_extract(payload,'$.title') FROM offers WHERE work_id=?", (wid,)).fetchone()[0]
            out[title] = (json.loads(meta), {g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))})
        return out

    def test_celebrate_culture_whole_series(self):
        opener = Opener(self.pages)
        self.assertEqual(self.service.backfill_fernsehserien(opener=opener), 2)
        with _db(self.path) as c:
            got = self.works(c, 'celebrate culture - black sheroes')
            for title, (m, genres) in got.items():
                self.assertEqual(genres, {'Dokumentation', 'Kultur'}, title)
                self.assertEqual(m['genre_source'], fs.SOURCE)
                self.assertEqual(m['fs_path'], '/celebrate-culture-black-sheroes')
            self.assertEqual(got['Shine – Der Weg zum Erfolg'][0]['fs_episode'],
                             {'season': 1, 'episode': 2, 'title': 'Shine – Der Weg zum Erfolg', 'date': '05.05.2023'})
            self.assertEqual(got['Celebrate Culture - Black SHEroes: Rise – Wie alles begann'][0]['fs_episode']['episode'], 1)
            # Flohmarkt: Kinderserie von KiKA, unsere Sendung läuft im SWR → nichts übernommen
            flo = self.works(c, 'flohmarkt')
            self.assertEqual(list(flo.values())[0][1], set())
            self.assertNotIn('fs_path', list(flo.values())[0][0])
            show = catalog.show_detail(c, 'celebrate culture - black sheroes')['show']
            self.assertEqual(show['fs_path'], '/celebrate-culture-black-sheroes')
        # zweiter Lauf: alles in der Frist geprüft, kein Abruf
        before = len(opener.calls)
        self.assertEqual(self.service.backfill_fernsehserien(opener=opener), 0)
        self.assertEqual(len(opener.calls), before)
        self.assertIn('fernsehserien.de', kids_rules.DERIVED_SOURCES)

    def test_block_pauses_without_marking(self):
        opener = Opener({**self.pages, '/celebrate-culture-black-sheroes': 429})
        self.assertEqual(self.service.backfill_fernsehserien(opener=opener), 0)
        self.assertGreater(fs._STATE['paused_until'], 0)
        with _db(self.path) as c:
            self.assertNotIn('celebrate culture - black sheroes', catalog.get_state(c, 'fs_checked', {}) or {})
        calls = len(opener.calls)
        self.assertEqual(self.service.backfill_fernsehserien(opener=Opener(self.pages)), 0)   # Pause gilt
        self.assertEqual(len(opener.calls), calls)

    def test_switch_off(self):
        self.settings['fernsehserien'] = False
        self.assertIsNone(self.service.fernsehserien_hourly(force=True))


class LocalFranchisePrefix(unittest.TestCase):
    """Björn 1.12. 23:20: „Das Imperium schlägt zurück“ – drei Dateien, zwei Kacheln (2 Fassungen + 1 einzeln)."""
    def rows(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_v06182 import row
        t = 'Das Imperium schlägt zurück'
        return [row(1, 'Filme/Das Imperium schlägt zurück (1980).mkv', ref='tt0080684', ref_title=t, ref_year=1980, minutes=124),
                row(2, 'Filme/Das Imperium schlägt zurück - 1080p.mkv', ref='tt0080684', ref_title=t, ref_year=1980, minutes=124, gb=8),
                row(3, 'Star Wars/Star Wars Episode V - Das Imperium schlägt zurück (1980).mp4', ref='tt0080684', ref_title=t,
                    ref_year=1980, minutes=127)]

    def test_series_prefix_is_same_film(self):
        import lokal
        out = lokal.group_versions(self.rows())
        self.assertEqual(len(out), 1)
        self.assertEqual(len(out[0]['versions']), 3)

    def test_episode_number_between_title_words(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_v06182 import row
        import lokal
        t = 'Star Wars: Das Erwachen der Macht'
        out = lokal.group_versions([row(1, 'Filme/Star Wars - Das Erwachen der Macht (2015).mkv', ref='tt2488496', ref_title=t, ref_year=2015, minutes=138),
                                    row(2, 'SW/Star Wars Episode VII - Das Erwachen der Macht (2015).mp4', ref='tt2488496', ref_title=t, ref_year=2015, minutes=138)])
        self.assertEqual(len(out), 1)

    def test_suffix_still_other_film(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_v06182 import row
        import lokal
        out = lokal.group_versions([row(1, 'Barbie Dreamtopia - Chelsea im Traumland.mp4', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=45),
                                    row(2, 'Barbie  Dreamtopia - (2016) - 720p - H264 AAC.mp4', ref_title='Barbie: Dreamtopia', ref_year=2016, minutes=41)])
        self.assertEqual(len(out), 2)

    def test_split_reason_for_diagnosis(self):
        import lokal
        a, b, c = self.rows()
        self.assertIn('keine Regel', lokal.split_reason(a, b))
        c['_facts'] = lokal._file_facts('/share/Das Imperium schlägt zurück (1997) Special Edition.mkv')
        self.assertIn('Jahr im Dateinamen passt nicht', lokal.split_reason(a, c))
        c['reference'] = {**c['reference'], 'id': 'tt9999999'}
        self.assertEqual(lokal.split_reason(a, c), 'verschiedene Kennungen derselben Datenbank')
        a['duration'] = 60 * 60
        self.assertIn('Laufzeit', lokal.split_reason(a, b))


if __name__ == '__main__':
    unittest.main()
