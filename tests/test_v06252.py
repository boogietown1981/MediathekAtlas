"""0.6.252 – CI macos-15 (PR #110): test_v06217.SlowMdnsTypo scheiterte mit 3,3 s, weil der dns-sd-Rückfall aus 0.6.246 erst
nach der Namensauflösung lief. dns-sd fragt jetzt parallel, innerhalb derselben Zeitgrenze."""
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import downloads  # noqa: E402
import netshares  # noqa: E402

ANSWER = '19:00:00.101  Add  40000002      14  ITSO-Home.local.  192.168.1.14                           120\n'


def fake_dns_sd(delay, text):
    """Wie das echte dns-sd: endet nie von selbst; schreibt nach ``delay`` Sekunden die Antwort (oder nichts)."""
    code = 'import sys,time;time.sleep(%r);sys.stdout.write(%r);sys.stdout.flush();time.sleep(60)' % (delay, text)

    def popen(args, **kw):
        return subprocess.Popen([sys.executable, '-c', code], **kw)
    return popen


class DnsSdInTime(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(netshares, 'PLATFORM', 'darwin');p.start();self.addCleanup(p.stop)
        self.addCleanup(self.no_threads_left)

    def no_threads_left(self):
        # CI ubuntu 1.12.: ein nachlaufender dns-sd-Faden (Popen.wait mit time.sleep) störte einen späteren Test, der time.sleep
        # ersetzt – nach jedem Test muss die dns-sd-Abfrage beendet sein
        for t in threading.enumerate():
            if t.name.startswith('netshares_dns_sd'):
                t.join(3)
                self.assertFalse(t.is_alive(), 'dns-sd-Abfrage läuft nach')

    def run_with(self, getaddrinfo, delay, text, **patch):
        fake = fake_dns_sd(delay, text)
        real = netshares._dns_sd_addr
        with mock.patch('socket.getaddrinfo', side_effect=getaddrinfo), \
                mock.patch.object(netshares, '_dns_sd_addr', side_effect=lambda h, seconds=None, done=None: real(h, fake, seconds, done)), \
                mock.patch.multiple(netshares, **patch) if patch else mock.patch.object(netshares, 'TRACE', {}):
            started = time.monotonic()
            got = netshares.resolve_addr('itso-hom.local')
            return got, time.monotonic() - started

    def test_typo_stays_fast_although_dns_sd_never_answers(self):
        def unknown(*a, **k):
            time.sleep(.3);raise OSError('nodename nor servname provided')
        got, took = self.run_with(unknown, 99, '')
        self.assertEqual(got, '')
        self.assertLess(took, 2)

    def test_timeout_bounded_by_the_same_limit(self):
        got, took = self.run_with(lambda *a, **k: time.sleep(3), 99, '', RESOLVE_SECONDS=.3)
        self.assertIsNone(got)
        self.assertLess(took, 1)

    def test_dns_sd_answer_used_when_getaddrinfo_hangs(self):
        got, took = self.run_with(lambda *a, **k: time.sleep(5), .3, ANSWER.replace('ITSO-Home', 'itso-hom'), RESOLVE_SECONDS=3)
        self.assertEqual(got, '192.168.1.14')
        self.assertLess(took, 3.5)


class StaleDownloadLock(unittest.TestCase):
    """Diagnose Pro 1.12. 19:10: liegengebliebene „….lock.partial“ blockierte Downloads dauerhaft (FileExistsError)."""
    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.lock = Path(tmp.name) / 'Film [abc].lock.partial'

    def test_old_empty_lock_replaced(self):
        self.lock.write_bytes(b'')
        os_time = time.time() - 3600
        import os
        os.utime(self.lock, (os_time, os_time))
        downloads.take_lock(self.lock)
        self.assertEqual(self.lock.read_text(), '%d@%s' % (os.getpid(), downloads._host()))

    def test_dead_process_lock_replaced(self):
        import os
        proc = subprocess.Popen([sys.executable, '-c', 'pass']);proc.wait()
        self.lock.write_text(str(proc.pid))
        downloads.take_lock(self.lock)
        self.assertEqual(self.lock.read_text(), '%d@%s' % (os.getpid(), downloads._host()))

    def test_running_download_kept(self):
        import os
        self.lock.write_text(str(os.getpid()))
        with self.assertRaisesRegex(ValueError, 'gerade schon heruntergeladen'):
            downloads.take_lock(self.lock)
        self.lock.write_bytes(b'')                       # eben angelegt, Nummer noch nicht geschrieben
        with self.assertRaisesRegex(ValueError, 'gerade schon'):
            downloads.take_lock(self.lock)

    def test_living_but_ancient_lock_replaced(self):
        import os
        self.lock.write_text(str(os.getpid()))
        downloads.take_lock(self.lock, now=time.time() + downloads.LOCK_STALE_SECONDS + 5)
        self.assertTrue(self.lock.exists())

    def test_fresh_lock_created(self):
        downloads.take_lock(self.lock)
        self.assertTrue(self.lock.exists())


if __name__ == '__main__':
    unittest.main()
