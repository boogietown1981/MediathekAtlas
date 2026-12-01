"""0.6.263 – Nacharbeit Mac-Befund 0.6.262 (BEFUND-06262).

* L1: Werkkatalog-Filter „Ohne Genre“ bei Reihen 188–240 s (korrelierte Unterabfrage je Folge, SR info ~3.000 Folgen).
* K1: ARD-Kinderkennzeichen – Kinderhinweise zuerst fragen („Anna“ stand an Stelle 274 von 1.236).
* Björn 1.12. 23:10 (Celebrate Culture): „ist die Serie eindeutig einem Genre zugeordnet, gilt es für alle Folgen“ – auch bei
  nur 1–2 Folgen mit eigenem Genre, wenn sie übereinstimmen und die Reihe kein Sammelthema/keine Riesenreihe ist.
* tt4009722: kein IMDb-Archiv-Film ohne Jahr und Laufzeit für einen Film mit Jahr.
"""
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import catalog  # noqa: E402
import genre_sources  # noqa: E402
import matching  # noqa: E402


def offer(title, topic, channel, n, duration=1800, url='', description=''):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'description': description,
            'url_video': 'https://example.org/%s.mp4' % n, 'url_website': url}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.c = sqlite3.connect(Path(tmp.name) / 'catalog.db');self.c.row_factory = sqlite3.Row
        self.addCleanup(self.c.close)
        catalog.initialize(self.c)

    def as_series(self, state='format'):
        self.c.execute('DELETE FROM work_genres')
        for w in self.c.execute('SELECT id,topic,meta FROM works').fetchall():
            m = json.loads(w['meta']);m.update(kind='series', title=w['topic'], genres=[], genre_source='Unbekannt')
            self.c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state=? WHERE id=?",
                           (w['topic'], w['topic'].lower(), json.dumps(m), state, w['id']))

    def give(self, title, genres, source='IMDb Offline'):
        wid = self.c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title')=?", (title,)).fetchone()[0]
        m = json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])
        m.update(genres=genres, genre_source=source)
        self.c.execute('UPDATE works SET meta=? WHERE id=?', (json.dumps(m), wid))
        for g in genres:
            self.c.execute('INSERT INTO work_genres VALUES(?,?)', (wid, g))

    def genres(self, title):
        wid = self.c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title')=?", (title,)).fetchone()[0]
        return {g for (g,) in self.c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))}


