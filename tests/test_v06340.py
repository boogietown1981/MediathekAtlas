"""0.6.340 (PROBE-06340-FILM-VON, am Mac von Hand): der Sender nennt die Regie („Film von …“, „Regie: …“). Stimmt sie mit
der IMDb-Regie überein, erklärt das eine andere Fassung; widerspricht sie, bleibt der Film „prüfen“. Echtes IMDb-Archiv.
Gegenproben aus der Probe: Buch statt Regie (Aschenbrödel-Remake), „von und mit“ (Darsteller), Tippfehler, ü/ue, Doppelname,
mitgelesenes Folgewort, Trailer, zwei Filme mit passender Regie."""
import gzip
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import imdb_archive  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

ROWS = {
    'basics': [
        'tt100\tmovie\tAlhambra\tAlhambra\t0\t1940\t\\N\t\\N\t\\N',
        'tt200\tmovie\tHirschfeld\tHirschfeld\t0\t2026\t\\N\t90\tDocumentary',
        'tt300\tmovie\tDrei Haselnüsse für Aschenbrödel\tTri orísky pro Popelku\t0\t1973\t\\N\t86\tFamily',
        'tt301\tmovie\tDrei Haselnüsse für Aschenbrödel\tTre nøtter til Askepott\t0\t2021\t\\N\t87\tFamily',
        'tt400\tmovie\tOhne Regie\tOhne Regie\t0\t2001\t\\N\t60\tDrama',
        'tt500\ttvSeries\tEine Serie\tEine Serie\t0\t2010\t\\N\t45\tDrama',
        'tt501\ttvEpisode\tEine Folge\tEine Folge\t0\t2010\t\\N\t45\tDrama',
    ],
    'ratings': ['tt100\t6.0\t10'],
    'episode': ['tt501\ttt500\t1\t1'],
    'akas': ['tt100\t1\tAlhambra\tDE\tde\t\\N\t\\N\t0'],
    'crew': ['tt100\tnm1\t\\N', 'tt200\tnm2\tnm2', 'tt300\tnm3\tnm5,nm6', 'tt301\tnm4\tnm5,nm6', 'tt400\t\\N\tnm6'],
    'principals': ['tt501\t1\tnm1\tactor\t\\N\t["X"]'],
    'people': ['nm1\tAntonio Graciani\t\\N\t\\N\tdirector\ttt100', 'nm2\tStina Werenfels\t\\N\t\\N\tdirector\ttt200',
               'nm3\tVáclav Vorlícek\t\\N\t\\N\tdirector\ttt300', 'nm4\tCecilie A. Mosli\t\\N\t\\N\tdirector\ttt301',
               'nm5\tBozena Nemcová\t\\N\t\\N\twriter\ttt300', 'nm6\tFrantisek Pavlícek\t\\N\t\\N\twriter\ttt300'],
}


def build_archive(root):
    files = {}
    for kind, rows in ROWS.items():
        path = root / (kind + '.gz')
        path.write_bytes(gzip.compress(('\t'.join(imdb_archive.HEADERS[kind]) + '\n' + '\n'.join(rows) + ('\n' if rows else '')).encode()))
        files[kind] = path
    archive = imdb_archive.Archive(root, threading.Event())
    imdb_archive.build(archive.path, files)
    return imdb_archive.Archive(root, threading.Event())


