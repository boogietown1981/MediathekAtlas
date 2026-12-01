"""0.6.181 – Laufzeit-Widersprüche bei Filmen, die der Sender selbst erklärt (probe_0679 Teil B, V6/V9)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog  # noqa: E402
import matching  # noqa: E402


def film(title, year, minutes, duration, ref='tt1', **kw):
    agrees = abs(minutes * 60 - duration) <= max(300, minutes * 6)
    return dict({'kind': 'movie', 'provider': 'IMDb Offline', 'title': title, 'year': year, 'reference_id': ref, 'similarity': 1.0,
                 'confidence': 'high', 'imdb_runtime_seconds': minutes * 60, 'runtime_agrees': agrees, 'runtime_mismatch': not agrees,
                 'source_duration_seconds': duration}, **kw)


def run(title, minutes, cands, year=None):
    meta = catalog.match_meta({'kind': 'movie', 'title': title, 'year': year}, {'title': title})
    rows = catalog.runtime_explained(meta, {'title': title, 'duration': minutes * 60}, cands)
    return meta, rows, matching.choose(meta, rows)


class MehrteilerTests(unittest.TestCase):
    def test_part_of_a_two_part_film(self):
        _, rows, chosen = run('Spuren der Rache (1/2) (Audiodeskription)', 87, [film('Spuren der Rache', 2016, 176, 87 * 60)])
        self.assertEqual((chosen['reference_id'], chosen['title'], chosen['film_part'], chosen['runtime_explained']),
                         ('tt1', 'Spuren der Rache (1/2)', 1, 'mehrteiler'))
        two = run('Spuren der Rache (2/2)', 89, [film('Spuren der Rache', 2016, 176, 89 * 60)])[2]
        self.assertNotEqual(catalog.canonical(chosen), catalog.canonical(two))        # die Teile bleiben zwei Werke

    def test_part_needs_the_sum_and_one_film(self):
        self.assertIsNone(run('Ken Folletts Eisfieber (2/2)', 70, [film('Ken Folletts Eisfieber', 2010, 200, 70 * 60)])[2])   # 140 ≠ 200
        both = [film('Das Konto', 2004, 180, 89 * 60), film('Das Konto', 2004, 178, 89 * 60, ref='tt2')]
        self.assertIsNone(run('Das Konto (2/2)', 89, both)[2])                                                            # zwei Filme
        self.assertIsNone(run('Opfer (1/3)', 111, [film('Opfer', 1986, 149, 111 * 60)])[2])                               # 333 ≠ 149


class FassungTests(unittest.TestCase):
    def test_broadcaster_title_and_year_explain_a_tv_cut(self):
        chosen = run('Der weite Himmel - Spielfilm, USA 1952', 115, [film('Der weite Himmel', 1952, 140, 115 * 60)])[2]
        self.assertEqual((chosen['reference_id'], chosen['runtime_explained']), ('tt1', 'fassung'))
        doc = run('Die Giacomettis - Dokumentarfilm, Schweiz 2023', 52, [film('Die Giacomettis', 2023, 104, 52 * 60)])[2]
        self.assertEqual(doc['runtime_explained'], 'fassung')

    def test_no_explanation_without_the_broadcaster_year_or_far_off(self):
        self.assertIsNone(run('Der weite Himmel', 115, [film('Der weite Himmel', 1952, 140, 115 * 60)])[2])          # kein Jahr
        self.assertIsNone(run('Im Rausch - Spielfilm, Frankreich 1988', 60, [film('Im Rausch', 1988, 168, 60 * 60)])[2])  # 0,36
        self.assertIsNone(run('Der weite Himmel - Spielfilm, USA 1952', 115, [film('Der weite Himmel', 1953, 140, 115 * 60)])[2])
        self.assertIsNone(run('Kurz - Spielfilm, USA 1952', 30, [film('Kurz', 1952, 90, 30 * 60)])[2])                  # unter 40 min

    def test_wired_into_lookup(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("usable=catalog.runtime_explained(judged,entry['source'],usable)", src)



class RequeueTests(unittest.TestCase):
    def test_selects_parts_and_suffix_films(self):
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_diagnosis_fixes import database
        with tempfile.TemporaryDirectory() as tmp:
            db = database(tmp)
            with db() as c:
                catalog.initialize(c)
                for i, (title, state) in enumerate([('Das Konto (1/2)', 'review'), ('Der weite Himmel - Spielfilm, USA 1952', 'retry'),
                                                    ('Der Film', 'review'), ('Das Konto (2/2)', 'matched')]):
                    c.execute("INSERT INTO works(id,title,kind,meta,state) VALUES(?,?,?,?,?)", ('w%d' % i, title, 'movie', '{}', state))
                self.assertEqual(sorted(catalog.runtime_works(c)), ['w0', 'w1'])
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn('self.requeue_reihen();self.requeue_runtime();', src)


if __name__ == '__main__':
    unittest.main()
