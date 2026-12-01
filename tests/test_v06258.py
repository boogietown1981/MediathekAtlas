"""0.6.258 – Björn 1.12.2026: 697 Filme und 3.586 Reihen ohne Genre („Unbekannt“), z. B. „Der grässliche Ghul“ von KiKA –
„kann man da nicht ableiten, dass das ein Kinderfilm/Animationsfilm ist“. Nur sichere Senderangaben: Kindersender,
feste Kopfzeile, Rubrik/Sendungsname; TMDB-Kennungen fragen TMDB. Freier Beschreibungstext zählt nie."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import catalog  # noqa: E402
import catalog_service  # noqa: E402


def offer(title, topic, channel, n, description='', duration=5400):
    return {'title': title, 'topic': topic, 'channel': channel, 'duration': duration, 'description': description,
            'url_video': 'https://example.org/%s-%d.mp4' % (channel.replace(' ', ''), n)}


class Header(unittest.TestCase):
    def test_header_only(self):
        cases = [('Berlin Kastanienallee', 'Dokumentation Deutschland 2020 +++ Sie ist …', ['Dokumentation']),
                 ('Das Licht in einem dunklen Haus - Krimidrama, Deutschland 2022', 'Wer bringt …', ['Krimidrama']),
                 ('Das Weihnachtsschnitzel | Komödie', 'Spielfilm Deutschland 2022 +++ …', ['Komödie']),
                 ('X', 'Krimi, Deutschland 2019. Text', ['Krimi']),
                 # Spielfilm/Fernsehfilm sagen kein Genre; freier Text nie
                 ('Junge Liebe · Der Ranger (5)', 'Spielfilm Deutschland 2021 Auf der Suche', []),
                 ('Der Wettbewerb', 'Fernsehfilm Österreich/Deutschland 2012 +++ Hubert', []),
                 ('Roger Schawinski im Gespräch', '«Inshallah» – diesen Titel trägt der Dokumentarfilm, den …', []),
                 ('Zwei am großen See', 'Kurzweilige und vergnügliche Heimat-Komödie vor dem Hintergrund', []),
                 ('HipHorses', 'Pferde und Western-Reiten mit …', []),
                 ('Teil 2 - Drama, ein Abend mit 2019', '', [])]
        for title, desc, want in cases:
            self.assertEqual(catalog.header_genres(title, desc), want, title)


class Derived(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'catalog.db'
        self.c = sqlite3.connect(self.path);self.c.row_factory = sqlite3.Row
        self.addCleanup(self.c.close)
        catalog.initialize(self.c)

    def put(self, rows, kind='movie', meta=None):
        catalog.ingest(self.c, rows)
        self.c.execute('DELETE FROM work_genres')
        for w in self.c.execute('SELECT id,meta,title,topic FROM works').fetchall():
            m = json.loads(w['meta']);m['genres'] = [];m.pop('genre_source', None)
            for key, value in (meta or {}).get(w['title'], {}).items():
                m[key] = value
            k = m.get('kind') or kind
            if k == 'series':
                m.update(kind='series', title=w['topic'], year=None)
                self.c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state='identified' WHERE id=?",
                               (w['topic'], catalog.showkey(m), json.dumps(m), w['id']))
            else:
                m['kind'] = 'movie'
                self.c.execute("UPDATE works SET kind='movie',meta=?,state='identified' WHERE id=?", (json.dumps(m), w['id']))

    def genres(self):
        out = {}
        for r in self.c.execute('SELECT w.title,w.meta,g.genre FROM works w LEFT JOIN work_genres g ON g.work_id=w.id'):
            entry = out.setdefault(r['title'], [set(), json.loads(r['meta']).get('genre_source')])
            if r['genre']:
                entry[0].add(r['genre'])
        return out

    def test_films(self):
        self.put([offer('Der grässliche Ghul', 'Filme', 'KiKA', 1, 'Jedes Jahr kommen die Monster aus Halloween Stadt …'),
                  offer('Berlin Kastanienallee', 'Berlin Kastanienallee', 'RBB', 2, 'Dokumentation Deutschland 2020 +++ Sie ist'),
                  offer('Macherinnen – die neue Ära im Basketball', 'Dokus', 'ZDF', 3, 'Deutschlands Basketballerinnen …'),
                  offer('Heute bin ich Samba', 'Fernsehfilm', 'ARD', 4, 'Ein Film über …'),
                  offer('Roger Schawinski im Gespräch', 'Schawinski', 'SRF', 5, 'diesen Titel trägt der Dokumentarfilm, den …')])
        stats = {}
        n, samples, _ = catalog.backfill_genres(self.c, None, stats=stats)
        g = self.genres()
        self.assertEqual(g['Der grässliche Ghul'], [{'Kinder'}, 'Sender (abgeleitet)'])
        self.assertEqual(g['Berlin Kastanienallee'], [{'Dokumentation'}, catalog.HEADER_SOURCE])
        self.assertEqual(g['Macherinnen – die neue Ära im Basketball'][0], {'Dokumentation'})
        self.assertEqual(g['Heute bin ich Samba'][0], set())             # „heute“ im Filmtitel ist keine Nachrichtensendung
        self.assertEqual(g['Roger Schawinski im Gespräch'][0], set())    # freier Text zählt nicht
        self.assertEqual((n, stats), (3, {'kindersender': 1, 'kopfzeile': 1, 'rubrik': 1}))
        self.assertEqual(catalog.backfill_genres(self.c, None)[0], 0)    # nur einmal

    def test_series_name_and_kids_channel_before_siblings(self):
        self.put([offer('Folge %d' % i, 'Yoga-Magazin', 'ORF', i, duration=1500) for i in range(2)] +
                 [offer('Folge %d' % i, 'PEEKs ZOO', 'KiKA', 10 + i, duration=1500) for i in range(2)] +
                 [offer('Folge %d' % i, 'Ökochecker', 'ARD', 20 + i, duration=1500) for i in range(2)], kind='series')
        catalog.backfill_genres(self.c, None)
        g = self.genres()
        self.assertEqual(g['Yoga-Magazin'][0], {'Magazin'})
        self.assertEqual(g['PEEKs ZOO'][0], {'Kinder'})
        self.assertEqual(g['Ökochecker'][0], set())                      # nichts Sicheres: bleibt offen

    def test_tmdb(self):
        self.put([offer('Märkte der Welt', 'Märkte der Welt', 'ARTE.DE', i, duration=1500) for i in range(3)] +
                 [offer('Ein Jahr in Kanadas Wildnis', 'Wildnis', 'PHOENIX', 9)],
                 meta={'Ein Jahr in Kanadas Wildnis': {'provider': 'TMDB', 'reference_id': '206361'}})
        for w in self.c.execute("SELECT id,meta FROM works WHERE title='Märkte der Welt'").fetchall():
            m = json.loads(w['meta']);m.update(kind='series', title='Märkte der Welt', year=None, provider='TMDB', reference_id='279186')
            self.c.execute("UPDATE works SET kind='series',title='Märkte der Welt',show_key=?,meta=? WHERE id=?",
                           (catalog.showkey(m), json.dumps(m), w['id']))
        todo = catalog.tmdb_genre_candidates(self.c, now=1000)
        self.assertEqual(sorted(k for _, _, k in todo), ['movie/206361', 'tv/279186'])      # eine Reihe nur einmal
        n, _ = catalog.apply_tmdb_genres(self.c, {'tv/279186': ['Dokumentarfilm'], 'movie/206361': None}, now=1000)
        self.assertEqual(n, 3)                                                              # alle drei Folgen
        self.assertEqual(self.genres()['Märkte der Welt'], [{'Dokumentation'}, catalog.TMDB_GENRE_SOURCE])
        # gescheiterter Abruf wird wieder versucht, ein beantworteter erst nach 30 Tagen
        self.assertEqual([k for _, _, k in catalog.tmdb_genre_candidates(self.c, now=2000)], ['movie/206361'])

    def test_service_without_db_during_fetch(self):
        self.put([offer('Ein Jahr in Kanadas Wildnis', 'Wildnis', 'PHOENIX', 9)],
                 meta={'Ein Jahr in Kanadas Wildnis': {'provider': 'TMDB', 'reference_id': '206361'}})
        self.c.commit()
        open_during = []
        svc = catalog_service.Service.__new__(catalog_service.Service)
        svc.stop = threading.Event()
        svc.settings = lambda: {'tmdb': 'k' * 32}
        state = {'open': 0}

        @contextmanager
        def db():
            c = sqlite3.connect(self.path);c.row_factory = sqlite3.Row;state['open'] += 1
            try:
                with c:
                    yield c
            finally:
                state['open'] -= 1;c.close()
        svc.db = db

        def fetch(path, key):
            open_during.append(state['open'])
            return {'genres': [{'id': 99, 'name': 'Dokumentarfilm'}]}
        self.assertEqual(svc.backfill_tmdb_genres(fetch=fetch, pause=0), 1)
        self.assertEqual(open_during, [0])
        svc.settings = lambda: {}
        self.assertEqual(svc.backfill_tmdb_genres(fetch=fetch, pause=0), 0)       # ohne TMDB-Zugang nichts


if __name__ == '__main__':
    unittest.main()
