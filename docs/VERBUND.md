# Verbund mehrerer Systeme (Ereignisformat `mediathekatlas-events-v1`)

Mehrere MediathekAtlas-Installationen teilen sich die Metadatenerkennung und tauschen die Ergebnisse über einen synchronisierten Ordner aus. Bevorzugt ist ein MeshSync-Ordner; jeder andere Ordnerabgleich funktioniert mit demselben Format. Jede Installation behält ihre eigene SQLite-Datenbank. Die Datenbank selbst wird nie synchronisiert.

## Einrichtung

1. In MeshSync auf jedem NAS unter **Geräte → Weitere Ordner und Freigaben** einen Ordner mit demselben Namen verbinden, z. B. `MediathekAtlasSync`.
2. In MediathekAtlas unter **Einstellungen → Verbund mehrerer Systeme** den lokalen Pfad dieses Ordners und einen Namen für das System eintragen.
3. MediathekAtlas prüft den MeshSync-Marker `.meshsync-folder`. Fehlt er, wird der Ordner nur nach ausdrücklicher Bestätigung als Verbundordner eingerichtet. Ein fehlender Ordner (Laufwerk nicht verbunden) wird nie neu angelegt.

Ohne Verbundordner oder bei nicht erreichbarem Ordner erkennt jede Installation wie bisher alle Titel allein.

## Schnelleinrichtung über einen Cloud-Ordner (seit 0.6.56)

Für mehrere Macs (oder PCs) ohne NAS: **Einstellungen → Verbund & andere Systeme → „Über iCloud Drive verbinden“** auf jedem Gerät einmal wählen. Gefunden werden iCloud Drive, Dropbox, OneDrive, Google Drive und Synology Drive. Angelegt wird nur der Unterordner `MediathekAtlas-Verbund`; danach gilt alles wie beim Verbundordner. Kein offener Port, kein NAS nötig; ausgeschaltete Geräte holen beim nächsten Start nach.

- Das offene Segment liegt im Datenordner (`verbund-staging/<hash>/`) und wird erst fertig in den Cloud-Ordner geschrieben.
- Fehlt ein früheres Segment noch (Synchronisation läuft), wartet das Lesen dieses Knotens bis zu 6 Stunden darauf. Ausgelagerte iCloud-Dateien (`.events-NNNNNN.jsonl.icloud`) werden mit `brctl download` angefordert.
- Ereignisse tragen nur die Entscheidung (`share_meta`, rund 500 Byte), keine Beschreibungen oder Besetzung. Segmente höchstens 2 MB (komprimiert über einen Cloud-Ordner 8 MB unkomprimiert, rund 1 MB `.gz`, damit iCloud wenige größere statt Hunderter kleiner Dateien hat); komprimiert als `events-NNNNNN.jsonl.gz`, sobald jedes System im Ordner `gzip` in `shares` meldet. Bisherige Ergebnisse werden in Runden zu höchstens 500 bis 300 MB eigenem Anteil je System geteilt (`mesh_journal_mb`; der Ordner wächst also mit der Zahl der Systeme). Die Komprimierung wird vor der ersten Runde entschieden.
- `node.json` enthält zusätzlich `host` (Hash aus Zufallswert und Rechnername) und `shares` (`["episodes"]`). Eine Datenbank, die auf einem anderen Rechner weiterläuft, bekommt eine eigene Knoten-ID.

## Direktverbindung ohne Sync-Ordner (seit 0.5.5)

Sind die Systeme nur über das Netzwerk verbunden (z. B. Mac und Synology über Tailscale), braucht es keinen gemeinsamen Ordner:

1. Auf dem NAS unter **Einstellungen → Verbund → Direktverbindung** „Dieses System freigeben“ wählen. Es erscheint ein Verbindungscode `http://<adresse>:8730#<schlüssel>`. Die Adresse ist die, über die der Browser das NAS gerade erreicht; die Tailscale-Adresse (100.x) wird zusätzlich angezeigt.
2. Am Mac den Code unter „Verbindungscode der Gegenstelle“ einfügen und „Verbinden“ wählen. Die Verbindung wird sofort geprüft.

