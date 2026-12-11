"""0.6.323 – Björns Nachtauftrag 8.12.2026. Mac-Probe PROBE-06321-FILM-VARIANTEN (Handprüfung): Original- und Übersetzungstitel
nebeneinander („Amur senza fin – Liebe ohne Ende“, „Trębaczka - (Å Øve)“) waren richtig, wenn BEIDE Teile denselben Film
trafen; falsch waren Treffer auf nur einen Teil („Reihe – Folgentitel“). Geprüft am echten imdb_archive.Archive."""
import gzip
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402

T = '\t'
N = '\\N'


def film(tt, title, year, minutes, original=None):
    return T.join((tt, 'movie', title, original or title, '0', str(year), N, str(minutes), 'Drama'))


def aka(tt, n, title, region='DE'):
    return T.join((tt, str(n), title, region, N, N, N, '0'))


ROWS = {'basics': [film('tt10', 'Amur senza fin', 2018, 91), film('tt12', 'Å Øve', 2023, 78), film('tt13', 'Practice', 2019, 30),
                   film('tt14', 'Eine andere Welt', 2001, 85), film('tt15', 'Frischer Wind', 2009, 88),
                   film('tt16', 'Zwei Namen', 2010, 90), film('tt17', 'Zweiter Name', 2012, 91),
                   film('tt18', 'Naerata ometi', 1985, 82),
                   T.join(('tt90', 'tvEpisode', 'Eins', 'Eins', '0', '2016', N, '89', 'Drama')),
                   T.join(('tt3', 'tvSeries', 'Eine Reihe', 'Eine Reihe', '0', '2016', N, '89', 'Drama'))],
        'ratings': [T.join(('tt10', '7.0', '100'))], 'episode': [T.join(('tt90', 'tt3', '1', '1'))],
        'akas': [aka('tt10', 1, 'Liebe ohne Ende'), aka('tt12', 1, 'Practice', 'GB'), aka('tt12', 2, 'Trębaczka', 'PL'),
                 aka('tt16', 1, 'Zweiter Name')],
        'crew': [T.join(('tt90', N, N))], 'principals': [T.join(('tt90', '1', 'nm1', 'actor', N, '["X"]'))],
        'people': [T.join(('nm1', 'Eine Person', N, N, 'actor', 'tt3'))]}


def build(root):
    files = {}
    for kind, lines in ROWS.items():
        path = root / (kind + '.gz')
        path.write_bytes(gzip.compress((T.join(imdb_archive.HEADERS[kind]) + '\n' + ''.join(x + '\n' for x in lines)).encode()))
        files[kind] = path
    imdb_archive.build(imdb_archive.Archive(root, threading.Event()).path, files)
    return imdb_archive.Archive(root, threading.Event())


class DoubleTitle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = build(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def ask(self, title, minutes):
        row = {'title': title, 'topic': 'Filme', 'duration': minutes * 60, 'channel': 'ARTE.DE'}
        meta = {'title': metadata.query_title(title), 'kind': 'movie'}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            found = metadata.film_double_title_candidates(row, meta)
        return row, meta, found

    def ids(self, title, minutes):
        return [c['reference_id'] for c in self.ask(title, minutes)[2]]

    def test_both_parts_same_film(self):
        self.assertEqual(self.ids('Amur senza fin  – Liebe ohne Ende', 91), ['tt10'])
        self.assertEqual(self.ids('Trębaczka - (Å Øve) (Originalversion mit Untertitel)', 78), ['tt12'])
        self.assertEqual(self.ids('Practice - (Å Øve) (Originalversion mit Untertitel)', 78), ['tt12'])   # der 30-min-Film passt nicht

    def test_candidate_is_accepted_by_the_usual_rules(self):
        row, meta, found = self.ask('Amur senza fin  – Liebe ohne Ende', 91)
        self.assertEqual(found[0]['reason'], metadata.DOUBLE_TITLE_REASON)
        self.assertTrue(found[0]['double_title'])
        self.assertEqual(matching.issues(meta, found[0]), [])
        self.assertTrue(matching.verified(meta, found[0]))

    def test_one_part_alone_is_no_evidence(self):
        self.assertEqual(self.ids('Maria Wern, Kripo Gotland - Eine andere Welt', 85), [])
        self.assertEqual(self.ids('Frischer Wind (1) – Schule am Meer', 88), [])
        self.assertEqual(self.ids('Naerata ometi - Sorridi lo stesso (Originalversion mit Untertitel)', 82), [])

    def test_second_fitting_film_keeps_it_open(self):
        # beide Teile treffen tt16, aber „Zweiter Name“ ist auch ein eigener Film mit passender Laufzeit
        self.assertEqual(self.ids('Zwei Namen - Zweiter Name', 90), [])

    def test_runtime_must_fit_and_no_short_items(self):
        self.assertEqual(self.ids('Amur senza fin  – Liebe ohne Ende', 45), [])
        self.assertEqual(self.ids('Amur senza fin  – Liebe ohne Ende', 20), [])

    def test_not_a_pair(self):
        self.assertEqual(self.ids('Amur senza fin', 91), [])
        self.assertEqual(self.ids('Amur senza fin - Liebe ohne Ende - Teil drei', 91), [])
        self.assertEqual(self.ids('Amur senza fin - Amur senza fin', 91), [])

    def test_end_to_end_through_the_search(self):
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            for title, minutes, want in (('Amur senza fin  – Liebe ohne Ende', 91, 'tt10'), ('Maria Wern, Kripo Gotland - Eine andere Welt', 85, None)):
                row = {'title': title, 'topic': 'Filme', 'duration': minutes * 60, 'channel': 'ARTE.DE'}
                found = metadata.candidates(row, {'title': title, 'kind': 'movie'}, {})['candidates']
                chosen = matching.choose({'title': metadata.query_title(title), 'kind': 'movie'}, found)
                self.assertEqual(chosen and chosen['reference_id'], want, title)

    def test_requeue_shape_and_wiring(self):
        self.assertTrue(metadata.double_title_shape('Amur senza fin  – Liebe ohne Ende'))
        self.assertTrue(metadata.double_title_shape('Trębaczka - (Å Øve) (Originalversion mit Untertitel)'))
        self.assertFalse(metadata.double_title_shape('Ein ganz normaler Film'))
        self.assertFalse(metadata.double_title_shape('Eins - Zwei - Drei'))
        self.assertFalse(metadata.double_title_shape('Der Pass - 2'))
        src = (ROOT / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("catalog.get_state(c,'query_noise_v06323',False)", src)
        self.assertIn('catalog.query_noise_works(c,metadata.double_title_shape)', src)
        self.assertIn("if not getattr(imdb_archive.ACTIVE,'updated',None):return self.requeue_duplicate_provider()", src)   # 0.6.326: der nächste Einmal-Lauf hängt daran

    def test_wired_only_without_title_year(self):
        src = (ROOT / 'metadata.py').read_text(encoding='utf-8')
        self.assertIn("if not suffix_year and kind in ('movie','unknown') and not any(x.get('kind')=='movie' for x in local):\n"
                      "                local.extend(film_double_title_candidates(row,meta))", src)
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06323')


if __name__ == '__main__':
    unittest.main()
