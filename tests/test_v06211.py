"""0.6.211 – Air-Diagnose 1.12. (0.6.197): N1 Netzkino seit 30.11. je Lauf 4–84 Kategorien „PersistedQueryNotFound“ (wechselnd);
N2 ~3.800 „geändert“ je Lauf statt 30–40 (Kategorie eines Films wechselt, wenn Kategorien fehlen)."""
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'tests'))
import netzkino  # noqa: E402
from test_netzkino_kit_graphql_catalog import home, cat  # noqa: E402


class Response(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class PersistedQueryRetry(unittest.TestCase):
    def run_with(self, answers):
        calls = []

        class Opener:
            def open(self, req, timeout=None):
                calls.append(1)
                return Response(json.dumps(answers[len(calls) - 1]).encode())
        with mock.patch.object(netzkino.urllib.request, 'build_opener', lambda *a: Opener()), \
                mock.patch.object(netzkino.time, 'sleep'), mock.patch.object(netzkino, '_notify'):
            return netzkino._fetch_graphql('CategoryDataBySlug', {'slug': 'x'}), len(calls)

    def test_retried(self):
        miss = {'errors': [{'message': 'PersistedQueryNotFound', 'extensions': {'code': 'PERSISTED_QUERY_NOT_FOUND'}}]}
        data, n = self.run_with([miss, miss, {'data': {'category': None}}])
        self.assertEqual((data, n), ({'category': None}, 3))

    def test_gives_up_after_three(self):
        miss = {'errors': [{'message': 'PersistedQueryNotFound', 'extensions': {'code': 'PERSISTED_QUERY_NOT_FOUND'}}]}
        with self.assertRaises(netzkino.GraphQLCatalogError):
            self.run_with([miss] * netzkino.PERSISTED_ATTEMPTS)   # 0.6.216: 4 Versuche

    def test_other_graphql_errors_not_retried(self):
        bad = {'errors': [{'message': 'nope', 'extensions': {'code': 'GRAPHQL_VALIDATION_FAILED'}}]}
        with self.assertRaises(netzkino.GraphQLCatalogError):
            self.run_with([bad, {'data': {}}])


class StableCategoryOnPartialRun(unittest.TestCase):
    def test_changed_only_for_real_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fetch = lambda op, var: home() if op == 'AllContent' else cat()
            netzkino.sync(root, graphql_fetch=fetch, now=120000)
            db = sqlite3.connect(root / 'netzkino.db') if (root / 'netzkino.db').exists() else None
            before = {r['url']: r.get('category') for r in netzkino.list_links(root, limit=10)} if hasattr(netzkino, 'list_links') else {}
            calls = {'n': 0}

            def partial(op, var):
                if op == 'AllContent':
                    return home()
                calls['n'] += 1
                if calls['n'] == 1:
                    raise netzkino.GraphQLCatalogError('PERSISTED_QUERY_NOT_FOUND', 'x')
                return cat()
            again = netzkino.sync(root, graphql_fetch=partial, now=130000)
            self.assertEqual(again['new'], 0)
            self.assertEqual(again['changed'], 0, again)
            after = {r['url']: r.get('category') for r in netzkino.list_links(root, limit=10)}
            self.assertEqual(after, before)
            if db:
                db.close()


if __name__ == '__main__':
    unittest.main()
