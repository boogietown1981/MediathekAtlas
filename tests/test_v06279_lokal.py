"""0.6.279 (gesammelt) – Air-Diagnose 0.6.278 (3.12.2026):
* LD1: neun Filme in zwei Teilen ohne Kennung (Firefox, Heartbreak Ridge …) blieben zwei Kacheln – jetzt eine Kachel mit Teilen,
  aber nur mit ausdrücklicher Teilnummer, gleichem Titel und Jahr im selben Ordner.
* LD2: Datei deutlich anders lang als der Film der Kennung (Susi und Strolch 76 min unter 2019, 101 Dalmatiner 79 min unter
  1996) – Hinweis „NFO-Kennung prüfen“, nichts wird geändert."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
from test_v06261 import row  # noqa: E402


def loose(i, path, title='Firefox', year=1982, minutes=53):
    return {'id': 'f%020d' % i, 'title': title, 'year': year, 'duration': minutes * 60 if minutes else None, 'size': int(4e9),
            'state': 'ok', 'playable': 1, 'offline_share': False, 'poster': '', 'reference': {}, '_facts': lokal._file_facts(path)}


class PartsWithoutId(unittest.TestCase):
    def test_cd1_cd2_one_tile(self):
        d = '/share/Filme/Firefox (1982)/'
        out = lokal.group_versions([loose(2, d + 'Firefox (1982) CD2.avi', minutes=0), loose(1, d + 'Firefox (1982) CD1.avi')])
        self.assertEqual(len(out), 1)
        self.assertEqual([p['number'] for p in out[0]['parts']], [1, 2])
        self.assertEqual(out[0]['id'], 'f%020d' % 1)

    def test_stays_apart_when_doubtful(self):
        # verschiedene Ordner
        out = lokal.group_versions([loose(1, '/share/A/Firefox (1982) CD1.avi'), loose(2, '/share/B/Firefox (1982) CD2.avi')])
        self.assertFalse(any(r.get('parts') for r in out))
        # verschiedenes Jahr
        d = '/share/Filme/'
        out = lokal.group_versions([loose(1, d + 'Firefox (1982) CD1.avi'), loose(2, d + 'Firefox (1990) CD2.avi', year=1990)])
        self.assertFalse(any(r.get('parts') for r in out))
        # ohne Teilnummer (nur Endnummer/Teilname) braucht es weiter eine Kennung
        out = lokal.group_versions([loose(1, d + 'Spring Walk 1.avi', title='Spring Walk', year=2002),
                                    loose(2, d + 'Spring Walk 3.avi', title='Spring Walk', year=2002)])
        self.assertFalse(any(r.get('parts') for r in out))
        # ohne Jahr: kein Titel-Schlüssel – seit 0.6.319 (BEFUND-06317 H1, Steamboy/Porco Rosso) zählt dann der gleiche Dateiname
        # ohne Teilangabe im selben Ordner; verschiedene Namensstämme bleiben getrennt
        out = lokal.group_versions([loose(1, d + 'Firefox CD1.avi', year=None), loose(2, d + 'Firefox CD2.avi', year=None)])
        self.assertEqual([len(r.get('parts') or []) for r in out], [2])
        out = lokal.group_versions([loose(1, d + 'Firefox CD1.avi', year=None), loose(2, d + 'Firefox II CD2.avi', year=None)])
        self.assertFalse(any(r.get('parts') for r in out))


class ReferenceRuntime(unittest.TestCase):
    def film(self, i, minutes, ref='tt2', title='Susi und Strolch', year=2019, path=None):
        r = row(i, path or '/share/Filme/%s (%d).mp4' % (title, year), ref=ref, ref_title=title, ref_year=year, minutes=minutes)
        r['imdb_id'] = ref
        return r

    def test_hint_when_file_does_not_fit(self):
        rows = [self.film(1, 76), self.film(2, 79, ref='tt3', title='101 Dalmatiner', year=1996), self.film(3, 101, ref='tt4', title='Aladdin')]
        out = lokal.reference_runtime_hints(rows, minutes={'tt2': 103, 'tt3': 103, 'tt4': 120})
        self.assertIn('Datei 76 min, der Film der Kennung 103 min', out[0]['runtime_hint'])
        self.assertTrue(out[0]['runtime_reference_off'])
        self.assertIn('ändert nichts', out[1]['runtime_hint'])          # 30 %
        self.assertFalse(out[2].get('runtime_hint'))                    # 19 %: Schnittfassung möglich, kein Hinweis

    def test_no_hint_for_parts_cuts_and_unknown(self):
        part = self.film(1, 40, path='/share/Filme/Susi und Strolch (2019) CD1.mp4')
        cut = self.film(2, 160, path="/share/Filme/Susi und Strolch (2019) Director's Cut.mp4")
        own = self.film(3, 70);own['runtime_hint'] = 'eigener Fassungs-Hinweis'
        short = self.film(4, 10)
        unknown = self.film(5, 50, ref='tt9')
        out = lokal.reference_runtime_hints([part, cut, own, short, unknown], minutes={'tt2': 103, 'tt9': 0})
        self.assertEqual([r.get('runtime_hint') for r in out], [None, None, 'eigener Fassungs-Hinweis', None, None])

    def test_minutes_from_imdb_archive(self):
        db = sqlite3.connect(':memory:', check_same_thread=False)
        db.execute('CREATE TABLE title_basics(tconst TEXT PRIMARY KEY, runtimeMinutes INTEGER)')
        db.execute("INSERT INTO title_basics VALUES('tt7',103)")
        archive = mock.Mock(updated=1);archive._reader.return_value = db
        lokal._REF_MINUTES.clear()
        with mock.patch('imdb_archive.ACTIVE', archive):
            self.assertEqual(lokal._reference_minutes(['tt7', 'tt8']), {'tt7': 103, 'tt8': 0})
        with mock.patch('imdb_archive.ACTIVE', None):           # zwischengespeichert, ohne Archiv
            self.assertEqual(lokal._reference_minutes(['tt7']), {'tt7': 103})
        lokal._REF_MINUTES.clear()
        with mock.patch('imdb_archive.ACTIVE', None):
            self.assertEqual(lokal._reference_minutes(['tt7']), {})

    def test_title_page_shows_hint_for_single_file(self):
        js = (ROOT / 'web' / 'portal_title.js').read_text(encoding='utf-8')
        self.assertIn("m.source === 'lokal' && m.runtime_hint && !(m.parts || []).length", js)


class YouTube403(unittest.TestCase):
    """Y1 (Air-Diagnose 0.6.278): „HTTP Error 403: Forbidden“ erscheint deutsch, vorübergehend, ohne Pause für ganz YouTube."""
    def test_german_and_temporary(self):
        import youtube_downloads
        text = 'ERROR: [download] Got error: HTTP Error 403: Forbidden\nERROR: unable to download video data: HTTP Error 403: Forbidden'
        reason, temporary, pause = youtube_downloads._failure(text, js_runtime=True, js_used=True)
        self.assertIn('HTTP 403', reason)
        self.assertNotIn('Forbidden', reason)
        self.assertEqual((temporary, pause), (True, False))


if __name__ == '__main__':
    unittest.main()
