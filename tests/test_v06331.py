"""0.6.331 (Björns Nachtauftrag 8.12.; Stichprobe PROBE-06320-OFFENE-TITEL): ein Werk, das nur wegen eines Wortes der
Beschreibung („Fernsehfilm“) als Film vorbelegt ist, nimmt die Sendereihe an, die der Sender zu genau diesem Angebot nennt.
Gegenproben: Filmplätze, Filmrubrik des Senders, eigene Kennung, Jahr des Senders, Serie aus einer Filmdatenbank."""
import json
import unittest
from unittest.mock import patch

import broadcaster
import catalog
import core
import imdb_archive
import matching
from test_broadcaster import ard_page
from tests.test_v0683 import Worker

STAMP = 1782086400
SEED = {'kind': 'movie', 'title': 'Zweieinhalb Tote – Die Bestatterin', 'provider': 'MediathekViewWeb',
        'reason': 'Senderangaben; Identität vor Download prüfen. Sendetermin ist kein Erscheinungsjahr.'}


def sender(title, reason='Sendereihe laut ARD Mediathek; Angaben zu genau diesem Angebot.', **extra):
    return dict({'kind': 'series', 'title': title, 'provider': 'ARD Mediathek', 'reference_id': 'abc', 'similarity': 1.0,
                 'confidence': 'high', 'evidence_type': 'broadcaster_page', 'year_mismatch': False, 'reason': reason}, **extra)


class Rule(unittest.TestCase):
    def test_sender_reihe_does_not_contradict_a_seeded_film(self):
        c = sender('Die Bestatterin')
        self.assertEqual(matching.issues(SEED, c), [])
        self.assertEqual(matching.choose(SEED, [c], work_only=True)['title'], 'Die Bestatterin')
        for title in ('MDR um 4', 'Der Ranger – Paradies Heimat', 'Der Usedom-Krimi', 'Rockpalast', 'ZAPP'):
            self.assertEqual(matching.issues(SEED, sender(title)), [], title)

    def test_film_slots_and_rubrics_still_contradict(self):
        for title in ('FilmMittwoch im Ersten', 'Filme im Ersten', 'DoX - Der Dokumentarfilm im BR', 'junger dokumentarfilm',
                      'ARD Debüt', 'Max Ophüls Preis', 'kinokino', 'Cinema Strikes Back', 'Spielfilm-Highlights', 'Dokumentationen'):
            self.assertIn('Medienart widerspricht der Quelle', matching.issues(SEED, sender(title)), title)

    def test_stronger_film_evidence_still_contradicts(self):
        c = sender('Die Bestatterin')
        for meta in (dict(SEED, reason='Film laut Sender (Filmrubrik oder Filmhinweis); in den Filmdatenbanken noch nicht gefunden'),
                     dict(SEED, provider='TMDB', reference_id='42'),
                     dict(SEED, title='Blindspot - Psychothriller, Deutschland 2024')):
            self.assertIn('Medienart widerspricht der Quelle', matching.issues(meta, c), meta)

    def test_other_sources_still_contradict(self):
        for c in (sender('Die Bestatterin', evidence_type=None), sender('Die Bestatterin', confidence='medium'),
                  sender('Die Bestatterin', reason='Einzelsendung laut ARD Mediathek; Angaben zu genau diesem Angebot.'),
                  {'kind': 'series', 'title': 'Die Bestatterin', 'provider': 'TVDB', 'reference_id': '1', 'similarity': 1.0, 'confidence': 'high'}):
            self.assertIn('Medienart widerspricht der Quelle', matching.issues(SEED, c), c)
        # und umgekehrt: eine als Serie vorbelegte Folge nimmt keinen Film an
        self.assertIn('Medienart widerspricht der Quelle', matching.issues(dict(SEED, kind='series'), dict(sender('X'), kind='movie')))


