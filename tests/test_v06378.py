"""0.6.378 (PROBE-06378-TITELTEIL-FILM und -HALTEGRUND, am Mac von Hand). (1) Mehr als 20 gleichnamige Filme: mit dem Jahr des
Senders zählen nur die Filme dieses Jahres ±1, genau einer muss zur Laufzeit passen („Zero“, „Black Box“). (2) Ein Titelteil,
der nicht die Sendung ist, mit dem Jahr des Senders (nur im Feld) und passender Laufzeit („Sieben Tage ohne – Die
Dienstagsfrauen“). Gegenproben: nur Laufzeit (8 von 25 fremd), zwei passende, Sendungsname als Titelteil, kurzer Beitrag."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import imdb_archive  # noqa: E402
import metadata  # noqa: E402
import test_v06340  # noqa: E402

BASICS = ['tt%d\tmovie\tZero\tZero\t0\t%d\t\\N\t%d\tDrama' % (1000 + i, 1960 + i, 70 + i) for i in range(24)]   # 1960–1983
BASICS += ['tt14858664\ttvMovie\tZero\tZero\t0\t2021\t\\N\t90\tCrime',
           'tt2000\tmovie\tZero\tZero\t0\t2019\t\\N\t45\tHorror',                 # Jahr ±1, Laufzeit passt nicht
           'tt2215511\ttvMovie\tSieben Tage Ohne\tSieben Tage Ohne\t0\t2014\t\\N\t88\tComedy',
           'tt1846487\ttvMovie\tDie Dienstagsfrauen\tDie Dienstagsfrauen\t0\t2011\t\\N\t89\tComedy',
           'tt3000\tmovie\tAlpenglühen\tAlpenglühen\t0\t2003\t\\N\t89\tRomance',   # nur Laufzeit: fremd
           'tt3100\tmovie\tDoppelt\tDoppelt\t0\t2014\t\\N\t88\tDrama', 'tt3101\tmovie\tGemoppelt\tGemoppelt\t0\t2014\t\\N\t89\tDrama']
BASICS += ['tt5000\ttvSeries\tEine Serie\tEine Serie\t0\t2010\t\\N\t45\tDrama', 'tt5001\ttvEpisode\tEine Folge\tEine Folge\t0\t2010\t\\N\t45\tDrama']
BASICS += ['tt%d\tmovie\tVoll\tVoll\t0\t2020\t\\N\t90\tDrama' % (4000 + i) for i in range(22)]   # auch im Jahr zu viele
ROWS = {'basics': BASICS, 'ratings': ['tt2215511\t6.0\t10'], 'episode': ['tt5001\ttt5000\t1\t1'], 'akas': ['tt2215511\t1\tSieben Tage ohne\tDE\tde\t\\N\t\\N\t0'],
        'crew': ['tt2215511\tnm1\t\\N'], 'principals': ['tt2215511\t1\tnm1\tactor\t\\N\t["X"]'],
        'people': ['nm1\tOlaf Kreinsen\t\\N\t\\N\tdirector\ttt2215511']}


class Base(unittest.TestCase):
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

    def choose(self, meta, row, rows):
        judged = catalog.match_meta(meta, row)
        rows = [dict(r, source_duration_seconds=row['duration']) for r in rows]   # wie die Laufzeitprüfung des Dienstes
        rows = catalog.film_named_series(judged, row, catalog.director_explained(judged, row, catalog.runtime_explained(judged, row, rows)))
        return catalog.auto_choice(judged, rows) or catalog.work_choice(judged, rows)


class CrowdedTitle(Base):
    def run_once(self, title, minutes, year, kind='movie'):
        row = {'title': title, 'topic': 'Fernsehfilm', 'channel': '3Sat', 'duration': minutes * 60, 'description': ''}
        meta = {'kind': kind, 'title': metadata.query_title(title)}
        if year:meta['year'] = year
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            rows = self.archive.candidates(row, meta)
        return rows, self.choose(meta, row, rows)

    def test_year_of_the_broadcaster_narrows_many_namesakes(self):
        rows, chosen = self.run_once('Zero', 89, 2020)
        self.assertEqual(sorted(r['reference_id'] for r in rows), ['tt14858664', 'tt2000'])
        self.assertEqual({r['reference_id']: r['confidence'] for r in rows}, {'tt14858664': 'high', 'tt2000': 'possible'})
        self.assertTrue(all(r['crowded_title'] for r in rows))
        self.assertEqual(chosen and chosen['reference_id'], 'tt14858664')

    def test_counter_examples(self):
        for title, minutes, year, kind in (('Zero', 89, None, 'movie'),        # kein Jahr: wie bisher nichts
                                           ('Zero', 60, 2020, 'movie'),        # keiner passt zur Laufzeit
                                           ('Zero', 89, 2000, 'movie'),        # kein Film in diesem Jahr
                                           ('Voll', 89, 2020, 'movie'),        # auch im Jahr mehr als 20
                                           ('Zero', 89, 2020, 'unknown')):     # Art unbekannt: Abfrage mit Serien, unverändert
            rows, chosen = self.run_once(title, minutes, year, kind)
            self.assertIsNone(chosen, (title, minutes, year, kind))
            if (minutes, year, kind) != (60, 2020, 'movie'):self.assertEqual(rows, [], (title, minutes, year, kind))
        rows, _ = self.run_once('Zero', 60, 2020)
        self.assertEqual({r['confidence'] for r in rows}, {'possible'})

    def test_few_namesakes_unchanged(self):
        rows, _ = self.run_once('Alpenglühen', 89, 2003)
        self.assertEqual([(r['reference_id'], r.get('crowded_title')) for r in rows], [('tt3000', None)])


class TitlePartWithYear(Base):
    def run_once(self, title, minutes, year, topic='Die Dienstagsfrauen'):
        row = {'title': title, 'topic': topic, 'channel': 'ARD', 'duration': minutes * 60, 'description': ''}
        meta = {'kind': 'movie', 'title': metadata.query_title(title)}
        if year:meta['year'] = year
        with mock.patch.object(imdb_archive, 'ACTIVE', self.archive):
            rows = metadata.film_part_year_candidates(row, meta)
        return rows, self.choose(meta, row, rows)

    def test_part_with_year_and_runtime_is_the_film(self):
        rows, chosen = self.run_once('Sieben Tage ohne – Die Dienstagsfrauen', 88, 2014)
        self.assertEqual([(r['reference_id'], r['title_part'], r['year_part']) for r in rows], [('tt2215511', 'Sieben Tage ohne', True)])
        self.assertEqual(chosen and chosen['reference_id'], 'tt2215511')

    def test_counter_examples(self):
        for title, minutes, year, topic in (('Sieben Tage ohne – Die Dienstagsfrauen', 88, None, 'Die Dienstagsfrauen'),   # kein Jahr
                                            ('Sieben Tage ohne – Die Dienstagsfrauen', 88, 2013, 'Die Dienstagsfrauen'),   # Jahr daneben
                                            ('Sieben Tage ohne – Die Dienstagsfrauen', 60, 2014, 'Die Dienstagsfrauen'),   # Laufzeit
                                            ('Sieben Tage ohne – Die Dienstagsfrauen', 30, 2014, 'Die Dienstagsfrauen'),   # Beitrag
                                            ('Liebe versetzt Berge – Alpenglühen', 89, 2011, 'Filme'),                     # nur Laufzeit
                                            ('Doppelt – Gemoppelt', 88, 2014, 'Filme'),                                    # zwei passende
                                            ('Neues – Die Dienstagsfrauen', 89, 2011, 'Die Dienstagsfrauen')):             # Sendung = erster Film
            rows, chosen = self.run_once(title, minutes, year, topic)
            self.assertEqual((rows, chosen), ([], None), (title, minutes, year))

    def test_wiring(self):
        src = (Path(__file__).resolve().parents[1] / 'metadata.py').read_text(encoding='utf-8')
        self.assertIn("if not suffix_year and kind in ('movie','unknown') and not any(x.get('kind')=='movie' for x in local):\n                local.extend(film_part_year_candidates(row,meta))", src)


if __name__ == '__main__':
    unittest.main()