Technik (`meshpeer.py`): Ohne eingetragenen Verbundordner liegt das Journal im Datenordner (`verbund/`). Der verbindende Rechner holt alle 30 Sekunden fehlende Segmente und neuere `node.json` der Gegenstelle (`GET /api/peer/index`, `GET /api/peer/file`) und lädt eigene hoch (`PUT /api/peer/file`). Nur der Rechner mit Gegenstelle baut Verbindungen auf; der Mac muss also nicht erreichbar sein. Alle Anfragen tragen den gemeinsamen Verbund-Schlüssel im Header `X-Atlas-Mesh-Key` (256 Bit). Niemand kann in das Knotenverzeichnis des Empfängers schreiben, veröffentlichte Segmente werden nie überschrieben, Pfade sind auf `nodes/<id>/events-NNNNNN.jsonl|node.json` beschränkt. Über Tailscale ist die Übertragung verschlüsselt; im offenen Netz ohne VPN nur im Heimnetz verwenden. Ein Verbundordner und eine Direktverbindung lassen sich kombinieren (das NAS gibt dann das Journal seines MeshSync-Ordners frei). Videodateien werden nicht übertragen; dafür gibt es „Herunterladen“ in der Download-Ansicht.

## Ordneraufbau

```
<Verbundordner>/
  .meshsync-folder              Marker von MeshSync, nur gelesen
  mediathekatlas-sync.json      {"format": "mediathekatlas-events-v1"}
  nodes/<knoten-id>/            32 Hex-Zeichen, nur dieser Knoten schreibt hier
    node.json                   Lebenszeichen alle 5 Minuten
    events-000001.jsonl         abgeschlossenes Segment, unveränderlich
    events-000002.jsonl.partial offenes Segment, MeshSync ignoriert es
```

Segmente werden nach 2 MiB oder 5 Minuten per Umbenennung veröffentlicht. Leser verarbeiten nur `.jsonl`-Dateien fremder Knoten und merken sich je Knoten Segment und Zeile.

## `node.json`

| Feld | Bedeutung |
| --- | --- |
| `format`, `node`, `name`, `version` | Format, Knoten-ID, Anzeigename, App-Version |
| `time` | Unix-Zeit des Lebenszeichens; älter als 15 Minuten = Knoten gilt als nicht erreichbar |
| `recognizing` | automatische Erkennung eingeschaltet |
| `rate` | gemessene Erkennungen pro Minute, gleitend gemittelt |
| `providers` | eingerichtete Anbieter (`TMDB`, `TVDB`, `OMDb`), nie Schlüssel |
| `seq` | letzte geschriebene Ereignisnummer |

## Ereignisse (eine JSON-Zeile je Ereignis)

```json
{"v":1,"id":"<knoten>:<seq>","node":"<knoten>","seq":17,"hlc":1793204402799,
 "type":"match.result","data":{"work":"<werk-id>","dest":"<id nach Zusammenführung>",
 "outcome":"matched","meta":{...},"providers":["TMDB"]}}
```

| `type` | `outcome` | Bedeutung |
| --- | --- | --- |
| `match.result` | `matched`, `identified`, `review` | automatisches Ergebnis; `review` enthält höchstens 10 Vorschläge |
| `match.manual` | `manual` | vom Nutzer bestätigte Zuordnung |

### Episodensuche (seit 0.6.56)

Eine bestätigte Episode wird als `match.result` mit `outcome` `matched` veröffentlicht (`work` = Werk-ID vor der Bestätigung und ursprüngliche Werk-IDs). „Keine Episode gefunden“:

| `type` | Felder in `data` | Bedeutung |
| --- | --- | --- |
| `episode.result` | `works` (≤ 8), `dest`, `outcome` = `unresolved`, `until`, `archive`, `sender` | bis `until` nicht erneut suchen, sofern das eigene IMDb-Archiv nicht neuer als `archive` ist und nicht nur hier die Senderabfrage (`sender`) aktiv ist |

Episoden-Bereiche werden nur unter Knoten mit `"episodes"` in `shares` aufgeteilt; ältere Knoten überspringen `episode.result`.

### Downloads (seit 0.5.2)

| `type` | Felder in `data` | Bedeutung |
| --- | --- | --- |
| `download.claim` | `key`, `works`, `title`, `until` | Download läuft, gilt bis `until` (2 h, alle 30 min verlängert) |
| `download.release` | `key`, `works`, `title` | abgebrochen oder fehlgeschlagen, Titel wieder frei |
| `download.done` | `key`, `works`, `title`, `path`, `size`, `sha256` | fertig; `path` relativ zum MeshSync-Ordner des Downloadziels, `null` wenn das Ziel nicht geteilt ist |

