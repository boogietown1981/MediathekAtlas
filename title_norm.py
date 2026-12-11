"""Titel vergleichbar machen – eine Stelle für alle Module (Code-Review 0.6.252 D5: neun eigene Normalisierungen).

Stufen (in der Reihenfolge, in der die Vorgaben sie anwenden):
  nfkc      Kompatibilitätszeichen zusammensetzen („ﬁ“ → „fi“, macOS-NFD-Dateinamen → NFC-Form)
  fold      Groß/klein (casefold, „ß“ → „ss“)
  plain     Akzente weg (NFKD, kombinierende Zeichen entfernt: „é“ → „e“, „ä“ → „a“)
  und       „&“ → „ und “
  words     Wörter (\\w) mit je einem Leerzeichen verbunden
  ascii     nur a–z/0–9 als Wörter
  compact   nur a–z/0–9 ohne Trenner

Vorgaben (jede ergibt exakt die frühere Fassung ihres Moduls; gespeicherte Schlüssel bleiben gültig – geprüft in
tests/test_v06273.py gegen die alten Fassungen):
  strict(...)        Wörter, Akzente bleiben, „&“ = „und“ – IMDb-Archiv-Index, Abgleich, Metadaten, fernsehserien.de
  loose(...)         Wörter ohne Akzente – Katalogschlüssel (catalog.key), Plattform-Titel (portal_sources)
  ascii_words(...)   a–z/0–9-Wörter ohne Akzente – geteilte Anbieterantworten (reference_share)
  compact(...)       a–z/0–9 ohne Trenner, „&“ = „und“ – Gesamtkatalog (unified_index)
  Besetzungsfotos (cast_photos) setzen die Stufen selbst zusammen (erst fold, dann plain, dann alnum): ihre Schlüssel liegen
  in people.sqlite, und die andere Reihenfolge ergäbe bei Sonderbuchstaben (𝔄, Ⓐ) andere Schlüssel.
  folded(...)        nur Groß/klein und Akzente – Live-TV-Sendernamen, Sortiertitel
  compact_de(...)    Kleinbuchstaben, nur a–z, 0–9 und ä/ö/ü/ß – Kinderecke (andere Akzentbuchstaben fallen weg)

Bewusst eigene Fassungen (anderer Zweck, eigene Regeln): lokal._norm_words (Dateinamen, ä → ae), film_collections.key
(ASCII ohne Zeichen außerhalb, „½“ → „12“), unified_index._words (nur Wörter ab 5 Zeichen), archive_core/anime_match.folded
(aus ArchiveMedia übernommen, von archive_recognition genutzt).

Neue Vergleiche nehmen eine dieser Vorgaben; eine neue Variante nur mit Begründung hier ergänzen.
"""
import re
import unicodedata

_NON_WORD = re.compile(r'[^\w]+')
_NON_ALNUM = re.compile(r'[^a-z0-9]+')
_NON_ALNUM_DE = re.compile(r'[^0-9a-zäöüß]+')


def nfkc(text):
    return unicodedata.normalize('NFKC', text)


def plain(text):
    """Akzente weg (NFKD + ohne kombinierende Zeichen); setzt Kompatibilitätszeichen mit auseinander."""
    return ''.join(ch for ch in unicodedata.normalize('NFKD', text) if not unicodedata.combining(ch))


def und(text):
    return text.replace('&', ' und ')


def words(text):
    return ' '.join(_NON_WORD.sub(' ', text).split())


def strict(value, compose=True, ampersand=True):
    """Wörter, Groß/klein egal, Akzente bleiben. compose=False: ohne NFKC (Fassung metadata.norm);
    ampersand=False: „&“ fällt weg statt „und“ (Fassung fernsehserien.de)."""
    text = str(value if value is not None else '')
    text = (nfkc(text) if compose else text).casefold()
    return words(und(text) if ampersand else text)


def loose(value):
    """Wörter ohne Akzente und ohne Groß/klein; „&“ fällt weg."""
    return words(plain(str(value if value is not None else '').casefold()))


def ascii_words(value):
    """Nur a–z/0–9 als Wörter (Groß/klein und Akzente egal); alles andere trennt."""
    return ' '.join(_NON_ALNUM.sub(' ', plain(str(value if value is not None else '').casefold())).split())


def alnum(text):
    """Alles außer a–z/0–9 weg."""
    return _NON_ALNUM.sub('', text)


def compact(value):
    """Nur a–z/0–9 ohne Trenner (Groß/klein, Akzente, Satzzeichen egal); „&“ zählt als „und“."""
    return alnum(und(plain(str(value if value is not None else '').replace('ß', 'ss')).casefold()))


def folded(value, ss=False):
    """Nur Groß/klein und Akzente angeglichen, Satzzeichen bleiben."""
    text = str(value if value is not None else '')
    return plain(text.replace('ß', 'ss')).casefold() if ss else plain(text.casefold())


def compact_de(value):
    """Kleinbuchstaben; behält a–z, 0–9, ä, ö, ü, ß; alles andere fällt weg."""
    return _NON_ALNUM_DE.sub('', str(value if value is not None else '').casefold())
