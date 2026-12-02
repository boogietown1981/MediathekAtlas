"""0.6.273 – eine Titel-Normalisierung (Code-Review 0.6.252 D5: neun eigene Fassungen).

title_norm bündelt die Stufen; jedes Modul ruft seine Vorgabe. Gespeicherte Schlüssel (IMDb-Archiv-Index, catalog.key,
reference_share, people.sqlite der Besetzungsfotos) dürfen sich nicht ändern: geprüft gegen wörtliche Kopien der alten
Fassungen an echten Titeln und 30.000 Zufallstiteln aus Sonderzeichen (Ligaturen, Fraktur, kombinierende Zeichen, ẞ, İ …)."""
import html
import random
import re
import sys
import unicodedata
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cast_photos  # noqa: E402
import catalog  # noqa: E402
import fernsehserien  # noqa: E402
import imdb_archive  # noqa: E402
import kids_catalog  # noqa: E402
import live_tv  # noqa: E402
import matching  # noqa: E402
import metadata  # noqa: E402
import portal_sources  # noqa: E402
import reference_share  # noqa: E402
import title_norm  # noqa: E402
import unified_index  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


# ---- wörtliche Kopien der Fassungen bis 0.6.272
def old_metadata(s): return re.sub(r'[^\w]+', ' ', str(s).casefold().replace('&', ' und ')).strip()
def old_imdb(s): return ' '.join(re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', s or '').casefold().replace('&', ' und ')).split())
def old_matching(s): return ' '.join(re.sub(r'[^\w]+', ' ', unicodedata.normalize('NFKC', str(s or '')).casefold().replace('&', ' und ')).split())


def old_fs(text):
    t = unicodedata.normalize('NFKC', html.unescape(str(text or ''))).casefold().replace('–', '-').replace('—', '-')
    return ' '.join(re.findall(r'\w+', t))


def old_portal(value):
    normal = unicodedata.normalize('NFKD', str(value or '')[:300].casefold())
    return re.sub(r'[^\w]+', ' ', ''.join(ch for ch in normal if not unicodedata.combining(ch))).strip()


def old_catalog(s):
    s = unicodedata.normalize('NFKD', str(s or '').casefold())
    return re.sub(r'[^\w]+', ' ', ''.join(c for c in s if not unicodedata.combining(c))).strip()


def old_reference(title):
    raw = unicodedata.normalize('NFKD', str(title or '').casefold())
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(ch for ch in raw if not unicodedata.combining(ch))).strip()


def old_unified(title):
    text = unicodedata.normalize('NFKD', str(title or '').replace('ß', 'ss'))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r'[^a-z0-9]+', '', re.sub(r'&', ' und ', text))


def old_sort(title):
    text = unicodedata.normalize('NFKD', str(title or '').replace('ß', 'ss'))
    text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    return re.sub(r'^[^a-z0-9]+', '', text) or text


def old_cast(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    return re.sub(r'[^a-z0-9]+', '', ''.join(c for c in value if not unicodedata.combining(c)))


def old_live(value):
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ''.join(c for c in value if not unicodedata.combining(c))


def old_kids(title): return re.sub(r'[^0-9a-zäöüß]+', '', str(title or '').casefold())


PAIRS = [('metadata.norm', old_metadata, metadata.norm), ('imdb_archive.norm', old_imdb, imdb_archive.norm),
         ('matching._norm', old_matching, matching._norm), ('fernsehserien.norm', old_fs, fernsehserien.norm),
         ('portal_sources.title_key', old_portal, portal_sources.title_key), ('catalog.key', old_catalog, catalog.key),
         ('reference_share.key', old_reference, lambda t: (reference_share.key({'kind': 'movie', 'title': t, 'year': 2000}) or '||').split('|')[1]),
         ('unified_index.title_key', old_unified, unified_index.title_key), ('unified_index._sort_title', old_sort, unified_index._sort_title),
         ('cast_photos.fold', old_cast, cast_photos.fold), ('live_tv._fold', old_live, live_tv._fold),
         ('kids_catalog._title_key', old_kids, kids_catalog._title_key)]

REAL = ['Billy Kuckuck – Aber bitte mit Sahne!', 'Tatort: Ätzend & Laut', 'Die Sendung mit der Maus', 'ŠKODA Ölprüfung ½',
        'Café Größenwahn', 'STRG_F', 'Löwenzahn', 'ẞTRASSE', 'Star Wars_ Das Imperium schlägt zurück (Episode V)',
        'Rico, Oskar und die Tieferschatten', 'Marvel\'s The Avengers', 'Brokenwood – Mord in Neuseeland', 'Ｆｕｌｌｗｉｄｔｈ',
        'Zoë Ørsted', 'İstanbul', 'ﬁnale', 'Celebrate Culture - Black SHEroes', '&amp; Co', '  ', '', None]
POOL = list("abcXYZ019 _-–—&:.,'!?()[]#/\\äöüÄÖÜßẞéÉèñçøØłŁıİﬁﬂ²³½ⅫＡｂ１㎏Æœ́̈  \t\nΣσςДжあ漢ǅǆ𝔄ⓐ") + \
    ['&amp;', '&quot;', '&#39;', 'Ǆ', 'ŉ', 'ΐ', 'ﬀ']


class SameKeys(unittest.TestCase):
    def test_every_module_keeps_its_keys(self):
        rnd = random.Random(6273)
        cases = REAL + [''.join(rnd.choice(POOL) for _ in range(rnd.randint(0, 16))) for _ in range(30000)]
        for name, old, new in PAIRS:
            for s in cases:
                if name == 'metadata.norm' and s is None:
                    continue                                    # metadata.norm(None) war „none“ und bleibt es
                self.assertEqual(new(s), old(s), '%s %r' % (name, s))
        self.assertEqual(metadata.norm(None), 'none')

    def test_presets(self):
        self.assertEqual(title_norm.strict('Tatort: Ätzend & Laut'), 'tatort ätzend und laut')
        self.assertEqual(title_norm.loose('Tatort: Ätzend & Laut'), 'tatort atzend laut')
        self.assertEqual(title_norm.compact('Tatort: Ätzend & Laut'), 'tatortatzendundlaut')
        self.assertEqual(title_norm.compact_de('Tatort: Ätzend & Laut'), 'tatortätzendlaut')
        self.assertEqual(title_norm.folded('Café'), 'cafe')


class OnePlace(unittest.TestCase):
    def test_no_module_rebuilds_it(self):
        own = re.compile(r"unicodedata\.normalize\('NFK[CD]'.{0,80}casefold|casefold\(\).{0,40}unicodedata\.normalize\('NFK")
        for name in ('metadata', 'imdb_archive', 'matching', 'fernsehserien', 'portal_sources', 'catalog', 'reference_share',
                     'unified_index', 'cast_photos', 'live_tv', 'kids_catalog'):
            text = (ROOT / (name + '.py')).read_text(encoding='utf-8')
            text = re.sub(r'(?s)\ndef _words\(.*?\n\n', '\n', text)          # unified_index._words: bewusst eigen (siehe title_norm)
            self.assertIn('title_norm', text, name)
            self.assertIsNone(own.search(text), name)

    def test_shipped_on_mac(self):
        self.assertIn("'title_norm.py'", (ROOT / 'build_macos.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