`key` ist `catalog.download_identity()` (bei eindeutiger Zuordnung die kanonische ID), `works` die lokalen Werk-IDs. Ein `done` bleibt maßgeblich; ein späterer `claim` oder ein `release` eines anderen Knotens ändert es nicht. Empfänger werten `path` nur innerhalb ihres eigenen MeshSync-Ordners aus und lehnen absolute Pfade und `..` ab.

`work` ist die aus der Filmliste abgeleitete Werk-ID (`catalog.identity`), auf allen Systemen gleich. `dest` ist die ID nach der Zusammenführung, bei eindeutiger Zuordnung die kanonische ID aus Anbieter und Referenz. `hlc` ist eine hybride logische Uhr in Millisekunden.

Ergebnisse mit Anbieterfehlern oder Pausen werden nicht verteilt. API-Schlüssel, lokale Pfade und Diagnosedaten stehen nie in Ereignissen.

## Bestand beim Beitritt (seit 0.5.9)

Beim ersten Verbinden veröffentlicht jedes System einmalig seine schon vorhandenen Zuordnungen (`manual` als `match.manual`, `matched`/`identified` als `match.result`), 1000 Werke je Runde. Als `work` dient jede ursprüngliche Werk-ID der Angebote des zusammengeführten Werks, als `dest` dessen ID. Ergebnisse, die ein System selbst aus dem Verbund übernommen hat, veröffentlicht es nicht erneut. Fortschritt im Zustand `mesh_backfill_<knoten>`.

## Aufteilung und Konflikte

- 256 Bereiche nach den ersten zwei Hex-Zeichen der Werk-ID. Zuteilung wie MeshSync `hubwork.owners()`: jeder aktive Knoten mindestens ein Bereich, Rest nach `rate`.
- Nutzerpriorisierte Titel werden immer lokal geprüft. Ist die eigene Warteschlange leer, hilft ein Knoten vom Ende der übrigen Bereiche aus. Treffen sich zwei Knoten, wird höchstens der gerade laufende Titel doppelt geprüft.
- Vorrang: `manual` > `matched` > `identified` > `review`; bei gleichem Rang mehr Anbieter, dann jüngere `hlc`, dann größere Knoten-ID. Alle Knoten kommen so zum selben Ergebnis.
- Eine lokale manuelle Zuordnung wird nie ersetzt, auch nicht durch eine fremde manuelle (seit 0.6.56). Eine abweichende fremde manuelle Zuordnung wird als Abweichung gemerkt (`mesh_conflicts`) und in der Oberfläche zur Entscheidung angeboten. Ein `review` eines Knotens mit weniger Anbietern blockiert einen besser ausgestatteten Knoten nicht.

## Grenzen dieser Version

- Noch nicht enthalten: Signaturen je Ereignis, Verdichtung alter Segmente, eigener Verbund-Reiter, bevorzugtes Download-NAS.
- Klicken zwei Personen innerhalb weniger Minuten auf zwei NAS denselben Titel an, bevor die Meldung übertragen ist, laden beide. Das Ergebnis bleibt korrekt, kostet aber einen Download.
- Die anderen Systeme prüfen nur die Dateigröße, nicht die Prüfsumme, damit schwache NAS nicht jedes Video neu einlesen müssen.
- MeshSync-Ordner sind keine Zugriffskontrolle: Alle Geräte im selben Mesh erhalten den Ordner.
- Wird ein Datenordner samt Datenbank auf ein zweites System kopiert, haben beide dieselbe Knoten-ID. Vor dem Kopieren den Verbund ausschalten oder auf dem Ziel die Datenbank neu anlegen.
- Getestet mit simulierten Instanzen in getrennten Datenordnern und gemeinsamem Ordner, nicht mit echtem MeshSync auf zwei NAS.

## Ausgelagerte iCloud-Dateien (seit 0.6.61)
- macOS 13 und älter: Platzhalter `.<name>.icloud`, Nachladen per `brctl download`.
- macOS 14 und neuer: Datei bleibt unter ihrem Namen, nur als „dataless“ markiert (`st_flags & SF_DATALESS`). Gelesen wird in einem Hilfsfaden mit Frist (20 s je Segment, 5 s für `node.json`); bis dahin „wartet auf …“, derselbe Ladevorgang läuft weiter und wird in der nächsten Runde abgeholt. Lesefehler halten die Leseposition.

