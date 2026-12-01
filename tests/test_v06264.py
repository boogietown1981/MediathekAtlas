"""0.6.264 – Korrekturen Mac-Befund 0.6.263 (BEFUND-06263), Genauigkeit vor Menge.

* M1: „1–2 einhellige Folgen“ übertrug aus Namen abgeleitete Sendergenres (Fit mit Felix → Kultur, plan b → Talk) und lief
  in Sammelthemen („Trailer“, „Beitrag“). Jetzt nur Kennungs-Genres, keine Sammelthemen, eigene rücknehmbare Quelle.
* M2: ARD-Kinderkennzeichen einer Folge („Happy Birthday, Sesamstraße!“) machte die Reihe „Klassik“ zu Kinderinhalt.
* K1: keine Wortliste mehr (Landesschau, BRISANT …), nur Kindersender und bekannte Kinderreihe im Sendungsnamen.
* Filter-Listen mit Genre werden nach dem Nachtrag verworfen."""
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
import genre_sources  # noqa: E402
from test_v06263 import Base, offer  # noqa: E402


class FewSiblings(Base):
    def test_derived_genre_not_spread(self):
        catalog.ingest(self.c, [offer('Felix %d' % i, 'Fit mit Felix', 'ARD', 'f%d' % i, 900) for i in range(1, 5)])
        self.as_series('identified')
        self.give('Felix 1', ['Kultur'], 'Sender (abgeleitet)')
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('Felix 3'), set())

    def test_reference_and_derived_must_agree(self):
        catalog.ingest(self.c, [offer('P %d' % i, 'plan b', 'ZDF', 'p%d' % i) for i in range(1, 5)])
        self.as_series('identified')
        self.give('P 1', ['Dokumentation'], 'IMDb Offline')
        self.give('P 2', ['Talk'], 'Sender (abgeleitet)')
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('P 3'), set())

    def test_container_topics(self):
        for n, topic in enumerate(('Trailer', 'Beitrag', 'Clips')):
            catalog.ingest(self.c, [offer('%s %d' % (topic, i), topic, 'ARD', '%d-%d' % (n, i), 120) for i in range(1, 4)])
        self.as_series('format')
        for topic in ('Trailer', 'Beitrag', 'Clips'):
            self.give('%s 1' % topic, ['Drama'], 'IMDb Offline')
        catalog.backfill_genres(self.c, None)
        for topic in ('Trailer', 'Beitrag', 'Clips'):
            self.assertEqual(self.genres('%s 2' % topic), set(), topic)

    def test_reference_spreads_with_own_source_and_undo(self):
        catalog.ingest(self.c, [offer('S %d' % i, 'Celebrate Culture - Black SHEroes', 'ZDF', 's%d' % i, 1700) for i in range(1, 4)])
        self.as_series('identified')
        self.give('S 1', ['Dokumentation'], 'IMDb Offline')
        catalog.backfill_genres(self.c, None)
        self.assertEqual(self.genres('S 2'), {'Dokumentation'})
        wid = self.c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title')='S 2'").fetchone()[0]
        self.assertEqual(json.loads(self.c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0])['genre_source'],
                         catalog.FEW_SOURCE)
        # die übertragenen Genres zählen nie als eigene Geschwister-Genres
        self.assertEqual(catalog.few_sibling_genres(self.c, 'celebrate culture - black sheroes'), ['Dokumentation'])
        self.assertEqual(catalog.undo_few_sibling(self.c), 2)
        self.assertEqual(self.genres('S 2'), set())
        self.assertEqual(self.genres('S 1'), {'Dokumentation'})


@contextmanager
def _db(path):
    c = sqlite3.connect(path, timeout=10);c.row_factory = sqlite3.Row
    try:
        yield c;c.commit()
    finally:
        c.close()


def page(item_child, show_child, lo=None, hi=None):
    return {'isChildContent': item_child, 'targetAudienceAgeMin': lo, 'targetAudienceAgeMax': hi, 'fskRating': 'FSK0',
            'widgets': [{'type': 'player_ondemand', 'isChildContent': item_child, 'show': {'isChildContent': show_child}}]}