class Reading(unittest.TestCase):
    CASES = (('Film von Robert Wiezorek und Norbert Porta', ['Antonio Graciani'], False),
             ('Regie: Wim Wenders. Mit Bruno Ganz', ['Wim Wenders'], True),
             ('Ein Film von Hans-Dieter Grabe Die Häuser an der Mauer', ['Hans-Dieter Grabe'], True),       # Folgewort
             ('Regie: Sebastian KoSpielfilm Deutschland 2019', ['Sebastian Ko'], True),                     # Text klebt
             ('Film von Dorothee Dörholt Algorithmen bestimmen', ['Dorothe Dörholt'], True),
             ('Regie: Anna Herberlein', ['Anna Heberlein'], True),                                         # Tippfehler
             ('Film von Michael Müller', ['Michael Mueller'], True),                                       # ü/ue
             ('Film von Jorge Linares Cadenas', ['Jorge Linares'], True),                                  # Doppelname
             ('Film von Michael Müller', ['Michael Bay'], False),                                          # Vorname zählt nicht
             ('Regie: Max Lackenbeger Bildquelle: ORF', ['Max Lackenberger'], True),
             ('Regie: Lea van Acken, Buch: Hans Meier', ['Lea van Acken'], True),
             ('Film von Vaclav Vorlicek', ['Václav Vorlícek'], True),
             ('Regie: Mike Marzuk', ['Sinan Akkus'], False),
             ('Dinner for One von und mit Freddie Frinton', ['Heinz Dunkhase'], None),                     # Darsteller
             ('Ein Film von und mit Freddie Frinton', ['Heinz Dunkhase'], None),
             ('Film von heute', ['Heinz Dunkhase'], None), ('Bericht aus Berlin', ['Heinz Dunkhase'], None),
             ('Regie: Wim Wenders', [], None))

    def test_names_and_verdict(self):
        for text, imdb, want in self.CASES:
            self.assertIs(metadata.director_agrees(metadata.named_directors(text), imdb), want, text)

    def test_several_names(self):
        self.assertEqual(metadata.named_directors('Dokumentarfilm von Anna Schmidt, Peter Müller und Lea van Acken\nBuch: Otto Beispiel'),
                         [['Anna', 'Schmidt'], ['Peter', 'Müller'], ['Lea', 'van', 'Acken']])
        self.assertEqual(metadata.named_directors(''), [])
        self.assertEqual(metadata.named_directors(None), [])