## Regel-Stand und Verschlüsselung (seit 0.6.385)

- **Regel-Stand:** `match.result`/`match.manual` tragen `data.rules` = Regel-Stand `metadata.RULES_REV` (Version, in der sich Suche, Abgleich, Rücknahmen oder Sperrlisten zuletzt geändert haben; steigt nicht mit jeder Version). Reihenfolge je Werk: Stufe (manuell > automatisch > `review`), dann Regel-Stand, dann wie bisher Rang, Anbieterzahl, Zeit, Knoten. Ein automatisches Ergebnis eines älteren Regel-Stands (auch ohne Angabe, also vor 0.6.385) wird gemerkt, aber nicht übernommen; das System sucht selbst. Ältere Versionen ignorieren das zusätzliche Feld.
- **Fremde Kennungen:** Eine Kennung, die dieses System für das Werk als fremd kennt (`catalog.work_foreign_identity`, dieselbe Prüfung wie `save_metadata`), wird aus dem Verbund nicht übernommen, auch nicht vor der eigenen Suche (`mesh_adopt_stored`).
- **Verschlüsselung:** Einstellungen → Verbund → „Schlüssel erzeugen“ auf einem Gerät, Code `MAV1-…` auf den anderen einfügen (`/api/mesh-secret`, Einstellung `mesh_secret`, der vorige Schlüssel bleibt zum Lesen in `mesh_secret_previous`). `node.json` meldet `enc:<Kennung>` in `shares` (Kennung = HMAC des Schlüssels, verrät ihn nicht). Verschlüsselt geschrieben wird erst, wenn jedes System im Ordner dieselbe Kennung meldet; der Status nennt fehlende Systeme. Format einer verschlüsselten Datei (Endung bleibt `.jsonl.gz`): `MAENC1\n` ‖ Kennung (8 Byte) ‖ Nonce (16 Byte) ‖ gzip-Inhalt XOR SHAKE-256(Schlüssel_enc ‖ Nonce) ‖ HMAC-SHA256(Schlüssel_mac, alles davor). Nur Python-Standardbibliothek. Ohne passenden Schlüssel wartet das Lesen dieses Knotens (Status „nicht lesbar“), nichts wird übersprungen.

## Rollen, Leitgerät und geteilte Tagesläufe (seit 0.6.388)

- **Rolle** (`mesh_role`, Einstellungen → Verbund): „rechnet mit“ (Standard) oder „übernimmt nur“. Ein übernehmendes System meldet `recognizing: false`, sucht weder Werke noch Folgen selbst (Prüfaufträge laufen weiter) und übernimmt die Ergebnisse der anderen – solange ein als „rechnet mit“ eingestelltes System seit höchstens 24 h (`LEAD_FRESH`) ein Lebenszeichen gab. Sonst rechnet es selbst (Rückfall, im Status sichtbar). `node.json` meldet `role` (eingestellt) und `recognizing` (tatsächlich).
- **Leitgerät** (`meshjournal.leader`): rechnendes System mit Lebenszeichen in 24 h und höchstem (`rules`, Anbieterzahl, Knoten). Nur es fährt fernsehserien.de (`fernsehserien_hourly`, `fs_episodes_hourly`), TVDB/TMDB-Folgenlisten (`db_episodes_hourly`), ARD-Kinder und den TMDB-/Wikidata-Teil des Genre-Nachtrags. Der IMDb-Archiv-Teil bleibt auf jedem System. Ohne Verbund oder ohne Leitgerät: alles wie bisher.
- **Tagesbudgets** gelten für den Verbund: `node.json` meldet `budget` (`{"fs": {Datum: n}, "db": …}`), jedes System zieht das heutige Budget der anderen ab.
- **Folgen des Leitgeräts** gehen als `match.result` (`matched`, mit `fs_path`/`fs_episode` bzw. `episode_list_ref`) in den Verbund. Übernommen wird mit denselben Schutzprüfungen wie lokal (`_fs_episode_conflict`, Zusammenführung abgelehnt → nicht übernommen) und mit `fs_before`/`db_before`, damit die Rücknahme-Knöpfe auch dort wirken (`catalog.mesh_episode_adopt`).
- **`genre.result`** (`data.items` ≤ 50 × {`work`, `genres`, `source`}, `data.rules`): Genre-Funde des Leitgeräts. Übernommen nur für Werke ohne jedes Genre, nur gleicher oder neuerer Regel-Stand, markiert `genre_via: "verbund"`, Diagnose `mesh_genres_adopted` (getrennt von `catalog_genres_backfilled`). Rücknahme: „Vom Verbund übernommene Genres zurücknehmen“ (`/api/mesh-genres-undo`).

