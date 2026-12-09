"""0.6.332 (BEFUND-06331): H1 „Cinema Strikes Back“ ist eine eigene Sendung und kein Filmplatz; H2 die Sendereihe
„Tatort Schimanski | restauriert in HD“ heißt „Tatort Schimanski“. Gegenproben: andere Namen mit „cinema“ bleiben
Filmplätze, ein Name ohne Fassungsvermerk bleibt, wie er ist."""
import json
import unittest

import broadcaster
import catalog
import matching
from test_broadcaster import ard_page
from tests.test_v0683 import Worker
from tests.test_v06331 import SEED, STAMP, sender


class OwnShow(unittest.TestCase):
    def test_cinema_strikes_back_is_a_programme_of_its_own(self):
        for title in ('Cinema Strikes Back', 'cinema  strikes back'):
            self.assertEqual(matching.issues(SEED, sender(title)), [], title)

    def test_other_cinema_names_stay_film_slots(self):
        for title in ('Cinema Night', 'Cinema Strikes Back Spezial', 'Sommerkino im Ersten', 'kinokino'):
            self.assertIn('Medienart widerspricht der Quelle', matching.issues(SEED, sender(title)), title)


class SeriesName(unittest.TestCase):
    def test_edition_note_is_no_part_of_the_name(self):
        for raw, want in (('Tatort Schimanski | restauriert in HD', 'Tatort Schimanski'),
                          ('Polizeiruf 110 – digital restauriert', 'Polizeiruf 110'),
                          ('Derrick | restaurierte Fassung in 4K', 'Derrick'),
                          ('Tatort Schimanski', 'Tatort Schimanski'), ('Kunst restauriert', 'Kunst restauriert'),
                          ('Restauriert in HD | Klassiker', 'Restauriert in HD | Klassiker'), ('X | restauriert in HD', 'X | restauriert in HD'),
                          ('', ''), (None, '')):
            self.assertEqual(broadcaster.series_name(raw), want, raw)

    def test_candidate_carries_the_clean_name(self):
        topic = 'Tatort Schimanski | restauriert in HD'
        row = {'title': 'Loverboy (2013)', 'topic': topic, 'duration': 5280}
        info = broadcaster.parse_ard(ard_page(series=topic, title='Loverboy (2013)', seconds=5280))
        c = broadcaster.candidate(row, dict(SEED, title='Loverboy'), info)
        self.assertEqual((c['title'], c['kind']), ('Tatort Schimanski', 'series'))
        plain = broadcaster.candidate(dict(row, topic='Die Bestatterin'), dict(SEED, title='Loverboy'),
                                      broadcaster.parse_ard(ard_page(series='Die Bestatterin', title='Loverboy (2013)', seconds=5280)))
        self.assertEqual(plain['title'], 'Die Bestatterin')


class Requeue(Worker):
    def stored(self, title):
        s = sender(title)
        del s['evidence_type']
        s['plausibility_issues'] = ['Medienart widerspricht der Quelle']
        return s

    def fill(self, done):
        with self.db() as c:
            catalog.ingest(c, [{'title': 'Film %d' % i, 'topic': 'Reihe', 'duration': 5280, 'channel': 'ARD', 'description': 'x' * 70 + str(i),
                                'url_video': 'https://example.org/q%d.mp4' % i, 'timestamp': STAMP} for i in range(2)])
            ids = [r[0] for r in c.execute('SELECT id FROM works ORDER BY id')]
            for wid, title in zip(ids, ('Cinema Strikes Back', 'kinokino')):
                c.execute("UPDATE works SET kind='movie',state='review',attempts=5,next_try=9e9,meta=? WHERE id=?",
                          (json.dumps(dict(SEED, suggestions=[self.stored(title)])), wid))
            for key in done:catalog.set_state(c, key, True)

    def states(self):
        with self.db() as c:
            return [r[0] for r in c.execute('SELECT state FROM works ORDER BY id')]

    def test_device_after_06331_searches_once_more(self):
        self.fill(('sender_reihe_v06331',))
        self.assertEqual(self.svc.requeue_sender_reihe_films(), 1)
        self.assertEqual(self.states(), ['pending', 'review'])
        with self.db() as c:
            c.execute("UPDATE works SET state='review'")
        self.assertEqual(self.svc.requeue_sender_reihe_films(), 0)                         # nur einmal
        self.assertEqual(self.states(), ['review', 'review'])

    def test_fresh_device_runs_once_for_both(self):
        self.fill(())
        self.assertEqual(self.svc.requeue_sender_reihe_films(), 1)
        self.assertEqual(self.svc.requeue_sender_reihe_films(), 0)
        with self.db() as c:
            self.assertEqual(catalog.get_state(c, 'sender_reihe_v06332')['with'], 'v06331')


if __name__ == '__main__':
    unittest.main()