class Archive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.archive = build_archive(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        opened = getattr(cls.archive._reader_local, 'opened', None)
        if opened:opened[1].close()
        cls.tmp.cleanup()

    def candidates(self, title, minutes, description, kind='movie'):
        row = {'title': title, 'topic': 'Film', 'duration': minutes * 60, 'description': description, 'channel': 'ARD'}
        meta = {'kind': kind, 'title': title}
        return row, meta, self.archive.candidates(row, meta)

    def choose(self, title, minutes, description, kind='movie'):
        row, meta, rows = self.candidates(title, minutes, description, kind)
        judged = catalog.match_meta(meta, row)
        rows = catalog.runtime_explained(judged, row, rows)
        return rows, matching.choose(judged, rows)

    def test_archive_reads_directors_not_writers(self):
        self.assertEqual(self.archive.directors('tt300'), ['Václav Vorlícek'])
        self.assertEqual(self.archive.directors('tt400'), [])
        self.assertEqual(self.archive.directors('tt999'), [])

    def test_contradiction_keeps_the_film_open(self):
        rows, chosen = self.choose('Alhambra', 43, 'Film von Robert Wiezorek und Norbert Porta', kind='unknown')
        self.assertIs(rows[0]['director_agrees'], False)
        self.assertIn(matching.DIRECTOR_ISSUE, matching.issues({'kind': 'unknown', 'title': 'Alhambra'}, rows[0]))
        self.assertIsNone(chosen)
        self.assertIsNone(matching.choose({'kind': 'unknown', 'title': 'Alhambra'}, rows, work_only=True))
        rows, chosen = self.choose('Alhambra', 43, 'Die rote Burg über Granada.', kind='unknown')     # ohne Namen: wie bisher
        self.assertNotIn('director_agrees', rows[0])

    def test_agreement_explains_another_cut(self):
        rows, chosen = self.choose('Hirschfeld', 52, 'Dokumentarfilm von Stina Werenfels')
        self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt200', 'doku_fassung'))   # Doku-Regel greift zuerst
        rows, chosen = self.choose('Hirschfeld', 130, 'Regie: Stina Werenfels')                    # 1,44: nur über die Regie
        self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt200', 'regie'))
        rows, chosen = self.choose('Hirschfeld', 130, 'Ein Porträt des Sexualforschers.')
        self.assertIsNone(chosen)
        rows, chosen = self.choose('Hirschfeld', 2, 'Regie: Stina Werenfels')                      # Trailer: nie
        self.assertIsNone(chosen)
        rows, chosen = self.choose('Hirschfeld', 200, 'Regie: Stina Werenfels')                    # über 1,8: nie
        self.assertIsNone(chosen)

    def test_only_the_director_counts_for_a_remake(self):
        row, meta, rows = self.candidates('Drei Haselnüsse für Aschenbrödel', 60, 'Märchenfilm. Regie: Václav Vorlíček')
        verdicts = {r['reference_id']: r.get('director_agrees') for r in rows}
        self.assertEqual(verdicts, {'tt300': True, 'tt301': False})
        rows = catalog.runtime_explained(meta, row, rows)
        self.assertEqual({r['reference_id']: r.get('runtime_explained') for r in rows}, {'tt300': 'regie', 'tt301': None})
        # die Buchautoren der Vorlage stehen bei beiden Filmen – sie belegen keinen der beiden
        row, meta, rows = self.candidates('Drei Haselnüsse für Aschenbrödel', 60, 'Film von Bozena Nemcová')
        self.assertEqual({r.get('director_agrees') for r in rows}, {None})       # 0.6.343: Buch = kein Urteil (vorher False)
        self.assertTrue(all('runtime_explained' not in r for r in catalog.runtime_explained(meta, row, rows)))

    def test_film_without_imdb_director_gets_no_verdict(self):
        row, meta, rows = self.candidates('Ohne Regie', 60, 'Regie: Erika Mustermann')
        self.assertNotIn('director_agrees', rows[0])


class Requeue(unittest.TestCase):
    def test_open_works_naming_a_director_are_searched_once(self):
        sug = [{'provider': 'IMDb Offline', 'kind': 'movie', 'reference_id': 'tt100', 'plausibility_issues': ['Laufzeit widersprüchlich']}]
        cases = (('a', 'unknown', 'review', sug, 'Film von Robert Wiezorek'), ('b', 'movie', 'retry', sug, 'Regie: Wim Wenders'),
                 ('c', 'movie', 'review', sug, 'Ohne Namen'), ('d', 'movie', 'review', [], 'Regie: Wim Wenders'),
                 ('e', 'movie', 'matched', sug, 'Regie: Wim Wenders'), ('f', 'series', 'review', sug, 'Regie: Wim Wenders'))
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for wid, kind, state, suggestions, text in cases:
                    c.execute("INSERT INTO works(id,title,kind,meta,state,show_key,attempts,next_try) VALUES(?,?,?,?,?,?,5,9e9)",
                              (wid, 'Film ' + wid, kind, json.dumps({'title': 'Film ' + wid, 'kind': kind, 'suggestions': suggestions}), state, wid))
                    c.execute('INSERT INTO offers(id,work_id,payload,rank,seen,active) VALUES(?,?,?,1,0,1)',
                              ('o' + wid, wid, json.dumps({'title': 'Film ' + wid, 'description': text, 'channel': 'ARD', 'duration': 3000})))
                self.assertEqual(sorted(catalog.director_works(c)), ['a', 'b'])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=0)):
                self.assertEqual(catalog_service.Service.requeue_director(svc), 0)
            with mock.patch.object(imdb_archive, 'ACTIVE', SimpleNamespace(updated=1)):
                self.assertEqual(catalog_service.Service.requeue_director(svc), 2)
                self.assertEqual(catalog_service.Service.requeue_director(svc), 0)
            with db() as c:
                self.assertEqual(dict(c.execute('SELECT id,state FROM works')),
                                 {'a': 'pending', 'b': 'pending', 'c': 'review', 'd': 'review', 'e': 'matched', 'f': 'review'})

    def test_run_is_wired_and_the_cache_key_moves(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertEqual(src.count('self.requeue_runtime_doc();self.requeue_director();'), 2)
        self.assertGreaterEqual(metadata.SEARCH_REV, 'v06340')


if __name__ == '__main__':
    unittest.main()