## Hauptstand (seit 0.6.391)

- Das Leitgerät schreibt höchstens wöchentlich `hauptstand/<knoten>-<unixzeit>.jsonl.gz` (zuerst im Datenordner, dann atomar in den Verbundordner; mit aktivem Verbund-Schlüssel versiegelt wie die Segmente). Erste Zeile: Kopf `{"format": "mediathekatlas-hauptstand-v1", "node", "time", "rules", "version", "cursors": {Knoten: [Segment, Zeile]}}`, danach Ereignisse im unveränderten Ereignisformat: das beste Ergebnis je Werk aus `mesh_results` (mit eigenem `rules`, Knoten und `hlc`), noch gültige `episode.result` und `genre.result` für Genres aus Netzquellen.
- Aufgenommen wird nur, was das Leitgerät selbst noch so am Werk trägt (gleiche Kennung, bei Folgen gleiche Nummer) und was hier nicht als fremde Kennung gilt – Zurückgenommenes kommt so nicht zurück.
- Ein System, das bei einem Knoten mindestens 10 Segmente hinter den Cursorn des neuesten lesbaren Hauptstands liegt (neues Gerät, lange still), spielt ihn über dieselben Wege wie Ereignisse ein (`mesh_apply`, `mesh_genre_store` mit allen Sperren), in Runden mit Zeitbudget, und liest danach ab dessen Cursorn weiter. Fortschritt im Status `hauptstand`. Nicht lesbar (fehlender Schlüssel, verfälscht) → voriger Hauptstand bzw. die Ereignisse.
- Ältere Versionen lesen nur `nodes/` und übersehen `hauptstand/`. Gelöscht wird nichts (Aufräumen alter Segmente erst nach eigener Freigabe).

## Aufräumen alter Verbund-Dateien (0.6.393)

Björn 11.12.2026: „Ja, nach 30 Tagen aufräumen“. Schalter *Einstellungen → Verbund → Rolle dieses Geräts* („Alte Verbund-Dateien
dieses Geräts löschen …“, Einstellung `mesh_prune`, Standard an). Höchstens einmal täglich löscht jedes System **nur eigene**
Dateien (`nodes/<eigene ID>/events-NNNNNN.jsonl(.gz)`, exakt dieses Muster, keine Links, nie `.partial` oder `node.json`):

- Bezug ist der jüngste lesbare Hauptstand, der laut Dateiname mindestens 30 Tage alt ist. Er und alle jüngeren lesbaren
  Hauptstände müssen das Segment über ihren Cursor abdecken. Nicht lesbare (falscher Schlüssel) zählen nicht.
- Jeder nicht stille Knoten (Lebenszeichen jünger als 30 Tage) muss das Segment laut `node.json` → `read` gelesen haben.
  Fehlt die Angabe (Version vor 0.6.393) oder ist `node.json` unlesbar, wird nichts gelöscht.
- Das jüngste eigene Segment bleibt immer. Je Runde höchstens 200 Dateien; vorher Diagnose `mesh_prune`, ein Fehler bricht ab
  (`mesh_prune_failed`, Wiederholung erst am nächsten Tag).
- Eigene Hauptstände, die älter als der Bezug sind, werden gelöscht; die zwei neuesten lesbaren und der Bezug bleiben.
- Mit Direktverbindungen (meshpeer) wird nicht gelöscht: sie übertragen keinen Hauptstand.
- Nach dem Löschen werden die eigenen Archive.org-Belege einmal neu angesagt (stehen nicht im Hauptstand).

Ein Gerät, dem nach seiner Rückkehr Segmente fehlen, spielt den Hauptstand ein, auch wenn sein Rückstand unter 10 Segmenten liegt,
statt an der Lücke zu warten. Der Status zeigt, was zuletzt gelöscht wurde und was das Löschen aufhält.
