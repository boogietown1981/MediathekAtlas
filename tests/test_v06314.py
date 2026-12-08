"""0.6.314: Direkte ARD-/ZDF-Sendermetadaten standardmäßig an (Björn 8.12. „zu den Senderdaten, ja bitte“) und
Live-TV ohne Untertitel beim Start, mit Einstellung (Björn 8.12.). Browser-Beleg: tests/browser/live_subtitles.cjs."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = r'''
import json, sys
sys.path.insert(0, %r)
import server
first = server.settings_defaults_v06314()
second = server.settings_defaults_v06314()
s = server.settings()
print(json.dumps({'first': first, 'second': second, 'direct': s['sender_direct_lookup'], 'live_subtitles': s['live_subtitles']}))
'''


def run(home, stored=None):
    os.makedirs(home, exist_ok=True)
    if stored is not None:
        c = sqlite3.connect(os.path.join(home, 'catalog.db'))
        c.execute('CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY,payload TEXT)')
        c.execute('INSERT OR REPLACE INTO settings VALUES(1,?)', (json.dumps(stored),))
        c.commit()
        c.close()
    env = {**os.environ, 'MEDIATHEKATLAS_HOME': home, 'MEDIATHEKATLAS_DISABLE_BACKGROUND': '1',
           'MEDIATHEKATLAS_DOWNLOAD_DIR': os.path.join(home, 'dl')}
    out = subprocess.run([sys.executable, '-c', RUN % str(ROOT)], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


class SettingsDefaults(unittest.TestCase):
    def test_stored_off_is_switched_on_once(self):
        with tempfile.TemporaryDirectory() as home:
            r = run(home, {'sender_direct_lookup': False, 'tmdb': 'x'})
            self.assertEqual(r, {'first': True, 'second': False, 'direct': True, 'live_subtitles': False})
            c = sqlite3.connect(os.path.join(home, 'catalog.db'))
            stored = json.loads(c.execute('SELECT payload FROM settings WHERE id=1').fetchone()[0])
            c.close()
            self.assertEqual(stored['tmdb'], 'x')          # übrige Einstellungen bleiben
            self.assertTrue(stored['defaults_v06314'])

    def test_later_choice_off_is_kept(self):
        with tempfile.TemporaryDirectory() as home:
            r = run(home, {'sender_direct_lookup': False, 'defaults_v06314': True})
            self.assertFalse(r['first'])
            self.assertFalse(r['direct'])

    def test_fresh_install_is_on(self):
        with tempfile.TemporaryDirectory() as home:
            r = run(home)
            self.assertTrue(r['direct'])
            self.assertFalse(r['live_subtitles'])


class Static(unittest.TestCase):
    def test_server_route_and_form(self):
        server = (ROOT / 'server.py').read_text(encoding='utf-8')
        self.assertIn("'sender_direct_lookup','live_subtitles','fernsehserien'", server)
        self.assertIn("'live_subtitles':s.get('live_subtitles',False)", server)
        self.assertIn('settings_defaults_v06314()', server.split("if __name__=='__main__':")[-1])
        html = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('<input type="checkbox" id="live_subtitles">', html)
        self.assertIn('id="sender_direct_lookup" checked', html)
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("live_subtitles:$('live_subtitles').checked", app)
        self.assertIn("d.settings.sender_direct_lookup!==false", app)

    def test_player_turns_live_default_subtitles_off(self):
        js = (ROOT / 'web' / 'player.js').read_text(encoding='utf-8')
        self.assertIn('if(live&&!liveSubsWanted())try{hls.subtitleDisplay=false;}catch{}', js)
        self.assertIn("const sp=S.info&&S.info.live&&!liveSubsWanted()?'off':pref('subs')", js)
        self.assertIn('subSelect.onchange=()=>{const v=subSelect.value;S.subsChosen=true;', js)
        self.assertIn('function liveTextOff()', js)


if __name__ == '__main__':
    unittest.main()


# ---------------------------------------------------------------- Hotfix: Endlosschleife der Folgensuche (Kurzdiagnose M4 0.6.313)
import time  # noqa: E402
from types import SimpleNamespace  # noqa: E402
from unittest import mock  # noqa: E402
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / 'tests'))
import catalog  # noqa: E402
import diagnostics  # noqa: E402
import imdb_archive  # noqa: E402
import test_v06298  # noqa: E402


class HolderConflictLoop(test_v06298.MergeGuard):
    """Die Folgensuche bestätigt eine Folge, save_metadata sperrt die Zusammenführung (andere Folge beim Halter). Vorher blieb der
    Eintrag sofort wieder fällig: am M4 9.709 Prüfungen derselben 4 Folgen in 6 min. Jetzt: genau eine Prüfung, dann Ruhe."""

    def run_worker(self, rounds):
        archive = SimpleNamespace(updated=1, episode_evidence=lambda source, m: {'candidates': [dict(test_v06298.VERIFIED)],
                                                                                 'series_with_episodes': True})
        events = []
        checked = 0
        with mock.patch.object(imdb_archive, 'ACTIVE', archive), \
                mock.patch.object(catalog, 'auto_choice', lambda m, cands: dict(cands[0]) if cands else None), \
                mock.patch.object(diagnostics, 'event', lambda name, **kw: events.append(name)):
            for _ in range(rounds):
                with self.db() as c:
                    due = c.execute('SELECT 1 FROM episode_queue WHERE work_id=? AND next_try<=?', ('a1', time.time())).fetchone()
                if not due:
                    continue
                checked += 1
                self.svc._episode_once_claimed('a1')
        return checked, events

    def test_blocked_episode_checked_once_then_rests(self):
        catalog._MERGE_BLOCKED_SEEN.clear()
        with self.db() as c:
            self.holder(c, 'Das Feuer')
            c.execute('UPDATE episode_queue SET next_try=0,attempts=0 WHERE work_id=?', ('a1',))
        checked, events = self.run_worker(50)
        self.assertEqual(checked, 1)
        self.assertEqual(events.count('catalog_episode_merge_blocked'), 1)
        with self.db() as c:
            q = c.execute('SELECT last_outcome,next_try,attempts FROM episode_queue WHERE work_id=?', ('a1',)).fetchone()
        self.assertEqual(q[0], 'holder_conflict')
        self.assertGreater(q[1], time.time() + 29 * 86400)
        self.assertEqual(q[2], 1)
        self.assertEqual(self.state('o-a1')[0], 'identified')
        self.assertEqual(self.svc.episode_matched, 0)

    def test_same_episode_still_matches(self):
        with self.db() as c:
            hid = self.holder(c, 'Eins (Audiodeskription)')
            c.execute('UPDATE episode_queue SET next_try=0 WHERE work_id=?', ('a1',))
        checked, _ = self.run_worker(5)
        self.assertEqual(checked, 1)
        self.assertEqual(self.state('o-a1')[0], 'matched')
        self.assertEqual(self.svc.episode_matched, 1)


class MergeBlockedEventThrottle(unittest.TestCase):
    def test_once_per_hour_per_episode(self):
        catalog._MERGE_BLOCKED_SEEN.clear()
        seen = []
        with mock.patch.object(diagnostics, 'event', lambda name, **kw: seen.append(kw)):
            m = {'title': 'Ding Dong', 'season': 8, 'episode': 1}
            self.assertTrue(catalog._merge_blocked_event(m, now=1000))
            for i in range(100):
                self.assertFalse(catalog._merge_blocked_event(m, now=1001 + i))
            self.assertTrue(catalog._merge_blocked_event(dict(m, episode=2), now=1200))
            self.assertTrue(catalog._merge_blocked_event(m, now=1000 + 3601))
        self.assertEqual(len(seen), 3)
        self.assertEqual(seen[-1].get('repeats_last_hour'), 100)


class ZeroRating(unittest.TestCase):
    def test_zero_tmdb_rating_not_shown(self):
        app = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
        self.assertIn("Number.isFinite(Number(m.rating))&&Number(m.rating)>0)body.append(el('small','★ '+m.rating+' / 10", app)
        self.assertNotIn("typeof work.rating==='number'?", app)
        self.assertNotIn("typeof work?.rating==='number'?", app)
