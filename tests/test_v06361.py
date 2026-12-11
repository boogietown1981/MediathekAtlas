"""0.6.361 (PROBE-06361-HALTEGRUND): Beitrag einer benannten Sendung wird nur mit Laufzeitbeleg zum gleichnamigen Film."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import catalog  # noqa: E402
import matching  # noqa: E402


def film(**kw):
    return dict({'kind': 'movie', 'provider': 'TMDB', 'title': 'Bald', 'year': 2024, 'reference_id': '1', 'similarity': 1.0, 'confidence': 'high'}, **kw)


class SendungFilm(unittest.TestCase):
    def judge(self, title, topic, rows, kind='unknown', minutes=53):
        source = {'title': title, 'topic': topic, 'channel': 'SRF', 'duration': minutes * 60, 'description': ''}
        meta = catalog.match_meta({'kind': kind, 'title': title}, source)
        out = catalog.sendung_film(meta, source, rows)
        return meta, out

    def test_issue_of_a_named_sendung_is_no_film_without_runtime(self):
        meta, out = self.judge('Bald', 'nachtwach', [film()])
        self.assertTrue(out[0].get('sendung_film_unproven'))
        self.assertIn(matching.SENDUNG_FILM_ISSUE, matching.issues(meta, out[0]))
        self.assertIsNone(catalog.auto_choice(meta, out) or catalog.work_choice(meta, out))

    def test_proof_keeps_the_film(self):
        for proof in ({'runtime_agrees': True}, {'runtime_explained': 'doku_fassung'}, {'director_agrees': True}):
            _, out = self.judge('#uploading_holocaust', 'Geschichte der Zweiten Republik', [film(title='#uploading_holocaust', **proof)])
            self.assertFalse(out[0].get('sendung_film_unproven'), proof)
        _, out = self.judge('Bald', 'nachtwach', [film(runtime_agrees=True, runtime_mismatch=True)])
        self.assertTrue(out[0].get('sendung_film_unproven'))

    def test_film_rubrics_own_name_and_other_kinds_are_untouched(self):
        rows = [film()]
        for title, topic, kind in (('Bald', 'Filme', 'unknown'), ('Bald', 'Schweizer Film', 'unknown'), ('Bald', 'Kino - Filme', 'unknown'),
                                   ('Bald', 'Spielfilm-Highlights', 'unknown'), ('Bald', 'Bald', 'unknown'), ('Bald', '', 'unknown'),
                                   ('Hexe Lilli 2 - Die Reise nach Mandolan', 'Hexe Lilli 2', 'unknown'), ('Bald', 'nachtwach', 'movie')):
            _, out = self.judge(title, topic, rows, kind)
            self.assertEqual(out, rows, (title, topic, kind))
        _, out = self.judge('Bald', 'nachtwach', [dict(film(), kind='series')])
        self.assertFalse(out[0].get('sendung_film_unproven'))

    def test_same_named_series_does_not_win_instead(self):
        # 0.6.362 (BEFUND-06361): „Hypnose“ (DW-Sendung) – Film fällt weg, die gleichnamige Serie darf nicht nachrücken
        series = dict(film(title='Hypnose', provider='IMDb Offline', reference_id='tt1', year=2007), kind='series')
        meta, out = self.judge('Hypnose', 'In Good Shape', [film(title='Hypnose'), series])
        self.assertTrue(out[0].get('sendung_film_unproven') and out[1].get('sendung_series_unproven'))
        self.assertIn(matching.SENDUNG_SERIES_ISSUE, matching.issues(meta, out[1]))
        self.assertIsNone(catalog.auto_choice(meta, out) or catalog.work_choice(meta, out))
        # die Sendung selbst als Serie und eine bestätigte Folge bleiben unberührt
        own = dict(series, title='In Good Shape')
        _, out = self.judge('Hypnose', 'In Good Shape', [own, dict(series, episode_verified=True)])
        self.assertFalse(out[0].get('sendung_series_unproven') or out[1].get('sendung_series_unproven'))
        # Reihe im Titel („Küchen der Welt - Türkei: Baklava“ unter einer ARTE-Rubrik) ist nicht der ganze Beitragstitel
        kitchen = dict(series, title='Küchen der Welt', provider='TMDB')
        meta, out = self.judge('Küchen der Welt - Türkei: Baklava', 'Entdeckung der Welt - Kulinarik', [kitchen], minutes=30)
        self.assertFalse(out[0].get('sendung_series_unproven'))

    def test_rule_is_wired(self):
        src = (Path(__file__).resolve().parents[1] / 'catalog_service.py').read_text(encoding='utf-8')
        self.assertIn("usable=catalog.sendung_film(judged,entry['source'],usable)", src)


if __name__ == '__main__':
    unittest.main()
