"""0.6.279 (gesammelt) – Diagnose 0.6.266 M4 Pro, Befund N1: der Spurenlauf (lokal_tracks) schrieb Datei- und NFO-Namen in seinen
Zustand (status.json → lokal.state.tracks) und ins Ereignis lokal_tracks_checked; diagnostics.clean() schwärzt das nicht, im
Diagnose-ZIP standen echte Dateinamen. Jetzt nur Zähler und allgemeine Hinweise ohne Namen/Pfade."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT));sys.path.insert(0, str(ROOT / 'tests'))
import lokal  # noqa: E402
import lokal_tracks  # noqa: E402
import test_v06249  # noqa: E402

SECRET = 'Urlaub Mallorca Privat'


class TracksWithoutNames(unittest.TestCase):
    setUp = test_v06249.Run.setUp
    film = test_v06249.Run.film
    scan = test_v06249.Run.scan
    probe = test_v06249.Run.probe

    def run_tracks(self, probe):
        events = []
        out = lokal_tracks.run_once(str(self.root), threading.Event(), pause=0, probe=probe,
                                    event=lambda name, **f: events.append((name, f)))
        return out, events

    def assertNoName(self, *values):
        text = json.dumps(values, ensure_ascii=False)
        self.assertNotIn('Mallorca', text)
        self.assertNotIn('Film (2001)', text)
        self.assertNotIn(str(self.share), text)

    def test_read_state_has_no_file_name(self):
        self.film('Film (2001)', test_v06249.OWN, folder=self.share / SECRET)
        self.scan()
        out, events = self.run_tracks(self.probe)
        self.assertEqual(out['nfo_added'], 1)
        self.assertNotIn('last_file', out)
        self.assertNoName(out, events, lokal.state(str(self.root))['tracks'])

    def test_errors_without_path(self):
        self.film('Film (2001)', test_v06249.OWN, folder=self.share / SECRET)
        self.scan()
        share = str(self.share)

        def unmounted(root, item):
            raise ValueError('Freigabe nicht eingehängt: %s' % share)
        out, events = self.run_tracks(unmounted)
        self.assertEqual((out['errors'], out['last_error']), (1, 'Freigabe nicht eingehängt'))
        self.assertNoName(out, events)

        def oserror(root, item):
            raise ValueError(os.path.join(share, SECRET, SECRET + '.mkv'))
        out, events = self.run_tracks(oserror)
        self.assertEqual(out['last_error'], 'ValueError')
        self.assertNoName(out, events)

    def test_nfo_write_error_without_name(self):
        path = self.film('Film (2001)', test_v06249.OWN, folder=self.share / SECRET)
        self.scan()
        err = PermissionError(13, 'Permission denied', str(path.with_suffix('.nfo')))
        with mock.patch.object(lokal_tracks, '_write', side_effect=err):
            out, events = self.run_tracks(self.probe)
        self.assertEqual((out['nfo_skipped'], out['last_error']), (1, 'NFO nicht beschreibbar: keine Berechtigung'))
        self.assertNoName(out, events)

    def test_ui_shows_no_file(self):
        js = (ROOT / 'web' / 'lokal_archive.js').read_text(encoding='utf-8')
        self.assertNotIn('last_file', js)


if __name__ == '__main__':
    unittest.main()
