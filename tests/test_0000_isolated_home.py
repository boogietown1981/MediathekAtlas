"""0.6.257 (Mac-Prüfung 0.6.256): Tests, die ``import server`` ausführen, legten den echten Startordner an und setzten seine
Rechte (~/Library/Application Support/MediathekAtlas). Dieses Modul wird beim Sammeln der Tests als erstes geladen und
setzt MEDIATHEKATLAS_HOME auf einen Temp-Ordner, wenn nichts anderes vorgegeben ist. Tests, die eigene Prozesse starten,
geben ihren Ordner weiterhin selbst mit."""
import atexit
import os
import shutil
import tempfile
import unittest

if not os.environ.get('MEDIATHEKATLAS_HOME'):
    _HOME = tempfile.mkdtemp(prefix='mediathekatlas-test-home-')
    os.environ['MEDIATHEKATLAS_HOME'] = _HOME
    atexit.register(shutil.rmtree, _HOME, True)


class IsolatedHome(unittest.TestCase):
    def test_home_is_not_the_real_one(self):
        home = os.path.realpath(os.environ.get('MEDIATHEKATLAS_HOME', ''))
        self.assertTrue(home)
        self.assertNotIn(os.path.join('Library', 'Application Support', 'MediathekAtlas'), home)
        self.assertNotEqual(home, os.path.realpath(os.path.expanduser('~/.mediathekatlas')))


if __name__ == '__main__':
    unittest.main()