class ArdShowFlag(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name);self.path = self.tmp / 'catalog.db'
        url = 'https://www.ardmediathek.de/video/x/y/ndr/Y3JpZDovL25kci5kZS9%s'
        with _db(self.path) as c:
            catalog.initialize(c)
            catalog.ingest(c, [offer('Happy Birthday, Sesamstraße!', 'Klassik', 'NDR', 'k0', 5400, url % 'k0')] +
                           [offer('Sinfoniekonzert %d' % i, 'Klassik', 'NDR', 'k%d' % i, 5400, url % ('k%d' % i)) for i in range(1, 4)] +
                           [offer('Folge %d' % i, 'Anna im Land der tausend Seen', 'BR', 'a%d' % i, 1500, url % ('a%d' % i)) for i in range(1, 3)])
            c.execute('DELETE FROM work_genres')
            for w in c.execute('SELECT id,topic,meta FROM works').fetchall():
                m = json.loads(w['meta']);m.update(kind='series', title=w['topic'], genres=[])
                c.execute("UPDATE works SET kind='series',title=?,show_key=?,meta=?,state='format' WHERE id=?",
                          (w['topic'], w['topic'].lower(), json.dumps(m), w['id']))

    def genres(self, c, title):
        wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.title')=?", (title,)).fetchone()[0]
        return {g for (g,) in c.execute('SELECT genre FROM work_genres WHERE work_id=?', (wid,))}

    def test_episode_flag_stays_with_episode(self):
        service = catalog_service.Service(lambda: _db(self.path), lambda: {}, threading.Event(), self.tmp)

        asked = []

        def lookup(row):
            if row['topic'] == 'Klassik':                 # wie BEFUND-06263: die gefragte Folge ist Kinderinhalt, die Sendung nicht
                asked.append(row['title'])
                return {'audience': genre_sources.ard_audience(page(True, False))}
            return {'audience': genre_sources.ard_audience(page(True, True, '5', '13'))}
        service.backfill_ard_kids(lookup=lookup)
        with _db(self.path) as c:
            titles = ['Happy Birthday, Sesamstraße!'] + ['Sinfoniekonzert %d' % i for i in range(1, 4)]
            kids = [t for t in titles if self.genres(c, t) == {'Kinder'}]
            self.assertEqual(kids, asked)                                         # nur die gefragte Folge
            self.assertEqual(len(asked), 1)
            self.assertEqual(self.genres(c, 'Folge 1'), {'Kinder'})
            self.assertEqual(self.genres(c, 'Folge 2'), {'Kinder'})                   # Sendung selbst ist Kinderinhalt


class ArdPriority(unittest.TestCase):
    def test_no_word_list(self):
        self.assertEqual(genre_sources.ard_priority({'channel': 'KiKA', 'topic': 'Wissen'}), 0)
        self.assertEqual(genre_sources.ard_priority({'channel': 'WDR', 'topic': 'Die Sendung mit der Maus'}), 1)
        self.assertEqual(genre_sources.ard_priority({'channel': 'SWR', 'topic': 'Landesschau', 'title': 'Die Sendung mit der Maus wird 50',
                                                    'description': 'für Kinder'}), 2)


class FilterCache(unittest.TestCase):
    def test_drop_genre_listings(self):
        with catalog._LISTING_LOCK:
            catalog._LISTING[('NOT EXISTS(SELECT 1 FROM work_genres g)', (), 'g', 'o')] = {'rows': [], 'built': 0}
            catalog._LISTING[("w.kind='movie'", (), 'g', 'o')] = {'rows': [], 'built': 0}
        try:
            catalog.drop_genre_listings()
            keys = [k[0] for k in catalog._LISTING]
            self.assertNotIn('NOT EXISTS(SELECT 1 FROM work_genres g)', keys)
            self.assertIn("w.kind='movie'", keys)
        finally:
            catalog._LISTING.pop(("w.kind='movie'", (), 'g', 'o'), None)


if __name__ == '__main__':
    unittest.main()
