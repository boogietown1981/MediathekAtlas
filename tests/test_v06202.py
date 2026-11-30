"""0.6.202 – Mac-Prüfung 0.6.201: Weiterschauen speicherte je Datei – nach zwei Fassungen standen zwei Einträge „Paddington (2014)“.
Fassungen eines lokalen Films sind ein Eintrag, die zuletzt gesehene führt (HTTP-Weg: tests/browser/lokal_versions.cjs)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import watch_state  # noqa: E402


def entry(key, at):
    return {'key': key, 'title': 'Paddington', 'watched_at': at}


class CollapseVersions(unittest.TestCase):
    def test_one_entry_per_film(self):
        view = {'continue': [entry('lokal:b', 20), entry('job:x', 15), entry('lokal:a', 10), entry('lokal:c', 5)],
                'progress': {'lokal:a': {'pos': 176, 'at': 10000}, 'lokal:b': {'pos': 70, 'at': 20000}, 'lokal:c': {'pos': 3, 'at': 5000}}}
        out = watch_state.collapse_versions(view, {'b': 'a'})
        self.assertEqual([e['key'] for e in out['continue']], ['lokal:b', 'job:x', 'lokal:c'])
        self.assertEqual(out['progress']['lokal:a']['pos'], 70)          # Kachel zeigt die zuletzt gesehene Fassung

    def test_without_groups_unchanged(self):
        view = {'continue': [entry('lokal:a', 1), entry('lokal:b', 2)], 'progress': {}}
        self.assertEqual(len(watch_state.collapse_versions(view, {})['continue']), 2)


if __name__ == '__main__':
    unittest.main()
