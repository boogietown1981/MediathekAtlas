"""0.6.308 – Pro-Diagnose M4 8.12. (0.6.297): NS1b Anmeldung nach Netzrückkehr abgelehnt (Passwort stimmt), NS2 Meldung von
mount_smbfs fehlte im Protokoll, S2 Oberfläche hing bei hängender Freigabe (Platzabfrage), L4 Lokal-Status „erreichbar“ veraltet."""
import os as _os, tempfile as _tempfile
_os.environ.setdefault('MEDIATHEKATLAS_HOME', _tempfile.mkdtemp(prefix='mediathekatlas-test-home-'))
import sys
import threading
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]));sys.path.insert(0, str(Path(__file__).resolve().parent))
import lokal  # noqa: E402
import netshares  # noqa: E402
import system_monitor  # noqa: E402
import test_v06214  # noqa: E402

AUTH = (77, '', 'mount_smbfs: server rejected the connection: Authentication error')


class Base(unittest.TestCase):
    mount_ok = test_v06214.Mounting.mount_ok

    def setUp(self):
        p = mock.patch('netshares.PLATFORM', 'darwin');p.start();self.addCleanup(p.stop)
        test_v06214.Mounting.setUp(self)
        for d in (netshares._AUTH_PAUSE, netshares._OUTAGE, netshares.LAST):
            d.clear();self.addCleanup(d.clear)
        p = mock.patch.object(netshares, 'AUTH_RETRY_SECONDS', 0);p.start();self.addCleanup(p.stop)
        run = test_v06214.Runner({'mount_smbfs': self.mount_ok})
        for share in ('Movie', 'Serien'):
            netshares.mount(self.root, 'nas', share, 'b', runner=run)
        self.mounted.clear()

    def mounts(self, run):
        return len([c for c in run.calls if c[0][0] == 'mount_smbfs'])


class AfterOutage(Base):
    def test_rejection_after_outage_retries_soon(self):
        with mock.patch.object(netshares, 'reachable', return_value=False), mock.patch.object(netshares, 'resolves', return_value=True):
            out = netshares.ensure(self.root, runner=test_v06214.Runner(), now=1000)           # NAS weg
        self.assertTrue(all(v.startswith('Server nicht erreichbar') for v in out.values()))
        flaky = {'n': 0}

        def mount(args):
            flaky['n'] += 1
            return AUTH if flaky['n'] <= 2 else self.mount_ok(args)     # 0.6.309: zweiter Versuch nur einmal je Ausfall
        run = test_v06214.Runner({'mount_smbfs': mount, 'security': (0, '', '')})
        out = netshares.ensure(self.root, runner=run, now=1600)          # zurück: abgelehnt, gleich noch einmal, wieder abgelehnt
        self.assertEqual(self.mounts(run), 2)
        self.assertTrue(all(v.startswith(netshares.AUTH_REASON) for v in out.values()))
        out = netshares.ensure(self.root, runner=run, now=1600 + 600)     # nächste Runde (nicht 30 min Pause): klappt
        self.assertEqual(set(out.values()), {'wieder eingebunden'})

    def test_without_outage_normal_pause(self):
        run = test_v06214.Runner({'mount_smbfs': AUTH, 'security': (0, '', '')})
        netshares.ensure(self.root, runner=run, now=1000)
        netshares.ensure(self.root, runner=run, now=1600)
        self.assertEqual(self.mounts(run), 1)

    def test_outage_tries_limited(self):
        netshares._OUTAGE['nas'] = 1000
        run = test_v06214.Runner({'mount_smbfs': AUTH, 'security': (0, '', '')})
        t = 1000
        for _ in range(netshares.AUTH_OUTAGE_TRIES):
            netshares.ensure(self.root, runner=run, now=t);t += 600
        tries = self.mounts(run)
        netshares.ensure(self.root, runner=run, now=t);t += 600              # 7. Ablehnung → 30 min Pause
        netshares.ensure(self.root, runner=run, now=t)
        self.assertEqual(self.mounts(run), tries + 1)


class Messages(Base):
    def test_mount_message_and_keychain_logged(self):
        run = test_v06214.Runner({'mount_smbfs': AUTH, 'security': (36, '', 'User interaction is not allowed.')})
        with mock.patch.object(netshares, '_event') as ev:
            netshares.ensure(self.root, runner=run, now=1000)
        fields = ev.call_args[1]
        self.assertIn('Authentication error', fields['messages'][0])
        self.assertEqual(fields['keychain'], ['gesperrt'])

    def test_permission_denied_not_password(self):
        self.assertEqual(netshares._explain('mount_smbfs: mount error: /x: Permission denied'), netshares.PERMISSION_REASON)
        self.assertEqual(netshares._explain('server rejected the connection: Authentication error'), netshares.AUTH_REASON)
        run = test_v06214.Runner({'mount_smbfs': (13, '', 'mount_smbfs: mount error: /x: Permission denied')})
        netshares.ensure(self.root, runner=run, now=1000)
        netshares.ensure(self.root, runner=run, now=1600)
        self.assertEqual(self.mounts(run), 4)                                # keine Anmelde-Pause


class LokalStatus(Base):
    def test_folder_in_down_share_unreachable(self):
        point = str(self.root / 'mounts' / 'nas-Movie')
        lokal.set_dirs(str(self.root), point + '/Filme')
        netshares.ensure(self.root, runner=test_v06214.Runner({'mount_smbfs': AUTH, 'security': (0, '', '')}), now=1000)
        st = lokal.state(str(self.root))
        folder = next(f for f in st['folders'] if f['folder'] == point + '/Filme')
        self.assertFalse(folder['reachable'])
        self.assertIn('Anmeldung', folder['share_down'])
        self.assertEqual(st['shares_down'], 1)


class Usage(unittest.TestCase):
    def setUp(self):
        system_monitor._STUCK.clear();self.addCleanup(system_monitor._STUCK.clear)

    def test_hanging_drive_answers_in_time(self):
        gate = threading.Event();self.addCleanup(gate.set)
        with mock.patch.object(system_monitor, 'USAGE_SECONDS', 0.2), \
                mock.patch.object(system_monitor.shutil, 'disk_usage', side_effect=lambda p: gate.wait(5)):
            started = time.monotonic()
            self.assertIsNone(system_monitor.free_bytes('/nas'))
            self.assertIsNone(system_monitor.free_bytes('/nas'))          # hängt noch: sofort, ohne neuen Faden
            self.assertLess(time.monotonic() - started, 1.5)

    def test_normal_drive(self):
        U = namedtuple('U', 'total used free')
        with mock.patch.object(system_monitor.shutil, 'disk_usage', return_value=U(100, 40, 60)), \
                mock.patch.object(system_monitor, '_important_capacity', return_value=None):
            self.assertEqual(system_monitor.usage('/x')['free'], 60)


if __name__ == '__main__':
    unittest.main()
