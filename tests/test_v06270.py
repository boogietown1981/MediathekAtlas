"""0.6.270 – ein ffprobe-Aufruf (Code-Review 0.6.252 D3): runtime_tools.probe_json für downloads, streaming, tracks,
lokal_details und encoder; jede Stelle behält Zeitgrenze und Meldung."""
import json
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import runtime_tools  # noqa: E402

DOC = {'streams': [{'codec_type': 'video', 'codec_name': 'h264', 'width': 1920, 'height': 1080},
                   {'codec_type': 'audio', 'codec_name': 'aac', 'tags': {'language': 'deu'}, 'channels': 2}],
       'format': {'duration': '60.0', 'format_name': 'mp4'}}


class ProbeJson(unittest.TestCase):
    def runner(self, code=0, out=None, exc=None):
        calls = []

        def run(args, **kw):
            calls.append((args, kw))
            if exc:
                raise exc
            return SimpleNamespace(returncode=code, stdout=json.dumps(DOC if out is None else out).encode() if not isinstance(out, bytes) else out)
        return run, calls

    def test_arguments_and_result(self):
        run, calls = self.runner()
        self.assertEqual(runtime_tools.probe_json('/x.mp4', '/bin/ffprobe', timeout=7, runner=run), DOC)
        args, kw = calls[0]
        self.assertEqual(args[0], '/bin/ffprobe');self.assertIn('-show_format', args);self.assertEqual(args[-1], '/x.mp4')
        self.assertEqual(kw['timeout'], 7)
        runtime_tools.probe_json('https://a/b.mpd', '/bin/ffprobe', streams_only=True, headers={'Referer': 'r'}, runner=run)
        args = calls[1][0]
        self.assertNotIn('-show_format', args);self.assertIn('-headers', args)

    def test_failures_have_kinds(self):
        for run, kind in ((self.runner(exc=subprocess.TimeoutExpired('f', 1))[0], 'timeout'), (self.runner(exc=OSError())[0], 'start'),
                          (self.runner(code=1)[0], 'exit'), (self.runner(out=b'kaputt')[0], 'json')):
            with self.assertRaises(runtime_tools.ProbeFailed) as cm:
                runtime_tools.probe_json('/x', '/bin/ffprobe', runner=run)
            self.assertEqual(cm.exception.kind, kind)

    def test_single_place(self):
        for name in ('downloads.py', 'streaming.py', 'tracks.py', 'lokal_details.py', 'encoder.py'):
            src = (ROOT / name).read_text(encoding='utf-8')
            self.assertIn('runtime_tools.probe_json(', src, name)
            self.assertNotIn("'-show_streams'", src, name)


if __name__ == '__main__':
    unittest.main()
