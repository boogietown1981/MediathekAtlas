"""0.6.353 (PROBE-06352-OFFENE-GRUENDE/-TITEL, Handprüfung am Mac): ein Film, der nur anders geschrieben ist (Artikel,
Satzzeichen, „&“/„’n’“, Fortsetzungszahl auf einer Seite, Jahr am Datenbanktitel), scheitert nicht mehr an „Titel nicht
eindeutig genug“ – nur mit Laufzeitbeleg, Jahr und als einziger solcher Film."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog  # noqa: E402
import catalog_service  # noqa: E402
import matching  # noqa: E402
from test_diagnosis_fixes import database  # noqa: E402

SAME = (  # (Sendertitel, Datenbanktitel, Jahr) – die acht Fälle der Stichprobe
    ('Jimmy Carter - Der Rock & Roll Präsident', 'Jimmy Carter - Der Rock’n’Roll-Präsident', 2020),
    ('Der Schimpansen-Komplex', 'Der Schimpansen-Komplex 2014', 2014),
    ('Postcard Killings', 'The Postcard Killings', 2020),
    ('Filmstunde 23', 'Filmstunde_23', 2024),
    ('Mädchen aus dem Regenwald', 'Das Mädchen aus dem Regenwald', 2011),
    ('Largo Winch: Die Burma Verschwörung', 'Largo Winch II - Die Burma-Verschwörung', 2011),
    ('Hexe Lilli 2 - Die Reise nach Mandolan', 'Hexe Lilli - Die Reise nach Mandolan', 2011),
    ('Spiel ihres Lebens', 'Das Spiel ihres Lebens', 2025),
)
DIFFERENT = (  # zu Recht offen (Stichprobe) und Gegenproben
    ('Frauen bauen', 'Frauen am Bauen', 2020),
    ('Wolfgang Amadeus Mozart', 'Wolfgang Amadeus Mozart: Requiem', 1981),
    ('Mit dem Zug durch Kanada', 'Mit dem Zug durch Kanadas Westen', 2019),
    ('Fabergé - Magie aus Gold und Edelstein', 'Fabergé - Magie aus Gold und Edelsteinen', 2016),
    ('Rocky 2', 'Rocky 3', 1982),                      # zwei verschiedene Fortsetzungen
    ('Rocky', 'Rocky II', 1979),                       # Fortsetzungszahl nur bei mindestens drei übrigen Wörtern
    ('Der Pate', 'Der Pate 2', 1974),
    ('Die Reise nach Mandolan 2', 'Die Reise nach Mandolan 3', 2012),
    ('Christina Stürmer: MTV Unplugged in Wien', 'Christina Stürmer - MTV Unplugged in Wien 2023', 2024),   # fremdes Jahr im Titel
    ('Alltagsgeschichte(n)', 'Alltagsgeschichte', 1985),
)


def cand(title, year, similarity=.92, **extra):
    return dict({'provider': 'TMDB', 'reference_id': str(abs(hash(title)) % 99999), 'title': title, 'kind': 'movie', 'year': year,
                 'similarity': similarity, 'runtime_agrees': True}, **extra)


class Spelling(unittest.TestCase):
    def test_pairs(self):
        for a, b, year in SAME:
            self.assertTrue(catalog.same_spelling(a, b, year), (a, b))
        for a, b, year in DIFFERENT:
            self.assertFalse(catalog.same_spelling(a, b, year), (a, b))

    def flagged(self, title, rows, kind='movie'):
        meta = {'title': title, 'kind': kind}
        out = catalog.spelling_explained(meta, {'title': title, 'duration': 5400}, rows)
        return [bool(r.get('title_spelling')) for r in out]

    def test_rule_needs_runtime_year_and_a_single_film(self):
        ok = cand('Das Mädchen aus dem Regenwald', 2011)
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok]), [True])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok], kind='unknown'), [True])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok], kind='series'), [False])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [dict(ok, runtime_agrees=False)]), [False])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [dict(ok, year=None)]), [False])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [dict(ok, kind='series')]), [False])
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [dict(ok, similarity=.7)]), [False])
        # zwei verschiedene Filme gleicher Schreibweise: offen
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok, dict(ok, reference_id='2', year=1990)]), [False, False])
        # derselbe Film bei zwei Anbietern mit derselben Nummer zählt einmal
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok, dict(ok)]), [True, True])
        # ein anderer Film heißt schon genau so: nichts anfassen
        self.assertEqual(self.flagged('Mädchen aus dem Regenwald', [ok, cand('Mädchen aus dem Regenwald', 1999, similarity=1.0)]), [False, False])

    def test_matching_drops_only_the_title_objection(self):
        meta = {'title': 'Postcard Killings', 'kind': 'movie'}
        c = cand('The Postcard Killings', 2020, similarity=.895)
        self.assertIn('Titel nicht eindeutig genug', matching.issues(meta, c))
        self.assertNotIn('Titel nicht eindeutig genug', matching.issues(meta, dict(c, title_spelling=True)))
        self.assertIn('Erscheinungsjahr widersprüchlich', matching.issues(dict(meta, year=2001), dict(c, title_spelling=True, year_mismatch=True)))

    def test_sender_suffix_is_removed_before_comparing(self):
        title = 'Postcard Killings - Spielfilm, USA/Deutschland 2020'
        self.assertEqual(self.flagged(title, [cand('The Postcard Killings', 2020, similarity=.895)]), [True])

    def test_open_works_are_searched_once_and_rule_is_wired(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                ids = {}
                for n, (title, sug) in enumerate((('Mädchen aus dem Regenwald', cand('Das Mädchen aus dem Regenwald', 2011)),
                                                  ('Frauen bauen', cand('Frauen am Bauen', 2020)))):
                    url = 'https://example.org/f%d.mp4' % n
                    catalog.ingest(c, [{'title': title, 'topic': 'Filme', 'duration': 5200, 'channel': 'ARD', 'description': 'x' * 80 + str(n),
                                        'url_video': url, 'timestamp': 1782086400 + n}])
                    wid = c.execute("SELECT work_id FROM offers WHERE json_extract(payload,'$.url_video')=?", (url,)).fetchone()[0]
                    m = json.loads(c.execute('SELECT meta FROM works WHERE id=?', (wid,)).fetchone()[0]);m['suggestions'] = [sug]
                    c.execute("UPDATE works SET meta=?,state='review',kind='movie',attempts=4,next_try=9e9 WHERE id=?", (json.dumps(m), wid))
                    ids[title] = wid
                self.assertEqual(catalog.spelling_works(c), [ids['Mädchen aus dem Regenwald']])
            svc = SimpleNamespace(db=db, busy=lambda *a: None)
            self.assertEqual(catalog_service.Service.requeue_spelling(svc), 1)
            self.assertEqual(catalog_service.Service.requeue_spelling(svc), 0)
            with db() as c:
                self.assertEqual(dict(c.execute('SELECT title,state FROM works')), {'Mädchen aus dem Regenwald': 'pending', 'Frauen bauen': 'review'})
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("usable=catalog.spelling_explained(judged,entry['source'],usable)", src)
        self.assertEqual(src.count('self.requeue_exact_now();self.requeue_spelling();'), 2)


if __name__ == '__main__':
    unittest.main()