class Filter(Base):
    def test_no_genre_filter_fast_on_big_show(self):
        rows = [offer('SR info %d' % i, 'SR info', 'SR', 'a%d' % i, 300) for i in range(5000)]
        rows += [offer('B %d' % i, 'Reihe %d' % (i // 10), 'ARD', 'b%d' % i) for i in range(400)]
        catalog.ingest(self.c, rows)
        self.as_series()
        for k in range(0, 40, 2):
            self.give('B %d' % (k * 10), ['Dokumentation'])
        self.c.commit();catalog.invalidate_listings()
        started = time.monotonic()
        none = catalog.listing(self.c, kind='series', genre='Ohne Genre')
        some = catalog.listing(self.c, kind='series', genre=catalog.UNKNOWN_EPISODES)
        seconds = time.monotonic() - started
        self.assertLess(seconds, 2.0)                       # vorher ~10 s auf dieser Maschine, am Mac 188–240 s
        self.assertEqual(none['total'], 21)                 # SR info + 20 Reihen ohne Genre
        self.assertEqual(some['total'], 20)
        tree = {(r['kind'], r['genre']): r['n'] for r in catalog.tree(self.c)}
        self.assertEqual(tree[('series', 'Ohne Genre')], none['total'])
        self.assertEqual(tree[('series', catalog.UNKNOWN_EPISODES)], some['total'])


class FewSiblings(Base):
    def test_celebrate_culture_one_episode_decides(self):
        catalog.ingest(self.c, [offer('Black SHEroes %d' % i, 'Celebrate Culture - Black SHEroes', 'ZDF', 'c%d' % i, 1700) for i in range(1, 5)])
        self.as_series('identified')
        self.give('Black SHEroes 1', ['Dokumentation'])
        stats = {}
        catalog.backfill_genres(self.c, None, stats=stats)
        for i in range(2, 5):
            self.assertEqual(self.genres('Black SHEroes %d' % i), {'Dokumentation'})
        self.assertEqual(stats.get('reihe_wenige_einhellig'), 3)

    def test_two_disagreeing_take_only_common(self):
        catalog.ingest(self.c, [offer('X %d' % i, 'Reihe X', 'ARD', 'x%d' % i) for i in range(1, 5)])
        self.as_series('identified')
        self.give('X 1', ['Krimi', 'Drama'])
        self.give('X 2', ['Krimi', 'Komödie'])
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('X 3'), {'Krimi'})
        catalog.ingest(self.c, [offer('Y %d' % i, 'Reihe Y', 'ARD', 'y%d' % i) for i in range(1, 4)])
        self.as_series('identified')
        self.give('Y 1', ['Krimi'])
        self.give('Y 2', ['Komödie'])
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('Y 3'), set())                 # widersprüchlich: nichts

    def test_big_show_and_container_stay_open(self):
        rows = [offer('News %d' % i, 'SR info', 'SR', 'n%d' % i, 300) for i in range(60)]
        rows += [offer('Film %d' % i, 'Filme im MDR', 'MDR', 'f%d' % i, 5400) for i in range(1, 4)]
        catalog.ingest(self.c, rows)
        self.as_series('format')
        self.give('News 0', ['Kultur'])                              # eine Einzelzuordnung unter 60 Beiträgen
        self.give('Film 1', ['Western'])
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('News 5'), set())
        self.assertEqual(self.genres('Film 2'), set())


class ArdOrder(Base):
    def test_kids_first(self):
        url = 'https://www.ardmediathek.de/video/x/y/br/Y3JpZDovL2JyLmRl%s'
        rows = [offer('Folge %d' % i, 'Magazin %d' % i, 'NDR', 'm%d' % i, url=url % ('m%d' % i)) for i in range(300)]
        rows += [offer('Der Film', 'Anna im Land der tausend Seen', 'BR', 'anna', url=url % 'anna',
                     description='Ein Abenteuer für Kinder ab 6 Jahren.')]
        rows += [offer('Folge 1', 'Sesamstraße', 'NDR', 'sesam', url=url % 'sesam')]
        rows += [offer('Folge 2', 'Wissen', 'KiKA', 'kika', url=url % 'kika')]
        catalog.ingest(self.c, rows)
        self.as_series()
        first = [k for k, *_ in genre_sources.ard_candidates(self.c, limit=2)]
        self.assertEqual(first, ['show:wissen', 'show:sesamstraße'])   # 0.6.264: Kinderwort im Text zieht nicht mehr vor


class YearlessArchive(unittest.TestCase):
    def test_film_with_year_not_on_yearless_entry(self):
        meta = {'kind': 'movie', 'year': 2002, 'title': 'The Four Seasons'}
        bare = {'kind': 'movie', 'provider': 'IMDb Offline', 'year': None, 'similarity': 1.0, 'reference_id': 'tt4009722'}
        self.assertIn('IMDb-Eintrag ohne Jahr und Laufzeit – Name allein ist kein Beleg', matching.issues(meta, bare))
        self.assertEqual(matching.issues(meta, {**bare, 'imdb_runtime_seconds': 3300}), [])
        self.assertEqual(matching.issues(meta, {**bare, 'reason': 'IMDb-Nummer aus der NFO-Datei'}), [])
        self.assertEqual(matching.issues({'kind': 'movie', 'title': 'Ohne Jahr'}, bare), [])

    def test_parody_is_satire(self):
        self.assertEqual(genre_sources.genres(['parody', 'crime television series']), ['Krimi', 'Satire'])


if __name__ == '__main__':
    unittest.main()