class EndToEnd(Worker):
    """Der ganze Weg der Erkennung mit dem echten ARD-Seitenleser."""
    CASES = (('Zweieinhalb Tote – Die Bestatterin', 'Die Bestatterin', 5280), ('Gäste zum Kaffee: Ein Maler', 'MDR um 4', 1860),
             ('Der Wettbewerb', 'FilmMittwoch im Ersten', 5280))

    def setUp(self):
        super().setUp()
        with self.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS metadata_cache(id TEXT PRIMARY KEY,payload TEXT,checked REAL)')
            catalog.ingest(c, [{'title': t, 'topic': topic, 'duration': seconds, 'channel': 'ARD',
                                'description': 'Fernsehfilm. ' + 'x' * 60 + t, 'url_video': 'https://example.org/f%d.mp4' % i, 'timestamp': STAMP,
                                'url_website': 'https://www.ardmediathek.de/video/x/y/ard/Y3JpZDovL2FyZC5kZS94eXo%d' % i}
                               for i, (t, topic, seconds) in enumerate(self.CASES)])
            self.kinds = {r['title']: r['kind'] for r in c.execute('SELECT title,kind FROM works')}

    def candidates(self, row, meta, settings):
        topic = dict((t, (topic, s)) for t, topic, s in self.CASES)[row['title']]
        info = broadcaster.parse_ard(ard_page(series=topic[0], title=row['title'], seconds=topic[1]))
        c = broadcaster.candidate(row, meta, info)
        return {'candidates': [c] if c else [], 'warnings': [], 'deferred_providers': [], 'provider_checks': []}

    def test_seeded_film_takes_the_sender_reihe(self):
        self.assertEqual(set(self.kinds.values()), {'movie'}, self.kinds)                 # Vorbelegung durch „Fernsehfilm“
        with patch.object(core, 'candidates', side_effect=self.candidates), \
             patch.object(imdb_archive, 'ACTIVE', self.archive):
            for _ in range(20):
                if not self.svc.metadata_once('identity'):break
        with self.db() as c:
            out = {json.loads(o['payload'])['title']: (w['title'], w['kind'], w['state'], json.loads(w['meta']).get('provider'))
                   for w in c.execute('SELECT * FROM works').fetchall()
                   for o in c.execute('SELECT payload FROM offers WHERE work_id=?', (w['id'],)).fetchall()}
        self.assertEqual(out['Zweieinhalb Tote – Die Bestatterin'][:2], ('Die Bestatterin', 'series'), out)
        self.assertEqual(out['Zweieinhalb Tote – Die Bestatterin'][3], 'ARD Mediathek', out)
        self.assertEqual(out['Gäste zum Kaffee: Ein Maler'][:2], ('MDR um 4', 'series'), out)
        self.assertEqual(out['Der Wettbewerb'][1:3], ('movie', 'review'), out)            # Filmplatz: bleibt Film in „prüfen“


class Requeue(Worker):
    def test_open_films_with_the_sender_reihe_are_searched_again_once(self):
        stored = {k: v for k, v in sender('Die Bestatterin').items() if k != 'evidence_type'}
        stored['plausibility_issues'] = ['Medienart widerspricht der Quelle']
        slot = dict(stored, title='FilmMittwoch im Ersten')
        other = dict(stored, plausibility_issues=['Medienart widerspricht der Quelle', 'Laufzeit widersprüchlich'])
        with self.db() as c:
            catalog.ingest(c, [{'title': 'Film %d' % i, 'topic': 'Reihe', 'duration': 5280, 'channel': 'ARD', 'description': 'x' * 70 + str(i),
                                'url_video': 'https://example.org/r%d.mp4' % i, 'timestamp': STAMP} for i in range(4)])
            ids = [r[0] for r in c.execute('SELECT id FROM works ORDER BY id')]
            for wid, sug, state in zip(ids, (stored, slot, other, stored), ('review', 'review', 'review', 'matched')):
                c.execute("UPDATE works SET kind='movie',state=?,attempts=5,next_try=9e9,meta=? WHERE id=?",
                          (state, json.dumps(dict(SEED, suggestions=[sug])), wid))
            for key in ('query_noise_v06322', 'query_noise_v06323', 'duplicate_provider_v06326', 'query_noise_v06330'):
                catalog.set_state(c, key, True)
        self.assertEqual(self.svc.requeue_query_noise_v06322(), 1)                         # Kette endet im neuen Lauf
        self.assertEqual(self.svc.requeue_query_noise_v06322(), 0)
        with self.db() as c:
            states = [r[0] for r in c.execute('SELECT state FROM works ORDER BY id')]
            self.assertEqual(catalog.get_state(c, 'sender_reihe_v06331')['requeued'], 1)
        self.assertEqual(states, ['pending', 'review', 'review', 'matched'])


if __name__ == '__main__':
    unittest.main()
