"""0.6.380. (1) PROBE-06380-SERIE-ALS-FILM: zählt der Sender Teil n von N ab drei Teilen („Mum - Saison 1 (1/6)“, „Trigonometry
(1/8)“, „The Team (1/4)“), ist der gleichnamige Film kein Treffer – außer seine Länge erklärt die Teile. Zweiteiler bleiben.
(2) BEFUND-06379: IMDb führt die Teile eines Folgetitels als „… 2“/„… 3“ – Folgetitel + Teilnummer des Senders belegt den Teil."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import test_v06340  # noqa: E402

ROWS = {'basics': ['tt9466696\ttvSeries\tAbenteuer Alpen\tAbenteuer Alpen\t0\t2018\t\\N\t45\tDocumentary',
                   'tt1\ttvEpisode\tDie Skitour des Lebens\tDie Skitour des Lebens\t0\t2018\t\\N\t45\tDocumentary',
                   'tt2\ttvEpisode\tDie Skitour des Lebens 2\tDie Skitour des Lebens 2\t0\t2018\t\\N\t45\tDocumentary',
                   'tt3\ttvEpisode\tDie Skitour des Lebens 3\tDie Skitour des Lebens 3\t0\t2018\t\\N\t45\tDocumentary',
                   'tt4\ttvEpisode\tÜber den Grat\tÜber den Grat\t0\t2018\t\\N\t45\tDocumentary'],
        'ratings': ['tt9466696\t6.0\t10'],
        'episode': ['tt1\ttt9466696\t1\t1', 'tt2\ttt9466696\t1\t2', 'tt3\ttt9466696\t1\t3', 'tt4\ttt9466696\t1\t4'],
        'akas': ['tt9466696\t1\tAbenteuer Alpen\tDE\t\\N\t\\N\t\\N\t0'], 'crew': ['tt9466696\tnm1\t\\N'],
        'principals': ['tt1\t1\tnm1\tactor\t\\N\t["X"]'], 'people': ['nm1\tErika Mustermann\t\\N\t\\N\tdirector\ttt9466696']}


def film(**extra):
    return dict({'kind': 'movie', 'provider': 'TMDB', 'reference_id': '1594876', 'title': 'Mum', 'year': 2024, 'similarity': 1.0,
                 'confidence': 'high', 'runtime_agrees': True, 'runtime_mismatch': False}, **extra)


class CountedParts(unittest.TestCase):
    def marks(self, title, rows=None, kind='movie'):
        out = catalog.counted_parts_film({'kind': kind, 'title': 'Mum'}, {'title': title, 'duration': 1620}, rows or [film()])
        return [bool(r.get('counted_parts_film')) for r in out]

    def test_three_or_more_counted_parts_are_no_film(self):
        for title in ('Mum - Saison 1 (1/6)', 'Trigonometry (1/8) (Originalversion mit Untertitel)', 'The Team (4/4)',
                      'Everything’s Gonna Be Okay - Saison 1 (10/10)', 'Hungry - Stagione 2 (2/6)', 'Canis familiaris (3/3)'):
            self.assertEqual(self.marks(title), [True], title)
        self.assertEqual(self.marks('Mum - Saison 1 (1/6)', kind='unknown'), [True])
        marked = catalog.counted_parts_film({'kind': 'movie'}, {'title': 'Mum - Saison 1 (1/6)'}, [film()])[0]
        self.assertIn(matching.COUNTED_PARTS_ISSUE, matching.issues({'kind': 'movie', 'title': 'Mum'}, marked))
        self.assertNotIn(matching.COUNTED_PARTS_ISSUE, matching.issues({'kind': 'movie', 'title': 'Mum'}, film()))

    def test_counter_examples(self):
        for title in ('Gladbeck (1/2)', 'Der letzte Patriarch (2/2) - Audiodeskription', 'Das Konto (2)', 'Mum', 'Mum (7/6)', 'Mum (0/6)'):
            self.assertEqual(self.marks(title), [False], title)
        # ein echter Dreiteiler, dessen Länge die Teile erklärt, und Serien-Kandidaten bleiben unberührt
        rows = [film(runtime_explained='mehrteiler'), {'kind': 'series', 'title': 'Mum'}, film(runtime_explained='fassung')]
        self.assertEqual(self.marks('Der Medicus (2/3)', rows), [False, False, True])

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("usable=catalog.sendung_film(judged,entry['source'],usable)", src)
        self.assertIn("usable=catalog.counted_parts_film(judged,entry['source'],usable)", src)
        self.assertLess(src.index('usable=catalog.counted_parts_film('), src.index('chosen=catalog.auto_choice(judged,usable)'))


class NumberedEpisodeTitle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        with mock.patch.object(test_v06340, 'ROWS', ROWS):
            cls.archive = test_v06340.build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def hit(self, title, kind='series'):
        source = {'title': title, 'topic': 'DOK', 'duration': 2700, 'channel': 'SRF'}
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            got = catalog.reihe_episode({'kind': kind, 'title': 'DOK' if kind == 'series' else title}, source, strict=True)
        return got and (got[1]['episode'], got[1]['episode_title'], bool(got[1].get('reihe_part_numbered')))

    def test_title_plus_part_number_names_the_part(self):
        self.assertEqual(self.hit('Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 2)'), (2, 'Die Skitour des Lebens (2)', True))
        self.assertEqual(self.hit('Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 3)'), (3, 'Die Skitour des Lebens (3)', True))
        self.assertEqual(self.hit('Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 3)', kind='unknown')[0], 3)

    def test_unnumbered_readings_unchanged(self):
        # Teil 1 und Titel ohne numerierte IMDb-Folge: wie bisher über den Titel allein (den Zwillings-Schutz prüft der Dienst)
        self.assertEqual(self.hit('Abenteuer Alpen – Die Skitour des Lebens (Staffel 2018, Folge 1)'), (1, 'Die Skitour des Lebens', False))
        self.assertEqual(self.hit('Abenteuer Alpen – Über den Grat (Staffel 2018, Folge 7)'), (4, 'Über den Grat', False))
        self.assertIsNone(self.hit('Abenteuer Alpen – Gibt es nicht (Staffel 2018, Folge 2)'))

    def test_service_skips_the_twin_guard_only_for_numbered_hits(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("if hit and not hit[1].get('reihe_part_numbered') and catalog.reihe_part_twins(c,wid,source.get('title')):hit=None", src)
        self.assertIn("if hit and not hit[1].get('reihe_part_numbered'):", src)


if __name__ == '__main__':
    unittest.main()
