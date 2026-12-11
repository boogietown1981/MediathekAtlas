# Validierung · MediathekAtlas 0.4.0 Preview

## 0.6.401 – Seitenbilder, Nachbesserung (11. Dezember 2026)
- Cloud: test_v06399, test_v06398, test_v06397, volle Suite, Node-Tests.
- Mac ohne Netz: Zuordnung Kachel → Seite je Sender (SRF mit Umlaut/Apostroph jetzt dabei, 3sat/ARTE http), KiKA Folge zuerst; Stub-Lauf. Mit Netz nach Björns Freigabe: je Sender höchstens 5 Kacheln – Bild gefunden und passend, Auslieferung über /api/sender-image, 404 ohne Pause, zweiter Durchgang ohne Doppelabruf.
- Nicht ausgeführt: voller Durchlauf, Air, Windows, NAS.

## 0.6.399 – Serienkacheln ohne Bild, Teil 3: Seitenbilder (11. Dezember 2026)
- Cloud: test_v06399, test_v06397, test_v06398, test_v06242, test_v06243, volle Suite, Node-Tests. Kein echter Abruf (Sender in der Cloud gesperrt).
- Mac: ohne Netz – Kandidaten und Zuordnung Kachel → Seite je Sender, Host-Listen, works unverändert; mit Netz (Björns „seitenprobe ja“ deckt Abrufe öffentlicher Seiten dieser Sender; je Sender höchstens 5 Kacheln) – Bild gefunden?, Bild wird über /api/sender-image ausgeliefert und in der Kachel gezeigt, ARTE-Bild ohne Titeltext lädt, SRF-Weiterleitungen, 404-Seiten bleiben ohne Bild und ohne Pause, zweiter Durchgang fragt nicht erneut.
- Nicht ausgeführt: voller Durchlauf (rund 2.200 Kacheln, etwa 30 Stunden), Air, Windows, NAS.

## 0.6.398 – Platzhalterbild zählt nicht (11. Dezember 2026)
- Cloud: test_v06398, test_v06396, test_v06397, volle Suite, Node-Tests.
- Mac (DB-Kopie, ohne Netz, im Browser): Kacheln mit Platzhalterbild vorher/nachher (Erwartung: keine Kachel zeigt ihn mehr; die 23 leihenden Kacheln zeigen ein echtes Bild oder den Buchstaben); Kinderecke: die 9 genannten Kacheln haben ein Bild; tile_candidates-Zahl steigt um die Gruppen nur mit Platzhalter; works-Tabelle unverändert; Serienseite und Detail ohne Platzhalter.
- Nicht ausgeführt: Air, TV-Ansicht, Windows, NAS.

## 0.6.397 – Serienkacheln ohne Bild, Teil 2 (11. Dezember 2026)
- Cloud: test_v06397, test_v06213, test_v06216, volle Suite, Node-Tests. Kein echter Abruf bei ARD/ZDF (in der Cloud gesperrt).
- Mac (DB-Kopie): ohne Netz – Zahl der Kandidaten (Erwartung rund 3.800, davon rund 1.330 mit abfragbarem Angebot), Dauer von tile_candidates, ohne ARD-/ZDF-Angebot wird nur vermerkt; mit Netz (öffentliche ARD-/ZDF-Abfrage ohne Schlüssel, falls freigegeben) – ein bis zwei Durchgänge: gefunden/gefragt, Stichprobe 20 Bilder passen zur Sendung, Stundenlimit wird eingehalten, Kachel zeigt das Bild; Erkennung/Kennungen unverändert.
- Nicht ausgeführt: voller Durchlauf aller 1.330 (rund 20 Stunden bei 12 je 10 min), Air, Windows, NAS.

## 0.6.396 – Serienkacheln ohne Bild, Teil 1 (11. Dezember 2026)
- Cloud: test_v06396, volle Suite, Node-Tests.
- Mac (DB-Kopie, ohne Netz, im Browser): Serienkacheln ohne Bild vorher/nachher gezählt wie die Oberfläche (Serienliste und zusammengeführte Liste); „Astrobot“ hat ein Bild; Stichprobe 30 geliehene Bilder passen zur Serie; Ladezeit der Serienliste vorher/nachher (erste Seite und Blättern); Datenbank unverändert.
- Nicht ausgeführt: Air, Kinderecke- und TV-Ansicht, Windows, NAS.

## 0.6.395 – Doku-Folgen kein Reihenfilm (11. Dezember 2026)
- Cloud: test_v06395, test_v06382, volle Suite, Node-Tests.
- Mac (DB-Kopie, ohne Netz): Reihenfilme vorher 821, nachher 818; genau die drei Doku-Werke verlieren die Markierung, kein anderes Werk ändert sich; 0 Kennungswechsel; die drei stehen weiter in ihrer Serienkachel.
- Nicht ausgeführt: Air, Windows, NAS.

## 0.6.394 – Verbund: Abos lassen aus, was ein anderes Gerät schon hat (11. Dezember 2026)
- Cloud: test_v06394_abo_verbund, volle Suite auf dem zusammengeführten Stand, Node-Tests; im Verbund-Thread click_all.cjs.
- Mac (Testverbund an DB-Kopien, ohne Netz, soweit ohne echten Download möglich): (a) Abo-Titel auf A fertig, B hat dasselbe Abo, kein geteilter Ordner: Auftrag auf B „remote“ mit Hinweis, Diagnose mesh_abo_skipped; (b) „Erneut“ bzw. von Hand gestarteter Download wird nicht übersprungen; (c) YouTube-Abo-Video danach abgelaufen, nicht neu angefordert, kein Budget; (d) mit geteiltem Ordner unverändert die bisherige Meldung; (e) ohne Verbund 0 Abweichungen gegenüber 0.6.393.
- Nicht ausgeführt: echter Download über das Netz (braucht Björns Ja), zwei echte Geräte, Windows, NAS.

## 0.6.393 – Verbund: Aufräumen alter Segmente (11. Dezember 2026)
- Cloud: test_v06393_aufraeumen, volle Suite auf dem zusammengeführten Stand, Node-Tests; im Verbund-Thread mesh_two_nodes.cjs und click_all.cjs.
- Mac (Testverbund an DB-Kopien, nur im Testordner): (a) Hauptstand 31 Tage alt, zwei Knoten: Zahl und Bytes gelöscht, Werkzahl beider gleich, Erkennung unverändert; (b) ein Knoten mit 0.6.390 (meldet kein 'read'): nichts gelöscht, Status nennt ihn; (c) Rückkehr mit altem Cursor nach dem Aufräumen: lädt Hauptstand, wartet nicht, liest Neues; (d) falscher/fehlender Schlüssel: nichts gelöscht; (e) fremde Knotenordner, .partial, node.json, Verknüpfungen unberührt, jüngstes Segment bleibt; (f) Schalter aus: nichts gelöscht; (g) ohne Verbund 0 Abweichungen gegenüber 0.6.392; (h) fertiger Download auf A ist auf einer frischen B nach dem Einspielen des Hauptstands bekannt, B lädt ihn nicht erneut.
- Nicht ausgeführt: echter Cloud-Ordner (iCloud/OneDrive: Löschen synchronisiert auf alle Geräte), zwei echte Geräte, Windows, NAS.

## 0.6.392 – Verbund: getrennte Werke, Wochenfrist des Hauptstands (11. Dezember 2026)
- Cloud: test_v06391_hauptstand, volle Suite, Node-Tests; im Verbund-Thread mesh_two_nodes.cjs.
- Mac: Lauf wie BEFUND-06391 – Werkzahl B = A nach dem Einspielen (Backfill und Hauptstand), kein zweiter Hauptstand von B; übrige Punkte a–g wie 0.6.391; ohne Verbund 0 Abweichungen gegenüber 0.6.390.
- Nicht ausgeführt: echter Cloud-Ordner, zwei echte Geräte, Air M1, Windows, NAS.

## 0.6.391 – Verbund Stufe 3, Hauptstand (11. Dezember 2026)
- Cloud: test_v06391_hauptstand, test_v06390, volle Suite auf dem zusammengeführten Stand, Node-Tests; im Verbund-Thread mesh_two_nodes.cjs.
- Mac (DB-Kopie mit rund 700.000 Werken, Testverbund): (a) mesh_snapshot_write – Größe und Zeit, mit und ohne Schlüssel, läuft die Erkennung dabei weiter; (b) frische Kopie einhängen – Ladezeit, Stichprobe 50 Werke gegen das Leitgerät, danach liest sie nur noch Neues; (c) falscher Schlüssel – gesperrt, nichts übernommen; (d) ein zurückgenommenes fremdes Werk (Rev./Culture Pop) steht nicht im Hauptstand und kommt beim Einspielen nicht zurück; (e) 0.6.390 im selben Ordner läuft unverändert; (f) ohne Verbund 0 Abweichungen gegenüber 0.6.390, im Verbundordner wird nichts gelöscht.
- Nicht ausgeführt: echter Cloud-Ordner (ausgelagerte Dateien bei iCloud), zwei echte Geräte, Air M1, Windows, NAS.

## 0.6.390 – Teilnummer bei der Folgenbestätigung (11. Dezember 2026)
- Cloud: test_v06390, volle Suite, Node-Tests.
- Mac (frische Kopie, ohne Netz, Folgenliste wie in BEFUND-06389 aus dem IMDb-Archiv): „Eisbär, Affe & Co.“ – „Umzug“ wird S02/E09, „Umzug (1)“ bleibt offen, keine Zusammenlegung; Zahl der Bestätigungen gegenüber 0.6.389 (welche fallen weg, sind sie zu Recht weg?); lesende Zählung im Bestand: Werke mit bestätigter Folge über fs/db, deren Angebote verschiedene Teilnummern tragen.
- Nicht ausgeführt: echte TMDB/TVDB-Listen, fernsehserien.de, Windows, NAS.

## 0.6.389 – Verbund: Folgenlisten-Titel, nur bestätigtes Werk (11. Dezember 2026)
- Cloud: test_v06388_verbund_rollen, volle Suite, Node-Tests.
- Mac: Lauf wie BEFUND-06388 c) – Folgen aus tmdb_find (Die Pfefferkörner) werden auf B übernommen, wenn A neu bestätigt; keine der 33 Zusammenlegungen mehr; Rücknahme-Knöpfe auf B; Folgensuche mehrere Runden; ohne Verbund 0 Abweichungen gegenüber 0.6.386.
- Nicht ausgeführt: echte Netzquellen, echter Cloud-Ordner, zwei echte Geräte, Windows, NAS.

## 0.6.388 – Verbund Stufe 2, Vorher-Stand der Runde 4 nachtragen (11. Dezember 2026)
- Cloud: test_v06388_verbund_rollen, test_v06384, volle Suite auf dem zusammengeführten Stand, Node-Tests; im Verbund-Thread mesh_two_nodes.cjs und click_all.cjs (Chromium).
- Mac (zwei Datenordner an DB-Kopien im Testverbund, ohne Netz bzw. mit nachgestellten Antworten): (a) B „übernimmt nur“ → keine Werk-/Folgensuche auf B, mesh_status.follow; node.json von A 25 h alt → B rechnet wieder selbst; (b) fs_episodes/db_episodes nur auf Leitgerät A; Budget: fs_episode_day auf A = 30 → B höchstens 10; (c) fs-Bestätigung von A ist auf B matched mit fs_before, der fs-Rücknahme-Knopf auf B setzt sie zurück; eine Bestätigung, die lokal an _fs_episode_conflict scheitert, wird nicht übernommen, keine Schleife in der Folgensuche (mehrere Runden laufen lassen); (d) Genre-Nachtrag auf A: B übernimmt nur Werke ohne Genre (genre_via), Sender-Genres unverändert, Rücknahme-Knopf; (e) ohne Verbund 0 Abweichungen gegenüber 0.6.386, zweiter Start keine Läufe; (f) Björns Weg 0.6.383 → 0.6.388: complete_round_before ergänzt die noch vorhandenen Werke, undo round4 unverändert 41.
- Nicht ausgeführt: echte Netzquellen, echter Cloud-Ordner, zwei echte Geräte, Air M1, Windows, NAS.

## 0.6.386 – Regel-Stand RULES_REV, Verweise nach Rücknahme (11. Dezember 2026)
- Cloud: test_v06384, test_v06385_verbund, volle Suite, Node-Tests.
- Mac: wie 0.6.385, zusätzlich: ein Knotenordner ohne Lebenszeichen seit über 30 Tagen (oder ohne node.json) hält die Verschlüsselung nicht auf und steht unter encryption.quiet, ein frischer Knoten ohne Schlüssel weiterhin unter missing; Ergebnis eines Knotens mit anderer App-Version, aber gleichem RULES_REV wird übernommen; mit älterem RULES_REV nicht; nach undo round4 (von 0.6.382 aus) zeigen die zwei eingehenden Verweise wieder auf das wiederhergestellte Werk.
- Nicht ausgeführt: echter Cloud-Ordner, zwei echte Geräte, Air M1, Windows, NAS.

## 0.6.385 – Verbund Stufe 1 (11. Dezember 2026)
- Cloud: test_v06385_verbund, volle Suite auf dem zusammengeführten Stand, Node-Tests; im Verbund-Thread zusätzlich mesh_two_nodes.cjs und click_all.cjs (Chromium) auf dem Stand vor dem Merge.
- Mac (zwei Datenordner an DB-Kopien, gemeinsamer Testordner als Verbund, ohne Netz): (1) Ergebnis eines Knotens mit älterer VERSION wird nicht übernommen, saved.older_rules zählt; (2) REV/Starting-Point-Kennung aus dem Verbund bleibt geblockt, saved.foreign_blocked, das Werk wird selbst gesucht; (3) Schlüssel auf A erzeugen, auf B einfügen → Status „Verschlüsselt“, neue Dateien beginnen mit MAENC1, B übernimmt weiter; falscher/fehlender Schlüssel → wartet; Schlüssel steht nicht in Diagnose/Log; (4) Zeit fürs Entschlüsseln eines 8-MB-Segments.
- Nicht ausgeführt: echter Cloud-Ordner (iCloud/OneDrive), zwei echte Geräte, Air M1, Windows, NAS.

## 0.6.384 – Nachtrag ARTE-Korrektur, Rücknahme überführter Werke (11. Dezember 2026)
- Cloud: test_v06384, test_v06383, betroffene Module, volle Suite, Node-Tests, Klicktest foreign_identities.cjs (Chromium).
- Mac (frische Kopie, ohne Netz, ganze Startkette; einmal von 0.6.382 aus, einmal von einem 0.6.383-Endstand aus): Runde 4 wie in BEFUND-06383, Nachtrag nimmt tt40931792 an „Ça reste entre nous“ zurück (von 0.6.382 aus: entsteht sie gar nicht erst?) und wohin der Film dann geht; Rücknahme round4 von 0.6.382 aus jetzt 57 von 57 exakt, auch die 13 überführten (Zielwerke unverändert bzw. entfernt); von 0.6.383 aus wie bisher 44; „Kurzschluss – Das Magazin“ nicht mehr dauerhaft wartend; sonst 0 Kennungswechsel; zweiter Start keine Läufe.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit lokal, Windows, Linux-Desktop, NAS.

## 0.6.383 – ARTE-Fehlzuordnungen, fünf Film-Paare (11. Dezember 2026)
- Cloud: test_v06383, betroffene Module, volle Suite, Node-Tests, Klicktest foreign_identities.cjs (Chromium).
- Mac (frische Kopie, ohne Netz, ganze Startkette): Zahl und Liste der zurückgenommenen Werke je Name (erwartet 25 Culture Pop, 24–29 Kino+, je 1 Film), nur ARTE; wohin die Werke nach der neuen Suche gehen und ob eine der Kennungen über einen anderen Weg (Vorlage, Geschwister, TVDB/TMDB derselben Sendung) zurückkommt; fünf Paare zusammengelegt, Grüffelo in Richtung des von Hand bestätigten Eintrags, Download-Vermerk bleibt; beide Rücknahmen genau; 0 Kennungswechsel sonst.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit lokal, Windows, Linux-Desktop, NAS.

## 0.6.382 – Zwei Filme getrennt, Reihenfilm erst ab 60 min (11. Dezember 2026)
- Cloud: test_v06382, betroffene Module, volle Suite, Node-Tests.
- Mac (frische Kopie, ohne Netz, ganze Startkette, auch von einem Stand NACH 0.6.381 aus): Neu in unserer Familie = zwei Einträge? Welche Reihenfilme von 40–59 min verlieren den Filmeintrag (Liste, von Hand: Folge oder Film)? 0 Kennungswechsel sonst.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.381 – Acht zusammengelegte Film-Einträge lösen (11. Dezember 2026)
- Cloud: test_v06381, betroffene Module, volle Suite, Node-Tests, Klicktest foreign_identities.cjs (Chromium).
- Mac (frische Kopie, ohne Netz): genau die acht Werke/152 Angebote gelöst, kein anderes Werk berührt; wohin die Angebote gehen (ARTE-Teile an die richtige Serie, Hungry/The Team offen, Im Schatten der Macht ohne tt0091785, Neu in unserer Familie als zwei Filme?); Rücknahme stellt Werke, Angebote, Genres und Aliase genau wieder her; echte Zweiteiler unverändert.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit lokal, Windows, Linux-Desktop, NAS.

## 0.6.380 – Serienfolge ist kein gleichnamiger Film; Folgetitel + Teilnummer (10. Dezember 2026)
- Cloud: test_v06380, betroffene Module, volle Suite, Node-Tests.
- Mac (Rohzustand, ganze Startkette, ohne Netz, Vorher/Nachher gegen 0.6.379): welche Film-Zuordnungen fallen weg (erwartet nur Angebote „(n/N)“ mit N ≥ 3), und WAS wird aus diesen Werken – bleibt offen oder gewinnt eine gleichnamige Serie (richtig/fremd von Hand)? Echte Mehrteiler unverändert. Abenteuer Alpen Folge 2/3 → E2/E3.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.379 – Mehrteiler unter einem Folgetitel, Titelreste, Budget-Meldung (10. Dezember 2026)
- Cloud: test_v06379, betroffene Module, volle Suite, Node-Tests.
- Mac (Kopie, ohne Netz): Gegenprobe „Europas starke Frauen“ (Folge 1 → E3, Folge 3 → E1) und „Wahnsinn am Everest“; lesende Zählung, wie viele Werke im Bestand mehrere Angebote mit gleichem Titel und verschiedener Teilnummer unter einer Folge tragen; 0 Kennungswechsel an erkannten Werken.
- Nicht ausgeführt: Suche mit Netz, echter YouTube-Abo-Lauf, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.378 – Filme mit häufigem Namen, Titelteil mit Senderjahr (10. Dezember 2026)
- Cloud: test_v06378 (kleines IMDb-Archiv mit 26 gleichnamigen Filmen), betroffene Module, volle Suite, Node-Tests.
- Mac (Kopie, ganze Startkette, ohne Netz): Zahl der Neu-Suche year_film_v06378; jede neue Zuordnung von Hand (erwartet Zero → tt14858664, Black Box → tt17055924, Sieben Tage ohne → tt2215511), auch Zuordnungen über alte Regeln; kein Kennungswechsel an erkannten Werken.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.377 – Sendung heißt anders als die Reihe; Rücknahme-Eintrag bleibt (10. Dezember 2026)
- Cloud: test_v06377 (kleines IMDb-Archiv mit den Mac-Zeilen), betroffene Module, volle Suite, Node-Tests.
- Mac (Kopie, ganze Startkette, ohne Netz): Zahl der Neu-Suche; jede neue Zuordnung von Hand (erwartet Kinderlieb → Tatort 250, Duisburg Ruhrort ×2 → Tatort 126, Herz ist Gold → Der Komödienstadel 111); Loverboy, Bengtzon bleiben offen; kein Kennungswechsel an erkannten Werken; H1 an nachgestellten Werken (Eintrag 0.6.338 nach Runde 3 + Rücknahme wieder da).
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.376 – Runde 3: REV, Starting Point, Découverte über weitere Kennungen (10. Dezember 2026)
- Cloud: test_v06376, betroffene Module, volle Suite, Node-Tests, Browser-Test foreign_identities.cjs (Chromium).
- Mac (Kopie von Björns Stand, ganze Startkette, ohne Netz): auf der M4-Kopie erwartet 0 Werke (dort hängen die Sendungen an IMDb und gehen über den ersten Lauf) – Lauf darf nichts anderes anfassen; dazu nachgestellte Werke mit TVDB 172361/376291/266730 und TMDB 32539 bei DW/KiKA/ARTE: zurückgenommen, bei anderem Sender nicht; Rücknahme per Klick stellt den Stand her; ältere Läufe unberührt.
- Nicht ausgeführt: Air-Bestand (Wirkung zeigt die nächste Air-Diagnose), Suche mit Netz, übrige Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.375 – weitere Zusätze im Film-Suchtitel (10. Dezember 2026)
- Cloud: test_v06375, Gegenprobe an 2.887 offenen Titeln, volle Suite, Node-Tests.
- Mac (Kopie, ganze Startkette, ohne Netz): Zahl der Neu-Suche; jede neue Zuordnung von Hand (erwartet u. a. Breaking Surface, Erwartung, Ein Sommer im Burgenland, Allmen); kein Kennungswechsel an erkannten Werken.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.374 – Genre bleibt bei der Wiederholungsprüfung (10. Dezember 2026)
- Cloud: test_v06374, volle Suite, Node-Tests.
- Mac (Kopie, ohne Netz): Startkette und drei Genre-Durchgänge gegen 0.6.373 – keine neuen Genre-Wechsel; ein erkanntes Werk mit „Sender (abgeleitet)“ über die Identitätssuche erneut speichern lassen (Vorlage oder gespeichertes Ergebnis), Genre bleibt.
- Nicht ausgeführt: Wiederholungsprüfung mit Netz (dort tritt der Fehler auf; Wirkung zeigt die nächste Air-Diagnose: catalog_genres_backfilled deutlich unter 7 Tsd.), Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.373 – Découverte über TVDB gesperrt (10. Dezember 2026)
- Cloud: test_v06373, volle Suite, Node-Tests.
- Mac (Kopie, ohne Netz): Sperre greift für ARTE-Sender bei TVDB 266730 (Vorlage, gespeicherte Vorschläge, ARTE-Geschwister), nicht für andere Sender; sonst kein Unterschied zu 0.6.372.
- Nicht ausgeführt: Suche mit Netz am echten TVDB-Treffer, Air-Bestand, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.372 – Starting Point (KiKA) über TMDB zurückgenommen (10. Dezember 2026)
- Cloud: test_v06372, betroffene Module, volle Suite, Node-Tests, Browser-Test foreign_identities.cjs (Chromium).
- Mac (Kopie von Björns Stand, ganze Startkette, ohne Netz): Lauf nimmt genau die 47 KiKA-Werke zurück, nichts sonst; wohin gehen sie danach; Rücknahme per Klick stellt den Stand davor her; Läufe von 0.6.338/0.6.347/0.6.368 und Klammern unberührt.
- Nicht ausgeführt: Suche mit Netz, übrige Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.371 – Serienwerke: nur Beleg, keine Neu-Suche (10. Dezember 2026)
- Cloud: test_v06371, betroffene Module, volle Suite, Node-Tests.
- Mac (Kopie s368, ganze Startkette, ohne Netz, Vergleich mit 0.6.368): Kennungswechsel an erkannten und format-Werken = 0 (Weltspiegel, Literaturclub); series_templates unverändert; die Reihen-Belege aus BEFUND-06370 weiter da; Zahl neu gesuchter Werke und „prüfen“ → „später erneut“.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.370 – Reihen-Beleg nur für das eine Werk (10. Dezember 2026)
- Cloud: test_v06370, test_v06369 (Nachspiel der 48 Mac-Zeilen: weiter 24 gefunden), volle Suite, Node-Tests.
- Mac (Kopie s368, ganze Startkette, ohne Netz, Vergleich mit 0.6.368): Kennungswechsel an erkannten und format-Werken = 0; neue Zuordnungen nur an den Werken mit eigenem Beleg, jede von Hand; series_templates unverändert; Zahl der neu gesuchten Werke und der Wechsel „prüfen“ → „später erneut“; Kachel-Lauf danach zieht nichts zurück ins Thema.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.369 – strenger Reihen-Beleg für Serienwerke (10. Dezember 2026)
- Cloud: test_v06369 (Nachspiel der 48 Mac-Zeilen im kleinen IMDb-Archiv), volle Suite, Node-Tests.
- Mac (Kopie s368, ganze Startkette, ohne Netz): die 24 erwarteten Werke als Folge; JEDE weitere neue Zuordnung von Serien-/unbekannten Werken von Hand; die 12 Gegenproben offen; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.368 – sechs fremde Kennungen, Schlussklammern, TVDB-Sperre (10. Dezember 2026)
- Cloud: test_v06368, volle Suite, Node-Tests, Browser-Test foreign_identities.cjs (Chromium).
- Mac (Kopie von Björns Stand, ganze Startkette, ohne Netz): Lauf nimmt genau die 30 Werke zurück (Countdown 15, Assistenzärzte 11, je 1 Olympia/Hanni und Nanni/Wölfe/Immigration Game), nichts sonst; wohin gehen sie danach; Klammer-Lauf: Zahl, Stichprobe, Kennungen unverändert; beide Rücknahmen stellen den Stand davor her; ältere Rücknahmen unberührt.
- Nicht ausgeführt: Suche mit Netz (TVDB-Sperre am echten Treffer), übrige Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.367 – Folgetitel ohne Schlussklammer (10. Dezember 2026)
- Cloud: test_v06367, volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.366, ganze Startkette, ohne Netz): neu geschriebene Folgetitel mit Klammer vollständig; Zuordnungen und Kennungen unverändert (NUMBERING wirkt auf die Folgensuche); Zahl bestätigter Folgen vorher/nachher.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.366 – Folgetitel mit Klammer (10. Dezember 2026)
- Cloud: test_v06366, volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.363, ganze Startkette, ohne Netz): Padoue/Alcazar mit vollständigem Folgetitel, Brokenwood episode_title deutsch; die 48 Zuordnungen aus BEFUND-06365 unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.365 – strenger Reihen-Beleg für Art „unbekannt“ (10. Dezember 2026)
- Cloud: test_v06365 (echtes IMDb-Archiv im Kleinen), volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.364, ganze Startkette mit IMDb-Archiv, ohne Netz): Galapagos, Mordshunger, Villa d'Este, La Roche Guyon als Folge; Brokenwood mit deutschem Folgetitel; JEDE neue Zuordnung unbekannter Werke von Hand; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.364 – Originalfolge aus dem Kopf der Beschreibung (10. Dezember 2026)
- Cloud: test_v06364 (echtes IMDb-Archiv im Kleinen), volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.363, ganze Startkette mit IMDb-Archiv, ohne Netz): Brokenwood „Mörderische Seiten“ als tt3640276 S6E2; jede weitere neue Zuordnung von Hand; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.363 – mehrteilige Portaltitel von Krimi-Reihen (10. Dezember 2026)
- Cloud: test_v06363 (echtes IMDb-Archiv im Kleinen), volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.362, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06363; Brokenwood „Mörderische Seiten“, Wolfsland „Ewig Dein“, Mord im Revier „Die tote Braut“ als Folge der richtigen Serie; jede weitere neue Zuordnung von Hand; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.362 – gleichnamige Serie rückt nicht nach (10. Dezember 2026)
- Cloud: test_v06361, volle Suite, Node-Tests.
- Mac (Kopie nach 0.6.360-Lauf, ohne Netz): werkzeuge/probe_06361_haltegrund.py aus dem 0.6.362-Checkout – „WÜRDE GEWÄHLT“ gegenüber 0.6.360 (231): heraus nur Bald, NICHTS neu hinein (die zehn Serien aus BEFUND-06361 bleiben offen), Küchen der Welt (166) unverändert drin; echte Suche an der Kopie: keine neue Serien-Zuordnung; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.361 – Beitrag einer Sendung gegen gleichnamigen Film (10. Dezember 2026)
- Cloud: test_v06361, volle Suite, Node-Tests.
- Mac (Kopie nach 0.6.360-Lauf, ohne Netz): werkzeuge/probe_06361_haltegrund.py erneut (spielt ab 0.6.361 den neuen Schritt mit) – welche der 231 Werke fallen aus „WÜRDE GEWÄHLT“ heraus (Erwartung: Bald, Spiel ihres Lebens, evtl. #uploading_holocaust ohne Laufzeitbeleg)? Kein richtiger Film darf herausfallen außer ohne Beleg; Startkette: erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.360 – Reihenfilm als IMDb-Folge (10. Dezember 2026)
- Cloud: test_v06360 (echtes IMDb-Archiv im Kleinen), volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.358, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06360; die zehn Werke aus BEFUND-06359 jetzt als Folge (Ranger E1/E4–E8 von tt8792478, Masuren S4E2, Saarland S1E1, Diplomatin S1E8/E9)?; jede weitere neue Zuordnung von Hand – vor allem Filme, die über die SENDUNG als Reihe zur Folge wurden; Kacheln: fallen sie in die vorhandene Reihenkachel, keine neue Doppelkachel; erkannte Werke unverändert.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.359 – „·“ als Trenner, Sendung zusätzlich als Reihe (10. Dezember 2026)
- Cloud: test_v06354–test_v06359, volle Suite, Node-Tests. Ohne IMDb-Archiv nicht nachspielbar, welche echten Werke treffen.
- Mac (Kopie auf Stand 0.6.358, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06359; jede neue Zuordnung von Hand (erwartet: Der Ranger ×6, Masuren-Krimi, Saarland-Krimi, Die Diplomatin ×2 – sofern IMDb sie als „Reihe - Folge“ führt); die neun Fallen aus PROBE-06354 bleiben offen; erkannte Werke unverändert; Doppelkacheln.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.358 – Neu-Suche für Werke mit widerlegtem Rivalen (10. Dezember 2026)
- Cloud: test_v06358, volle Suite, Node-Tests.
- Mac (Kopie auf Stand 0.6.356, ganze Startkette, ohne Netz): Zahl rivals_v06358 (Erwartung klein, mindestens „Unter einem Dach (3) · NEU“); dieses Werk danach tt38682329 und mit dem vorhandenen Werk in einer Kachel; sonst keine andere Zuordnung als in BEFUND-06357 nachgespielt.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.357 – widerlegte Rivalen (10. Dezember 2026)
- Cloud: test_v06357, test_v06336, volle Suite, Node-Tests.
- Mac (Kopie nach 0.6.356-Lauf, ohne Netz): „Unter einem Dach (3) · NEU“ gezielt neu suchen lassen – jetzt tt38682329 und mit dem vorhandenen Werk zusammen?; Gegenprobe Alhambra/Dinner for One bleiben offen; über alle offenen Film-/unbekannten Werke nachspielen, wo catalog_unanswered_rivals bisher hielt und jetzt nicht mehr – jede dieser Zuordnungen von Hand.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.356 – Reihenfilm vor dem Folgetitel-Film (10. Dezember 2026)
- Cloud: test_v06354–test_v06356, volle Suite, Node-Tests.
- Mac (Kopie nach 0.6.355-Lauf, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06356; „Unter einem Dach (3) · NEU“ → tt38682329 und „Küssen verboten (5) · NEU“ → tt38682335 erkannt?; jede weitere neue Zuordnung von Hand; vor allem: wird irgendwo ein bisher als Vorschlag stehender RICHTIGER Film durch einen Reihenfilm ersetzt?; die neun Fallen bleiben offen; erkannte Werke unverändert; Doppelkacheln.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.355 – „· NEU“ an Reihenfilmen (10. Dezember 2026)
- Cloud: test_v06355, test_v06354, volle Suite, Node-Tests.
- Mac (Kopie nach 0.6.354-Lauf, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06355; die elf „· NEU“-Werke (Unter einem Dach, Küssen verboten, Usedom-Krimi Sturmtief/Geisternetze/Wendepunkt) – erkannt? fallen sie mit dem vorhandenen Film zusammen oder bleiben zwei Kacheln?; jede weitere neue Zuordnung von Hand; die neun Fallen aus PROBE-06354 bleiben offen; kein erkanntes Werk ändert sich.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.354 – Reihenfilm in IMDb-Reihenfolge (10. Dezember 2026)
- Cloud: test_v06354 (echtes IMDb-Archiv im Kleinen), volle Suite, Node-Tests.
- Mac (Kopie, ganze Startkette mit IMDb-Archiv, ohne Netz): Zahl reihe_title_v06354; welche Werke werden neu zugeordnet (Erwartung: die „K passt“-Fälle der Probe mit Art movie/tvMovie, rund 30) – jede Zuordnung von Hand prüfen; „Neu in unserer Familie“ (1)/(2), „Die Tote in den Dünen“, Kundschafter, Dällebach Kari, Tanja müssen offen bleiben; Kacheln: keine neue Doppelkachel; Gegenprobe: kein bisher erkanntes Werk ändert sich.
- Nicht ausgeführt: Suche mit Netz, Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.353 – Schreibweise des Filmtitels (10. Dezember 2026)
- Cloud: test_v06353, volle Suite, Node-Tests; Nachspiel an PROBE-06352-OFFENE-TITEL.jsonl (vorher/nachher: +8, keine andere Änderung).
- Mac (Kopie nach vollem Lauf): Zahl spelling_v06353 (Erwartung 8), ohne Netz keine neue Zuordnung und keine verlorenen Vorschläge; Regel an den gespeicherten Vorschlägen nachspielen (catalog.spelling_explained + auto_choice) – welche Werke würden zugeordnet, von Hand prüfen; Gegenprobe an ERKANNTEN Filmen: wie viele haben einen zweiten Kandidaten, den die Regel jetzt zuließe (darf die Wahl nicht ändern).
- Nicht ausgeführt: Suche mit Netz (TMDB) – die tatsächliche Zuordnung der acht Filme ist damit nur nachgespielt, nicht am echten Ablauf gesehen. Klicktests, Windows, Linux-Desktop, NAS.

## 0.6.352 – Gesperrte Kennungen nicht als Vorschlag (10. Dezember 2026)
- Cloud: test_v06352, volle Suite, Node-Tests.
- Mac (Kopie nach vollem Lauf mit 0.6.351, dann 0.6.352): Zahl der Werke/Vorschläge des einmaligen Laufs (Erwartung um 411), danach kein offenes Werk mit gesperrter Kennung als Vorschlag beim gesperrten Sender; eine Neu-Suche eines REV-Werks speichert den Vorschlag nicht wieder; andere Sender behalten ihn; identified/matched unverändert.
- Nicht ausgeführt: Klicktests (keine Oberflächenänderung), Suche mit Netz, Windows, Linux-Desktop, NAS.

## 0.6.351 – Reihenschlüssel bei der ARTE-Übernahme (10. Dezember 2026)
- Cloud: test_v06350 (8 Tests) und Node-Tests. Die volle Suite lief auf 0.6.350 (4.041 grün) und nicht erneut – geändert ist nur catalog.adopt_arte_siblings.
- Mac (Kopie nach vollem Lauf): ARTE-Übernahme wie in BEFUND-06350 (175), Doppelkacheln bleiben bei 73, „Agree to Disagree!“ eine Kachel; volle Suite.
- Nicht ausgeführt: volle Suite in der Cloud, Klicktests, Suche mit Netz, Windows, Linux-Desktop, NAS.

## 0.6.350 – ARTE-Sprachfassungen, YouTube-Pause beginnt neu (10. Dezember 2026)
- Cloud: test_v06350, test_v06349, test_v06280_y2, volle Suite, Node-Tests.
- Mac (Kopie von Björns Stand nach vollem Lauf, IMDb-Klon): Zahl der übernommenen Werke (Erwartung um 198 abzüglich Schutzfälle), 40 davon von Hand, kein Werk mit widersprüchlicher Schwester zugeordnet, die 8 bekannten Fehltreffer breiten sich nicht aus (Culture Pop, Kino+, Ça reste entre nous, Red River), zweiter Lauf 0, Dauer des Laufs.
- Nicht ausgeführt: Suche mit Netz, Klicktests (keine Oberflächenänderung; click_all lief auf 0.6.349), Windows, Linux-Desktop, NAS.

## 0.6.349 – YouTube-Pause bei HTTP 403, Titel im Verdachts-Ereignis (10. Dezember 2026)
- Cloud: test_v06349, test_v06280_y2, test_v06321, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac: Suite; ein YouTube-Abo-Download an einer Kopie geht weiter durch (kein Fehlalarm: ein einzelner 403 pausiert nichts); Text der Pause im Abo-Bereich lesbar. Die echte 403-Serie ist nur am Air beobachtbar (nächste Air-Diagnose).
- Nicht ausgeführt: echter YouTube-Abruf aus der Cloud, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.348 – Rücknahme getrennt, Neu-Suchen nur mit aktivem Angebot (10. Dezember 2026)
- Cloud: test_v06348, test_v06347, test_v06338, volle Suite, Node-Tests, Klicktests Chromium (click_all, foreign_identities).
- Mac (Kopie von Björns Stand, IMDb-Klon, ganze Startkette): nach dem Lauf kein Werk „pending“ ohne aktives Angebot; Film-Rücknahme stellt genau die drei Filme zurück, die Serien bleiben berichtigt (und umgekehrt); KiKA „Adventskalender“ bleibt offen; Zahlen der Neu-Suchen gegenüber 0.6.347.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.347 – Drei Film-Kennungen zurücknehmen, Kette der Neu-Suchen (9. Dezember 2026)
- Cloud: test_v06347, test_v06338, test_v06175, volle Suite, Node-Tests, Klicktests Chromium (click_all, foreign_identities).
- Mac (Kopie von Björns Stand, IMDb-Klon, GANZE Startkette): die drei Filme werden zurückgenommen (Zahl, übersprungene gemischte Werke), wohin gehen sie nach der Neu-Suche, die Kennungen kommen nicht zurück, Rücknahme stellt her; Merker v06322/v06323/v06326/v06330/v06331 werden gesetzt, Zahl der Werke je Lauf, jede neue Zuordnung daraus von Hand (diese Läufe liefen an Björns Stand noch nie); Dauer; keine Schleife.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.346 – Schutzregeln Serie/Sendeplatz/Langfassung (9. Dezember 2026)
- Cloud: test_v06346, test_v06333, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie von Björns Stand, IMDb-Klon, ganze Startkette): Bald, Elizabeth Taylor, Holocaust-Film und Geheimnisvolles Amerika bleiben offen; Love around the World wird zugeordnet; Zahl exact_now_v06346 und jede Zuordnung daraus von Hand; Vergleich der 149 Zuordnungen von 0.6.345 – welche fallen durch die Schutzregeln weg, zu Recht?
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.345 – Vorschläge stummer Anbieter bleiben (9. Dezember 2026)
- Cloud: test_v06345, test_v06336, volle Suite, Node-Tests; click_all lief auf 0.6.344 und nicht erneut (keine Oberflächenänderung).
- Mac (Kopie, ohne Netz): die eingereihten Kurzfilme behalten ihre TMDB-Vorschläge; nichts wird dadurch neu zugeordnet; die ganze Startkette (nicht nur einzelne Neu-Suchen) erfasst Moria Six, Wie die Liebe geht, Mein Körper mein Kunstwerk (runtime_doc) und Love around the World (query_noise).
- Nicht ausgeführt: click_all, Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.344 – Kurzfilm-Folgejahr, Titelteil mit Regie (9. Dezember 2026)
- Cloud: test_v06344, test_v06340, test_v06341, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon; Kurzfilme brauchen TMDB – mit Netz nur nach Björns Ja, sonst nur die IMDb-Fälle): Zahlen short_film_v06344 und director_part_v06344; jede neue Zuordnung von Hand; Berlin Bouncer → tt9584906; Schabernack, Outside bleiben offen; nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.343 – Autor als „Film von“ (9. Dezember 2026)
- Cloud: test_v06340, test_v06341, test_v06330, test_v06333, test_v06336; Node-Tests; alle Pakete. Volle Suite und click_all liefen auf 0.6.342 und nicht erneut (Änderung nur in imdb_archive.candidates).
- Mac (Kopie, IMDb-Klon): Helden der Meere bleibt bei Neu-Suche zugeordnet; die „Regie widerspricht“-Fälle (Alhambra, Che Guevara, Pearl Harbor, Herbst, Route 66) bleiben zurückgehalten; Gegenprobe 259 „Film von“-Werke gegen 0.6.342.
- Nicht ausgeführt: volle Suite, click_all, Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.342 – Regie: leerer Film, Jahr ohne Laufzeit (9. Dezember 2026)
- Cloud: test_v06340, test_v06341, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Pumas bleibt offen; Der Wettbewerb wird erkannt; Sydney, St. Tropez, Der Strafverteidiger offen; Hirschfeld und die sechs richtigen bleiben; hält der neue Film-Einwand sonst etwas zurück?
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.341 – Regie: Serie, Jahr, aktive Angebote (9. Dezember 2026)
- Cloud: test_v06340, test_v06341, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Sydney, St. Tropez, Der Strafverteidiger bleiben offen; Hirschfeld und Der Wettbewerb werden erkannt; Das erste Jahr wird nicht eingereiht; die sechs richtigen Zuordnungen von 0.6.340 bleiben; hält FILM_NOT_SERIES_ISSUE sonst etwas zurück, das vorher richtig Serie wurde?
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.340 – Regie des Senders gegen IMDb-Regie (9. Dezember 2026)
- Cloud: test_v06340, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Zahl director_v06340; jede neue Zuordnung über „regie“ von Hand (erwartet Hirschfeld, Der Wettbewerb, Aschenbrödel 1973, Lotte Tobisch, Glückskind – soweit kein anderer Einwand bleibt); Vor der Morgenröte (2 min) bleibt offen; welche Werke hält „Regie widerspricht“ zurück und zu Recht? Die neun Fehlalarme der Probe (Grabe, Heberlein, Ko, ORF-Bildquelle, Dörholt) dürfen bei einer Neu-Suche nicht mehr widersprechen. Nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.339 – Nachlauf fremde Kennungen (9. Dezember 2026)
- Cloud: test_v06338, test_v0635_deferred_index, test_nas_packages, Klicktest foreign_identities; volle Suite lief auf 0.6.338 und nicht erneut; Node-Tests; alle Pakete.
- Mac (Kopie): frisch von Björns Stand – das eine Starting-Point-Werk ohne aktives Angebot wird mitgenommen (98 statt 97); von 0.6.338 kommend – Nachlauf zählt 1; Meldung mit Tausenderpunkt.
- Nicht ausgeführt: volle Suite, click_all, Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.338 – Fremde Kennungen zurücknehmen, Musical → Musik (9. Dezember 2026)
- Cloud: test_v06338, volle Suite, Node-Tests, Klicktests Chromium (click_all, foreign_identities).
- Mac (Kopie): Zahlen des Laufs gegen die Vorschau (Nano 2.987, Starting Point 98, REV 197, Découverte 177, Musical 781; Abweichungen erklären); wohin gehen die zurückgenommenen Werke nach der Neu-Suche, kommt keine der vier Kennungen zurück (auch nicht über Vorlage/Geschwister); Rücknahme stellt den Stand davor her (Abgleich je ID); nichts sonst verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: echte Daten, Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.337 – Gegner-Regel mit Laufzeitbeleg (9. Dezember 2026)
- Cloud: test_v06336 (neu RuntimeProof), test_v06333; volle Suite lief auf 0.6.336 und nicht erneut (Änderung nur in catalog.unanswered_rivals); Node-Tests; alle Pakete.
- Mac (Kopie, ohne Netz): Emily und Widerstandskämpfer im Ruhestand werden wieder zugeordnet; Alhambra, Dinner for One, Alceste bleiben offen; Flaschendrehen von Hand ansehen; 98 Doku-Zuordnungen; nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: volle Suite, Klicktest (keine Oberflächenänderung), Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.336 – Unvollständige Suche entscheidet nicht gegen gespeicherte Vorschläge (9. Dezember 2026)
- Cloud: test_v06336, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Alhambra, Dinner for One, Alceste bleiben offen und behalten ihre TMDB-Vorschläge; die 98 Dokumentarfilm-Zuordnungen aus 0.6.335 – wie viele bleiben, welche hält die neue Regel zurück (Zahl catalog_unanswered_rivals)? Nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: Suche mit Netz (dort antwortet TMDB, die Regel greift nicht), Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.335 – Dokumentarfilm-Fassungen: Genre nur von IMDb, auch „unbekannt“, Langfassung (9. Dezember 2026)
- Cloud: test_v06333 und ältere Laufzeit-Tests, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Zahl runtime_doc_v06335; jede neue Zuordnung über doku_fassung/doku_langfassung von Hand (Film und unbekannt); die Fremden der Probe (Geparden, Turbulencia, Großstadtspatzen, Zirkusleben, Die Reise, Este es mi cuerpo, Befreiung) bleiben offen; die 13 Zuordnungen aus 0.6.334 bleiben; nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.334 – Gekürzte Dokumentarfilme nur für Filme (9. Dezember 2026)
- Cloud: test_v06333 (mit Gegenprobe „unbekannt“), ältere Laufzeit-Tests, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac: Prüfpunkte wie 0.6.333; zusätzlich: kein Werk der Art „unbekannt“ wird über „doku_fassung“ zugeordnet.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.333 – Gekürzte Dokumentarfilme (9. Dezember 2026)
- Cloud: test_v06333 und die älteren Laufzeit-Tests (test_v06181_runtime, test_v06183, test_v06184), volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie, IMDb-Klon, ohne Netz): Zahl runtime_doc_v06333; jede neue Zuordnung von Hand (erwartet rund 12 Dokumentarfilme, kein Spielfilm, kein Teil); nichts verlässt identified/matched; keine Schleife.
- Nicht ausgeführt: Suche mit Netz, Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.332 – Sendereihe: eigene Sendung, Fassungsvermerk (9. Dezember 2026)
- Cloud: test_v06332, test_v06331, test_broadcaster, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie): sender_reihe_v06332 zählt die drei Ausgaben von „Cinema Strikes Back“; kein anderer Filmplatz kommt durch; kein Werk verlässt identified/matched.
- Nicht ausgeführt: echte Senderseiten (aus der Cloud gesperrt), Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.331 – Sendereihe des Senders für als Film vorbelegte Werke (9. Dezember 2026)
- Cloud: test_v06331 (Regel, Gegenproben, ganzer Weg), volle Suite, Node-Tests, Klicktest Chromium (click_all). Stichprobe: 40 von 49 Fällen, von Hand richtig.
- Mac (Kopie, mit ARD-/ZDF-Seiten wie in der App üblich oder aus dem Zwischenspeicher): Zahl sender_reihe_v06331; wohin gehen die Werke (Reihe, Reihenfilm unter Filme, Magazin)? Jede neue Einordnung von Hand; kein echter Einzelfilm darf in einer Reihe landen.
- Nicht ausgeführt: echte Senderseiten (aus der Cloud gesperrt), Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.330 – Film-Suchtitel: weitere Sender-Zusätze (9. Dezember 2026)
- Cloud: test_v06330 und ältere Suchtitel-Tests, volle Suite, Node-Tests, Klicktest Chromium (click_all). Stichprobe PROBE-06320-OFFENE-TITEL: 20 von 1.008 Titeln suchen anders, von Hand durchgesehen.
- Mac (Kopie, IMDb-Klon, ohne Netz): Zahl der neu gesuchten Werke (query_noise_v06330), neue Treffer von Hand gegenprüfen (richtig/falsch), nichts verlässt identified/matched.
- Nicht ausgeführt: Suche mit Netz (TMDB/TVDB), Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.329 – Hinweis sichtbar, heal_topics abgebaut (9. Dezember 2026)
- Cloud: betroffene Module (test_v06328, test_erkennung_lernreihen, test_v0601_routing), volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac: Gegenprobe wie in BEFUND-06328 mit gesetztem Speicherhinweis (externes Downloadlaufwerk fehlt): Hinweis steht in der Statuszeile. Update-Kopie: kein Hinweis, Zahlen unverändert.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.328 – Einmal-Läufe abgebaut, erster Teil (9. Dezember 2026)
- Cloud: test_v06328, volle Suite, Node-Tests, Klicktest Chromium (click_all).
- Mac (Kopie Stand 0.6.207 oder neuer): Update startet ohne Hinweis, Ereignis legacy_database fehlt, Zahlen identified/review unverändert zum Start mit 0.6.327. Frische Installation: kein Hinweis, auch nicht beim zweiten Start mit Werken. Gegenprobe an einer Kopie, der die Merker episode_queue_recheck_v0641/truncated_notes_v06121 entfernt wurden: Hinweis erscheint, Werke unverändert.
- Mac, Senderzählung: Vorschau gegen 1.290/117 aus BEFUND-06327 (erwartet rund 1.440: die 15 falsch offenen Sendungen kommen zurück, ohne ihre Hörfassungen); die 4 richtigen bleiben offen; keine doppelten Nummern.
- Nicht ausgeführt: echtes Gerät mit Stand vor 0.6.121 (keines bekannt), Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.327 – Senderzählung: Sammelreihen und Fassungen (9. Dezember 2026)
- Cloud: test_v06325, volle Suite, Node-Tests, Klicktests Chromium (click_all, sender_count).
- Mac (Kopie): Vorschau-Zahl gegen 1.492 (erwartet rund 1.450: ohne Astrid Lindgren 19, Guetnachtgschichtli 13, 9 Fassungen); welche Sendungen fallen NEU heraus (Liste – falsch herausgefallene melden); Kick It Like Trudi/Stubete ohne doppelte Nummern; Rücknahme exakt.
- Doppelte Anbieter-Einträge (H1 aus BEFUND-06326): an den gespeicherten Vorschlägen der 177 Werke nachrechnen – Küchen der Welt wird entschieden, Doctor Who/The Deal bleiben offen; mit Netz nur nach Björns Ja.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.326 – doppelte Einträge eines Anbieters (9. Dezember 2026)
- Cloud: test_v06326, volle Suite, Node-Tests, Klicktest Chromium.
- Mac (Kopie, mit Netz zu TVDB/TMDB nötig – sonst nicht bewertbar): Ereignis catalog_duplicate_provider_requeued (Zahl, welche Sendungen); nach der Suche: „Küchen der Welt“-Folgen erkannt über TMDB 287363 mit Staffel/Folge; 20 von Hand (Folgentitel = TMDB-Folge?); andere betroffene Sendungen einzeln ansehen (sind die doppelten Einträge wirklich dieselbe Sendung?).
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.325 – Senderzählung als Schalter (9. Dezember 2026)
- Cloud: test_v06325, volle Suite, Node-Tests, Klicktests Chromium.
- Mac (Kopie): Schalter ist aus und bleibt beim Update aus, ohne Schalter keine Änderung; „Vorschau zeigen“ – Zahl gegen PROBE-06325 (erwartet deutlich unter 2.307: nur „prüfen“, ohne die vier Fehlmuster und kleine Sendungen); Schalter an → Stundenlauf legt ab; 30 abgelegte Folgen von Hand (Zählung = Sendertitel?), Forum/Jahresrückblick/Sport/DOK/SRF school bleiben offen; Rücknahme stellt den Stand genau wieder her; Folgensuche ohne Schleife.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.324 – Median-Laufzeit für Serien über die Senderseite, Archive.org L3/L4 (9. Dezember 2026)
- Cloud: test_v06324, test_archive_probe_queue_l4, volle Suite, Node-Tests, Klicktests Chromium (click_all, archive_fix).
- Mac (Kopie): HUNDERTZEHN – Nachtrag und (auf einer Kopie ohne Merker sender_series_recheck_v06320) Nachprüfung kommen zum selben Urteil, kein Zurücknehmen-und-wieder-Füllen; Archive.org: Spurprüfungs-Schalter bleibt aus, Anime-Themensuche wird pausiert angelegt, Neuberechnung nach PARSE_VERSION p4.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.323 – Doppeltitel Original/Übersetzung (9. Dezember 2026)
- Cloud: test_v06323, volle Suite, Node-Tests, Klicktest Chromium.
- Mac (Kopie + IMDb-Archiv als Klon): Ereignis catalog_query_noise_requeued rules=v06323 (Zahl); alle Werke mit reason „Originaltitel und zweiter Titel …“ auflisten und JEDEN von Hand gegenprüfen (Erwartung: Amur senza fin, I see the sun, Trębaczka/Practice = Å Øve, Die Welt braucht mehr Zauberer; kein Treffer bei Reihenfilmen).
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.322 – sichere Film-Zusätze im Suchtitel, Archive.org-Zuordnung von Hand (9. Dezember 2026)
- Cloud: test_v06322, test_archive_assign_l1_l2, volle Suite, Node-Tests, Klicktests Chromium (click_all, archive_fix).
- Mac (Kopie + IMDb-Archiv als Klon): Ereignis catalog_query_noise_requeued (rules v06322) – wie viele Werke; nach dem Durchlauf: wie viele davon erkannt, und JEDEN neuen Treffer von Hand gegenprüfen (Erwartung aus der Probe: Alma & Oskar, Mutter muss weg, Hüftkreisen mit Nancy, Edgar Wallace, Erde, Endlich Tacheles …; kein Treffer bei Maria Wern/Dänemark-Krimi/Legenden/Schule am Meer). Archive.org: „Zuordnung korrigieren“, Neuberechnung nach PARSE_VERSION.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.321 – Magazin-Schutz, Filmjahr hinter Vermerk, TVDB „Musical“, Verdachtsliste (9. Dezember 2026)
- Cloud: test_v06321, volle Suite, Node-Tests, Klicktests Chromium.
- Mac (Kopie): neue „nano“-Ausgabe bleibt ohne TMDB 205001; Quarks/Einstein mit ihrer echten Reihe (Sachgenre) weiter erkannt – Gegenprobe, ob eine richtige Magazin-Kennung verloren geht; „prüfen“-Filme mit Jahr hinter Sprachvermerk vorher/nachher zählen; nach einem db_episodes-Lauf Liste identity_suspects von Hand prüfen (wie viele sind wirklich fremde Reihen?).
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.320 – Serien-Genres über die Senderseite genauer, archive_core (8./9. Dezember 2026)
- Cloud: test_v06320, volle Suite, Node-Tests, Klicktests Chromium.
- Mac (Kopie mit Stand 0.6.318 bzw. 0.6.319): Ereignis catalog_sender_series_recheck – welche Reihen verlieren das Genre (Liste; erwartet Verschollen, Das Phantom, ANGST, Hookline, evtl. vince/Die Pilgerin), Kontrovers/Umschau/Nordseereport behalten es; Marple/Poirot bekommen es im selben Lauf; zweiter Start: kein weiterer Lauf. Archive.org-Reiter und „Fassungen prüfen“ (PR #116).
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echtes Netz.

## 0.6.319 – Film-Teile, Namens-Vorschau, Wiederholen-Hinweis, Quote nach Folgenliste (8. Dezember 2026)
- Cloud: test_v06319, volle Suite, Node-Tests, Klicktests Chromium.
- Mac (Kopien): Neu-Lesen – die 8 Filme aus BEFUND-06317 H1 jetzt je eine Kachel mit Teilen, Titel ohne „CD2“/Kürzel; keine Datei, deren Titel zu Recht „Teil n“ trägt, verliert ihn; keine fremden Dateien als Teile verbunden. Namens-Vorschau: die 12 Fälle aus H2 nicht mehr übergangen, „Peter Pan und Wendy“ weiter übergangen. Quote: Zahl „Einzelbeiträge ohne Folgenliste“ je Sender plausibel?
- Mac, Serien über Senderseite: „Agatha Christies Marple“ jetzt mit Genre? Liste der Treffer erneut (vor allem Ein-Wort-Namen: welche fallen weg, sind die vier fraglichen dabei?). Die vier fraglichen aus 0.6.318 tragen ihr Genre im Bestand noch – Liste der Werke mit sender_series_ref, deren Reihe jetzt nicht mehr bestätigt würde, für eine Rücknahme.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS, echter 403-Fall.

## 0.6.318 – Erkennungsquote nur für zuordenbare Titel (8. Dezember 2026)
- Cloud: test_v06318, quota.cjs (Chromium), Laufzeit an synthetischem Katalog mit 686.000 Werken (8 s), volle Suite, Node-Tests.
- Mac (Kopie von catalog.db und lokal.sqlite3): Zahlen der Quote an Björns Bestand (lokal, Mediatheken, je Sender), Dauer der Zählung, Stichprobe „nicht gezählt“ (stehen dort Spielfilme/Serien, die zuordenbar wären?) und der Arbeitsliste (sind das wirklich fiktionale Reihen?).
- Mac, Filmreihen-Genre: wie viele Filme bekommen ein Genre, Liste der Reihen mit Genre zur Sichtprüfung (stimmt jedes?), „Die Toten am Meer – Tod an der Klippe“ danach mit Genre? Vorher prüfen, ob TMDB 1384484 selbst ein Genre nennt.
- Mac, Serien über Senderseite: wie viele Reihen/Folgen sind betroffen (Anbieter ARD/ZDF Mediathek, ohne Genre), wie viele bekommen ein Genre; Liste Reihe → IMDb-Reihe zur Sichtprüfung (jede richtig?); „Agatha Christies Marple“ danach mit Genre und Beschreibung? Dauer des Laufs.
- Nicht ausgeführt: Firefox/WebKit (CI), Windows, Linux-Desktop, NAS.

## 0.6.317 – Film-Teile mit Folgen-NFO, Hinweise 1–4 zur Namens-Vorschau (8. Dezember 2026)
- Cloud: test_v06317, test_v06316, test_v06315, lokal_tidy.cjs, volle Suite, Node-Tests.
- Mac (Kopien, NAS nur lesend, Björns Ja): Neu-Lesen – wechseln genau die Teil-1-Dateien der Sammelserien (erwartet um 15) von Folge zu Film, keine anderen; Teile als eine Kachel. Vorschau am echten Bestand: Zahl der Vorschläge (vorher 2.086), Zahl „nur Schreibweise“, neue Übergangen-Gründe mit Stichprobe (trifft „Dateiname passt nicht sicher zur NFO-Kennung“ zu viele richtige?), Dauer. Anpassen/Rücknahme an Kopien wie bei 0.6.316, dazu „NFO berichtigen“ → Zuordnung bleibt.
- Nicht ausgeführt: SMB-Schreiben, Windows, Linux-Desktop, NAS im Betrieb.

## 0.6.316 – Namen, Ordner und NFO erkannter Filme nach Vorschau und Klick (8. Dezember 2026)
- Cloud: test_v06316 (Vorschau ändert nichts, nur sichere Kennung, Teile/Fassungen/Folgen übergangen, Anpassen + Rücknahme stellen den Dateibaum Byte für Byte wieder her, Verlauf zieht um, Rückrollen bei Fehler), tests/browser/lokal_tidy.cjs (Chromium), volle Suite, Node-Tests.
- Mac (nur an einer Kopie: eigener Datenordner, Kopie von lokal.sqlite3, Testordner mit Kopien weniger Dateien – nicht am Archiv; Björns Ja): Vorschau am echten Bestand lesen (Zahl der Vorschläge, Stichprobe der Zielnamen, Dauer auf der Netzfreigabe), Anpassen und Rücknahme an den Kopien auf APFS und auf einer SMB-Freigabe (Umlaute NFD/NFC, Groß-/Kleinschreibung).
- Nicht ausgeführt: Windows, Linux-Desktop, NAS-Pakete im Betrieb.

## 0.6.315 – Teile lokaler Folgen, Gruppenkürzel, NS3/L4b (8. Dezember 2026)
- Cloud: test_v06315, test_v06298/06308/06309 (Netzfreigaben), volle Suite, Node-Tests, Klicktests.
- Mac (Kopie von lokal.sqlite3 + Archiv lesend, Björns Ja): Vorschau – welche Dateien wechseln von Film zu Folge (erwartet die 15 aus der Probe, keine weiteren), Dauer des einmaligen Neu-Lesens (DESCRIBE_VERSION), Chinese Ghost Story; Netzfreigabe: Protokoll netshare_ensure mit keychain-Feld bei gesperrtem Mac.

## 0.6.314 – Sendermetadaten an, Live-TV-Untertitel aus (8. Dezember 2026)
- Cloud: test_v06314 (HolderConflictLoop mit 0.6.313 rot: 50 statt 1 Prüfung), live_subtitles.cjs (mit 0.6.313 rot), player_tracks.cjs, volle Suite, Node-Tests, Klicktests.
- Mac zuerst: Kopie des M4-Datenordners mit 0.6.313-Stand (nach Trennlauf) unter 0.6.314 starten, 10 min: catalog_episode_merge_blocked je Folge höchstens 1×, episode_queue last_outcome holder_conflict mit next_try +30 T, keine Dauerlast.
- Mac: Update von 0.6.313 an einer Kopie – Einstellung „Direkte Sendermetadaten“ danach an (vorher aus gespeichert), einmal ausschalten + Neustart bleibt aus; Live-TV ARD/ZDF/3sat mit Untertitelspur startet ohne Untertitel, Auswahl „Deutsch“ wirkt, Einstellung an → Sender-Vorgabe; Folgenquelle ZDF-Sendungsseiten im Diagnoseprotokoll.

## 0.6.313 – Live-TV zwei Zeilen je Gruppe, Netzkino-Hinweis (8. Dezember 2026)
- Cloud: live_tv_rows.cjs, netzkino_sitemap_note.cjs, epg_live.cjs, test_v06313, volle Suite, Node-Tests, Klicktests.
- Mac: Live-TV mit echter Senderliste ansehen (Gruppen zwei Zeilen, Alle anzeigen, Suche/Gruppe/Favoriten vollständig, Fenster schmal/breit); Netzkino-Seite zeigt den Sitemap-Hinweis.

## 0.6.312 – SRF-Alias fernsehserien.de, Netzkino-Sitemap-Gründe (8. Dezember 2026)
- Cloud: test_v06312, test_v0532_netzkino_sitemap, test_netzkino_kit_catalog_sync, volle Suite, Node-Tests, Klicktests, lokal_twin.cjs.
- Mac: probe_06313_fs_sendungen.py mit Checkout 0.6.312 (Urteil jetzt), Netzkino-Abgleich in der App (Status zeigt html_statt_sitemap/sitemap_ohne_filme, Titelzahl unverändert).

## 0.6.311 – Zwillings-Hinweis über alle Fassungen (8. Dezember 2026)
- Cloud: test_v06311 (2012 mit Fassungen 151,4/158 min markiert, Remakes mit Fassungen nicht, Stützung über zweite Fassung), test_v06310, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06310_zwillinge.py mit Checkout 0.6.311 an Kopie (erwartet 7 Paare, nur „2012“ tmdb:124082 markiert).

## 0.6.310 – Zwillingskacheln mit falscher NFO (8. Dezember 2026)
- Cloud: test_v06310 (2012 markiert, Remakes mit anderer Laufzeit nicht, beide gestützt nicht, Teile/kurze nicht, vorhandener Hinweis bleibt), volle Suite, Node-Tests, Klicktests.
- Mac: probe_06310_zwillinge.py mit Checkout 0.6.310 an Kopie des Datenordners (M4 und, wenn möglich, Air): Zahl der Hinweise, „2012“ markiert, keine Fehlhinweise bei echten verschiedenen Filmen.

## 0.6.309 – Trennlauf Sendungskennung/Folgentitel, Anmeldeversuche begrenzt (8. Dezember 2026)
- Cloud: test_v06309, test_v06308, test_v06306, test_v06298, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06306_trennlauf.py mit Checkout 0.6.309 an Kopie (8 Werke, show_key der neuen Werke = Ursprungswerk, Folgentitel lesbar).

## 0.6.308 – Netzfreigaben nach Netzwechsel, Platzabfrage mit Zeitlimit (8. Dezember 2026)
- Cloud: test_v06308 (Übergang nach Ausfall, normale Pause ohne Ausfall, Begrenzung, Meldung/Schlüsselbund im Protokoll, Permission denied, Lokal-Status, hängende Platzabfrage), test_v06298, test_v06214, volle Suite, Node-Tests, Klicktests.
- Mac/M4 (nur mit Björns Netz): nach Netzunterbrechung Verlauf netshare_ensure (messages, keychain); /api/state antwortet bei hängender Freigabe in < 6 s; „Lokale Medien“ zeigt Ordner der fehlenden Freigabe als nicht erreichbar.

## 0.6.307 – Schlüssel ohne Leerzeichen enger (8. Dezember 2026)
- Cloud: test_v06307, test_v06303–06306, test_v06298, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06306_trennlauf.py mit Checkout 0.6.307 an Kopie (8 trennbar); Sperre/Ertrag mit probe_06292 gegen 0.6.304 (Datums-/Ukrainekrieg-Paare nicht mehr gleich).

## 0.6.306 – Trennlauf gemischter Folgen-Werke (8. Dezember 2026)
- Cloud: test_v06306 (Plan trennbar/unklar, Trennung einmalig, neue Werke in der Folgensuche, Sperre gegen Rückkehr, Sicherung, Rücknahme, Lauf in der Nachstart-Wartung), volle Suite, Node-Tests, Klicktests; probe_06306 an synthetischer DB.
- Mac: probe_06306_trennlauf.py mit Checkout 0.6.306 an Kopie – genau die 8 sicheren Werke getrennt, neue Werke offen und fällig, Sperre hält sie auseinander, Rücknahme stellt den Stand her.

## 0.6.305 – Apostroph-Schreibweisen (8. Dezember 2026)
- Cloud: test_v06305, test_v06304, test_v06303, test_v06298, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06292 mit 0.6.305 an Kopie (Die Borger S1E3, SommerLacher S2E1 nicht mehr gesperrt, sonst gleich 0.6.304); probe_06302 (weiter 8 trennbar).

## 0.6.304 – Teilnummern, Schreibweisen, Netzfehler (8. Dezember 2026)
- Cloud: test_v06304 (Teil 1/2, &/und, Apostroph, Daheim in den Bergen, Wiederholung/Überspringen/Abbruch bei Netzfehlern), test_v06303, test_v06298, test_v06294, test_v06282, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06302_trennung_vorschau.py mit Checkout 0.6.304 an Kopie (Eisenbahn-Romantik ×2, Fertig lustig, Daheim in den Bergen nicht mehr „trennbar“, Bergdoktor S16E4 „unklar“); Sperre mit probe_06292 (Lauf sollte bei einzelnen Netzfehlern durchlaufen).

## 0.6.303 – Titelgleichheit Sperre/Vorschau (8. Dezember 2026)
- Cloud: test_v06303 (Paare aus BEFUND-06302, Jahres-Staffel, Pausengrund), test_v06298, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06302_trennung_vorschau.py Stand 2 mit Checkout 0.6.303 an Kopie (Stichprobe „trennbar“ auf Fehltrennungen prüfen); Sperre: probe_06296/probe_06292 mit 0.6.303 (keine neuen Fehlsperren, keine neuen Zusammenführungen verschiedener Folgen).

## 0.6.302 – Sendernummer für alle Kennungen (8. Dezember 2026)
- Cloud: test_v06298 SenderNumber (TVDB-Fall gegen 0.6.301 rot), test_v06279_fs, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06295_fs_auswahl.py mit Checkout 0.6.302 (Ertrag wie 0.6.298 außer Siebenstein; Zahl „Sendernummer weicht ab“); probe_06302_trennung_vorschau.py an Kopie (nur Vorschau für Björn).

## 0.6.301 – Titelseite geteilte Fassung (8. Dezember 2026)
- Cloud: test_v06300 (TitlePage gegen 0.6.300 rot), volle Suite, Node-Tests, Klicktests.
- Mac: Titelseite „Ab in den Knast“ im Browser (Knopf „Diese Fassung (Teil 1 von 2)“, „3 Dateien in 2 Fassungen“, Abzeichen „⧉ 3 Dateien“); Abspielen nur mit Björns Ja.

## 0.6.300 – Lokale Mehrfachkacheln (8. Dezember 2026)
- Cloud: test_v06300 (gegen 0.6.299 rot), test_v06261/06273 (Mac-Muster D1), test_v06298 (Pause), volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06279_lokal_doppel.py Stand 2 mit Checkout 0.6.300 an Kopie M4: Ab in den Knast 1 Kachel/2 Fassungen, Mad Max ×3 je 1, Ewoks 1, die 17 Neuverfilmungen weiter getrennt; Titelseite Ab in den Knast „Diese Fassung (Teil 1 von 2)“ im Browser.

## 0.6.299 – Netzfreigaben-Pause, Diagnose-Export (8. Dezember 2026)
- Cloud: test_v06298 (AuthPause, Redaction, OldLogLines; gegen 0.6.298 rot), test_v06214/06239/06240, test_diagnostics/06260/06279_privacy, volle Suite, Node-Tests, Klicktests.
- Mac: Diagnose-Export ansehen (by_provider lesbar, keine Dateinamen); Netzfreigabe-Pause nur mit Björns echtem NAS prüfbar – nicht ohne sein Ja.

## 0.6.298 – Sperre gemischter Folgen in der Erkennung, fernsehserien.de-Auswahl (8. Dezember 2026)
- Cloud: test_v06298 (Titelpaare, Sperre in save_metadata und store_outcome, gleiche Folge/Halter ohne Titel/manuell weiter zusammen, „&“, Auswahl „ohne Treffer“, Sendernummer bei IMDb; gegen 0.6.297 rot), volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): Erkennungslauf an frischer Kopie (--imdb) und Ereignisse catalog_episode_merge_blocked zählen/gegenlesen (blockt sie echte gleiche Folgen?); probe_06296_gemischte_werke.py Stand 3 mit Checkout 0.6.298 (Fehlalarme weg?); probe_06295_fs_auswahl.py ohne --mit-unresolved (neue Auswahl, Ertrag je Sendung, Grund „Sendernummer weicht ab“).

## 0.6.297 – Fassungszusatz nach Sendernummer (8. Dezember 2026)
- Cloud: test_v06297 (leere Klammern, Strich-Zusatz, Halter gleich, Titeltreffer; gegen 0.6.296 rot), test_v0628x/0629x, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): wie 0.6.296 (probe_06292_position.py alle Anbieter + Gegenlesen gemischter Werke) – Tiere bis unters Dach/Pfefferkörner wieder wie 0.6.293, 0 neu gemischt.

## 0.6.296 – Halter-Prüfung auch bei „work_identified“ (8. Dezember 2026)
- Cloud: test_v06296 (andere Folge nicht zusammengeführt, Umzug des Ziels gefolgt, gleiche Folge weiter zusammen; gegen 0.6.295 rot), test_v0628x/0629x, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06292_position.py (alle Anbieter, --sendungen 800) mit Checkout 0.6.296 an frischer Kopie (--imdb) und Gegenlesen gemischter Werke: 0 neu gemischte Werke (Werkel-Ferkel, Rudis Rasselbande, Watzmann ermittelt), Panda-Zusammenführungen derselben Folge bleiben; Rest wie 0.6.294; danach probe_06295_fs_auswahl.py.

## 0.6.295 – Untertitel-Name fernsehserien.de (8. Dezember 2026)
- Cloud: test_v06295 (Paare, Richtung, Sender/Jahre Pflicht), test_v06265/06279/06281/06282, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06295_fs_auswahl.py mit Checkout 0.6.295 an frischer Kopie (--imdb, --sendungen 40, ggf. --ab 40) – fs1_namensregel: angenommene Paare gegenlesen (gleiche Sendung?), Bestätigungen dieser Sendungen stichprobenartig; Merkmale je Sendung für FS2.

## 0.6.294 – BEFUND-06293 H1–H3 (8. Dezember 2026)
- Cloud: test_v06294 (fremder Halter sperrt, gleicher/ohne Titel nicht; 404 läuft weiter, 429 beendet; Platzhalter/Klammerzusatz sperrt nicht; gegen 0.6.293 rot), test_v0628x/0629x, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06292_position.py (alle Anbieter, --sendungen 800) und probe_06293_imdb_unresolved.py mit Checkout 0.6.294 an frischer Kopie (--imdb) plus Gegenlesen: 0 gemischte Werke neu, kein Abbruch bei TVDB 464299, Checkpoint/Zoom/Pirate Academy/Robin Hood Zugewinn, Zugewinn sonst wie 0.6.293.

## 0.6.293 – IMDb „unresolved“ über TMDB (8. Dezember 2026)
- Cloud: test_v06293 (unresolved bestätigt, IMDb andere Nummer sperrt, gleiche Nummer zusätzlich/ohne Nummer sperrt nicht, Halter-Fälle; gegen 0.6.292 rot), test_v0628x/0629x, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06292_position.py (alle Anbieter) bzw. probe_06293_imdb_unresolved.py mit Checkout 0.6.293 an frischer Kopie (--imdb) – Zugewinn ~2.300, 0 Widersprüche zur IMDb-Zählung, „andere Folge unter dieser Nummer“ kleiner (Tiere bis unters Dach/ECHT/Pfefferkörner/Checkpoint/Zoom), Inga Lindström S15E4 nachsehen.

## 0.6.292 – Position im ersten Lauf (8. Dezember 2026)
- Cloud: test_v06292 (ein Lauf bestätigt „Folge N“ und Position, zwei „Folge N“-Treffer reichen nicht; gegen 0.6.291 rot), test_v06291, test_v0628x/0629x, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06292_position.py mit Checkout 0.6.292 an frischer Kopie ohne frühere db_episodes-Bestätigungen (--imdb) – Panda ~212 über Position im ERSTEN Lauf, keine andere Sendung in „sendungen_mit_position“.

## 0.6.291 – fortlaufende Position (8. Dezember 2026)
- Cloud: test_v06291 (Position, Staffel 51/0 ausgenommen, ≥ 3 passende nötig, eine Abweichung sperrt, Laufzeit), test_v0628x/0629x, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06282_db_folgen.py oder probe_06291_laufnummer.py mit Checkout 0.6.291 an Kopie (--imdb) – Panda ~216 neu bestätigt, Stichprobe Staffel/Folge („(#N)“ im Listentitel, Erstausstrahlung steigend), keine andere Reihe betroffen.

## 0.6.290 – mehrere Fassungszusätze (8. Dezember 2026)
- Cloud: test_v06290, test_v0628x/06290, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac: probe_06288_konflikte.py mit Checkout 0.6.290 – „Angebote im Werk mit verschiedenen Folgentiteln“ nur noch ZDF.reportage, Unter unserem Himmel 2022/36 bestätigt.

## 0.6.289 – gemischte Angebote (8. Dezember 2026)
- Cloud: test_v06289 (fremder Titel/andere Folge blockt, Fassung und Angebot ohne Folgentitel nicht), test_v0628x, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06288_konflikte.py mit Checkout 0.6.289 an Kopie (--imdb) – bestätigt gegen 5.772 (0.6.288), Zahl „Angebote im Werk mit verschiedenen Folgentiteln“ und Beispiele (ZDF.reportage, Terra X Lesch & Co sollen dazugehören, keine echten Fassungen).

## 0.6.288 – Fassungen derselben Folge (7. Dezember 2026)
- Cloud: test_v06288 (Fassung, Vorsatz, andere Sprache/Titel/Nummer bleiben Konflikt; DB-Lauf), test_v0628x, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06288_konflikte.py mit Checkout 0.6.288 an Kopie (--imdb, --beispiele 200) – „andere Folge unter dieser Nummer“ 179 → ~11 (Simon, Terra X Lesch & Co, In aller Freundschaft), neue Bestätigungen zusammengeführt mit dem Halter (eine Kachel/Folge, Fassungen als Angebote).

## 0.6.287 – Folgentitel nur Nummer (7. Dezember 2026)
- Cloud: test_v06287 (Treffer, Episode N, nicht in Liste, mehrdeutig, Nummer mehrfach, „Folge 12“ unverändert; DB-Lauf mit Laufzeitprüfung), test_v0628x, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): probe_06282_db_folgen.py bzw. probe_06287_folgen_gruende.py mit Checkout 0.6.287 an Kopie (--imdb-Klon): neue Schloss-Einstein-Bestätigungen gegenlesen (Staffel/Folge laut Sender/fernsehserien.de), Zahl „kein eigener Folgentitel“ gegen 347, je-Sendung-Zählung für „Titel nicht im Episodenführer“.

## 0.6.286 – Status nach Rücknahme (7. Dezember 2026)
- Cloud: test_v06286, test_v0628x, volle Suite, Node-Tests, Klicktests.
- Mac: Rücknahme an Kopie – Einstellungszeile zeigt direkt danach „jetzt 0 Werke“; probe_06286_folgen_gruende.py an Kopie (--imdb-Klon) für die nächste Runde.

## 0.6.285 – LD1b, N2b (7. Dezember 2026)
- Cloud: test_v06285 (ein Teil mit Kennung: CD1/CD2 eine Kachel in beiden Richtungen; anderes Jahr/Titel/Ordner, zweite Kennung im Ordner, Datei ohne Teilnummer bleiben getrennt; Übersicht bei 1 fälligen Eintrag), test_v06279_lokal, test_v06261, volle Suite, Node-Tests, Klicktests.
- Mac (Vorschau vor Ausgabe): werkzeuge/probe_06279_lokal_doppel.py mit Checkout 0.6.285 an Kopie (Air-Stand, Wörter „firefox rookie“, dann ohne Wörter) – Kachelzahl gegen 0.6.284, keine neue Zusammenlegung verschiedener Filme; Diagnose-Export zeigt episode_queue_waiting.

## 0.6.284 – BEFUND-06283 H1/H2 (7. Dezember 2026)
- Cloud: test_v06284 (Vorpremiere nur mit bestätigter Staffel und ≤ 60 Tage, Grenze, versetzte Staffel bleibt offen; Testlauf zählt Vorpremieren; works_now = zurückzunehmende Werke, auch nach Mehrfachzählung; scan_progress), test_v0628x, test_v06279*, volle Suite, Node-Tests, Klicktests.
- Mac: Kopie mit fs-Lauf – neue Vorpremieren-Bestätigungen (Grund „Vorpremiere …“) einzeln gegenlesen, „Angebot vor der Erstausstrahlung“ gegen 95 (0.6.283); Rückfrage db-Rücknahme nennt dieselbe Zahl wie „undone“.

## 0.6.283 – N1/N2, Rücknahme db_episodes (7. Dezember 2026)
- Cloud: test_v06283 (fortlaufende Nummer, Sonderfolgen ohne Zählung, mehrfach vergebene Nummer, Rücknahme mit Frist, Erkennungs-Bestätigungen bleiben), test_v06282, test_v06281_fs_trial, test_v06279_fs, volle Suite, Node-Tests, Klicktests.
- Mac: Kopie mit fs- und db-Lauf – Zahl „Nummer im Titel weicht ab“ (vorher 700) und neue Bestätigungen gegenlesen (Tiere bis unters Dach, Pfefferkörner; Dschungelbuch bleibt abgelehnt); PUR+ S9E35 nicht bestätigt; Rücknahme-Knopf db_episodes an Kopie.

## 0.6.282 – H1–H4, TVDB/TMDB-Folgenlisten (7. Dezember 2026)
- Cloud: test_v06282 (Schreibweisen, Nummer-Abweichung, mehrdeutig; db_episodes: eindeutig/Laufzeit/kein eigener Titel/Konflikt/unvollständige Liste/Anbieterfehler/Schalter/Schlüssel/Tagesgrenze/Frist; Oberfläche; H4), volle Suite, Node-Tests, Klicktests.
- Mac: probe_06282_db_folgen.py an Kopie mit --imdb-Klon (Beispiele gegenlesen: Fehlzuordnungen?); Update beide Wege, Ereignis db_episodes je Stunde, Anzeige unter Einstellungen; fs-Testlauf mit H1 (Die Wilden Kerle), Rückfrage beim Beenden.

## 0.6.281 – fernsehserien.de-Folgen als Testlauf (7. Dezember 2026)
- Cloud: test_v06281_fs_trial (Standard an, Hauptschalter, Messung ohne Titel, Sendung ohne Führer, fs_before + Rücknahme ohne erneuten Abruf), test_v06279_fs, volle Suite, Node-Tests, Klicktests.
- Mac: nach Update an Kopie mit Netz – Ereignis fs_episodes je Stunde, Einstellungen zeigen Testlauf-Zeile, Stichprobe bestätigter Folgen gegen fernsehserien.de/Mediathek (Fehlzuordnungen?); Rücknahme-Knopf an Kopie (Zahl zurück = works_now); probe_06281_folgenquellen.py --netz an Kopie (TVDB/TMDB- und ARD/ZDF-Zugewinn).

## 0.6.280 – H1–H3, Y2, P1 (7. Dezember 2026)
- Cloud: test_v06280 (Langfassung/Kürzung im Text, ⚠ am Cover, TVDB nicht sendung_only, einmalige Rückholung, deutsche Systemmeldungen), test_v06280_y2 (Schwelle, Stufen 6/12 h, Ablauf 24 h, Neustart, Zurücksetzen, Protokoll-Verdichtung), volle Suite, Node-Tests, Klicktests.
- Mac: Kachel/Titelseite „Die zwei Türme“ (Text „andere Fassung“, ⚠ am Cover); Folgen-Warteschlange: „Die WG“ nach Update nicht mehr sendung_only (episode_queue_heal-Ereignis); Abo-Bereich bei YouTube-Sperre (seit/bis, tools/youtube-bot.json); Zahl der catalog_topic_majority_kept-Zeilen; Rückfall Kacheln/Doppel wie 0.6.279.

## 0.6.279 – Folgen-Warteschlange, Diagnose-Befunde, Teile ohne Kennung (3. Dezember 2026)
- Cloud: test_v06279 (Ruhezustände, no_offer: Parken/Rückkehr/Import/ingest, bind, token_ok), test_v06279_fs (Regel, Wiederholung mit Staffelbeleg, Versatz Bergdoktor, Ablauf, Tagesgrenze), test_v06279_privacy (keine Dateinamen in Zustand/Ereignis), test_v06279_lokal (CD1/CD2 ohne Kennung, Laufzeit gegen Kennung, YouTube 403), volle Suite, Node-Tests, Klicktests.
- Mac: Diagnose nach dem Update – Folgen-Warteschlange total − waiting ≈ 0 nach dem Import, status.json ohne Dateinamen; probe_06279_lokal_doppel.py an Kopie (LD1 Firefox & Co. eine Kachel, LD3 Star Wars Ursache); Titelseite eines Films mit LD2-Hinweis (Susi und Strolch/101 Dalmatiner) ansehen, „NFO prüfen“; fs_episodes bleibt aus.

## 0.6.278 – Aufräumen D9/D1/S4 (2. Dezember 2026)
- Cloud: test_v06278 (kein doppelter Fremdcode, Anbieter-Gerüst je Anbieter: set_auto/_run/_notify, Zahlenhelfer, DOCTYPE in TTML/MPD abgewiesen), volle Suite, Node-Tests, Klicktests.
- Mac: Suite; Anbieterseite einmal öffnen (Automatik an/aus bei 2 Anbietern an Kopie); Internet Archive „Fassungen prüfen“ (media_probe aus vendor/archivemedia).

## 0.6.277 – P1 Informationssender, kompakte Statuszeile (2. Dezember 2026)
- Cloud: test_v06277 (ORF-Kurzspot ignoriert, Rücknahme; drei lange Fremdfolgen heben Schutz auf; 95 % genügt; nur Kurzangebote), test_v06276, cards_unify.cjs (abgeschnittene Zustandszeile, Gegenprobe ohne CSS rot), volle Suite, Node-Tests, Klicktests.
- Mac: probe_06276_infosender.py erneut (taken_back_works > 0, „Alles, was Recht ist“ ohne Drama/Komödie, die 11 übrigen Reihen unverändert); Weiterschauen kompakt ansehen; probe_06277_mischkacheln.py an Kopie (Zahlen A–D, Kontrollkacheln).

## 0.6.276 – Mac-Befund 0.6.275, Einlesen, Informationssender (2. Dezember 2026)
- Cloud: test_v06276, test_v06274, cards_unify.cjs (K1–K7), catalog_cards, click_all, volle Suite, Node-Tests.
- Mac: Karten-Bilder mit echten Daten (kompakt, hell, Abos ohne Bild, Archive), Shining/Dalmatiner-Text; probe_06276_einlesen.py zweimal (alte/neue NFO-Rückfragen, Zeiten); lokal_scan walk/read_seconds; probe_06276_infosender.py (was zurückgenommen wird); probe_06276_panorama.py.

## 0.6.275 – Karten vereinheitlicht (2. Dezember 2026)
- Cloud: cards_unify.cjs (vier Ansichten, Bilder berichte/karten-06275 vorher-/nachher-), catalog_cards.cjs, click_all, lokal_versions/lokal_parts, volle Suite, Node-Tests.
- Mac: echte Merkliste/Weiterschauen, YouTube-Abos, Internet Archive an Kopie ansehen (Cover, Fortsetzen, Entfernen, Fassungen prüfen), Kartengröße kompakt/groß; Shining-Hinweis neutral.

## 0.6.274 – W1, Sendeformen, Laufzeit-Hinweis (2. Dezember 2026)
- Cloud: test_v06274 (Pause nach Neustart: Knopf und Hintergrundlauf fragen nicht; Deckel 1 Tag; paralleler Lauf stoppt; Miniserie/Seifenoper nicht auf Film, nur-Sendeform → ohne Genre, Rücknahme nur eigener Quelle; 101 Dalmatiner 79/103 min → Hinweis, Kachel unverändert; kleine Unterschiede und Schnittfassungen still), volle Suite, Node-, Klicktests.
- Mac (Kopie): nach 429 neu starten → keine Wikidata-Anfrage bis zur Uhrzeit; „Unter weißen Segeln“-Filme ohne Miniserie/Seifenoper; 101 Dalmatiner zeigt ⚠ an Kachel und Titelseite; probe_06273_doppel.py unverändert (Kacheln 1.879).

## 0.6.273 – Mängel BEFUND-06272, Titel-Normalisierung (2. Dezember 2026)
- Cloud: test_v06273 (alle 31 Kennungen der Mac-Probe als Soll/Ist, jede Datei genau einmal, keine Teile nebenbei; Reihenfolge egal; harte Gründe; Teilname ohne 240p/Kopie, Four Seasons bleibt Teilname; NFO-Randfälle; F1 mit abgeleitetem Genre; Film/Folge-Paar exakt, Laufzeit, andere Reihe, abgeleitetes Folgengenre nicht weiter; Titel-Normalisierung gegen alte Fassungen), volle Suite, Node-, Klicktests.
- Mac (Kopie): probe_06273_doppel.py erneut (Soll: Star Wars ×5, Eiskönigin, 101 Dalmatiner, Terminator 2/3 je eine Kachel; Barbie, Hobbit, Rio 2, Mad Max, Knast, Susi wie bisher; Teile-Kacheln 17); probe_06273_film_folge.py (Zahl der Paare, Stichprobe); NFO-Testsatz 26/26 wie 0.6.266; Genre-Knopf Filmseite sofort; Warteschlangen-Stelle Celebrate Culture.

## 0.6.272 – Wikidata-Pause auch für den Knopf (2. Dezember 2026)
- Cloud: test_v06271 (Pause: keine Anfrage bei drei Klicks, Text „nachgeholt“, Warteschlange vorn; Retry-After 7200 s), volle Suite, Node-, Klicktests.
- Mac: wie 0.6.271; zusätzlich bei 429 (falls auftritt) Text mit Uhrzeit und keine weiteren Abrufe im Netzwerkprotokoll.

## 0.6.271 – Genre gezielt nachschlagen (2. Dezember 2026)
- Cloud: test_v06271 (Wikidata trotz 30-Tage-Frist, ganze Reihe aus einer Folge, andere Reihe unberührt; fernsehserien.de falscher Sender bleibt offen, richtiger Sender ganze Reihe; 429 → „nicht erreichbar“ statt „kein Genre“; Schalter aus; Vorrang geöffneter Reihen in beiden Warteschlangen, Frist 7 Tage; HTTP-Weg), volle Suite, Node-, Klicktests.
- Mac (Kopie): Billy Kuckuck Titelseite → Knopf; Ergebnistext und Zahlen (Ereignis genre_now); falls Genre: alle Folgen und Werkkatalog „Ohne Genre“ zählt weniger; Zeit bis Antwort (< 60 s); zwei weitere Reihenfilme ohne Genre; Einstellungsfeld „Billy Kuckuck“.

## 0.6.270 – Ein ffprobe-Aufruf (2. Dezember 2026)
- Cloud: test_v06270, alle 970 Tests rund um ffprobe/Spuren/Encoder/Streaming, volle Suite, Node-, Klicktests.
- Mac: Filmseite Tonspuren (lokal, Freigabe), Download mit NFO-Spuren, Umwandlung eines Downloads, Wiedergabe mit Tonspurwahl – je einmal.

## 0.6.269 – Lokale Doppel D1, F1, Netzkino aufgeräumt (2. Dezember 2026)
- Cloud: test_v06269 (echte Dateimuster Star Wars/Frozen/Mad Max; getrennt: ohne NFO, Barbie, Terminator mit falscher Kennung, Four Seasons, CD1/CD2; fs-Reihenfolge; Swift/Route weg, Modulliste Pflicht; Abdeckung unbekannt), volle Suite, Node-, Klicktests.
- Mac: doppel-Probe an Kopie von lokal.sqlite3 (35 Gruppen: welche fallen zusammen, why der übrigen), Four Seasons 4 Teile, Teile-Kacheln unverändert; fernsehserien Reihenfolge (Celebrate in den ersten Läufen); Netzkino-Seite Abdeckungszeile.

## 0.6.268 – Geteilte Anbieterantworten absichern (2. Dezember 2026)
- Cloud: test_v06268 (Laufzeit je Angebot, Trailer erbt nichts, Folgenbestätigung nicht geteilt, Fehler/Pause nicht gespeichert, neuer Schlüssel, alte Einträge gezählt/entfernt, Heilung einmal verdrahtet), volle Suite, Node-, Klicktests.
- Mac: Probe probe_06268_referenzcache.py an Kopie vor dem Update (Zahlen), Ereignis reference_share_healed nach Start, Plattform-Zuordnungen (Netzkino, Pluto, JustWatch …) vorher/nachher nach einem Abgleichlauf.

## 0.6.267 – Kinderecke ohne Querscrollen, NFO an einer Stelle (2. Dezember 2026)
- Cloud: test_v06267, kids_corner.cjs mit Bildschirmfoto (zwei Zeilen, kein Überstand), volle Suite, Node-, Klicktests.
- Mac: Kinderecke am echten Bestand (543 Titel) in Chrome und Safari, Fensterbreite klein/groß, „Alle anzeigen“ je Reihe, iPad falls verfügbar; NFO-Ergänzung an Kopie (Spuren, .bak einmal).

## 0.6.266 – Startseite zwischenspeicherbar (1. Dezember 2026)
- Cloud: test_v06266 (gzip gleich Klartext, Seite no-store mit Sitzungszeichen und eingebetteten Skripten, einmal zusammengesetzt, nach Dateiänderung neu; Dateien ETag/304), volle Suite, Node-, Klicktests (Chromium lädt die komprimierte Seite).
- Mac: Chrome-Entwicklerwerkzeuge Netzwerk: „/“ übertragen ~240 KB, zweiter Aufruf style.css 304; Ladezeit Startseite vorher/nachher; Safari einmal öffnen; Kinderecke lädt.

## 0.6.265 – fernsehserien.de, lokale Fassungen mit Reihennamen (1. Dezember 2026)
- Cloud: test_v06265 (Seitenleser Reihe/Episodenführer an nachgebauten Seiten, Annahme nur mit Name+Sender+Jahren, Ersatz abgeleiteter Genres, Folgenangabe, Zwischenspeicher ohne zweiten Abruf, Sperre → Pause ohne Merker, Schalter; Reihenname vor dem Titel = eine Kachel, Barbie-Zusatz bleibt getrennt, Trenngrund für die Diagnose), volle Suite, Node-, Klicktests. fernsehserien.de ist aus der Cloud gesperrt – echte Abrufe nicht geprüft.
- Mac: echte Abrufe an Kopie (Celebrate Culture – Black SHEroes Genre + Folgen, Flohmarkt „prüfen“, Abstand ≥3 s, Zwischenspeicher, Schalter aus), Ereignis catalog_genres_fernsehserien (Zahlen, ersetzt, Stichproben); Imperium-Kachel am echten Archiv bzw. „why“ in der Doppel-Diagnose.

## 0.6.264 – Korrekturen Mac-Befund 0.6.263 (1. Dezember 2026)
- Cloud: test_v06264 (abgeleitetes Genre breitet sich nicht aus, Widerspruch Kennung/abgeleitet, Sammelthemen, eigene Quelle + Rücknahme; Folgen-Kennzeichen bleibt an der Folge, Sendungs-Kennzeichen für die Reihe; Vorrang ohne Wortliste; Filter-Listen verworfen), volle Suite, Node-, Klicktests.
- Mac: reihe_wenige_einhellig (Zahl, Stichproben; erwartet deutlich weniger als 2.002), Klassik ohne Kinder, Anna in den ersten Stunden, Filter = Baum direkt nach Nachtrag.

## 0.6.263 – Nacharbeit Mac-Befund 0.6.262 (1. Dezember 2026)
- Cloud: test_v06263 (Filter „Ohne Genre“/„einzelne Folgen“ mit 5.000-Folgen-Reihe < 2 s und gleich wie tree(); Celebrate Culture, widersprüchliche Folgen, Riesenreihe und Sammelthema bleiben offen; ARD-Reihenfolge; jahrloser IMDb-Eintrag), volle Suite, Node-, Klicktests.
- Mac: Filter „Ohne Genre“ Reihen erster Aufruf (Sekunden), Zahl reihe_wenige_einhellig mit Stichproben, „einzelne Folgen“ vorher/nachher (395), Celebrate Culture, Anna im ersten Lauf, How to Tatort.

## 0.6.262 – Genre-Rückfall Wikidata/ARD, Reihen-Genre für Folgen (1. Dezember 2026)
- Cloud: test_v06262 (Genre-Zuordnung nur bekannte, mehrdeutige Kennung, Abfrageform, Kandidaten/Eintragen/Merker, vorhandene Regie bleibt, gescheiterter Stapel nicht gemerkt; ARD-Felder, Reihe bekommt „Kinder“ einmal je Reihe, Kinderecke-Quelle abgeleitet, Stundenlimit ohne Merker; Reihenkennung mit Kurzbeitrag-Ausnahme), volle Suite, Node-, Klicktests. Wikidata und ARD sind aus der Cloud gesperrt – echte Abfragen nicht geprüft.
- Mac: Ereignisse catalog_genres_wikidata/catalog_genres_ard_kids an Kopie (Zahlen, Stichproben), Anna im Land der tausend Seen „Kinder“ + Zielgruppe, Billy Kuckuck Filmreihe/Wikipedia, Werkkatalog-Zahlen vorher/nachher.

## 0.6.261 – Teile eines Titels, „Ohne Genre“, Genre-Nachtrag sichtbar (1. Dezember 2026)
- Cloud: test_v06261 (Teile nummeriert/benannt/mit Fassungen/CD1-CD2, Zweifelsfälle getrennt, echtes Einlesen mit Titelseite und Weiterschauen; Kurzbeitrag ohne Erzählgenre, Kinderserie gleich lang mit Genre; Werkkatalog-Zählung und Filter; Status und Neuzählung; H1–H3), lokal_parts.cjs (Bildschirmfoto geprüft), lokal_unassigned.cjs, volle Suite, Node-, Klicktests.
- Mac: Four-Seasons-Kachel am echten Archiv (Kopie), Werkkatalog „Ohne Genre“ Filme/Reihen und „einzelne Folgen“ an Kopie von Björns Datenordner, Zahl kurzbeitrag_ohne_fiktion, H1-Fälle (Kopflos, Nobody) nach Einlesen.

## 0.6.260 – Lokal nur Eindeutiges online, NFO nur für Erkanntes (1. Dezember 2026)
- Cloud: test_v06260 (Regel mit Archiv-Attrappe, Kamera-/Datumsnamen, Privatvideo ohne Abfrage bis zum Klick, Ordner-Klick, Titelseiten-Klick, zugeordneter Titel bleibt, früherer Bericht bleibt erhalten, Freigabe weg mit Ordner; Download-/Archiv-NFO nur mit Kennung; G2, Kopfzeile, Reise; Export-Schwärzung), Klicktest „Nicht zugeordnet“, volle Suite, Node-, Klicktests.
- Mac: probe_06260_eindeutig.py an Kopie von Björns Datenordner mit IMDb-Archiv (zugeordnete ohne Verlust; Zahl „wird nicht zugeordnet“); 0.6.260 an Kopie: Gruppe „Nicht zugeordnet“, „Online suchen“ je Datei/Ordner, Download ohne Kennung ohne NFO, YouTube mit NFO; probe_06258_genres.py erneut (G2).

## 0.6.259 – Wertungs-Symbole, Genre G1/G2, Datenschutz-Rest (1. Dezember 2026)
- Cloud: test_v06259, test_v06258, rating_icons.cjs (Bildschirmfoto geprüft), volle Suite, Node-, Klicktests.
- Mac: Titelseite eines Films mit Wikidata-Wertungen (z. B. „Marvel's The Avengers“) in Chrome ansehen; probe_06258_genres.py erneut (keine Nicht-Genres in kopfzeile, keine Spielfilme unter „Filme, Dokus, Kabarett“); Ausschluss-Szenario: Schlüssel nicht mehr in reference_share.sqlite3, Privattitel nicht mehr in diagnostic.jsonl und im Diagnose-Export.

## 0.6.258 – Genre-Lücke (1. Dezember 2026)
- Cloud: test_v06258 (Kopfzeile ja, freier Text nein; KiKA-Film/Reihe → Kinder vor Geschwistern; Rubrik/Sendungsname; TMDB-Kandidaten je Kennung einmal, alle Folgen, 30 Tage Ruhe, Abruf ohne offene DB), angepasste test_v06127/test_v06132, volle Suite, Node-, Klicktests.
- Mac: probe_06258_genres.py an einer Katalogkopie (Regeltreffer und Stichproben je Regel prüfen, keine Fehlzuordnung), danach 0.6.258 an Kopie: Werkkatalog „Unbekannt“ kleiner, Diagnoseereignis catalog_genres_backfilled mit Regelzahlen.

## 0.6.257 – Datenschutz beim Austragen (1. Dezember 2026)
- Cloud: test_v06257 (geteilte Antworten nur der Privattitel weg, fremde Quelle bleibt; Berichte und ffprobe-Daten weg; Pfadtext nicht mehr in den Datenbankdateien; Kinderecke-Liste sofort ohne Kachel; reference_share nicht im Verbund), test_v06255 (Altname mit Kennung), test_0000_isolated_home, volle Suite, Node-, Klicktests.
- Mac: Ausschluss-Szenario aus BEFUND-06256 wiederholen: reference_share.sqlite3 ohne Privattitel, lokal_media/lokal_reference_checks ohne sie, `strings` der Datenbanken ohne Privatpfad, /api/kids sofort ohne den Titel; Testlauf legt ~/Library/Application Support/MediathekAtlas nicht an.

## 0.6.256 – Netzfreigabe-Ordnerbaum (1. Dezember 2026)
- Cloud: test_v06256 (Ausschluss: Einträge weg, Ordner beim Einlesen nicht betreten, Verlauf/Kinderprofil/Kinderecke/Personen bereinigt, Ausschlüsse nur innerhalb, Spurenlauf meidet sie), netshare_more.cjs mit Bildschirmfoto, volle Suite, Node-, Klicktests.
- Mac (Björns NAS): „Weitere …“ → „Filme“ → „Weiter: Ordner wählen …“ → zwei Ordner ankreuzen, einen Unterordner ausschließen → Zusammenfassung → bestätigen; Privatvideos tauchen nirgends auf; „Ordner wählen …“ an der ganz eingetragenen Freigabe → Unterordner abhaken → Titel weg aus Katalog, Weiterschauen, Kinderecke, Personenseite.

## 0.6.255 – YouTube-Dateinamen (1. Dezember 2026)
- Cloud: test_v06255 (Björns Titel → „2026-11-19 - LIVE Kinder lernen Schwimmen & Spielen im Pool - Wasserspaß, Lernvideo, Familie Vania.mp4“, gleicher Name anderes Video „(2)“/„(3)“, dasselbe Video bleibt erkannt, NFO-Kennung, Vorhanden-Prüfung „Teil 2“), volle Suite, Node-, Klicktests.
- Mac: ein Abo-Video laden → Name ohne [Kennung], NFO mit <uniqueid type="youtube">; vorhandene Abo-Dateien unverändert und weiter als geladen erkannt. Download-NFO mit Ton ohne Untertitel → Untertitel ergänzt; Personenseite bei ausgehängter Freigabe zeigt Archivfilme; Avengers-Filmreihe: 2012 vorhanden.

## 0.6.254 – ein NFO-Leser (1. Dezember 2026)
- Cloud: test_v06254 (Latin-1 in allen Lesern, DOCTYPE überall abgewiesen, Adresse vor dem XML, falsche Deklaration, Sprachcodes), volle Suite, Node-, Klicktests.
- Mac: Archiv mit Latin-1-NFO (Spurentest „Latin1 Film“) zeigt „Grüße aus München“; Download mit deutscher Tonspur → NFO „ger“.

## 0.6.253 – NFO bytegenau, DW über TVDB, Netzfreigabe Weitere/Unterordner, Untertitel (1. Dezember 2026)
- Cloud: Spurentest-Dateien des Mac-Threads (vorher) durch add_tracks: alle außer „Kaputt“/„Mit Spuren“ ergänzt, Rest bytegleich, Latin-1-Umlaute erhalten, CRLF+Tabs fortgeführt. test_v06253 (dieselben Fälle synthetisch, falsche Kodierung unberührt, mehrdeutige Stelle unberührt; Kurzname-Sperre gegen TVDB 294801; Filmreihe nach Jahr; Sperre mit Rechner; add=false, Trennen trägt Unterordner aus), netshare_more.cjs (Freigabe-Endpunkte nachgebildet, Archivordner und Auswahlfenster echt; Bildschirmfotos geprüft), volle Suite, Node-, Klicktests.
- Mac: Spurentest wiederholen (nachher bytegleich bis auf den Block); frische Kopie: DW „Deutschland“ nach dem Start nicht unter TVDB 294801; Filmreihe Avengers 2012 vorhanden; an Björns NAS „Weitere …“ auf „Serien“ → Freigaben ohne Passwort; „Filme“ → „Unterordner wählen …“ → Unterordner einlesen; Seitenleiste mit neuem Untertitel.

## 0.6.252 – CI-Fix dns-sd, Download-Sperre (1. Dezember 2026)
- Cloud: test_v06252 (dns-sd als echter Prozess nachgebildet: Tippfehler < 2 s, Zeitüberschreitung in der Grenze, Antwort von dns-sd genutzt; Sperre leer/alt, toter Prozess, laufender Download, uralte Sperre), test_v06217/v06246/v06216, volle Suite, Node-, Klicktests.
- Mac/CI: macos-15-Lauf von PR #110 muss grün werden; am Mac ein abgebrochener Download (App während des Ladens beenden) lädt nach dem Neustart.

## 0.6.251 – Besetzung/Crew (1. Dezember 2026)
- Cloud: cast_photos.cjs (Gruppen, Reihenfolge, Fotos, „Weitere“), lokal_filmseite.cjs, Bildschirmfoto geprüft (umbrechend, zwei Gruppen), volle Suite, Node-, Klicktests.
- Mac: Toy Story 4 bzw. Avengers aus dem Archiv – Producer stehen unter Crew als „Produktion“, „(Stimme)“, kein Scrollbalken.

## 0.6.250 – Bewertungen, Filmreihen (1. Dezember 2026)
- Cloud: test_v06250 (NFO-Bewertungen und set_id, Unsinn/ohne Quelle weg, Vorrang beim Zusammenführen, Wikidata-Auswertung mit Tomatometer/Publikum/Metascore, Zwischenspeicher und Pause, Teile aus dem Archiv, TMDB-Sammlung mit Archiv zusammengeführt, ohne Schlüssel/ohne Netz, eindeutige Suche), volle Suite, Node-, Klicktests. Wikidata selbst ist aus der Cloud nicht erreichbar – die SPARQL-Abfrage ist ungeprüft.
- Mac (echtes Netz): Filmseite Avengers: Endgame (Archiv) – Bewertungszeile mit RT/Metacritic nach ~1 s; Filmreihe mit 4 Teilen (Archiv vorhanden/fehlt), Klick öffnet; Mediathek-Film mit IMDb-Kennung ebenso; einmaliges Neulesen der NFO ohne Fehler, Dauer.

## 0.6.249 – Spurenlauf Archiv (1. Dezember 2026)
- Cloud: test_v06249 (nur fehlende Spuren, Felder und Kommentare bleiben, vorhandene nie überschrieben, Sonderfälle unberührt, Lauf zählt und schreibt .nfo.bak, ohne NFO nichts, fremde NFO nichts, Merker nachgezogen, nicht beschreibbar gezählt, ausgehängt übersprungen, Fehler/ffprobe fehlt, nur ein Lauf), volle Suite, Node-, Klicktests.
- Mac (an Kopie eines Archivordners, nie am Original ohne Björns Ja): Fortschritt unter „Lokale Medien“, NFO ergänzt mit .nfo.bak, Einlesen danach ohne „geändert“; Freigabe als eine Zeile; Plakat oben bündig.

## 0.6.248 – SMB-Schlüsselbund, NFO-Spuren, DW-Vorlage (1. Dezember 2026)
- Cloud: test_v06248 (Spuren schreiben/lesen, Rückfall auf NFO, fremde NFO nicht, write_nfo mit Spuren, Download-NFO ergänzen einmal, ffprobe-Grenze, Archiv unberührt, Vorlage mit Kurzname verworfen, „zu groß“ und ein Ereignis), test_v06246 KeychainPrompt (zustandsbehaftet, „quit: returned 1“ = gespeichert, Auflisten trotz Speicherfehler), volle Suite, Node-, Klicktests.
- Mac SMB (nur mit Björns Ja): „Freigaben anzeigen“ mit Passwort an 192.168.1.14 – keine Fehlermeldung, Freigaben erscheinen, netshare_listed mit keychain saved true.
- Mac Erkennung: DW „Deutschland“ nach dem Start nicht wieder tt4445154 (Grund nicht „Serienidentität aus bereits bestätigter Folge“); catalog_short_name_reseeded nur einmal.
- Mac NFO: Download-NFO ohne Tonspuren werden ergänzt (.nfo.bak daneben), Archivordner unberührt; „NFO anlegen“ auf Klick enthält audio/subtitle.

## 0.6.247 – YouTube-Abo-Budget (1. Dezember 2026)
- Cloud: test_v06246 AboBudgetBigVideo (zu großes Video wartet mit Grund, drei kleinere eingereiht; alter Code: eines), YouTube-Budget-Tests 0.6.45/0.6.60, volle Suite, Node-, Klicktests.
- Mac Kurzname: Vorschau wie probe_06246_kurzname mit 0.6.247 – erwartet nur Deutschland (DW 8, SRF 1); Terra X, Deville, Einsame Herzen, krass nass! unverändert. SMB wie Prüfliste 0.6.246.
- Mac: an Kopie von Björns Stand My Little Pony / Zig & Sharko – nach der nächsten Prüfung neue Aufträge bis nahe 10 GB, youtube_abo_budget_skip nennt das große Video.

## 0.6.246 – SMB-Schlüsselbund, Kurzname + Laufzeit (1. Dezember 2026)
- Cloud SMB: test_v06246 KeychainPrompt (neuer Eintrag ohne -U, vorhandener wird gelöscht und neu angelegt, alter bleibt bei Fehlschlag, ohne Eintrag klare Meldung, 180 s Zeitlimit, Kennwort nie in Argumenten, Fehler mit Schritten im Protokoll, dns-sd-Adresse); alte Netzfreigabe-Tests 06214–06243 grün.
- Mac SMB (nur mit Björns Ja, kein Passwort durch uns): echte Anmeldung an 192.168.1.14 bzw. ITSO-Home.local mit vorhandenem altem Eintrag – keine Abfrage „Zugriffsrechte ändern“ mehr bzw. App wartet; Freigaben erscheinen; Ereignis netshare_listed/netshare_list_failed mit Schritten.
- Cloud: test_v06246 (Regel mit Grenzfällen, echtes Archiv mit Kurzname „Deutschland“ → Kandidat widersprochen, passende Laufzeit unverändert, Einmal-Lauf nur für unbestätigte, nur einmal, ohne Archiv nichts), volle Suite, Node-, Klicktests.
- Mac: Ereignis catalog_short_name_reseeded (Zahl, Beispiele) am echten Bestand mit IMDb-Archiv; danach „Deutschland“ DW ohne tt4445154; matched unverändert; Liste aller umgestellten Werke prüfen (keine echten Folgen).

## 0.6.245 – „foreign“-Tempo (1. Dezember 2026)
- Cloud: test_v06245 (work_channels gleich der Unterabfrage inkl. inaktiver Angebote und Werke ohne Angebot, bestätigte Kennungen lesen keine Angebote, Rundschau unverändert), volle Suite, Node-, Klicktests; synthetisch foreign 3,2 → 2,0 s, gleiche Züge.
- Mac: catalog_tile_pass_seconds zweimal, „foreign“ deutlich unter 8,5 s bei gleichen 40 Zügen (PULS 31, Rundschau 8, Operation Autsch! 1).

## 0.6.244 – Kachel-Lauf-Tempo (1. Dezember 2026)
- Cloud: test_v06244 (Gastgeber-Abfragen über work_listing, keine Zählung ohne Kandidat, Kachel-Lesung mit/ohne work_tile gleich und ohne Sortierung, Index erst nach dem Serverstart, kaputte Metadaten brechen kein Schreiben ab, Ferien-Werk mit Jahr kehrt zurück), volle Suite, Node-, Klicktests; synthetische 620k-DB: Lesung 1,1 → 0,3 s, gleiche Kacheln.
- Mac: catalog_tile_pass_seconds zweimal (nach Update und nach Neustart), Ereignis catalog_index_build bzw. Index work_tile vorhanden; Doppelkacheln/Reihenfilme unverändert.

## 0.6.243 – Härtung, Messung (1. Dezember 2026)
- Cloud: test_v06243 (Port nur 443, Umleitungen nur zu Sender-Bildservern, Standard-Opener eingeschränkt, catalog_tile_pass_seconds mit allen Abschnitten, Dialog-Meldung), volle Suite, Node-, Klicktests.
- Mac: S1/S2 wie in BEFUND-06242 erneut; Ereignis catalog_tile_pass_seconds im ersten Lauf (Werte je Abschnitt bitte in den Befund).

## 0.6.242 – Senderbilder-Zwischenspeicher (1. Dezember 2026)
- Cloud: test_v06242 (erlaubte Server, einmal laden, keine Nicht-Bilder/zu große, Aufräumen, Vorladen fehlender Filmbilder, Route über echten HTTP-Weg: 200 aus Zwischenspeicher, 302 bei Fehlschlag, 404 fremde Adresse; Oberfläche verdrahtet), volle Suite, Node-, Klicktests.
- Mac: Ansehen-Modus „10 Fakten zum Christentum“ ohne Browser-Zwischenspeicher – Bild aus /api/sender-image; Ereignis film_sender_pictures_cached; Größe des Ordners cache/sender_images.

## 0.6.241 – Reihenfilm-Doppel, V2, NFS (1. Dezember 2026)
- Cloud: test_v06241 (Film-Kern, ein Film je Kachel und Kern, andere Kachel bleibt, zweiter Lauf 0; V2 Bergdoktor/Kafka erlaubt, Tagesgespräch/Puls mit eigener Sendung fremd; NFS ohne rdonly, Export-Feld nur als Rückfall), volle Suite, Node-, Klicktests.
- Mac: probe_06241_reihenfilme.py und probe_06225_vorlagen.py an DB-Kopie (Stand nach 0.6.240-Update).

## 0.6.240 – NFS (1. Dezember 2026)
- Cloud: test_v06240 (Export-Namen, showmount, mount-Tabelle, macOS nobrowse und Finder-Rückfall, Fehlertext privilegierte Ports, Linux gio, Windows-Hinweis, Server-Route), volle Suite, Node-, Klicktests.
- NICHT ausgeführt: echter NFS-Server (macOS/Linux). Am Mac nur, wenn ein NFS-Export vorhanden ist (ITSO-Home?), sonst nur Dialog-Regression.

## 0.6.239 – Netzfreigaben Windows/Linux (1. Dezember 2026)
- Kacheln: Formel-1-Fall (BEFUND-06238) als Test, scheitert mit 0.6.238, grün mit 0.6.239. Mac: probe_06238_kacheln.py erneut – weggefallen 0, neu wie 0.6.238 (10 Paare).
- Cloud (Linux): test_v06239 (mDNS-Paket, Namenskompression, kaputte Pakete, Suche mit Ersatz-Socket; Windows: Anmeldeinformationsverwaltung, net view deutsch, net use ohne Passwort, Gast, Fehler 1219/53/1326, Trennen ohne Löschen, UNC als Ordner; Linux: secret-tool über Standardeingabe, gio mount/info/list, smbclient mit PASSWD in der Umgebung, fehlendes Passwort, Verfügbarkeit nur mit GVfs-Sitzung), macOS-Tests 0.6.214–0.6.217 unverändert grün; echte mDNS-Abfrage im Container ohne Absturz (keine Server).
- NICHT ausgeführt: echter Windows-Rechner (ctypes CredWriteW/NetShareEnum, net use), echter Linux-Desktop mit GVfs/Samba-Server; mDNS gegen echtes NAS.

## 0.6.238 – Rest Doppelkacheln (1. Dezember 2026)
- Cloud: test_v06238 (Schreibweise, Senderthema, Rubrikthema, Gegenfälle Nordmagazin/Rubrik-Mehrheit, beendete Reihe mit/ohne Bestätigung, zweiter Lauf leer), volle Suite, Node-, Klicktests; Vorschau-Skript an 322k-Synthese lauffähig.
- Mac: probe_06238_kacheln.py an DB-Kopie mit IMDb-Klon; jeden neuen Fall prüfen.

## 0.6.237 – Reihenfilm-Name (1. Dezember 2026)
- Cloud: test_v06237 (Namensbildung, Berichtigung gespeicherter Namen, Player-Titel, zweiter Lauf ohne Änderung), volle Suite, Node-, Klicktests.
- Mac: probe_06237_reihenfilme.py an DB-Kopie; Filme-Liste „Brokenwood“ ohne „… Neuseeland – Mord in Neuseeland: …“.

## 0.6.236 – Mehrteiler und Korrektur BEFUND-06235 (1. Dezember 2026)
- Automatisch: tests/test_v06235.py angepasst (Brokenwood mit Reihenfilm-Markierung wird Folge), tests/test_v06236.py (Nils Holgersson aus den echten Beschreibungen: ein Mehrteiler, Teile 1–4, zweiter Lauf 0; nicht bei nur zwei Teilen, Lücke, abweichender Laufzeit, zu großem Abstand, fehlendem gemeinsamen Namen, Sendungsthema, erkannten Werken), gesamte Suite, Node- und Browsertests. Am Mac: probe_06236_filmteile.py, PRUEFLISTE in releases/0.6.236.

## 0.6.235 – Korrektur Mac-Befund 0.6.234 (1. Dezember 2026)
- Automatisch: tests/test_v06235.py (Brokenwood-Folgen werden Folgen mit Folgentitel, zweiter Lauf 0, Altfall Mordshunger unberührt; Toni Costa ohne Serienwerke, Bremerhaven-Krimi mit Reihenfilm-Markierung, Annika Bengtzon mit erkanntem Film, Neu in unserer Familie mit 2 Serienwerken bleiben Filme; film_shaped/unknown_role unverändert; classify_unknown in beide Richtungen), gesamte Suite, Node- und Browsertests. Am Mac: probe_06235_filmteile.py, PRUEFLISTE in releases/0.6.235.

## 0.6.234 – Brokenwood-Folgen (1. Dezember 2026)
- Automatisch: tests/test_v06234.py (drei Brokenwood-Schreibweisen sind Folgen, auch mit Filmwort; Rubrik-Thema, fremde Reihe, kein eigener Folgentitel und echte Filme bleiben Filme; einmaliger Neu-Seed ändert nur die Folge), gesamte Suite, Node- und Browsertests. Am Mac: probe_06234_filmteile.py, PRUEFLISTE in releases/0.6.234.

## 0.6.233 – Kachel-Lauf (1. Dezember 2026)
- Automatisch: tests/test_v06233.py (nach jeder der acht Kachel-Regeln ist die eingetragene Lesung gleich einer frischen; leere Kachel fällt weg), test_v06228 angepasst, gesamte Suite, Node- und Browsertests. Synthetische DB (322k Serienwerke): eingetragene Lesung nach allen Regeln gleich der frischen. Am Mac: catalog_tile_rules_seconds und Dauer des Kachel-Laufs gegen 0.6.232 (59 s), PRUEFLISTE in releases/0.6.233.

## 0.6.232 – Z1 und tiny_beside (1. Dezember 2026)
- Automatisch: tests/test_v06232.py (verwaister Gast zieht zu den umgezogenen Gastgebern, bleibt Gast, kein Pendeln; mehrdeutig/familienfremd → wie bisher gelöst; winzige Datenbank-Kachel in große Kachel bei gleichem Thema, bei Rubrik-Thema nur mit Beleg, stabil gegen alle Kachel-Regeln; nicht bei anderem echtem Thema, zu kleiner großer Kachel, kurzem Namen, manuell, drei Kacheln, familienfremd), gesamte Suite, Node- und Browsertests. Am Mac: probe_06232_kacheln.py, PRUEFLISTE in releases/0.6.232.

## 0.6.231 – kennungen (1. Dezember 2026)
- Automatisch: tests/test_v06231.py (Archiv-Ausgaben in der Laufzeit → eine Kachel in beide Richtungen, stabil gegen alle Kachel-Regeln und die Helix-Regel, Kennung bleibt; neue Ausgaben neben alter Reihe und familienfremd bleiben getrennt; zwei Datenbank-Kacheln verschiedener Datenbanken mit Beleg → eine, nicht bei gleicher Datenbank, Jahresabstand > 4, ohne Beleg, familienfremd), test_v06226 unverändert grün, gesamte Suite, Node- und Browsertests. Am Mac: probe_06231_kacheln.py, PRUEFLISTE in releases/0.6.231.

## 0.6.230 – sender_db und B1 (1. Dezember 2026)
- Automatisch: tests/test_v06230.py (Aktuelle Stunde eine Kachel, stabil gegen alle Kachel-Regeln, Kennung bleibt; größere Datenbank-Kachel nimmt Senderkachel mit Splitter; nicht bei Reporter, Extra 3, anderem Thema, familienfremd, manuell, ohne führende Senderkennung; B1 Fassungswörter kein Beleg), gesamte Suite, Node- und Browsertests. Am Mac: probe_06230_kacheln.py, PRUEFLISTE in releases/0.6.230.

## 0.6.229 – Korrektur Mac-Befund 0.6.228 (1. Dezember 2026)
- Automatisch: tests/test_v06229.py (G1 Die ersten Menschen und G2 Mythos Kongo bleiben getrennt; gleicher Folgentitel bei verschiedener Laufzeit und gleiche Laufzeit ±0,5 % werden eine Kachel), tests/test_v06228.py unverändert grün, gesamte Suite, Node- und Browsertests. Am Mac: probe_06229_kacheln.py, PRUEFLISTE in releases/0.6.229.

## 0.6.228 – Rubrik-Themen und Kachel-Lauf (1. Dezember 2026)
- Automatisch: tests/test_v06228.py (Wildes Indochina, Irlands Küsten in beide Richtungen, stabil gegen alle Kachel-Regeln; nicht bei kurzem Namen, zwei echten Themen, zwei Datenbank-Kacheln, familienfremd, manuell; gemeinsame Lesung im Lauf), angepasste Quelltext-Tests 0.6.222/0.6.224/0.6.227, gesamte Suite, Node- und Browsertests. Am Mac: probe_06228_kacheln.py, PRUEFLISTE in releases/0.6.228.

## 0.6.227 – Korrektur Mac-Befund 0.6.226 (1. Dezember 2026)
- Automatisch: tests/test_v06227.py (ganze Reihe nach ended_db_tile_moves behält Kennung; identified-Gäste neben bestätigten Folgen behalten sie; Helix weiter gelöst; Tagesgespräch BR ← SRF abgewiesen), test_v06226 angepasst, gesamte Suite, Node- und Browsertests; Laufzeit foreign_identity_moves an synthetischer DB (322k Serienwerke) 3,4 s. Am Mac: probe_06227_kacheln.py, PRUEFLISTE in releases/0.6.227.

## 0.6.226 – V2 und Doppelkacheln (1. Dezember 2026)
- Automatisch: tests/test_v06226.py (Bergdoktor/Kafka-Übernahme erlaubt, eigene Sendung/Mehrheit abgewiesen; beendete IMDb-Kachel in Ausgaben-Kachel, stabil gegen alle Kachel-Regeln, nicht bei laufender/kürzlich beendeter Reihe, ohne Archiv, manuell, familienfremd, anderem Thema; Wikidata-Kachel ENE MENE BU, familienfremd bleibt), test_v06225 angepasst, gesamte Suite, Node- und Browsertests. Am Mac: probe_06226_kacheln.py und probe_06225_vorlagen.py, PRUEFLISTE in releases/0.6.226.

## 0.6.225 – Serienvorlage nachgeschärft (1. Dezember 2026)
- Automatisch: tests/test_v06225.py (Senderkennung nur für die eigene Familie, 7 Fälle aus BEFUND-06224; gemeinsame/unbekannte Sender; Tatort ORF/SRF; eigene Sendung braucht bestätigte Werke; mehrere Vorlagen je Thema → keine), test_v06224 angepasst, gesamte Suite, Node- und Browsertests. Am Mac: Vorschau probe_06225_vorlagen.py, PRUEFLISTE in releases/0.6.225.

## 0.6.224 – Nachbesserung Mac-Befund 0.6.223 (1. Dezember 2026)
- Automatisch: tests/test_v06224.py (Vorlage bleibt für 10 Koproduktions-/Übernahme-Fälle der 56er-Vorschau; abgewiesen nur mit eigener gleichnamiger Sendung ≥ 3 Werke derselben Familie; Reihenfolge H1; Ereignisnamen L1), tests/test_v06223.py angepasst, gesamte Suite, Node- und Browsertests. Am Mac: Vorschau probe_06224_vorlagen.py, PRUEFLISTE in releases/0.6.224.

## 0.6.223 – Erkennungsfehler fremde Senderkennung (1. Dezember 2026)
- Automatisch: tests/test_v06223.py (BR-Rundschau unter SRF-TVDB und BR/ARD-PULS unter SRF-TMDB werden Beitrag der eigenen Sendung, stabil; nicht ohne/zu kleine Schwester-Sendung, nicht bei echter Serie mit bestätigten Folgen, gemeinsamem Sender 3sat oder zu großem Anteil; Vorlage in Erkennung und Import nur für die eigene Familie, Werk-IDs beim zweiten Import gleich; Helix-Gäste mit beendeter IMDb-Reihe, nicht bei laufender/kürzlich beendeter Reihe oder ohne Archiv), gesamte Suite, Node- und Browsertests. Am Mac: Vorschau probe_06223_fremdkennung.py vor dem Start, PRUEFLISTE in releases/0.6.223.

## 0.6.222 – Serien-Doppelkacheln (1. Dezember 2026)
- Automatisch: tests/test_v06222.py (winzige Datenbank-Kachel in große Ausgaben-Kachel, stabil gegen alle Kachel-Regeln, keine verwaisten Gäste; nicht bei anderem Thema, ≥ 5 Werken, familienfremd, manuell, nicht größerem Ziel; Themen-Schreibweise/Gebärdensprache; kleine Reihe nimmt gleich viele Ausgaben), gesamte Suite, Node- und Browsertests. Am Mac: Vorschau probe_06222_kacheln.py vor dem Start, PRUEFLISTE in releases/0.6.222.

## 0.6.221 – Nachträge Mac-Befund 0.6.220 (1. Dezember 2026)
- Automatisch: tests/test_v06221.py (neue Werke folgen Geschwistern; nicht bei fremder Kennung, Mehrheit in eigener Kachel, zwei Gastkacheln, unbestätigtem Werk; keine verwaisten Gäste; lokal.dirs ausgeschlossen; Personenindex „pending“), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.221.

## 0.6.220 – Nachbesserung Mac-Befund 0.6.219 (1. Dezember 2026)
- Automatisch: tests/test_v06220.py (nur im Download-Ordner schreiben: verknüpft/alt/Archiv im Download-Ordner/Symlink/keine Ordner; Kennung aus Auftrag tmdb/imdb/guid; Werk über job.work_id und downloaded_items; Konflikt einmal protokolliert; Serien-Regie „einzelne Folgen“; unbekannte Kennung), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.220.

## 0.6.219 – Personenseite, NFO für Downloads, Z1/Z2 (1. Dezember 2026)
- Automatisch: tests/test_v06219.py (ZDF ~original, Suchtreffer eager; Personenindex mit echtem imdb_archive.Archive, Person mit TMDB-Attrappe und Zwischenspeicher, Zuordnung ohne Kennung nur im Titel, ohne Archiv; Download-NFO: anlegen, ergänzen mit .nfo.bak, abweichend/unlesbar unangetastet, Folgen ausgenommen), gesamte Suite, Node- und Browsertests; Browser-Nachbau Personenseite (Filmseite → Person → Titel öffnen, Person ohne Kennung, Regie über Titel). Am Mac: PRUEFLISTE in releases/0.6.219.

## 0.6.218 – Nachbesserung Mac-Befund 0.6.217 (1. Dezember 2026)
- Automatisch: tests/test_v06218.py (ZDF-Bildgröße, Ausschnitt kein Film, echte Kurzfilme und ganze Filme bleiben, Heilung nur nicht bestätigter Werke), gesamte Suite, Node- und Browsertests. Am Mac: Probe probe_06218_clips.py vor dem Start, PRUEFLISTE in releases/0.6.218.

## 0.6.217 – Nachbesserung Mac-Befund 0.6.216 (1. Dezember 2026)
- Automatisch: tests/test_v06217.py (Tippfehler-Name schnell „nicht gefunden“, keine zweite Namensauflösung, Port-Prüfung an der Adresse; Ansehen-Modus-Bild), gesamte Suite, Node- und Browsertests; Nachbau Ansehen-Modus-Suche mit Senderbild im Browser. Am Mac: PRUEFLISTE in releases/0.6.217.

## 0.6.216 – Nachbesserung Mac-Befund 0.6.215 (1. Dezember 2026)
- Automatisch: tests/test_v06216.py (Netzkino zweiter Durchgang und Slug, 4 Versuche; ZDF-Adressen und Seitenbild; keine Markierung ohne Abfrage; Brokenwood-Gäste folgen dem umbenannten Gastgeber, verwaiste Gäste; Netzfreigabe-Name nicht gefunden), gesamte Suite, Node- und Browsertests. ZDF ist aus der Cloud gesperrt (HTTP 403): Bildabruf nur am Mac prüfbar. Am Mac: PRUEFLISTE in releases/0.6.216.

## 0.6.215 – Nachbesserung Mac-Befund 0.6.211–0.6.213 (1. Dezember 2026)
- Automatisch: tests/test_v06215.py (PersistedQueryNotFound ohne Code wiederholt, IMDb Offline/OMDb eine Kachel, NFO-Ablehnung 400 ohne ERROR, Zürich-Krimi/Vogelperspektiven zusammen, kurze Titel nicht), tests/test_v06213.py (Senderbild-Durchgang), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.215.

## 0.6.214 – Netzfreigaben einbinden, macOS (1. Dezember 2026)
- Automatisch: tests/test_v06214.py (Mac-Befehle nachgestellt), gesamte Suite, Node- und Browsertests. Echte SMB-Anmeldung und mount_smbfs nur am Mac prüfbar: PRUEFLISTE in releases/0.6.214 (Björn meldet sich selbst an).

## 0.6.213 – Mediathek-Filme: Doppel, Folgen, Senderbilder (1. Dezember 2026)
- Automatisch: tests/test_v06213.py (Fälle der M4-Probe: zusammen 3 ½ Stunden, 12 heißt, Seitensprung, Alles Schwindel, Deep thought, Weihnachtsschnitzel-crid, Rikkis Hörfassung, beim Erkennen sofort; getrennt Zwei im falschen Film, Aschenputtel, Medicus, Todesengel mit anderem Jahr, Politik, Schlips zeigt, Tatort Matterhorn, zwei IMDb-Nummern, zwei manuelle; „NN. Titel“ unter Sendung kein Film, unter „Filme“ schon; Senderbild nur ARD/ZDF, Datenbank-Poster hat Vorrang, Stundenlimit), Probe-Nachbau aller 85 Titel (76 zusammen, 11 getrennt), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.213.

## 0.6.212 – Filmseite lokal, falsche NFO (1. Dezember 2026)
- Automatisch: tests/test_v06212.py (drei NFO-Fälle vom M4, alter Abgleich verworfen, „NFO prüfen“, Dateiangaben/Erreichbarkeit, Spuren aus ffprobe echt und zwischengespeichert, NFO schreiben mit Sicherung, nur im Archivordner), tests/browser/lokal_filmseite.cjs (echter Server, Filmseite, Cover-Klick, Routen), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.212.

## 0.6.211 – Netzkino-Wiederholung, Kinderecke-Gedächtnis über Neustart (1. Dezember 2026)
- Automatisch: tests/test_v06211.py (Netzkino-Wiederholung, Kategorie bei Teilabgleich, „geändert“), tests/test_v06211_kinder.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.211.

## 0.6.210 – Ausgaben-Kacheln mit Senderfamilien (1. Dezember 2026)
- Automatisch: tests/test_v06210.py (Rundschau gesperrt, Familien MDR Garten/Sesamstraße/Kurzstrecke/funk/DW, Serienregeln ohne Senderprüfung: Schloss Einstein, Robin Hood; Sportschau; keine Reparatur), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.210.

## 0.6.208 – Sendungsausgaben in der Kachel ihrer Sendung (1. Dezember 2026)
- Automatisch: tests/test_v06208.py (Ausgaben-Kachel zur Datenbank-Kachel, kleine Datenbank-Kachel als Gastgeber, größte Datenbank-Kachel bei mehreren, Gegenproben, zweiter Lauf still, Gäste behalten Kennung, Namen nur für gezeigte Kacheln), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.208.

## 0.6.207 – Kachel-Lauf wieder in Sekunden (1. Dezember 2026)
- Automatisch: tests/test_v06207.py (Abfrageplan work_topic, 4.800 Kachel-Züge in Sekunden ohne Doppelte, Leerlauf nur bei Änderung, abgebrochener Lauf ohne Abdruck), gesamte Suite, Node- und Browsertests. Zeitmessung an synthetischer Groß-DB (CHANGELOG). Am Mac: PRUEFLISTE in releases/0.6.207.

## 0.6.206 – Sendungseinträge ziehen mit, Doppelkacheln wie die Oberfläche (1. Dezember 2026)
- Automatisch: tests/test_v06206.py (Einträge der alten ZDF-Kachel ziehen mit, Weg nach 0.6.205, fremde Kennung bleibt, anderes Thema bleibt, zweiter Lauf still, Oberflächen-Zählung, Schlüssel je Version), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.206.

## 0.6.205 – Doppelkacheln nach Probe 06205, alle Namen unter „Alle“ (1. Dezember 2026)
- Automatisch: tests/test_v06205.py (Größte-Kennung-Kachel mit echtem Archiv, Gegenproben, zweiter Lauf still, Gäste behalten Kennung, Robin Hood unter „Alle“; jeweils gegen 0.6.204 rot), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.205.

## 0.6.204 – Korrektur BEFUND-06203 (30. November 2026)
- Automatisch: tests/test_v06202.py IdentityTiles (Brokenwood eine Kachel, Gegenproben Staffel/Sender/fremder Name, Gäste ohne Pendeln), gesamte Suite, Node- und Browsertests. Am Mac: beide Wege, PRUEFLISTE in releases/0.6.204.

## 0.6.203 (nicht bestanden) – Korrektur BEFUND-06202 (30. November 2026)
- Automatisch: tests/test_v06202.py erweitert (Platzhalter auf allen Wegen, Neubeginn von Senderdaten, Handwerkskunst, erster Leerlauf, Brokenwood eine Kachel; jeweils gegen 0.6.202 rot), gesamte Suite, Node- und Browsertests. Am Mac: beide Wege (0.6.183 direkt, 0.6.201 → 0.6.203), PRUEFLISTE in releases/0.6.203.

## 0.6.202 (nicht bestanden) – Doppelkacheln, Platzhalterfolgen, Weiterschauen je Film (30. November 2026)
- Automatisch: tests/test_v06202.py (Kachel-Züge mit Gegenproben, Gast-Schutz End-to-End, Heureka/Backstage, Platzhalter mit echtem Archiv, Brokenwood), gesamte Suite, Node- und Browsertests. Offline-Vorschau am Mac: werkzeuge/probe_06202_kacheln.py (020c9230b: 176 → 100). Am Mac: PRUEFLISTE in releases/0.6.202.

## 0.6.201 – NFO-IMDb-Datei führt die lokale Kachel (30. November 2026)
- Automatisch: tests/test_v06200.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.201.

## 0.6.200 – Mehrheitsregel bei Leerlauf (30. November 2026)
- Automatisch: tests/test_v06200.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.200.

## 0.6.199 – lokale Doppel mit zwei Kennungs-Schreibweisen (30. November 2026)
- Automatisch: tests/test_v06199.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.199.

## 0.6.198 – eine Kennung je Sendung, Reihenfolgen statt Kinofilm (30. November 2026)
- Automatisch: tests/test_v06198.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.198.

## 0.6.197 – Henke’s Corner, Hinweise 0.6.196 (30. November 2026)
- Automatisch: tests/test_v06197.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.197.

## 0.6.196 – Fassungen nach Laufzeit, NFO-Änderung (30. November 2026)
- Automatisch: tests/test_v06196.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.196.

## 0.6.195 – Lokale Doppel, Kinderecke-Reihen (30. November 2026)
- Automatisch: tests/test_v06195.py, Klicktest kids_corner, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.195.

## 0.6.194 – Hinweise BEFUND-06193 (30. November 2026)
- Automatisch: tests/test_v06193.py, Klicktest lokal_archive.cjs (Karte „Lokale Medien“), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.194.

## 0.6.193 – Lokale Medien L1–L6 (30. November 2026)
- Automatisch: tests/test_v06193.py (u. a. 7 Ordner kurz nacheinander gespeichert → alle eingelesen), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.193.

## 0.6.192 – Korrektur BEFUND-06191 (30. November 2026)
- Automatisch: tests/test_v06192.py (gegen den alten Stand geprüft: 4 von 5 Tests rot mit 0.6.191), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.192.

## 0.6.191 – Korrektur BEFUND-06190 (30. November 2026)
- Automatisch: tests/test_v06191.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.191.

## 0.6.190 – Erkennung Reihen/Mehrteiler, Wikidata-Alter (30. November 2026)
- Automatisch: tests/test_v06190.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.190.

## 0.6.189 – Korrektur kids-rules (29. November 2026)
- Automatisch: tests/test_v06189.py (HTTP, gegen 0.6.188 rot), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.189.

## 0.6.188 – Befunde 0.6.187 (29. November 2026)
- Automatisch: tests/test_v06185.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.188.

## 0.6.187 – Kinderecke K3 Teil 2, Finder-Fenster, Befunde 0.6.184 (29. November 2026)
- Automatisch: tests/test_v06185.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.187.

## 0.6.186 – Lokale Cover-Dateien, US-Freigabe (29. November 2026)
- Automatisch: tests/test_v06185.py (Cover-Datei, US-Freigabe), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.186.

## 0.6.185 – Korrektur Kinderecke-Neuaufbau (29. November 2026)
- Automatisch: tests/test_v06185.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.185 (Kinderecke 15 min offen, höchstens ein Neuaufbau ohne echte Änderung).

## 0.6.184 – Lokale Medien Cover/FSK, Reihenfilme, Mehrteiler, Magazin-Genres (29. November 2026)
- Automatisch: tests/test_v06184.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.184.

## 0.6.183 – Befunde 0.6.181, Diagnose 0.6.180 (29. November 2026)
- Automatisch: tests/test_v06183.py, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.183.

## 0.6.182 – Lokale Medien (29. November 2026)
- Automatisch: tests/test_v06182.py, Gegenrechnung der Fassungsregeln gegen probe_lokal_doppel-pro.json, gesamte Suite (2.489, eine Altprüfung „jede Aufgabe startbar“ nach Korrektur grün), Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.182 (Kachelzahl, Fehlfälle, Kinderecke-Freigabe, Weiterschauen, Aufgabe).

## 0.6.181 – Erkennung Mehrteiler/TV-Fassung, Kinderecke nach Freigabe (29. November 2026)
- Automatisch: tests/test_v06181.py, tests/test_v06181_runtime.py, Gegenrechnung gegen probe_0679-pro.json (36/600 neu, alle plausibel), gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.181.

## 0.6.180 – Korrekturen nach Mac-Prüfung 0.6.176–0.6.178 (29. November 2026)
- Automatisch: tests/test_v06179.py und tests/test_v06180.py (gegen den Vorstand jeweils rot), catalog_cards.cjs mit Breitenprüfung, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.180.

## 0.6.179 – Korrekturen nach Mac-Prüfung 0.6.176 (29. November 2026)
- Automatisch: tests/test_v06179.py (gegen 0.6.178 geprüft: 4 von 6 rot), test_v06175/06176, gesamte Suite, Node- und Browsertests. Am Mac: PRUEFLISTE in releases/0.6.179 (Kinderecke 30 min offen, probe_0675 erneut).

## 0.6.178 – Katalogkarten Variante A (29. November 2026)
- Automatisch: tests/browser/catalog_cards.cjs (16 Fälle bei 235 px Kartenbreite, alle Karten 450 px hoch), Klicktests (Filmreihen, Lokale Medien, Red Bull TV, Klick-alles …), Node-Smoke, gesamte Suite. Am Mac: PRUEFLISTE in releases/0.6.178 (echte Kataloge, Chrome, Kartengrößen klein/groß).

## 0.6.177 – ARD-Fernsehfilmreihen (29. November 2026)
- Automatisch: tests/test_v06177.py (Folge der Reihe, Reihe vorn mit Audiodeskription, nur Serie/zwei gleichnamige Serien/kein Trenner/drei Teile/keine Archivdaten unverändert, Auswahl der Neusuche), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.177.

## 0.6.176 – Kinderecke-Laufzeit (29. November 2026)
- Automatisch: tests/test_v06176.py (Inhaltsstempel, Liste bleibt bei gleichen Eingaben, Obergrenze 15 min, unfertig/unbekannt baut, invalidate, Gedächtnis je Reihe mit Änderung einer Reihe, Ablauf, gleicher Stempel mit und ohne Gedächtnis, Mac-Befunde 0.6.175: Dauer-Abweichung hält offen, Zählfeld namesake, Knopfname im Grund, Vorschau-Hinweis), gesamte Suite, Node-Tests, Klicktests. Synthetische Messung `_kids_shows` 3,79 → 0,21 s. Am Mac: PRUEFLISTE in releases/0.6.176 (Diagnose über 30 min mit Downloads).

## 0.6.175 – Erkennung ARD/ZDF & Co., Befunde Lokale Medien (29. November 2026)
- Automatisch: tests/test_v06175.py (Suchtitel-Rauschen und Einmal-Neusuche, gleichnamige Serien ab 10 Werken, Film/Folgenbeleg hält offen, Sendung vorn im Titel unter ARTE-Rubrik, Rubrik-Serie „Sport“, ARTE Concert, abgelaufene getrennt, `lokal.state` nach Entfernen), Klicktest lokal_archive.cjs („/“ bleibt im Fenster mit Meldung, Entfernen leert die Liste, Quellen-Knopf), gesamte Suite, Node-Tests, Klicktests. Am Mac: probe_0675.py an DB-Kopie mit IMDb-Klon, PRUEFLISTE in releases/0.6.175.

## 0.6.174 – Ordner-Auswahlfenster, „Lokale Medien“ unter Plattformen, „Mehr davon“ (29. November 2026)
- Automatisch: tests/test_v06174.py (Ordnerliste, versteckte Einträge, Dateimodus, Abschneiden, Fehlertexte, Orte, Finder-Dialog mit Ersatz-Aufrufer, Adressen und Kinderecken-Sperre, Verdrahtung), Klicktest tests/browser/lokal_archive.cjs (Verweis aus den Einstellungen, Reiter „Lokale Medien“, Ordner per Auswahlfenster hinzufügen und einlesen, Dateimodus mit .nfo-Filter, Knöpfe an Bibliotheks-/Verbund-/Speicherort-Feldern), Klicktest tests/browser/kids_corner.cjs (Scroll-Einstellungen an „Mehr davon“; am 0.6.173-CSS rot, jetzt grün), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.174.

## 0.6.173 – Kinderecke Titel, Scrollen, Weiterschauen (29. November 2026)
- Automatisch: Klicktest tests/browser/kids_corner.cjs (kidsLayout: Titelfelder genau zwei Zeilen ohne Innenabstand unten, sehr langer Titel gekürzt, Weiterschauen ohne Hochformat und gleich hoch, Reihen proximity/contain/eigene Balkenfarbe; Bildschirmfoto), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.173 (Sichtprüfung in Chrome mit „Bildlaufleisten immer anzeigen“, Trackpad).

## 0.6.172 – PIN für den Elternbereich (28. November 2026)
- Automatisch: tests/test_v06172.py (8: Profil-Hinweise – nur Stände des entfernten Profils gelöscht, ungültige Präfixe abgelehnt, Folgenliste nach Wechsel; dazu PIN-Regeln inkl. Zeilenumbruch/Unicode-Ziffern, nur Salz+Hash, Sperre nur mit PIN, entfernte PIN gibt frei, Fehlversuche und wachsende Pause, erlaubte Pfade, Cookie, Verdrahtung, keine PIN in Ereignissen), Klicktest tests/browser/kids_corner.cjs (kidsPin: Sperre per Cookie, 423, Umleitung der Hauptansicht, PIN-Feld falsch/richtig, Entsperren, Entfernen), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.172. Netzwerkmodus (Anmeldung vor dem Zurücksetzen) nur über die bestehende Anmeldeprüfung abgedeckt, nicht eigens am NAS geprüft.

## 0.6.171 – Unfertige Kinderliste baut sich selbst fertig (28. November 2026)
- Automatisch: tests/test_v06171.py (3: zweimal unfertig, dann fertig – ohne weiteren Aufruf entsteht die volle Liste; Grenze 30 min; nur ein Nachlauf gleichzeitig), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.171.

## 0.6.170 – Kinderprofile (28. November 2026)
- Automatisch: tests/test_v06170.py (6: Anlegen/Ändern/Entfernen mit Prüfungen, Grenze 8, Schlüssel-Präfix und Stände je Profil, Kanalfilter, Hauptansicht ohne fremde Profile, Verdrahtung/Paket), Klicktest tests/browser/kids_corner.cjs erweitert (zwei Profile, „Wer schaut?“, ausgeblendeter Kanal, Stand unter kp2:, unbekanntes Profil 400, Wechsel), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.170.

## 0.6.169 – Reihenprüfung stückweise (28. November 2026)
- Automatisch: tests/test_v06169.py (3: Antwort gleich der Vollbewertung bei alter Folge hinter 250 neueren, mehrere Stücke nötig; Stichprobe liest nur 100; Sperre/ohne Grundlage), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.169.

## 0.6.168 – Kinderecke ohne Wartezeit, Teilzeiten (28. November 2026)
- Automatisch: tests/test_v06168.py (7: Werk-Fakten gleich der 0.6.167-Abfrage mit und ohne MATERIALIZED, Teilzeiten gefüllt, unfertige Liste nur ein Hintergrund-Aufbau ohne Warten, ohne Liste wartend, wartender Aufbau meldet kids_shelf_refreshed, Undo ohne Grund), gesamte Suite, Node-Tests, Klicktests. Synthetische Messung 1,20 → 0,88 s (300 Reihen). Am Mac: PRUEFLISTE in releases/0.6.168.

## 0.6.167 – Veraltete Katalogliste, schnellere Reihenprüfung (28. November 2026)
- Automatisch: tests/test_v06167.py (4: Ergebnis mit und ohne Zwischenspeicher gleich, Themen einmal je Aufbau, Aggregation von vor der Änderung nicht gespeichert, Wartender bekommt neuen Aufbau – beide Listen-Tests am alten Code rot), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.167.

## 0.6.166 – Netzkino-Beschreibungen, Doppel in einer Reihe (27. November 2026)
- Automatisch: tests/test_v06166.py (4: kids_undo_result, Doppel innerhalb einer Reihe, Grund weggefallener Kacheln, Beschreibung aus Details ohne Überschreiben), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.166.

## 0.6.165 – Kinderecke verschobene Nummern, Zurücknehmen (27. November 2026)
- Automatisch: tests/test_v06165.py (7: Stillstand mit n-challenge erneuert yt-dlp, Schrittzeiten; verschobene Nummer gleiche Dauer einmal, andere Dauer/Nummern-Titel/Reihenname bleiben, Freigabe→Sperre→Zurücknehmen stellt Freigabe her, Teile ebenso, alte Tabelle bekommt Spalte), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.165.

## 0.6.164 – Kinderecke Befunde 0.6.162 (27. November 2026)
- Automatisch: tests/test_v06164.py (7: Grenze je Teil, Einzelreihe unverändert, Doppel ohne Nummern, verschiedene Nummern/Dauer bleiben, Sperren/Zurücknehmen aller Teile, Sperrziel in Zwillingen und Verdrahtung, TVDB-Platzhalter), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.164.

## 0.6.163 – YouTube-Anfragen und Meldungen (27. November 2026)
- Automatisch: tests/test_v06163.py (8: Rückstand ohne neue Liste, Liste nach Abstand/„Jetzt prüfen“/Einstellungsänderung, kein yt-dlp-Aufruf bei Rückstand, Spalte in bestehender DB, Meldungen ohne „Bot“, echte Bot-Prüfung pausiert weiter, Serie zweier Videos pausiert, Erfolg/Zugangsprüfung beendet die Pause), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echter YouTube-Abruf. Am Mac: PRUEFLISTE in releases/0.6.163.

## 0.6.162 – Kinderecke gleichnamige Reihen (27. November 2026)
- Automatisch: tests/test_v06162.py (4: Zusammenführen nur bei gleichem Namen, Folgen aller Zwillinge einmal, Fehler eines Zwillings, Einbindung), angepasster Bildtest 0.6.121, gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.162.

## 0.6.161 – YouTube-Zugang prüfen (27. November 2026)
- Automatisch: tests/test_v06161.py (7: Simulation statt Download, sofortige Erneuerung, ohne neuere Ausgabe, ohne Deno, Eingabe, force, Auftragssuche, Verdrahtung), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echter YouTube-Abruf. Am Mac: PRUEFLISTE in releases/0.6.161.

## 0.6.160 – Ursache B1 yt-dlp-Lösungsskript (27. November 2026)
- Automatisch: tests/test_v06160.py (7: Erkennung, stabil→Nightly mit 12-h-Sperre und Kanal, Prüfsummenfehler installiert nichts, eigenes neueres yt-dlp hat Vorrang, fetch-Meldung/Ereignis, Neueinreihen je Version, Verdrahtung), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echter YouTube-Abruf, echte Nightly-Ausgabe gegen Player b485e332. Am Mac: PRUEFLISTE in releases/0.6.160.

## 0.6.159 – B1 Air-Diagnose 0.6.153 (27. November 2026)
- Automatisch: tests/test_v06159.py (6: Meldetexte je Laufzeitzustand, Client-Erkennung, fetch mit Deno/ohne Deno, Ereignis ohne URLs, Warnung ändert Bewertung nicht), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echter YouTube-Abruf (Netz gesperrt). Am Mac: PRUEFLISTE in releases/0.6.159.

## 0.6.158 – Befunde Mac-Prüfung 0.6.157 (27. November 2026)
- Automatisch: tests/test_v06158.py (4; Regel gegen alle 86 echten Kandidatengruppen der Pro-Kopie), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.158.

## 0.6.157 – Befunde Mac-Prüfung 0.6.156 (27. November 2026)
- Automatisch: tests/test_v06157.py (3), angepasste Tests 0.6.152/0.6.156, gesamte Suite, Node-Tests, Klicktests (film_reihen.cjs). Nicht hier geprüft: echte Kataloge (Genres von „Zärtliche Chaoten“), Air-Bilder. Am Mac: PRUEFLISTE in releases/0.6.157.

## 0.6.156 – Befunde Mac-Prüfung 0.6.155 (27. November 2026)
- Automatisch: tests/test_v06156.py (3), tests/browser/film_reihen.cjs (neu: Reihenkachel per Knopf, Titel, Bild → alle Filme, kein „Serie nicht gefunden“; Mehrteiler öffnet Teile), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echte Kataloge, Air-Bilderlauf. Am Mac: PRUEFLISTE in releases/0.6.156.

## 0.6.155 – Hinweise Mac-Prüfungen 0.6.152–0.6.154 (27. November 2026)
- Automatisch: tests/test_v06155.py (4), tests/test_v06154.py (angepasst), gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echte Kataloge, Air-Bilderlauf mit erschöpftem Limit, 3,75-s-Serienaufruf (Pro). Am Mac: PRUEFLISTE in releases/0.6.155.

## 0.6.154 – Filmreihen-/Mehrteiler-Kacheln korrigiert (26. November 2026)
- Automatisch: tests/test_v06154.py (3: eine Kachel je Reihenname, eigene Filmwerke mit Trenner, zusammengeführte Titel, Fortsetzungen, Fassungen, „Teil 1/ 2“), tests/test_v06150.py, gesamte Suite, Node-Tests, Klicktests. Nicht hier geprüft: echte Kataloge (Pro/Air-Kopie) – Am Mac: PRUEFLISTE in releases/0.6.154.

## 0.6.153 – Filmreihen-Kacheln ab Werk aus (26. November 2026)
- Automatisch: tests/test_v06150.py (angepasst), tests/test_v06153.py (5), tests/browser/lokal_archive.cjs (echte MKV: Start, Spulen; sample.mkv; 4 Läufe in Folge grün), Chromium gegen eigenen Server 10 Starts ohne Abbruch (vorher etwa jeder dritte mit „data source error“), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.153.

## 0.6.152 – Korrekturen Mac-Prüfung 0.6.147 (26. November 2026)
- Automatisch: tests/test_v06152.py (13), tests/browser/kids_corner.cjs (+2), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.152.

## 0.6.151 – Lokale Filmarchive (26. November 2026)
- Automatisch: tests/test_v06151.py (17), tests/browser/lokal_archive.cjs (neu, Einstellungen → Einlesen → Katalog → Titelseite → Abspielquelle), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.151 (echte SMB-Freigabe, NFO-Bestand, Abmelden der Freigabe).

## 0.6.150 – Filmreihen und Mehrteiler unter Filme (26. November 2026)
- Automatisch: tests/test_v06150.py (4), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.150 (echter Katalog: welche Reihen werden zusammengefasst, Sendeplätze einzeln, Laufzeit).

## 0.6.149 – Kinderecke-Kanäle, Fortschritt im Katalog (26. November 2026)
- Automatisch: tests/test_v06149.py (4), tests/browser/kids_corner.cjs (+3), gesamte Suite, Node-Tests, Klicktests. Am Mac: PRUEFLISTE in releases/0.6.149 (u. a. Kanal neu abonnieren, erstes Video geladen → Reihe und Kanalfilter ohne Neustart).

## 0.6.148 – Nummerierte Folgen als Serie, geladene Titel zuerst (26. November 2026)
- Automatisch: tests/test_v06148.py (12), tests/browser/kids_corner.cjs (+6), gesamte Suite, Node-Tests, Klicktests; Bildschirmfoto der Testkopie in releases/0.6.148. Am Mac: echte Kinderecke „Die verwegenen Vier“ (PRUEFLISTE in releases/0.6.148).

## 0.6.147 – Kinderecke Vorschläge nach dem Video (26. November 2026)
- Automatisch: tests/test_v06147.py (4), tests/browser/kids_corner.cjs (+3), gesamte Suite, Node-Tests, Klicktests; Bildschirmfoto der Testkopie in releases/0.6.147. Am Mac: echte Kinderecke (PRUEFLISTE in releases/0.6.147).

## 0.6.146 – Kinderecke Kachelhöhe, Bilder (26. November 2026)
- Automatisch: tests/test_v06146.py (5), gesamte Suite, Node-Tests, Klicktests. Am Mac: Kinderecke ansehen, kids_pictures_fetched (PRUEFLISTE in releases/0.6.146).

## 0.6.145 – filmfriend, Senderstatistik (26. November 2026)
- Automatisch: tests/test_v06145.py (5), gesamte Suite, Node-Tests, Klicktests. Am Mac: filmfriend-Abgleich am echten Netz, Diagnose-Export (PRUEFLISTE in releases/0.6.145).

## 0.6.144 – Filmliste ohne Wartezeit nach Markierlauf (26. November 2026)
- Automatisch: tests/test_v06144.py (7), gesamte Suite, Node-Tests, Klicktests. Am Mac: Laufzeit Air direkt nach catalog_series_films_marked (PRUEFLISTE in releases/0.6.144).

## 0.6.143 – M1-Air-Diagnose (26. November 2026)
- Automatisch: tests/test_v06143.py (14), gesamte Suite, Node-Tests, Klicktests. Am Mac: Startprotokoll (arm64-Auswahl), IMDb-Platzsperre an einer Kopie, Filmlisten-Fortsetzung (PRUEFLISTE in releases/0.6.143).

## 0.6.142 – Reihenfilme, Tatort ohne Landangabe (26. November 2026)
- Automatisch: tests/test_v06140.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.142).

## 0.6.141 – Reihenfilme, Korrektur Mac-Urteil 0.6.140 (26. November 2026)
- Automatisch: tests/test_v06137.py, tests/test_v06140.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.141).

## 0.6.140 – Reihenfilme neu (26. November 2026)
- Automatisch: tests/test_v06137.py, tests/test_v06140.py, gesamte Suite, Node-Tests, Klicktests; synthetische 686k-DB (Filmliste 0,68 s, Markierlauf 3,6 s, Suche 0,2 s). Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.140).

## 0.6.139 – 0.6.138 ohne Reihenfilme (26. November 2026)
- Automatisch: gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.139).

## 0.6.138 – Korrektur Mac-Urteil 0.6.136 (26. November 2026)
- Automatisch: tests/test_v06138.py (4), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.138).

## 0.6.137 – Reihenfilme auch unter Filme (26. November 2026)
- Automatisch: tests/test_v06137.py (6), gesamte Suite, Node-Tests, Klicktests; Laufzeitmessung an der synthetischen 686k-Werke-DB. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.137).

## 0.6.136 – Korrektur Mac-Urteil 0.6.135 (25. November 2026)
- Automatisch: tests/test_v06135.py (8), tests/test_v0697.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.136).

## 0.6.135 – 3sat-Filme, Sport-Genres, Kopierschutz-Kacheln (25. November 2026)
- Automatisch: tests/test_v06135.py (7), tests/test_v0697.py angepasst, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.135).

## 0.6.134 – Kinderecke-Zwilling (25. November 2026)
- Automatisch: neuer Test in tests/test_v06113_kinder_zwilling.py (gegen 0.6.133 rot, jetzt grün), alle Kinderecke-Tests, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung der 32 Titel (PRUEFLISTE in releases/0.6.134).

## 0.6.133 – Kinderecke-Filme nur mit abspielbarem Angebot (25. November 2026)
- Automatisch: tests/test_v06132.py (14), alle Kinderecke-Tests (134), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.133, deckt 0.6.132 mit ab).

## 0.6.132 – Krimireihen, 3sat, Genre-Nachtrag, freier Speicher (25. November 2026)
- Automatisch: tests/test_v06132.py (11), angepasst test_v06125/test_v06127, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.132); Speicherwert über osascript nur am Mac prüfbar.

## 0.6.131 – Korrektur Mac-Urteil 0.6.130 (ECHT, Rückweg nach 0.6.129) (25. November 2026)
- Automatisch: tests/test_v06130.py (20, angepasst), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.131).

## 0.6.130 – Korrektur Mac-Urteil 0.6.129 (S, L5, L3) und Trailer (24. November 2026)
- Automatisch: tests/test_v06130.py (13), tests/test_epg_programmfuehrer.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.130).

## 0.6.129 – Live-TV-Befunde L1–L5 (24. November 2026)
- Automatisch: tests/test_epg_programmfuehrer.py (21), gesamte Suite, Node-Tests, Klicktests (click_all, epg_live). Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.129, enthält 0.6.128).

## 0.6.128 – Korrektur Diagnose Pro 0.6.127 (24. November 2026)
- Automatisch: tests/test_v06128.py (11), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.128).

## 0.6.127 – Genre-Nachtrag, Leerzeichen-Reihen (23. November 2026)
- Automatisch: tests/test_v06127.py (5), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.127).

## 0.6.126 – Programmführer Stufe 1, Wunschliste-Link (23. November 2026)
- Automatisch: tests/test_epg_programmfuehrer.py (16), gesamte Suite, Node-Tests, Klicktests (click_all, epg_live). Quellen am echten Netz: SRF und ARD am 23.11. im Browser abgefragt, ZDF nicht. Echter Lauf: Mac-Prüfung (PRUEFLISTE in releases/0.6.126).

## 0.6.125 – Korrektur Mac-Urteil 0.6.123 (F, S) (23. November 2026)
- Automatisch: tests/test_v06125.py (4), tests/test_v06123.py (angepasst), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.125).

## 0.6.124 – 3sat-Titelteile, Suchspeicher, Kinderecke nach Heilungen (23. November 2026)
- Automatisch: tests/test_v06124.py (8), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.124).

## 0.6.123 – Keine Sendungsausgaben als Film, Einstellungen bei belegter Datenbank (23. November 2026)
- Automatisch: tests/test_v06123.py (5), gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.123).

## 0.6.122 – Sammelstand Erkennung 0.6.121 + Kinderecke-Bilder (23. November 2026)
- Automatisch: tests/test_v06121.py, tests/test_v06121_kinder_bilder.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.122).

## 0.6.120 – Korrektur Mac-Urteil 0.6.119 (23. November 2026)
- Automatisch: tests/test_v06120.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.120).

## 0.6.119 – Korrektur Mac-Urteil 0.6.118 (23. November 2026)
- Automatisch: tests/test_v06119.py, tests/test_film_suffix_year.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.119).

## 0.6.118 – Korrektur Mac-Urteil 0.6.117 (23. November 2026)
- Automatisch: tests/test_v06118.py, tests/test_v06117_air.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.118).

## 0.6.117 – Sammelstand Erkennung/Kinderecke (23. November 2026)
- Automatisch: tests/test_v06117_air.py, tests/test_v06117_jahrgaenge.py, tests/test_v06117_kinder_k7.py, tests/test_v0688.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.117).

## 0.6.116 – Sammelstand Erkennung/YouTube/Kinderecke (23. November 2026)
- Automatisch: tests/test_v06116.py (2), tests/test_v06116_kinder_maerchen_start.py, tests/test_v0690_kanal_vorschlaege.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.116).

## 0.6.115 – Kinderecke: Altersweg nur mit eigenem Kindersignal, Listen-Stempel (23. November 2026)
- Automatisch: tests/test_v06115_kinder_altersweg.py (3), angepasst test_v0699, test_v06114_kinder_nachbesserung; gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.115, Teil K; pruefe_kinderecke.py mit --stabil).

## 0.6.114 – Sammelstand Erkennung/YouTube/Kinderecke (23. November 2026)
- Automatisch: tests/test_v06114.py (10), tests/test_v06114_kinder_nachbesserung.py (6), tests/test_v0690_kanal_vorschlaege.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.114, Teile E, Y, K).

## 0.6.113 – Sammelstand Erkennung/YouTube/Kinderecke (23. November 2026)
- Automatisch: tests/test_v06113.py (8), tests/test_v06113_kinder_zwilling.py (6), tests/test_v06113_kinder_sperren.py (4), tests/test_v0690_kanal_vorschlaege.py, gesamte Suite, Node-Tests, Klicktests. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.113, Teile E, Y, K; pruefe_kinderecke.py).

## 0.6.112 – Kinderecke Wege je Folge (23. November 2026)
- Automatisch: tests/test_v06112_kinder_wege.py (7, auf 0.6.111 rot), gesamte Suite, Klicktests kids_corner/click_all/unknown_reasons. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.112, Skript pruefe_kinderecke.py mit Weg je Folge).

## 0.6.111 – Serien-Nachladen nachgebessert (23. November 2026)
- Automatisch: tests/test_v0694_serien_nachladen.py (19), gesamte Suite, Klicktests series_autoload.cjs, click_all.cjs. Echte Downloads und Prüfung an Björns Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.111).

## 0.6.110 – Kanal-Vorschläge nachgebessert (23. November 2026)
- Automatisch: tests/test_v0690_kanal_vorschlaege.py (20), gesamte Suite, Klicktests youtube_discover.cjs, abo_settings.cjs, click_all.cjs. Echte YouTube-Abfragen und Prüflauf: Mac-Prüfung (PRUEFLISTE in releases/0.6.110).

## 0.6.109 – Kinderecke Senderweg (23. November 2026)
- Automatisch: tests/test_v06109_kinder_senderweg.py (8, auf 0.6.108 rot), gesamte Suite, Node-Tests, Klicktests click_all/kids_corner/unknown_reasons. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.109, Wortsuche + Folgen ohne Kindersender).

- Schreibweise der Reihen: tests/test_v06109_schreibweise.py (Paare der Mac-Prüfung A1 in beide Richtungen, Rücknahme mit/ohne alte Regel).
## 0.6.108 – Korrektur Erkennung (23. November 2026)
- Automatisch: tests/test_v06108.py (6, u. a. 8 Mile über den Arbeiter vor dem Rückstau), gesamte Suite, Node-Tests, Klicktests click_all/kids_corner/unknown_reasons. Echter Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.108).

## 0.6.106 – Reihennamen (22. November 2026)
- Automatisch: tests/test_v06106.py (10), tests/test_v06106_kinder_zulassung.py (10, auf 0.6.105 rot), gesamte Suite, Node-Tests, Klicktests click_all/kids_corner/unknown_reasons. Zahlen am echten Bestand: Mac-Prüfung (PRUEFLISTE in releases/0.6.106).

## 0.6.105 – Altersregel Kinderecke (22. November 2026)
- Automatisch: tests/test_v0705_kinder_altersweg.py (3, auf 0.6.104 rot), gesamte Suite 1.938 grün, Klicktests kids_corner/click_all. Zahlen an echten Daten und Wikidata-FSK: Mac-Prüfung (PRUEFLISTE in releases/0.6.105).

## 0.6.104 – Sammelstand 0.6.103 + 0.6.100 + 0.6.101 (22. November 2026)
Volle Suite, Node-Tests und alle Klicktests (Chromium) auf dem zusammengeführten Stand; Mac-Prüfung nach PRUEFLISTE 0.6.104.

## 0.6.103 – Kinderecke leer / Live-Sender-Fehler (22. November 2026)
- Automatisch: tests/test_v0703_kinderecke_datenformen.py (2, auf 0.6.99 rot), gesamte Suite, Klicktests. Echte Daten (Liste gefüllt, Live-Sender spielen, kein kids_shelf_prewarm_failed): Mac-Prüfung (PRUEFLISTE in releases/0.6.103).

## 0.6.99 – Kinderecke: Altersgrenze, Elternfreigabe, Kindersender live (22. November 2026)
- Automatisch: tests/test_v0699_kinder_freigabe.py (8), gesamte Suite, Klicktests kids_corner.cjs (Live-Sender, Elternbereich, Freigeben) und click_all.cjs. Wikidata-FSK am echten Netz und Zahlen an echten Daten: Mac-Prüfung (PRUEFLISTE in releases/0.6.99).
## 0.6.100 – Kanal-Vorschläge ohne Reiter „Kanäle“ (22. November 2026)
- Automatisch: tests/test_v0690_kanal_vorschlaege.py, test_v0689_abo_archiv.py, gesamte Suite, Klicktests youtube_discover.cjs, portrait_video.cjs, kids_corner.cjs, click_all.cjs. Echte YouTube-Abfragen (Suche, Playlists, Schlagwörter mit Deno): Mac-Prüfung (PRUEFLISTE in releases/0.6.100).
## 0.6.101 – Serien-Nachladen: deutsche Fassung, Lücken, Fenster (22. November 2026)
- Automatisch: tests/test_v0694_serien_nachladen.py (13). Echte Fassungswahl bei ARTE/OmU-Doppelangeboten: Mac-Prüfung (PRUEFLISTE in releases/0.6.101).

## 0.6.98 – Korrektur Kinderecke (22. November 2026)
- Automatisch: tests/test_v0698_kinderecke_korrektur.py (4, auf 0.6.95 alle rot), gesamte Suite, Klicktests kids_corner.cjs und click_all.cjs. Zählung an echten Daten (Serien vorher/nachher, Stichprobe 50, Bereinigung): Mac-Prüfung (PRUEFLISTE in releases/0.6.98).

## 0.6.97 – Korrektur Sendungsvorschläge, Filme 3sat/ARD, Lernreihen (22. November 2026)
- Siehe releases/0.6.97/PRUEFLISTE.md. Automatisch: tests/test_v0697.py, test_erkennung_*.py.

## 0.6.93 – Gruppen in der Kinderecke (22. November 2026)
- Automatisch: tests/test_v0693_kinderecke_gruppen.py (4), Klicktest tests/browser/kids_corner.cjs (Gruppenreihen, Chips, „Alle …“). Verteilung auf echte Daten: Mac-Prüfung (PRUEFLISTE in releases/0.6.93).
## 0.6.94 – Angefangene Serien automatisch offline (22. November 2026)
- Automatisch: tests/test_v0694_serien_nachladen.py (11), Klicktest tests/browser/series_autoload.cjs (Chromium). Echte Daten (Signal „zu Ende gesehen“ aus Player und Kinderecke, Downloads einer echten Serie, Reserve/Grenzen, Oberfläche): Mac-Prüfung (PRUEFLISTE in releases/0.6.94).
## 0.6.95 – Hochformat-Videos (22. November 2026)
- Automatisch: tests/browser/portrait_video.cjs (Kinderecke, Player, Ansehen-Modus, Vollbild; Hoch- und Querformat; 1280×800 und 390×844). Vorher rot für Kinderecke (Video 2.276 px hoch bei 800 px Fenster), danach grün. Echtes Short am Mac: Mac-Prüfung.

## 0.6.91 – Kinderecke: Märchen, Serienfolgen, Blättern (22. November 2026)
- Automatisch: tests/test_v0691_kinderecke.py (5, vorher mit altem Code alle 5 rot), tests/test_v0646_kids_catalog.py, Klicktest tests/browser/kids_corner.cjs (Chromium, 264 Filme, Pfeile, „Alle …“). Echte Daten (Anzahl Märchen/KiKA, Folgen je Serie, Ladezeit /api/kids): Mac-Prüfung (PRUEFLISTE in releases/0.6.91).

## 0.6.90 – Kanal-Vorschläge (22. November 2026)
- Automatisch: tests/test_v0690_kanal_vorschlaege.py (6), tests/browser/youtube_discover.cjs (Chromium). Echte YouTube-Antworten (Reiter „Kanäle“ über yt-dlp, channelSections, --write-description): Mac-Prüfung.

## 0.6.89 – Archiv gesehener YouTube-Abo-Videos (22. November 2026)
- Automatisch: tests/test_v0689_abo_archiv.py (6). Echte Verschiebung auf APFS/exFAT und Wiedergabe aus dem Archiv: Mac-Prüfung (PRUEFLISTE in releases/0.6.89).

## 0.6.88 – Folgensuche, Sendungsvorschläge, täglicher Abgleich (22. November 2026)
- Siehe PRUEFLISTE in releases/0.6.88. Automatisch: tests/test_v0688.py; Ergebnisse der vollen Suite im Bericht an den Koordinator.

## 0.6.87 – Themenwörter bei Suche und Auswahl (22. November 2026)
- Automatisch: gesamte Python-Suite (1.848, alle grün nach Korrektur des neuen Tests), Node-Tests, Klicktest; neu `tests/test_v0687.py`: „Doku“/„Sport“/„Masterclass“/„Kultur“ werden nicht als Serie gesucht und nicht Serie aus dem Senderhinweis, „Terra X“ weiter; Serie „Doku“ nie für Thema „Doku“. Gegenprobe auf 0.6.86: beide Tests rot.
- Nicht geprüft: Wirkung auf Björns Bestand (Prüfliste).

## 0.6.86 – Umzug exFAT, Heilungen zuerst, Themen-Vorlagen (22. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest; neu `tests/test_v0686.py`: `._`-Dateien weder kopiert noch geprüft, beim Aufräumen entfernt, Ziel nur mit Hilfsdateien leer; Knopftext je Ziel; Folgen-Arbeiter wartet auf die Heilungen und läuft danach, Frist öffnet; „Sport“-Vorlage gelöscht und Werk neu erkannt, „Puls“ bleibt.
- Nicht geprüft: echter Umzug exFAT → APFS auf dem Mac (Prüfliste), Wirkung auf Björns Bestand.

## 0.6.85 – Kurzserien, Planet Schule ohne Portal-Thema (21. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest; neu `tests/test_v0685.py`: Kurzserie ohne ganze Ausgabe bleibt Serie, Rubrik „Kurz und witzig“/Portal nie, Rücknahme abgelegter Kurzserien (Magazin-Clips bleiben, kein erneutes Ablegen), Portal-Identität unter leerem/anderem Thema neu erkannt.
- Nicht geprüft: Wirkung auf Björns Bestand (Prüfliste).

## 0.6.84 – Planet Schule über die Serienvorlage (21. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest; neu `tests/test_v0684.py`: kompletter Weg mit vorhandener Portal-Vorlage, echter ARD-Seitenauswertung und TVDB-Portaltreffer; alle Werke behalten die Reihe aus dem Titel, keine neue Vorlage, Neuimport ohne Vorlage. Gegenprobe: derselbe Test auf dem Code von 0.6.82 endet mit „planet schule“ / ARD Mediathek wie in der Mac-Prüfung.
- Nicht geprüft: Wirkung auf Björns Bestand (Prüfliste).

## 0.6.83 – Erkennung Runde 4, Abo-Schalter (21. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest; neu `tests/test_v0683.py`: Clip-Sendung ohne IMDb-Folgen wird mit allen Clips Beitrag, ganze Ausgabe bleibt; KiKA, Genre Animation und gemischte Sendung bleiben; geparkte logo!-Ausgabe und Clips wieder fällig, Drama-Folge nicht, nur einmal. `tests/test_v0679.py`: Schalter aus behält ungesehene Videos, Schalter an löscht das älteste ungesehene, angeheftete/Favoriten/angefangene bleiben.
- Nicht geprüft: Wirkung auf Björns Bestand (Prüfliste), Abo-Schalter nur im Testordner.

## 0.6.82 – Planet Schule gegen ARD-Mediathek-Erkennung (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0682.py`: ARD-Seite mit Reihe „planet schule“ liefert keinen Kandidaten, „Servicezeit“ weiter; Werke unter dem Portal (identified ARD, format/segment, matched TVDB mit episode_verified) neu erkannt, manual bleibt.
- Nicht geprüft: Verhalten nach mehreren Stunden Erkennung auf Björns Bestand (Prüfliste).

## 0.6.81 – Ladezeiten, Planet Schule (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0681.py`: matched-Werk unter „Planet Schule“ neu erkannt, manual bleibt; veraltete Kinderecke antwortet sofort und wird im Hintergrund erneuert; Vorabaufbau und Zeitmessung im Server. Messung auf synthetischer Kopie (686.000 Werke): Gruppenliste 1,0–1,5 s.
- Nicht geprüft: Ladezeiten auf Björns Gerät (Prüfliste).

## 0.6.80 – Standard „ohne Grenze“ (21. November 2026)
- Automatisch: gesamte Python-Suite; `tests/test_v0679.py` prüft den Standard 0 (ohne Grenze). Sonst wie 0.6.79.

## 0.6.79 – Gesamtbudget Abos, Platz fürs IMDb-Update, Kurzclip-Regel (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0679.py` (7): Einstellung Gesamtbudget, zwei Abos ohne eigenes Budget über 10 GB gesamt → Start wartet mit Hinweis, „ohne Grenze“ lässt starten, Verwaltung/Diagnose zählen; Reserve wächst auf IMDb-Platzbedarf nur bei gleichem Laufwerk; Oberfläche nennt Gesamtbudget und IMDb-Platz; nummerierte Folgen aus der Kurzclip-Einordnung zurück in die Folgensuche.
- Nicht geprüft: echtes Laufwerk, Björns Abos (Prüfliste releases/0.6.79/PRUEFLISTE.md).

## 0.6.78 – Korrektur nach Mac-Prüfung 0.6.77 (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0678.py` (7): 0.6.76-Beiträge einer datierten Sendung ohne Ausgabenlänge (Median 19 min) zurückgenommen und wieder in der Folgensuche, Kaffee oder Tee? mit IMDb-Laufzeit 2 h bleibt Beitrag (neu gekennzeichnet `imdb_dated_v0677`), unmarkierte 0.6.75-Reste ≥ 10 min geprüft, kurze Beiträge und nicht datierte Sendungen unberührt, Nutzerentscheidungen bleiben, ohne IMDb-Archiv kein Lauf, nur einmal; Sammellauf startet bei alter Regelversion sofort; Planet-Schule-Titel mit „·“/„⋅“ → Serie, bestehende Werke neu erkannt.
- Nicht geprüft: Wirkung auf Björns Katalog (Prüfliste releases/0.6.78/PRUEFLISTE.md).

## 0.6.77 – Kurzclip-Sendungen, alte Wikidata-Vorschläge, alte Miniserien (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0677.py`: Sendung aus 1–9-min-Clips erkannt, 28-min-Serie mit wenigen Extras und Sendung mit 3 Angeboten nicht; markierte Clips einmalig als Beitrag abgelegt, Serie unverändert; ungestempelter Wikidata-Vorschlag schwach, gestempelter/typgerechter nicht; „stark!“ übernimmt „Stark“ 1993 nicht, bestehende Werke neu erkennen. Ohne die Änderungen schlagen die Tests fehl.
- Nicht geprüft: Wirkung auf Björns Katalog (Prüfliste releases/0.6.77/PRUEFLISTE.md).

## 0.6.76 – Korrektur 0.6.75 (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0676.py`: datierte Sendung ohne IMDb-Laufzeit und längstes Angebot 1.537 s → keine längere Grenze; mit 45-min-Ausgabe im Katalog → 20 min; Kennzeichen nur für Beiträge ≥ 10 min; „Wolken, Wolle, Wales“ und „Dampfwolken über Osteuropa - Teil 1“ → Folge; geteilter Hauptteil, „- Teil 2“, zu kurz, Kurzclip → nichts.
- Nicht geprüft: Wirkung auf den Katalog (Prüfliste releases/0.6.76/PRUEFLISTE.md).

## 0.6.75 – Beiträge datierter Sendungen, laufende Nummern (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0675.py`: Rezept-Beitrag 964 s einer „Episode dated“-Sendung → Beitrag; Sendungsname → Ausgabe; 60-min-Angebot, „(S2026/E12)“, bestätigte Folge, Nutzerprüfung → nichts; ohne IMDb-Beleg weiter 10 min; Spielserie mit 60 benannten Folgen nicht datiert; Eisenbahn-Titel ohne Laufnummer → Folge 1061/1062, doppelter Name/Serienname/ungenau/Kurzclip/„1. FC Köln“ → nichts; Neu-Einreihung nur der betroffenen Serien, auch nach 0.6.73, ohne Archiv kein Merker.
- Nicht geprüft: Wirkung auf Björns Katalog (Prüfliste releases/0.6.75/PRUEFLISTE.md).

## 0.6.74 – Sammelstand (21. November 2026)
- Automatisch: gesamte Python-Suite beider Ketten, Node-Tests, Klicktest Chromium.
- Nicht geprüft: Mac-Lauf des zusammengeführten Stands (Prüfliste releases/0.6.74/PRUEFLISTE.md).

## 0.6.73 – Sturm der Liebe dreistellig (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0673.py`: „Episode 150“, „Folge 150“, „Episode 150 (Audiodeskription)“ mit Metadaten aus `core.identify` → Folge 150; kein Treffer bei mehreren Staffeln, Kurzclip, Titeldatum, abweichender Nummer, gesetzter Staffel, „3/10“. Ohne die Korrektur schlagen 3 Tests fehl.
- Nicht geprüft: Wirkung auf den Katalog (Ziel: die 660 offenen „Episode N“ 215–999 überwiegend zugeordnet).

## 0.6.71 – Sturm der Liebe „Episode N“ (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0671.py`: „Episode 150“ (auch mit Audiodeskription) bei Sendedatum 2026 und IMDb-Jahr 2006 → Folge 150; kein Treffer bei unbekannter Nummer, mehreren Staffeln, Kurzclip, widersprechendem Titeldatum, „2/6“; Abo-Ereignis mit planned_gb.
- Nicht geprüft: Wirkung auf den Katalog (Ziel: Sturm der Liebe mindestens +800).

## 0.6.70 – Daily Soaps in der Folgensuche (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0670.py` mit einem kleinen IMDb-Archiv nach den echten Mustern: Dahoam-Titel mit Datum und Nummer (auch Audiodeskription) → Staffel 1/Folge N; Sturm-der-Liebe „Folge 4556“, „Folge (4612)“, „Sturm der Liebe (4612)“ → Folge, Titel „Folge N“ statt „Episode #1.N“; kein Treffer bei unbekannter Nummer, widersprechendem Datum, widersprechendem Folgennamen, Serie mit mehreren Staffeln, „2/3“, Kurzclip, abweichender gespeicherter Nummer; geprüfte Folgen sofort fällig.
- Nicht geprüft: Wirkung auf Björns Katalog und das echte IMDb-Archiv (Zielzahlen in der Prüfliste).

## 0.6.68 – Folgensuche: Ausgaben nach Tag und Gast (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0668.py`: Tag ohne Jahr am Sendetag (auch „vom 23.10.“ und Jahreswechsel) → Ausgabe, an anderem Tag/als Drama/nummeriert nicht; Gast-Titel der eigenen Sendung → Ausgabe, fremde Sendung/„Der ungebetene Gast“ nicht; geprüfte Gast-Ausgaben sofort fällig, gewöhnliche Folgen warten weiter, BR24-Fall abgelegt und Hinweis gelöscht; Archiv-Hinweis ohne Prüfung einmal je Stunde; Abo-Aufträge über dem Budget per tick zurückgenommen, wartende gezählt, „verplant“ getrennt angezeigt.
- Regeln an echten Titeln aus der Testkopie abgeleitet (30 Beispiele, 39 Protokollstichproben); Wirkung auf den Katalog nicht gemessen.

## 0.6.67 – Episoden-Einordnung absichern (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0667.py`: zurückgerollte Runde ohne Zähler/Ereignis, Wiederholung zählt einmal und meldet den Ort, Wirkungen erst nach der Einheit, fehlgeschlagene Einheit verwirft sie, Sendungssperre exklusiv und nach der Einheit frei, vier Worker legen 12 Beiträge genau einmal ab.
- Nicht geprüft: Verhalten unter echter Last auf Björns Katalog (Anzahl Sperren je Stelle).

## 0.6.66 – Abo-Speicherbudget (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0660.py`: Aufträge aus der Zeit ohne Budget gehen über dem Budget zurück auf „gewünscht“, kein weiterer Start; Download-Start wartet mit Hinweis, „Jetzt versuchen“ startet; erstes Video eines leeren Abos startet; gelernte Rate (Untergrenze fest, Obergrenze 4×); Anzeige und Verdrahtung.
- Nicht geprüft: Björns echtes Abo mit 18,7 GB (welches Abo, welche Videos), echte Dateigrößen von YouTube.

## 0.6.65 – Episodensuche nach Mac-Gegenprüfung (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0665.py`: große Warteschlange bei aufgebrauchtem Senderkontingent mit vier Workern läuft mit und ohne IMDb-Archiv vollständig durch, „bereit“ ohne abgelaufene Werke, zurückgesetzte Ausgaben ohne Angebot einmalig wieder abgelegt (Nutzer-Neuprüfung bleibt), Wikidata-Film/-Serie mit unbekannter Klasse bleibt, Person bleibt draußen.
- Nicht geprüft: Björns echter Katalog bzw. die Mac-Testkopie (Zahlen zu Einträgen ohne Angebot und Archivstatus sind angefragt), echte Wikidata-Antworten für „Der Baum“ und „100% Wolf“.

## 0.6.58 – Erkennung (20. November 2026, Mac-Gegenprüfung nicht bestanden, nicht ausgegeben)
- Automatisch: gesamte Python-Suite (1639 Tests, grün), neu `tests/test_v0658.py`: abgelegte Beiträge bleiben nach weiteren Erkennungen in der Serie abgelegt, kein erneutes Einordnen (Zähler bleibt 12 statt zu wachsen), unveränderte Geschwister unberührt, zurückgesetzte Werke werden ohne IMDb-Abfrage wieder abgelegt, Nutzer-Neuprüfung bleibt, Reihenfolge bei verbrauchtem Senderkontingent, Wikidata-Personen/-Taxa/-Begriffe verworfen und gemerkt, Filme behalten Genres, 429 pausiert nach Retry-After (60 s bis 15 min), Prüfung „pausiert“ ohne Fehler. Gegenprobe: mit dem Code von 0.6.55 schlagen 10 der 11 Tests fehl.
- Nicht geprüft (keine Datenbank in der Cloud): Wirkung auf Björns echten Katalog (Anzahl zurückgesetzter Werke, Trefferquote danach), echte Wikidata-Antworten.
## 0.6.72 – Sicherung, Startprotokoll, Samsung (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0672_backup_followup.py` (Klick während laufender Sicherung, Anfrage während der Sicherung, Version im Startprotokoll über das echte `launcher.sh`, Samsung Automatik/gleiche Region).
- Nicht geprüft (nur auf dem Mac): Doppelklick in der echten Oberfläche, Startprotokoll der gebauten App.

## 0.6.69 – Datenbanksicherung (21. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0669_backup_tasks.py` (jede startbare Aufgabe startet, „läuft bereits“ ohne Fehler, Sicherung wird bei ständigem Schreiben fertig, ein Schritt mit WAL / kleine Schritte ohne).
- Nicht geprüft (nur auf dem Mac): Sicherung der echten 2,9-GB-Datenbank bei laufender Erkennung (Dauer, Größe der WAL-Datei währenddessen).

## 0.6.64 – Samsung TV Plus: Region und Automatik (21. November 2026)
- Automatisch (Cloud, Chromium): gesamte Python-Suite, neu `tests/test_v0664_samsung_settings.py` (neue Region lädt sofort, gleiche Region nicht, unbekannte Region abgelehnt, Liste der neuen Region, Automatik aus verhindert Neuabruf, Verdrahtung), neu `tests/browser/samsung_setup.cjs` (Block zeigt Stand, Automatik aus/an wird gespeichert, Regionswahl gesendet), `click_all.cjs`.
- Nicht geprüft: echter Abruf der Senderliste für Österreich/Schweiz (Netz in der Cloud gesperrt), Wiedergabe österreichischer/schweizerischer Sender aus Deutschland, Safari/Firefox.

## 0.6.62 – dailyme TV (20. November 2026)
- Automatisch (Cloud): gesamte Python-Suite grün, neu `tests/test_v0662_dailyme.py` (Mitschnitte vom Mac: robots.txt, Inhalte-Sitemap mit über 1.000 Sendungen, Startseite, Film „Plötzlich Vater“ mit FSK 6/2013/Kategorie, Serie mit 100 Folgen 401–500; dazu robots.txt, Listen, Film-/Serienseiten, JSON-LD, JavaScript-Hülle, Sitemaps, Bildhosts, Lauf mit Zählern, zweiter Lauf innerhalb einer Woche, robots sperrt alles, Netzfehler, nie eine Player-Quelle, Verdrahtung); `node tests/*.cjs` grün; `click_all.cjs` und `dmax_joyn.cjs` (dailyme-Reiter, Filme, Serie mit Folgen-Kacheln „Anbieter“, Links zu dailyme.de) ohne Befund.
- Nicht geprüft (dailyme.de aus der Cloud gesperrt): voller Lauf am echten Netz (Dauer, Fehler), Anteil erkannter Filme/Serien, Öffnen der Links im Browser. Mac-Prüfung steht aus.

## 0.6.61 – Verbund: Befunde der Mac-Prüfung (20. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0661_verbund_followup.py` (Feld `name` im Protokoll, auto_tick meldet und räumt auf, dataless-Erkennung, langsames Nachladen mit Frist ohne zweiten Ladevorgang, Lesefehler hält die Position, gesperrter Zwischenspeicher).
- Nicht geprüft (nur auf dem Mac): echtes `SF_DATALESS` unter macOS 27, Dauer des Nachladens durch iCloud, Sicherung von 2,9 GB mit Protokolleintrag.

## 0.6.59 – Folgen als Kacheln mit Abspielknopf (20. November 2026)
- Automatisch (Cloud, Chromium): gesamte Python-Suite 1668 Tests grün, `node tests/*.cjs` grün, `click_all.cjs`, `player_tracks.cjs`, `cast_photos.cjs`, `kids_corner.cjs` ohne Befund, neu `tests/browser/episode_tiles.cjs` (Raster 4 Spalten bei 1400 px, 1 Spalte bei 420 px ohne Querscrollen, Wege lokal/Player/Anbieter, Aufrufe `playMedia`/`playJob`/`playPluto`, Anbieterlink im neuen Tab, Gesehen/Fortschritt, Staffelwahl, Listenansicht, Offline-Kopie wechselt auf „Lokal“).
- Nicht geprüft: echte Serien mit vielen Folgen auf Björns Datenbank, echte lokale Dateien, Autostart beim Anbieter mit der Erweiterung, Safari/Firefox. Mac-Prüfung steht aus.

## 0.6.57 – Vollständige Besetzung (20. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0657_cast_more.py` (weitere Personen in Abspannreihenfolge ohne gezeigte und ohne sonstige Crew, Begrenzung 40, zweites Öffnen ohne TMDB, Fotos weiterer Personen ladbar, Seite ohne eigene Besetzung, Fehler nicht gespeichert, unbekannter Titel als Fehlanzeige gemerkt, Serie aus den Werken, vorhandene Seriendaten haben Vorrang, Verdrahtung). Browsertest `cast_photos.cjs` erweitert: „Weitere 6 anzeigen“, Film ohne Besetzung mit 14 Personen und „Alle 2 anzeigen“. Klicktest `click_all.cjs`.
- Nicht geprüft (TMDB und Plex aus der Cloud gesperrt): „Der Pass“ auf echten Daten, Plex-Titel mit eigener IMDb-ID, echte TMDB-Credits großer Serien.

## 0.6.56 – Erkennung zwischen Geräten teilen (20. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0653_mesh_share.py` (Staging, Absturz/Ordnerwechsel, Lücken und ausgelagerte iCloud-Dateien, Ereignisprüfung, Cloud-Ordner-Suche, Episode übernommen ohne Suche, „keine Episode“ nicht erneut gesucht außer mit neuerem Archiv/Senderabfrage, ältere Knoten, manuelle Abweichung behalten/übernehmen, kopierter Datenordner). Zwei-Instanzen-Test `tests/browser/mesh_two_nodes.cjs`: zwei Server mit allen Hintergrunddiensten (offline), gemeinsamer iCloud-Ordner, Klick „Über iCloud Drive verbinden“ auf beiden, je 128 Bereiche, 30 Ergebnisse von A auf B übernommen (B ohne Anbieterabfrage), kein offenes Segment im Cloud-Ordner, Abweichung auf beiden Seiten gemeldet, Übernahme auf B, A unverändert.
- Mac-Gegenprüfung 20.11.2026 (erste Fassung): Beitritt, Aufteilung 128/128, Übernahme, keine .partial-Dateien, „ausschalten“ in Ordnung; nicht bestanden wegen Datenmenge (6,4 KB je Ergebnis). Danach schlankes Journal: Test misst unter 700 Byte je Ereignis mit großen Metadaten (Hochrechnung rund 500 Byte unkomprimiert, 65 Byte komprimiert), Segmentgrenze, gzip nur bei allen Systemen, Größengrenze.
- Nicht geprüft (nur auf echten Geräten): echtes iCloud Drive (Laufzeit der Synchronisation, ausgelagerte Dateien unter macOS 14+, Rückfrage „Zugriff auf iCloud Drive“), Dropbox/OneDrive/Google Drive, Größe des Journals bei Björns Beständen (Bestand beim Beitritt wird einmal geteilt), Windows.

## 0.6.55 – Besetzung mit Fotos (20. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0655_cast_photos.py` (Dateinamen für Darsteller und Regie, einmaliger Download und danach lokal auch offline, nur ausgegebene Fotos und sichere Namen, kein Speichern von Fehlern/Nicht-Bildern und Sperre 30 min, Budget entfernt die ältesten, Route mit Seitenschlüssel, Verdrahtung Titelseiten). Browsertest Chromium `cast_photos.cjs`: Reihe „Besetzung & Regie“ mit Rollen, Hinweis und Knopf ohne Schlüssel, Fotos über `/api/cast-photo` (der Browser fragt TMDB nie direkt), Initialen ohne Foto, 403 ohne Seitenschlüssel. Klicktest `click_all.cjs`.
- Nicht geprüft (TMDB aus der Cloud gesperrt): echte Fotos von image.tmdb.org, Regie-Fotos aus den Crew-Angaben echter Titel, Serien mit `aggregate_credits`, Ladezeit einer Titelseite mit 24 Personen beim ersten Öffnen.

## 0.6.54 – Offline-Kopien für ServusTV und Red Bull TV (20. November 2026)
- Automatisch: gesamte Python-Suite, neu `tests/test_v0654_redbull_servus_offline.py` (Film und Folge in die gemeinsame Warteschlange, Ablehnung Live/Sendung/Geosperre/Jugendschutz/Kopierschutz ohne Eintrag, Verfügbarkeitsende begrenzt die Frist und löscht pünktlich, Titel mit < 1 h Restlaufzeit abgelehnt, frische Adresse beim Download ohne Token auf der Platte, H.264 bis 1080p bevorzugt, Red-Bull-Mandant `rbtv`, Verdrahtung Routen/Pakete/Oberfläche). Nachträge: `provider_base.open_capped` gegen einen lokalen Server, der annimmt und nie antwortet (Abbruch nach 1 s Frist statt 30 s Socket-Timeout), normale Antwort und HTTP-Fehler unverändert; DMAX-Lauf stoppt nach 3 Zeitüberschreitungen, teilweise, nächster Versuch nach 2 h; filmfriend 1200 Detailabrufe; ServusTV-Lauf mit einer Zeitüberschreitung bleibt „vollständig“ mit Hinweis, ab 4 (bzw. 3 %) teilweise, Startseite weiterhin Fehler. Klicktest Chromium (`click_all.cjs`), `redbull_live.cjs` erweitert: Knopf „Offline speichern (30 Tage)“ mit Hinweis „private Kopie“, Auflösungsdialog, Anfrage an `/api/redbulltv-download-add` (in der Cloud: verständliche Meldung „nicht erreichbar“).
- Nicht geprüft (Red-Bull-Hosts aus der Cloud gesperrt): echter Download je eines Films von ServusTV und Red Bull TV, Abspielen der MKV offline, ob und unter welchem Namen der Player ein Verfügbarkeitsende liefert (`servustv.END_KEYS`), Codec-Leiter von ServusTV.

## 0.6.52 – filmfriend, Gesamtfrist für Anbieter-Abrufe (20. November 2026)
- Grundlage: Original-Antworten von filmfriend vom Mac (filmfriend_samples.zip, 14 Antworten ohne Login); die Tests lesen sie mit, wenn sie im Projektordner liegen.
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest Chromium, `dmax_joyn.cjs` mit filmfriend (Filme, Serien, kein Abspielen, Hinweis Bibliotheksausweis).
- Nicht geprüft (aus der Cloud gesperrt): echter Lauf über den ganzen filmfriend-Katalog (Zahl der Titel, Laufzeit, ob die Kinder- und Doku-Seiten eigene Suchen haben), ob `Accept-Language: de` deutsche Titel liefert (der Mac bekam ohne diese Angabe Englisch), Gesamtfrist am echten Netz.

## 0.6.50 – DMAX/TLC über die Website-Schnittstelle, ServusTV-Geosperre, Joyn-Titel (20. November 2026)
- Grundlage: Prüfung von 0.6.48 auf Björns Mac am echten Netz (Antworten von public.aurora.enhanced.live, 403 „geo blocked“ bei ServusTV, Joyn-Titel mit Zeichencodes).
- Automatisch: siehe Bericht zum PR (Python-Suite, Node-Tests, Browser-Klicktests). DMAX-Tests mit Antworten in der auf dem Mac gefundenen Form; ServusTV: Geosperre ohne Wiederholung, nicht „teilweise“, Übernahme aus `refused_pages`, normales 403 weiter mit Wiederholungen; Joyn: Zeichencodes.
- Nicht geprüft (aus der Cloud gesperrt): echter Abruf von public.aurora.enhanced.live (Feldnamen außer den auf dem Mac gesehenen), HGTV (weggelassen), Wiedergabe von DMAX/TLC (bewusst ausgeschaltet: Manifest 401 auf dem Mac).

## 0.6.49 – Werke ohne erkannte Art, Gründe je Sender (20. November 2026)
- Automatisch: gesamte Python-Suite (1580, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund, neu `unknown_reasons.cjs` (Spalte „Art offen“, Gründe je Sender und Sendung, Bildschirmfoto) ohne Befund. Neu `tests/test_v0649_unknown_rest.py`: schwache/mögliche Vorschläge, alte und neue Anbieterfehler, Rücknahme mit „Erneut prüfen“, Regeln sofort nach Update, Rubrik-Korrektur einmalig, TVDB-404-Treffer, gemerkte Erkennungsquote.
- Grundlage: Diagnose 20.11.2026 16:46 UTC (0.6.43, M3 Pro), Zahlen aus status.json; einzelne Vorschläge des echten Bestands waren nicht einsehbar.
- Nicht geprüft: Wirkung am echten Bestand (wie viele der 14.270 Werke mit Vorschlägen jetzt eingeordnet werden), Laufzeit der einmaligen Korrektur auf 685.000 Werken; Gegenprobe an einer Kopie auf Björns Mac steht aus.
 DMAX/TLC/HGTV, Joyn-Folgen, Red-Bull-Kennungen, Mac-Start (20. November 2026)
- Automatisch: gesamte Python-Suite (1568, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund, `redbull_live.cjs` und neu `dmax_joyn.cjs` (Plattform DMAX & Co. mit Abzeichen, Joyn-Serie mit Folgenliste „Kostenlos“/„Joyn+“) in Ordnung. Joyn-Lesung gegen drei echte Serienseiten vom 20.11.2026 (Navy CIS, Dittsche, Geordie Shore) geprüft.
- Grundlage: Joyn-Seiten von Björns Mac; DMAX/TLC/HGTV nach den öffentlichen Schnittstellen (disco-api, loma-cms), Red-Bull-Kennungen nach dem Befund auf dem Mac.
- Nicht geprüft (aus der Cloud gesperrt): echter Abruf und echte Wiedergabe bei DMAX/TLC/HGTV (Geosperre, Token, Angebotsfenster), echter Red-Bull-TV-Abruf mit den neuen Kennungen, Joyn-Seiten anderer Serienarten; macOS-Dialog nur unter Linux nachgestellt. Gegenprobe auf Björns Mac steht aus.

## 0.6.47 – Red Bull TV, WELT/n-tv im Live-TV, Mac-Start (20. November 2026)
- Automatisch: gesamte Python-Suite (1547, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund, Player-Spuren, Kinderecke und Einrichtungsassistent in Ordnung. Neu `tests/test_v0647_redbull_news.py`: Red-Bull-TV-Abruf in eigene Datenbank und Tabellen (ServusTV unberührt), zweiter Katalogbereich wird gefunden und gemerkt, kein Bereich → klare Meldung und `redbulltv_scope_missing`, Wiedergabe mit ServusTV-Mandant als zweitem Versuch, Kopierschutz abgelehnt und gemerkt, getrennte Laufkennungen; WELT spielt nach Prüfung (2 Minuten zwischengespeichert), n-tv nur Link, Fehler ohne Adresse protokolliert, WELT von Samsung TV Plus im selben Eintrag. Neu `tests/test_v0647_mac_launcher.py`: .app-Aufbau unter einem Zufallspfad, Startskript endet sofort, Server läuft in eigener Sitzung weiter, Start aus dem Terminal bleibt im Vordergrund, Laufzeit unabhängig vom Pfad. Neu `tests/browser/redbull_live.cjs` (Chromium): Plattform „Red Bull TV“ mit Film und Sendung, Live-TV-Gruppe „Nachrichten (privat)“, n-tv als Link zu n-tv.de, WELT fragt `/api/play?sender=welt` an.
- Grundlage: Red Bull TV nutzt dieselben Schnittstellen wie ServusTV (HAR vom 13.11.2026, tv-api.redbull.com/api-player.redbull.com); WELT-Adresse aus der Free-TV/IPTV-Liste (nur offizielle, freie Streams); n-tv steht dort nicht.
- Nicht geprüft (aus der Cloud gesperrt): echter Red-Bull-TV-Katalog (Bereich `/rbtv/…`, Startseite „discover“, Player-Mandant `rbtv`), echte Wiedergabe von Red Bull TV und WELT, Geosperren, ob n-tv.de einen freien Stream anbietet; macOS selbst (LaunchServices, App Translocation, Doppelklick bei hängender Instanz) nur nachgestellt unter Linux. Gegenprobe auf Björns Mac steht aus.

## 0.6.46 – Kinderecke mit Filmen und Serien, Vollbild beim Anbieter, Neustart nach „App beenden“ (20. November 2026)
- Automatisch: gesamte Python-Suite (1530, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund, Player-Spuren und Einrichtungsassistent mit echter Erweiterung in Ordnung. Neu `tests/browser/kids_corner.cjs` (Chromium): Werkkatalog mit Kinderfilm, Trickfilm, Kinderkrimi, Familiendrama, unabgeglichenem Titel und Serie mit Krimi-Folge; nur die eindeutigen Kinderinhalte erscheinen, Film und Folge spielen, nächste Folge wird angeboten, `/api/kids-play` lehnt alles andere mit 404 ab. Nachgestellte Anbieterseite: `autostart.js` meldet „fullscreen“, Player füllt das Fenster, erster echter Klick schaltet das Element-Vollbild ein, Esc räumt auf, Schalter „aus“ lässt alles wie bisher.
- Neustart: `tests/test_v0646_instance_restart.py` mit echtem Serverprozess (Linux, Python 3.13 und 3.14): „Beenden“ endet in unter 15 s mit Code 0 und der nächste Start läuft; ein zweiter Start meldet die laufende Instanz und beendet sich; eine eingefrorene Instanz (SIGSTOP, hält die Sperre, antwortet nicht) wird nach 12 s beendet und ersetzt. Paketprobe: Server aus dem macOS-ZIP gestartet, `/api/instance`, `/kinder`, Beenden.
- Nicht nachgestellt: der Hänger selbst. In der Cloud (leerer Bestand, Python 3.13 und 3.14) endete auch 0.6.45 sauber; die Ursache auf Björns Mac (großer Bestand, laufende Hintergrundarbeit) ist nicht belegt. Die Lösung wirkt unabhängig davon; hängt das Beenden wieder länger als 10 s, steht der Stand der Threads in `shutdown-hang.log`.
- Nicht geprüft: Vollbild auf den echten Seiten von Joyn, TOGGO, Crunchyroll, RTL+, Rakuten TV, JustWatch (aus der Cloud nicht erreichbar bzw. Anmeldung/Kopierschutz), `chrome.windows`-Vollbild in echtem Chrome auf macOS (Logik mit nachgestelltem `chrome.*` geprüft), Wirkung der Kategorie „Kinder“ auf Björns echtem Bestand, Wiedergabe echter Sender-/Anbieter-Streams in der Kinderecke, Safari/iPad, Windows (Prozess beenden über `tasklist`), NAS.

## 0.6.45 – Anbieter-Player, Player-Diagnose, ServusTV 403, Abo-Speicherbudget (20. November 2026)
- Automatisch: gesamte Python-Suite (1501, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund (neu: Reserve-Auswahl, Budgetfeld im Abo-Formular, Anbieter-Hinweis), Player-Spuren in Ordnung. Neu `tests/test_v0645.py`: verweigerte ServusTV-Seite gemerkt, übersprungen, nach 7 Tagen einmal ohne Pausen geprüft, wieder erreichbare Seite vergessen, Schub-403 weiter wiederholt; Joyn/RTL+/Crunchyroll nie abspielbar; Budget-Standard, Grenzen, Migration bestehender Tabelle; Budget voll → wartet, gesehenes Video macht Platz, ungesehenes bleibt; Reserve blockiert Einreihen und Start, „Jetzt versuchen“ nicht.
- Grundlage ServusTV: `servustv_sync_completed` aus Björns Diagnosen vom 16.–20.11. (immer `refused: 15`, `recovered: 0`).
- Nicht geprüft: echter Abruf bei ServusTV (tv-api.redbull.com aus der Cloud gesperrt), „Player nicht geladen“ in Björns Chrome (nicht nachstellbar; die nächste Diagnose zeigt `player_missing`, falls es wieder auftritt), echte Abo-Downloads mit Budget auf seinem Mac, Safari, NAS, Windows.

## 0.6.44 – Episodensuche, Ausgaben-Daten, Protokoll, Abo-Versatz, Dateinamen, Verwaltung oben (20. November 2026)
- Automatisch: gesamte Python-Suite (1489, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund (neu: „… verwalten“ direkt unter der Statuszeile auf allen elf Plattformseiten), Player-Spuren in Ordnung. Neu `tests/test_v0644.py`: Kontingent erschöpft → IMDb entscheidet (7 Tage), Ausfall stellt weiter zurück (bestehender Test), drei Datumsformen mit Gegenbeispielen, Protokoll-Stichprobe, langsame Anbieterantwort, Abo-Abstand und ein Abo je Lauf, Dateinamen (Emojis, Hashtags, ｜ ⧸, NFC), alter Dateiname wird weiter gefunden, vorhandener Kanalordner bleibt.
- Erkennungslücken mit den Stichproben-Titeln aus Björns Diagnose vom 20.11. 16:46 UTC nachgestellt (vorher None, jetzt Ausgabe).
- Pakete gebaut (SPK, QPKG mit QDK v2.5.3, deb, Linux, Windows-ZIP/Setup, macOS-ZIP), SHA256 geprüft, Version und CFBundleVersion 6044 im Paket kontrolliert.
- Nicht geprüft: Wirkung auf Björns Bestand (nächste Diagnose: `episode_sender_budget_session`, Protokolldauer), Dateinamen auf echtem exFAT/SMB, Safari, NAS, Windows.

## 0.6.43 – Werke ohne erkannte Art einordnen (20. November 2026)
- Automatisch: gesamte Python-Suite (1468, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund. Neu `tests/test_v0643_unknown_kind.py`: Regeln je Art mit Gegenbeispielen (Filmwort ohne Spielfilmlänge, datierte Ausgabe, Sammelrubrik), Ausschlüsse (ungeprüft, Vorschläge, Anbieterfehler, Prüfauftrag, Benutzerentscheidung), Hintergrunddurchgang mit Diagnosezusammenfassung, Intervall, Wiederholbarkeit, Einzelsendung wandert zur Sendung.
- Grundlage: Zählung „Art unbekannt“ je Sender aus status.json beider Diagnosen vom 20.11. (MacBook Air 0.6.40, MacBook Pro 0.6.42) und die Titelbeispiele aus `metadata_status`.
- Nicht geprüft: Wirkung auf Björns Bestand (die Diagnosen enthalten keine Titelliste der unbekannten Werke; die nächste Diagnose zeigt sie im Ereignis `unknown_classified`), Dauer des Lesedurchgangs auf USB, Safari, NAS, Windows.

## 0.6.42 – Datenbank auf USB-Laufwerk (20. November 2026)
- Automatisch: gesamte Python-Suite (1458, 4 übersprungen), alle Node-Tests. Neu `tests/test_v0642_usb_locks.py`: Staging-Datei beim Öffnen nie leer (Test schlägt ohne die Änderung fehl), vollständiges Schema, Fehlername im Protokoll, Verbund ohne Schreibvorgang bei leerer Runde, Einstellungen nur über `store_settings`, Protokollgröße.
- Befund aus Björns Diagnose vom 20.11. 08:32 UTC (0.6.40) ausgewertet: berichte/diagnose-2026-11-20.md.
- Nicht geprüft: exFAT-Verhalten selbst (Linux-Testumgebung ohne macOS/exFAT; Hypothese wird mit `sqlite_error` in der nächsten Diagnose bestätigt oder widerlegt), Wirkung auf die Sperren bei Björn, Safari, NAS, Windows.

## 0.6.41 – Episodensuche: Sendungsausgaben und Beiträge (19. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktests Chromium (`click_all`, `player_tracks`); Ergebnisse im PR. Neu `tests/test_v0641_episode_editions.py`: Regeln mit Gegenbeispielen (Drama-Kurzclip, nummerierte Folgen, historisches Datum im Folgentitel, Trailer, Priorität, „Prüfen“-Auftrag), IMDb „Episode dated …“ (Treffer, falsches Datum, zwei Ausgaben am selben Tag), Folgentitel mit Zähler, Geschwister in einem Durchgang, kein Senderabruf für datierte Ausgaben, Diagnosebeispiele, einmalige Neuprüfung.
- Muster an Björns Diagnose vom 19.11. 19:45 nachgezählt (Titel der erkannten Serienwerke, Laufzeitverdachte, Senderzähler). Die Diagnose enthält keine Titel je Episodenprüfung; deshalb neu `episode_unresolved_sample`.
- Nicht geprüft: Wirkung auf Björns Bestand (erst mit der nächsten Diagnose), echtes IMDb-Archiv (Testumgebung ohne Zugriff auf datasets.imdbws.com), Safari, NAS, Windows.

## 0.6.40 – Sammelstand 0.6.36–0.6.39 (19. November 2026)
- Nach dem Zusammenführen: gesamte Python-Suite (1437, 4 übersprungen), alle Node-Tests, Klicktest Chromium ohne Befund, Player-Spuren in Ordnung, Erweiterungs-Assistent mit echter Erweiterung ok (ein erster Lauf scheiterte an einer Wartezeit, zwei weitere Läufe grün).
- Pakete gebaut (SPK, QPKG, deb, Linux, Windows-ZIP/Setup, macOS-ZIP), SHA256 geprüft.
- Nicht geprüft: Björns Mac/Bestand, Safari, NAS, Windows.

## 0.6.39 – Erkennung ARD/ZDF (19. November 2026)
- Automatisch: siehe PR. Neu `tests/test_v0639_recognition_noise.py`: Suchtitel bereinigt (und echte Titel unverändert), Serienabfrage für nummerierte Teile, Datumsregel mit Gegenbeispielen, ARTE-Fremdsprachfassungen (Länge, deutsche Fassung, Anzahl), Neuzuordnung geprüfter Werke ohne Treffer (Werke mit Vorschlag und Filme bleiben).
- Regeln an den 1.086 erfolglosen Prüfungen aus Björns Diagnose 16:12 nachgezählt.
- Nicht geprüft: Wirkung auf Björns Bestand (Zahlen erst nach dem Formatdurchlauf in einer neuen Diagnose), Trefferquote der bereinigten Suchtitel bei TMDB/TVDB (Testumgebung ohne Anbieterzugriff).

## 0.6.38 – Einrichtungsassistent Chrome-Erweiterung (19. November 2026)
- Automatisch: gesamte Python-Suite (1411, 4 übersprungen), Node-Tests, Klicktests Chromium (`click_all`, `player_tracks`). Neu `tests/test_v0638_extension_wizard.py` (10): Ordner anlegen, nur Geändertes neu schreiben, alte Dateien entfernen (Fremdes bleibt), Status, Finder/Explorer/xdg-open und fehlender Dateimanager, Manifest und Skripte ohne Datenversand, Routen.
- Neuer Browsertest `tests/browser/extension_wizard.cjs` mit der echten Erweiterung in Chromium (geladen wie „Entpackte Erweiterung laden“, Entwicklermodus an): App legt den Ordner beim Start an; ohne Erweiterung Zustand „nicht installiert“ und Schritte; Erweiterung wird bei offener Seite geladen und meldet sich ohne Neuladen; App schreibt neue Fassung, Erweiterung lädt sich selbst neu und meldet die neue Version.
- Befund dabei: Chrome deaktiviert entpackte Erweiterungen beim Neuladen, wenn der Entwicklermodus aus ist; der Assistent setzt den Entwicklermodus voraus (Schritt 2).
- Pakete gebaut (SPK, QPKG, deb, Linux, Windows-ZIP/Setup, macOS-ZIP), SHA256 geprüft, `atlas_bridge.js` in jedem Paket.
- Nicht geprüft: Ziehen des Ordners aus dem Finder auf `chrome://extensions` und ⌘⇧G im Ordnerdialog auf Björns Mac, „Ordner im Finder zeigen“ unter macOS (`open -R`), Edge/Brave, Windows.

## 0.6.37 – Downloads als Liste, fehlende Dateien, Abos unter YouTube, Werkkatalog unter Plattformen (19. November 2026)
- Automatisch: gesamte Python-Suite (1421, 4 übersprungen), Node-Tests, Klicktest Chromium ohne Befund (neu: YouTube → Abos, Plattformen → ARD, ZDF & Co., alter Link „legacy“). Neu `tests/test_v0637_missing_files.py`: Wiederfinden über verschobenen Download-Ordner, Namenssuche mit Größenprüfung, zwei Kandidaten bleiben offen, Entfernen nur fehlender fertiger Einträge, Umzug „übernehmen“ schreibt nur vorhandene Pfade um.
- Echter Server mit Testdaten im Browser (Chromium): Gruppe „Datei fehlt“, automatische Suche fand 1 von 3 Dateien im neuen Ordner, Detailzeile ohne Überlauf, Bildschirmfotos.
- Nicht geprüft: Björns echter Bestand nach dem Umzug auf /Volumes/Docking, Safari, NAS, Windows.

## 0.6.36 – Kindervideos von YouTube (19. November 2026)
- Automatisch: siehe Bericht im PR. Neu `tests/test_v0636_youtube_kids.py`: Laufzeitsuche (eigenes Deno zuerst), `--js-runtimes` nur bei neuem yt-dlp, Versionsabfrage einmalig, altes System-yt-dlp tritt zurück, Deno-Installation mit Prüfsumme (manipuliert → Fehler), Release-Dateinamen je System, Deno-Fehler nicht fatal, einmaliges Neueinreihen.
- Geprüft gegen das offizielle yt-dlp 2026.10.26: Optionen `--js-runtimes`/`--remote-components` vorhanden, `yt_dlp_ejs` im Zipapp enthalten, Client-Logik (visionos ohne JS, Kindervideo-Hinweis) im Quelltext.
- Nicht geprüft: echter Download eines Kindervideos (youtube.com ist aus der Testumgebung gesperrt), Deno-Download auf Björns Mac.

## 0.6.35 – Start ohne Indexanlage (19. November 2026)
- Automatisch: gesamte Python-Suite (1402, 4 übersprungen), Node-Tests, Klicktest Chromium. Neu `tests/test_v0635_deferred_index.py`: Schema ohne Index, Auswahl ohne Index, Aufbau im Hintergrund einmalig, Fehler wird gemeldet statt geworfen.
- Echter Start mit synthetischer 868-MB-Datenbank (400.000 Werke) ohne Index: Adresse nach 0,8 s, Index danach im Hintergrund (0,3 s auf SSD).
- Nicht geprüft: Dauer der Indexanlage auf Björns Docking-2, macOS-App-Start auf seinem Mac, NAS, Windows.

## 0.6.34 – Sammelstand 0.6.32 + 0.6.33 (19. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest Chromium auf dem zusammengeführten Stand; Pakete gebaut, SHA256 geprüft.

## 0.6.32 – IMDb-Archiv an eigenem Ort (19. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktests Chromium. Neu `tests/test_v0630_imdb_location.py`: Umzug auf ein Laufwerk mit Prüfung und Umschalten ohne Neustart, Löschen des alten Orts, zurück in den Datenordner, Übernahme eines vorhandenen Archivs (Kopie darüber gesperrt), Warten auf laufenden Neuaufbau, Systemumzug ohne altes Archiv, fehlendes und verschwindendes Laufwerk.
- Nicht geprüft: Umzug von 21,8 GB auf Björns Docking-2 (Dauer), Abfragezeit dort, NAS, Windows.
## 0.6.33 – Auswahl mit SQLite 3.45 (19. November 2026)
- Automatisch: gesamte Python-Suite mit Python 3.12/SQLite 3.45.1 und 3.13/SQLite 3.53.1; `tests/test_v0631_identity_pick.py` mit 3.45.1 vorher rot, jetzt grün.

## 0.6.31 – Hauptworker-Auswahl (19. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktests Chromium; neuer Test mit altem Code rot, mit neuem grün. Synthetische Messung 690.000 Werke: Auswahl 0,19 s → 0,002 s, ohne Zeilenlesen.
- Nicht geprüft: Björns Datenbank auf Docking-2 (Dauer der einmaligen Indexanlage dort), NAS, Windows.

## 0.6.29 – Sammelstand (19. November 2026)
- Automatisch: gesamte Python-Suite (1385, 4 übersprungen), Node-Tests, Klicktests Chromium (`click_all.cjs` ohne Befund, `player_tracks.cjs` in Ordnung).
- Nicht geprüft: Björns Mac mit Docking/Docking-2, exFAT real, NAS, Windows.

## 0.6.28 – Diagnose 19.11. (19. November 2026)
- Automatisch: gesamte Python-Suite (1380, 4 übersprungen), Node-Tests, Klicktest Chromium (`click_all.cjs` ohne Befund). Neu `tests/test_v0628_diagnose_1911.py` (12): Veröffentlichen ohne Hardlinks (Errno 45 nachgestellt), nie überschreiben, Neueinreihen, Wiederholung bei Verbindungsabbruch, Zähler bei Teilfehler, Zähler der Werkzuordnung.
- Nicht geprüft: echtes exFAT-Laufwerk am Mac (nur mit nachgestelltem Errno 45), echter YouTube-Abruf (kein Schlüssel in der Testumgebung), NAS, Windows.

## 0.6.27 – YouTube-Abos im Dashboard, Katalogtabelle, gegliederte Downloads (19. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests, Klicktest Chromium (`click_all.cjs` inkl. Quelle „YouTube-Abos“ und Katalogtabelle). Neu `tests/test_v0627_dashboard_abos.py`.
- Ablauf mit echtem Server und Beispieldaten (3 Abos, 19 Abo-Aufträge, Chromium 1600 px): Dashboard „Alle“ und „YouTube-Abos“, Downloads gegliedert, Katalogtabelle, Plattformkarte, Aufgaben – ohne Skript- oder Serverfehler.
- Nicht geprüft: Björns Mac mit echtem Bestand (viele Kanäle/Aufträge), Safari, iPad, NAS.

## 0.6.26 – Dienst bei Umzug und langsamem Laufwerk (19. November 2026)
- Automatisch: gesamte Python-Suite (1351, 4 übersprungen), Node-Tests, Klicktests Chromium. Neu `tests/test_v0626_busy_drive.py`: hängender Teil im Diagnose-Export endet nach der Frist, hängende Laufwerksliste blockiert die Speicherorte-Anzeige nicht, Pausen nur im Umzug-Thread, startup.log aus dem Startordner.
- Ablauf mit echtem Server (Chromium): „Diagnose-ZIP herunterladen“ liefert das ZIP in 0,3 s.
- Nicht geprüft: Wirkung der E/A-Drosselung auf Björns Mac mit Docking-2 (nur dort messbar), NAS, Windows.

## 0.6.25 – Sicherer Rückweg und Wächter (19. November 2026)
- Automatisch: gesamte Python-Suite (1342, 4 übersprungen), Node-Tests, Klicktests Chromium (`click_all.cjs`, `player_tracks.cjs`). Neu `tests/test_v0625_storage_safety.py`: Björns Fall (Ziel nach Abschluss weg) → Meldung mit Rückweg, Rückstellung ändert weder Standardort noch Kopie, „Alte Daten löschen“ danach verweigert, Startskript-Aufruf, Wächter inkl. kurzem Aussetzer, WAL-Kopie ohne Nebendateien.
- Ablauf mit echtem Server (Linux, Chromium): Datenordner im Betrieb entfernt → Server endet nach ~20 s mit Exit 3 und Hinweistext; Laufwerk zurück, in Einstellungen „Bisherigen Ort wieder verwenden“ → Neustart, App läuft am Standardort, Hinweis auf nicht mehr benutzte Kopie.
- Nicht geprüft: macOS-Dialog mit drittem Knopf (osascript nur auf dem Mac), Björns Docking-2, NAS, Windows.

## 0.6.24 – Episodensuche (17. November 2026)
- Automatisch: gesamte Python-Suite; nachgestellte Fälle mit lokalem IMDb-Archiv (TMDB-Jahr ±1, „Folge 12: Titel“, „Titel (S01/E12)“, „Titel (Folge 12)“): mit 0.6.23 kein Treffer, mit 0.6.24 Treffer bei unveränderter Serienidentität. Auswahl der nächsten Folge bei 200.000 Einträgen: 1,2 s → 1 ms. Klicktest Chromium.
- Nicht geprüft: Trefferquote mit Björns echtem Katalog und IMDb-Archiv (21,8 GB); echte IMDb-Daten sind in der Testumgebung nicht abrufbar.

## 0.6.23 – Prüfung im laufenden Betrieb (16. November 2026)
- Automatisch: gesamte Python-Suite; Björns Fehlerbild nachgestellt (Protokoll wächst, Verbund-Ereignisse kommen hinzu und verschwinden zwischen Kopie und Prüfung): mit 0.6.22 „failed“, mit 0.6.23 „ready“, Abschluss beim Start zieht beides nach. Klicktest Chromium.
- Auf dem Gerät (Björn, 17.11.2026): Umzug „System und Datenbank“ auf dem MacBook Air nach /Volumes/Docking-2/MediathekAtlas/System mit 0.6.23 erfolgreich („das hat geklappt“). Weiterhin nicht geprüft: Downloads-/Zwischenspeicher-Umzug am Mac, NAS, Windows.

## 0.6.22 – Umzug großer Datenbanken (16. November 2026)
- Automatisch: gesamte Python-Suite; neue Tests für schrittweise Datenbankkopie bei gleichzeitigen Schreibzugriffen (kein Neubeginn, Kopie konsistent), Abbruch mitten in der Datei, Strukturprüfung ab 512 MB. Probelauf mit 565-MB-Datenbank: 39 Fortschrittsmeldungen, Strukturprüfung statt quick_check. Klicktest Chromium.
- Nicht geprüft: Dauer auf Björns MacBook Air mit externem Laufwerk (5,5-GB-catalog.db, 21,8-GB-IMDb-Archiv).

## 0.6.21 – Sammelstand 0.6.19 + 0.6.20 (16. November 2026)
- Skriptprüfung: jede von PR #70 und #71 hinzugefügte Zeile steht im zusammengeführten Stand (außer Versionsangaben). Testläufe siehe PR.

## 0.6.20 – Speicherorte mit Umzug (16. November 2026)
- Automatisch: gesamte Python-Suite, `tests/test_v0620_storage_locations.py` (offene WAL-Datenbank konsistent kopiert, Wiederaufnahme ohne Doppelkopie, Abbruch ohne halbe Datei, Inhaltsabweichung erkannt, Download- und Abo-Umzug mit Pfadänderung in catalog.db, Warten auf laufenden Download, System-Umzug mit Nachkopieren beim Start, Rückweg an den Standardort, abgezogenes Laufwerk → Meldung statt leerem Neuanfang, Löschen nur nachweislich gleicher Dateien).
- Ende-zu-Ende mit echtem Server (Linux): Downloads umgezogen, System umgezogen, „Jetzt neu starten“ (gleiche PID, gleicher Port), Altdaten gelöscht, danach Laufwerk entfernt → Start endet nach 30 s mit Code 3 und Meldung, nichts neu angelegt. Klicktest Chromium.
- Nicht geprüft: echtes externes Laufwerk/exFAT und SMB-Freigabe am Mac, macOS-Dialog im Startskript, NAS-Pakete, Windows (Neustart dort von Hand).

## 0.6.19 – Korrekturen aus der Diagnose von 0.6.18 (16. November 2026)
- Automatisch: gesamte Python-Suite, Node-Tests; neu `tests/test_v0619_diagnose_0618.py`, Crunchyroll-Tests mit nachgebildeter Filmliste (Einträge vom Typ „series“).
- Nicht geprüft: echte Antwort von crunchyroll.com (aus der Cloud gesperrt); die Zahl 168 ist aus 1.690 − 1.522 geschlossen. Die nächste Diagnose zeigt `list_stats` mit `films` je Liste.

## 0.6.18 – Sammelstand 0.6.14–0.6.17 (16. November 2026)
- Skriptprüfung: jede von PR #66, #67 und #68 hinzugefügte Zeile steht im zusammengeführten Stand (außer Versionsangaben). Testläufe siehe PR.

## 0.6.17 – Crunchyroll-Filme als Serie (16. November 2026)
- Neu getestet mit nachgebildeter Liste nach Björns Beispiel: Ein-Folgen-Serie wird Film (Seite `/de/series/…`), nach dem Öffnen Wiedergabeseite und Laufzeit; laufender Simulcast mit einer Folge bleibt Serie; „… The Movie“ mit 2 Folgen wird Film; „Filmriss …“ mit 12 Folgen bleibt Serie; zweite Filmliste entfällt, sobald Filme erkannt sind.
- Nicht geprüft: echte Felder `episode_count`/`season_count`/`is_simulcast` in der Liste von crunchyroll.com (gesperrt). `list_stats.single_episode` in der nächsten Diagnose zeigt die Zahl der Treffer.

## 0.6.16 – ServusTV-Katalog (16. November 2026)
- Automatisch: gesamte Python-Suite, `node --check`/Node-Smoke-Tests; `tests/test_v0601_servustv.py` erweitert (lange Clips, Ereignisseiten, Teaserkacheln, Film-Seiten, einzelne 403 übersprungen, Schwelle für „teilweise“).
- Abgleich mit Björns HAR vom 13.11.2026 (nur die darin enthaltenen Karten): alt 397 Folgen/83 Sendungen/30 Filme → neu 580/104/33, dazu 18 Sportseiten zum Weiterlesen.
- Nicht geprüft: echter Abruf bei ServusTV (tv-api.redbull.com aus der Bauumgebung gesperrt), Laufzeit und 403-Verhalten mit den zusätzlichen Seiten, Wiedergabe der langen Clips.

## 0.6.15 – Crunchyroll-Filme, zweiter Versuch (16. November 2026)
- Diagnose 0.6.13 ausgewertet (siehe CHANGELOG). Neu getestet: Liste, die `type=movie_listing` mit Serien beantwortet, führt zur zweiten Liste `type=movie` und zum Film mit direkter Wiedergabeseite; Zählwerte ohne Titel; funktionierende Filmliste fragt nicht doppelt.
- Nicht geprüft: echte Antworten von crunchyroll.com (gesperrt). Ob Filme ankommen, zeigt Björns nächste Diagnose (`crunchyroll.list_stats`).

## 0.6.14 – Abo-Videos pro Stunde (16. November 2026)
- Diagnose 0.6.13 von Björn ausgewertet (Ablauf siehe CHANGELOG).
- Automatisch: gesamte Python-Suite (1291 Tests, 3 übersprungen), Klicktest Chromium ohne Befund; echter Server: Auswahl zeigt 4/h (alle 15 Min.), Umstellen auf 2 speichert und zeigt alle 30 Min.; neu `tests/test_v0614_abo_pacing.py` (7): Standard 4/h mit 15 Min. Abstand, Klicks von Hand und „Jetzt versuchen“ ohne Wartezeit, Einstellung und ungültige Werte, zurückgestellte Uhr, Bot-Sperre ab 1 Std., Verdrahtung.
- Nicht geprüft: ob 4 Videos pro Stunde bei Björns Anschluss die Sperre wirklich vermeiden (echtes YouTube aus der Bauumgebung gesperrt).

## 0.6.13 – Abo-Downloads (16. November 2026)
- Automatisch: gesamte Python-Suite (1284 Tests, 4 übersprungen), `node --check` und Node-Smoke-Tests, Klicktest Chromium ohne Befund; neu `tests/test_v0613_download_retry.py` (14): Abstände und Aufgeben, Pause der Quelle mit „Jetzt versuchen“, Einteilung der yt-dlp-Fehler, Phasen, Abbruch eines Downloads ohne Daten (mit verkürzter Frist), Pausen nur für Abo-Downloads, Wiedereinreihen nach dem Update, Abo-Prüfung während der Pause, Grund am Abo-Video.
- Echter Server mit einem Abo-Auftrag „kein Bot“ (Fehler aus 0.6.12) und einem unterbrochenen Abo-Download: nach dem Start beide „Geplant für …“ (15 Min. bzw. 1 Min.), Karte im Download zeigt die Phase statt „Geschwindigkeit wird ermittelt“ (Chromium).
- Nicht geprüft: echtes YouTube (aus der Bauumgebung gesperrt), ob YouTube die Bot-Prüfung bei Björn nach der Pause wieder aufhebt, Safari/Firefox, NAS.

## 0.6.12 – Sammelstand 0.6.6–0.6.11 (16. November 2026)
- Prüfung, dass jede von PR #58 und #62 hinzugefügte Zeile im zusammengeführten Stand steht (außer Versionsangaben).
- Ergebnisse der Testläufe siehe PR.

## 0.6.11 – YouTube-Abos je Profil (16. November 2026)
- Automatisch: gesamte Python-Suite (1254 Tests, 4 übersprungen), Klicktest Chromium.
- Echter Server mit der Datenbank aus 0.6.7 (alte Tabelle, 3 Abos, eins ohne Kinderecke): Umbau beim Start, Kinderecke zeigt nur die zwei Kinder-Kanäle, `/api/watch-home` nur den dritten; Verwaltung mit Reitern, neues Abo desselben Kanals unter „Für mich“, Einstellungen aufklappen (Chromium, Bildschirmfotos).
- Nicht geprüft: echtes YouTube, Safari/Firefox, NAS.
## 0.6.10 – Crunchyroll mit Filmen (16. November 2026)
- Ursache aus Björns Diagnose (0.6.8): Katalogabruf erfolgreich, 1.690 Serien, 0 Filme; Zugang über den Web-Client klappt (`client: web`), also kein Cloudflare-Problem.
- Automatisch: gesamte Python-Suite und Node-Smoke-Tests (Ergebnis siehe PR). Neu: Filme aus der Liste `movie_listing`, Abfragen mit `type`, Teil-Ergebnis bei gescheiterter Filmliste, Neuladen eines alten Katalogs.
- Nicht geprüft: echte Antwort von crunchyroll.com auf `type=movie_listing` (aus der Bauumgebung gesperrt). Bleibt die Filmzahl bei 0, bitte Diagnose schicken.

## 0.6.9 – Korrekturen aus der Diagnose vom 16.11.2026 (16. November 2026)
- Diagnose-ZIP ausgewertet (0.6.8, macOS arm64, Python 3.14.10, 23.245 Ereignisse von 15.11. 22:07 bis 16.11. 09:05 UTC).
- Automatisch: gesamte Python-Suite (1247 Tests, 4 übersprungen), `ruff` (F, E9) für alle geänderten Module.
- Neu: `tests/test_v0609_diagnose.py` (9) – Frist für Ausgaben einer Sendereihe (alle Anbieter, Streuung begrenzt, andere Fälle unverändert), Dienst-Durchlauf mit IMDb-Offline-Ergebnis (scheitert mit 0.6.8, grün mit 0.6.9), Hintergrund-Erneuerung des Katalogstands, Werkzeugbericht, Netzkino-Hinweis, Aufbau von `/api/state`.
- Echter Server (leeres Datenverzeichnis): `/api/state` 0,1 s bzw. 0,004 s, Werkzeuge erkannt; Diagnose-ZIP mit `recognition` (fertig) und `runtime`. Python 3.14.6: `ytdl_bridge.load()` ohne `SyntaxWarning`.
- Nicht geprüft: Wirkung auf Björns Mac mit 685.000 Werken (die Last durch die täglichen Neuprüfungen sinkt erst, wenn jede betroffene Ausgabe einmal neu geprüft wurde, also binnen eines Tages); ob die 5–16 s von `/api/state` wirklich von Katalogzählung oder Werkzeugprüfung kamen (in einer Testdatenbank mit 685.000 Werken dauerte die Zählung 0,1 s) – das zeigt erst `state_slow_parts` in der nächsten Diagnose. Pakete: QPKG nur aus der CI.

## 0.6.8 – Ansehen-Modus für Erwachsene (15. November 2026)
- Automatisch: gesamte Python-Suite (1238 Tests, 4 übersprungen), Node-Smoke-Tests (4), Klicktest Chromium inkl. `/ansehen` (ohne Befund).
- Neu: `tests/test_v0608_watch_mode.py` (10) – Offline-Liste (nur fertige, vorhandene Dateien, neueste zuerst, ohne Abo-Videos, Fortschritt/gesehen, Folgen-Beschriftung, unsichere Bildadressen verworfen), Kinderecke weiter nur Kinder-Abos, Ansehen-Modus mit allen Abos, Adressen, Skriptliste, Vollbild vor dem Player, Seitenschlüssel für lokale Dateien.
- Echter Server mit künstlichen Daten (Pluto TV, Plex, YouTube, Netzkino-Startbestand, 4 Abos mit 16 Videos, 3 Offline-Filme, echte MP4-Datei, Chromium) auf Desktop 1440 px, iPad quer und iPhone 13: Startseite mit Reihen, Filme, Live-TV, Offline, Suche, Titelseite und zurück, Player bildschirmfüllend. Gefunden und behoben: Seite im Vollbild lag über dem Player (Vollbild jetzt vor dem Öffnen abgewartet); lokale Dateien bekamen zuerst 403 (Seitenschlüssel fehlte).
- Nicht geprüft: echte Anbieterdaten und -bilder (aus der Bauumgebung gesperrt), Safari/iPad-Vollbild (iPhone kennt Vollbild nur für Videos), Firefox/WebKit nur in der CI, Fernseher-Browser, NAS-Hardware. QPKG nur aus der CI (QDK hier nicht installierbar).

## 0.6.7 – YouTube-Kanal-Abos und Kinderecke (14. November 2026)
- Automatisch: gesamte Python-Suite (1228 Tests, 4 übersprungen), Node-Smoke-Tests (4), Klicktest Chromium (ohne Befund).
- Neu: `tests/test_v0607_youtube_abos.py` – „nur neue“ mit Startbestand und späterem Upload, „alle“ mit Reihenfilter und Nachholen, Shorts, Schalter aus (nichts geladen, Hinweis), abgelaufene Videos nie neu, Höchstzahl entfernt nur gesehene, Fehler am Abo, yt-dlp-Liste ohne Schlüssel, Kinderecke (neu/angefangen/Reihenfolge), Ziel nur im Downloadordner, MP4-Umwandlung, Adressen und Planer.
- Echter Server mit künstlichen Daten (3 Abos, 12 echte MP4-Dateien, Chromium): Kinderecke mit Kanal-Knöpfen, NEU/Haken, Video startet im Vollbild direkt aus der Datei (`raw=1`), am Ende „Gleich geht's weiter mit …“, „Zurück“ verlässt Vollbild; Verwaltung zeigt Abos, Zahlen und Hinweis „yt-dlp fehlt“.
- Nicht geprüft: echtes YouTube (aus der Bauumgebung gesperrt) – weder Kanalliste per yt-dlp/API noch Download; Safari/iPad-Vollbild, Firefox; NAS-Hardware.
## 0.6.6 – Untertitel und Tonspur im Player (14. November 2026)
- Automatisch: gesamte Python-Suite, Node-Smoke-Tests, Klicktest Chromium, neuer Player-Test `tests/browser/player_tracks.cjs` in Chromium (Firefox/WebKit nur in der CI), `ruff` (F, E9).
- Von Hand in Chromium: echter HLS-Stream mit zwei WebVTT-Untertitelspuren über hls.js (Wahl, Umschalten, „Aus“, Merken); lokale MKV mit zwei Tonspuren und eingebetteten SRT-Untertiteln (Spurenliste per ffprobe, WebVTT-Ausgabe, ffmpeg-Ausgabe mit englischer Spur).
- Nicht geprüft: echte Plex-Streams und -Untertitel (kein Zugang zu Anbietern in der Testumgebung), ob Plex die Untertitel als Begleitdatei (`key`) oder nur eingebettet liefert; Untertiteldateien von ARD/ZDF/arte live; Safari.

## 0.6.5 – Sprachen je Titel (14. November 2026)
- Sammelstand (0.6.1 + 0.6.2 + 0.6.3 + 0.6.4 + Sprachen) automatisch: gesamte Python-Suite (1210 Tests, 3 übersprungen), Node-Smoke-Tests (4), Klicktest Chromium (ohne Befund), `ruff` (F, E9) für alle geänderten Module.
- Sichtprüfung mit Testdaten (Chromium): Katalog mit Filter „Originalfassung“, Kachel „🗣 DE · OV · UT DE“, Titelseite eines Mediathek-Films mit regulärer Fassung + OmU, Titelseite eines Pluto-TV-Films mit im Stream erkannten Spuren.
- Nicht geprüft: echte Anbieter (kein Netz zu den Anbietern in der Testumgebung). Ob Pluto TV, Rakuten TV, Joyn, TOGGO, Plex und RTL+ in ihren Katalogantworten Sprachfelder liefern, ist ungeklärt; ohne Felder bleibt es bei Stream-Prüfung, Titelzusätzen und Annahme. Ob die HLS-Listen der Anbieter `LANGUAGE` setzen, zeigt erst das Abspielen. JustWatch-Sprachen (GraphQL `audioLanguages`) bewusst nicht abgefragt, um die Katalogabfrage nicht zu gefährden. Laufzeit des Sprachfilters mit dem vollen Mediathek-Katalog (~700.000 Werke) auf NAS ungemessen. Firefox/WebKit nur in der CI.

## 0.6.4 – YouTube „Filme & TV“ (14. November 2026)
- Automatisch: gesamte Python-Suite (1176 Tests, 3 übersprungen), Node-Smoke-Tests.
- Im Browser (Chromium, künstliche Daten): Knopf nimmt die Quelle auf und verschwindet; geschützter Film zeigt „↗ Bei YouTube ansehen“ ohne Offline-Knopf, einbettbarer Film „▶ Ansehen“; keine Skriptfehler.
- Nicht geprüft: echter Abruf bei JustWatch und YouTube (beide aus der Entwicklungsumgebung gesperrt). Unbestätigt sind das Kürzel des JustWatch-Pakets für YouTubes Gratisfilme in Deutschland (deshalb Namenssuche mit Rückfall) und ob JustWatch diese Angebote für Deutschland vollständig führt. Firefox/WebKit nur in der CI; NAS, macOS, Windows ungeprüft.

## 0.6.3 – Plex offline (14. November 2026)
- Automatisch: gesamte Python-Suite, Node-Smoke-Tests, Klicktest Chromium, `ruff` (F, E9) für die geänderten Module.
- Neu: `tests/test_v0603_plex_offline.py` (Film ohne Kopierschutz in der gemeinsamen Warteschlange, Folge als Serienfolge benannt, Ablehnung von kopiergeschützten Titeln/Serien/Live-Sendern, kein Token im Auftrag, Adresse erst beim Download, Titelseite, Route, Netzprüfung mit gepatchtem Kontext).
- Browser (Chromium, nachgestellter Plex-Katalog ohne Netz): Kachel zeigt „⬇ Offline speichern (30 Tage)“ nur bei Titeln ohne bekannten Kopierschutz, kopiergeschützter Titel nur „Bei Plex ansehen“; Auswahl-Dialog → „Vorgemerkt“; Bereich „Offline-Kopien von Plex“ zeigt den Auftrag. Der Download selbst scheiterte erwartungsgemäß am fehlenden Netz („Plex ist nicht erreichbar“).
- Nicht geprüft: echter Plex-Download (Plex ist in der Bauumgebung gesperrt), DASH-Kopie mit ffmpeg gegen echte Plex-Streams, Safari/Firefox, echte NAS.

## 0.6.2 – API v1 und Geräteschlüssel (14. November 2026)
- Automatisch: gesamte Python-Suite (1181 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium inklusive Schlüssel anlegen, `/api/v1` mit Schlüssel aufrufen, Schlüssel löschen (ohne Befund).
- Echter Server, Einzelplatz: ohne Schlüssel 401 auf allen v1-Adressen (auch unbekannten), mit Schlüssel Katalog, Live, Merkliste, Downloads; Schlüssel öffnet keine andere Adresse (403); Merkliste schreiben und in der Weboberfläche wiederfinden; fertiger Download: Liste, Wiedergabe-Auskunft, Datei nur mit Ticket ohne Kopfzeile; verfälschtes Ticket 401; Ticket öffnet nur die Medienadressen; gelöschter Schlüssel 401; Schlüssel und Ticket stehen nicht im Protokoll.
- Echter Server, Netzwerkmodus mit Anmeldung: Schlüssel ersetzt die Anmeldung nur für `/api/v1`; alle anderen Adressen verlangen weiter die Anmeldung; nach 10 falschen Schlüsseln ist der Aufrufer gesperrt.
- Im Browser angesehen (Chromium, dunkel und hell): Karte „Geräte und Apps (API v1)“ mit neuem Schlüssel und Liste.
- Nicht geprüft: echte Clients (tvOS, Android), umgewandelte Streams (ffmpeg) über `/api/v1/stream` mit Ticket, Zugriff von einem zweiten Gerät im Netz, NAS-Hardware, Firefox/WebKit (nur CI).

## 0.6.1 – Routen-Tabelle (14. November 2026)
- Automatisch: gesamte Python-Suite (1171 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium (ohne Befund), `ruff` (F, E9) für `server.py` und `routing.py`.
- Vergleich alt gegen neu: Server 0.6.0 und 0.6.1 nebeneinander gestartet, 327 gleiche Aufrufe (56 GET-Adressen mit/ohne Parameter und mit/ohne Token, 51 POST-Adressen mit zwei Eingaben). Statuscodes und Antworten gleich; 12 Abweichungen nur durch Zeitstempel, Geräteschlüssel, Pfade.
- Echte Aufrufe im Test: Stufen (offen, angemeldet, mit Token), 404 für unbekannte Adressen und falsche Methode, jede GET-Adresse antwortet ohne Programmfehler.
- Nicht geprüft: POST-Adressen mit Netz- oder Systemwirkung (Abrufe, Updates, Beenden) im Vergleich; Netzwerkmodus mit Anmeldung nur über die vorhandenen Tests; Firefox/WebKit nur in der CI; echte NAS.

## 0.6.0 – Planer und Anbieter-Rahmen (14. November 2026)
- Automatisch: gesamte Python-Suite (1155 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium inkl. Profilauswahl in Verwaltung → System (ohne Befund).
- Start mit Hintergrundarbeit (70 s, ohne Netz zu den Anbietern): 31 Threads statt 52, `/api/system-monitor` meldet Profil; Profil „low“ per `/api/settings` übernommen, unbekanntes Profil abgelehnt.
- WAL: jede Anbieter-Datenbank nach dem Öffnen im Modus `wal` (Test); Rakuten-Test prüft jetzt auch die `-wal`-Datei auf Werbe-IDs.
- Nicht geprüft: echte NAS (Profil „Schwache Hardware“ wird dort automatisch gewählt), Datenordner auf Netzwerkfreigabe mit WAL, echte Katalogabrufe.

## 0.5.108 – Konsolidierung (14. November 2026)
- Automatisch: gesamte Python-Suite (1140 Tests, 4 übersprungen: macOS-Build, yt-dlp), Node-Smoke-Tests, Syntaxprüfung, Klicktest Chromium (ohne Befund). Im Browser (Chromium): Kachel mit Bild blendet den Titeltext aus, ohne Bild nicht; Haken „Besetzung“/„Fassungen“ ausblenden greift über die neuen Klassen.
- Neuabruf nach Update: Schleife jedes Anbieters einmal mit teilweisem Katalog laufen lassen → genau ein Abruf je Version (Test).
- Nicht geprüft: echtes Safari < 15.4 / Firefox < 121 (nur Chromium hier, Firefox/WebKit in der CI), echte Anbieter, NAS-Hardware.

## 0.5.107 – RTL+ Gratisbereich, Meine Abos (13. November 2026)
- Automatisch: gesamte Python-Suite (1135 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium (ohne Befund); im Browser: „Meine Abos“ in Verwaltung → Darstellung, Haken RTL+ zeigt sofort auch Abo-Titel mit „In deinem RTL+ Abo“, ohne Fehler. RTL+ gegen nachgebaute Antworten im Aufbau eines öffentlichen RTL+-Free-Clients (Ordner 193, Block-Pfade).
- Nicht geprüft: echter RTL+-Gastbereich und ob er alle kostenlosen Titel enthält; Anmeldung bei RTL+/Crunchyroll im Browser (liegt bei Björn).

## 0.5.106 – RTL+-Links (13. November 2026)
- Automatisch: gesamte Python-Suite (1132 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium (ohne Befund). Link-Schema aus Björns echter Adresse; ob jede Kachel den richtigen Namensteil (`seo`) liefert, prüft erst der Test bei Björn.

## 0.5.105 – Sammelstand 0.5.103 + 0.5.104 (13. November 2026)
- Nach dem Zusammenführen erneut: gesamte Python-Suite (1128 Tests, 3 übersprungen), Node-Smoke-Tests, Klicktest Chromium (ohne Befund).

## 0.5.104 – Korrekturen nach Diagnose (13. November 2026)
- Grundlage: Björns Diagnose (0.5.102, macOS): Plex 0 Titel (`/library/sections` → 404), RTL+ 144 Titel „teilweise“ (404), ServusTV-Abruf lief gerade, alter WordPress-Fehler stand noch da; alle Hosts per DNS/TLS erreichbar. Björns Bildschirmfoto: RTL+-Filmlink endet auf „Diese Seite existiert nicht“.
- Automatisch: gesamte Python-Suite (1121 Tests, 3 übersprungen), dazu Node-Smoke-Tests und Klicktest Chromium (siehe Commit). Neue Fälle gegen nachgebaute Antworten.
- Nicht geprüft: echte Plex-Hubs, echte RTL+-Linkadressen (kein Mitschnitt von plus.rtl.de; die Bauumgebung erreicht plus.rtl.de nicht).
## 0.5.103 – Kinder und Familie getrennt (13. November 2026)
- Automatisch: gesamte Python-Suite (1125 Tests, 4 übersprungen). Neu `tests/test_v05103_kinder_familie.py` (7 Tests): Labels, düstere Titel nie unter Kinder, FSK-Grenzen, Familie + Animation, FSK aus Plattform-Zeilen (Bewertung zählt nicht), alter Filterwert, Migration der gespeicherten Labels und ARD/ZDF-Filter/-Baum. Angepasst: Erwartungen „Kinder & Familie“ in älteren Tests (0.5.3, 0.5.38, 0.5.83, 0.5.87, TVDB, Metadaten).
- Nicht geprüft: Björns echter Bestand (wie viele Titel nach der Umstellung unter Kinder/Familie stehen), NAS-Hardware.

## 0.5.102 – RTL+ als Katalog, ServusTV nach HAR (13. November 2026)
- Automatisch: gesamte Python-Suite (1118 Tests, 3 übersprungen; der Bündeltest `test_runtime` braucht den neu gebauten macOS-Ordner), alle Node-Smoke-Tests, Klicktest `tests/browser/click_all.cjs` in Chromium (ohne Befund). `tests/test_v0601_servustv.py` (11 Tests) gegen Antworten im Aufbau von Björns Mitschnitt: Katalog über Seiten, Leisten und Sendungen mit Seitenwechsel (Offset 0/20), `reference`-Leiste übersprungen, Bildvorlage, Sendungs-Ids aus Karte bzw. Name, Clips ausgelassen, Fehler behält den Katalog, Live-Rückfall; Wiedergabe (Jugendschutz, Geosperre, Kopierschutz gemerkt, Live-Kanal), `streaming.resolve`, Titelseite. `tests/test_v0602_rtlplus.py` (9 Tests): Gast-Zugang, Ordner und Folgeseiten, Premium nur gezählt, Genres, Links, signierte Bilder, Erneuerung nach 401, Teilfehler und Ausfall behalten den Katalog, nie abspielbar, nur RTL-Hosts.
- Im Browser (Chromium, echter Server, Kataloge aus den nachgebauten Schnittstellen): Reiter ServusTV mit 1 Film, 2 Sendungen, 2 Live-Sendern („Live ansehen“); Reiter RTL+ mit 2 Filmen und 3 Serien, Kacheln mit „Bei RTL+ ansehen“ statt „Ansehen“, Titelseite mit „🔒 Kopiergeschützt · nur bei RTL+“; Dashboard-Quellen ServusTV (mit Live-Leiste) und RTL+; Reiter Live-TV mit ServusTV · 2. Keine Skriptfehler, keine fehlgeschlagenen Anfragen.
- Nicht geprüft: echte Schnittstellen von ServusTV und RTL+ (aus der Bauumgebung gesperrt). ServusTV: Aufbau aus dem Mitschnitt übernommen, Vollständigkeit des Katalogs und Geosperren offen. RTL+: Schnittstelle aus Open-Source-Clients, kein Mitschnitt; Link-Muster `plus.rtl.de/video-tv/<bereich>/<name>-<id>` und Ordner-Ids unbestätigt.

## 0.5.101 – ServusTV On (13. November 2026)
- Automatisch: gesamte Python-Suite (1111 Tests, 3 übersprungen), alle Node-Smoke-Tests, Klicktest `tests/browser/click_all.cjs` in Chromium ohne Befund. Neu `tests/test_v0601_servustv.py` (13 Tests) gegen nachgebaute Antworten: REST-Katalog mit zwei Seiten (130 Einträge), Sendung „Bergwelten“ mit Staffel/Folge, Filmformat bleibt Film, HTML-Entitäten und Tags entfernt; Sitemap-Rückfall mit Titeln aus der Player-Schnittstelle bzw. aus `video:`-Angaben, Nicht-Video-Seiten ausgelassen, Sitemaps mit DOCTYPE/ENTITY abgelehnt; Fehler behält den Katalog; Wiedergabe (geprüftes HLS, Zwischenspeicher, Jugendschutz- und Geosperre-Meldung, Kopierschutz gemerkt auch nach neuem Katalogauf), Live mit Ausweichadresse, `streaming.resolve`, Live-TV, Titelseite, Verdrahtung.
- Im Browser (Chromium, echter Server, Katalog aus der nachgebauten Schnittstelle): Reiter ServusTV mit 126 Filmen, 1 Sendung, 2 Live-Sendern; Titelseite mit „Abspielen“ und „Bei ServusTV ansehen“; Dashboard-Quelle ServusTV mit Live-Leiste; Reiter Live-TV mit Anbieter ServusTV · 2. Keine Skriptfehler, keine fehlgeschlagenen Anfragen.
- Nicht geprüft: echte ServusTV-Schnittstellen (gesperrt). Offen ist vor allem die Katalogquelle (Route und Feldnamen der WordPress-Schnittstelle bzw. Aufbau der Sitemaps), außerdem die Live-Adressen und Geosperren.

## 0.5.100 – Plex auf Basis 0.5.99 (13. November 2026)
- Die Prüfungen von 0.5.98 (unten) gelten weiter; für 0.5.100 erneut ausgeführt: siehe Zeile „Sammelstand“.
- Automatisch: gesamte Python-Suite (1051 Tests, 3 übersprungen), alle Node-Smoke-Tests. Neu `tests/test_v0598_plex.py` (8 Tests) gegen eine nachgebaute Plex-Schnittstelle: Bereiche und Seiten (230 Filme in drei Seiten), Rückfall auf Hubs, ein Gast-Zugang je Lauf, Erneuerung nach 401, Folgen, Wiedergabe (DASH ohne Schutz über ffmpeg ohne Adresse im Browser, `license` und `ContentProtection` abgelehnt und gemerkt, auch nach neuem Katalogauf), Live über `hls_guard`, Live-TV, Titelseite, Fehler behält den Katalog, keine Bilder mit Token.
- Im Browser (Chromium, echter Server, Katalog aus der nachgebauten Schnittstelle): Reiter Plattformen → Plex mit 60 Filmen, 1 Serie, 1 Live-Sender; geschützter Film zeigt „Bei Plex ansehen“, Titelseite mit „Nur beim Anbieter abspielbar“; Serien- und Live-Ansicht; Dashboard-Quelle „Plex“ mit Live-Leiste; Reiter Live-TV mit Anbieter Plex. Keine Skriptfehler, keine fehlgeschlagenen Anfragen.
- Nicht geprüft: Plex selbst (aus der Bauumgebung gesperrt). Offen ist damit, ob `/library/sections/<key>/all` für den Gratis-Katalog antwortet (sonst greifen die Hubs, die eventuell nicht alles zeigen), wie viele Titel in Deutschland ohne Kopierschutz kommen und ob ffmpeg die DASH-Streams mit Werbung sauber abspielt.
## 0.5.99 – Helles Design, Systemmonitor, Klicktest (13. November 2026)
- Automatisch: gesamte Python-Suite (1090 Tests, 3 übersprungen, nach dem Zusammenführen mit 0.5.96 und 0.5.97), alle Node-Smoke-Tests. Neu `tests/test_v0599_theme_monitor.py` (10 Tests): Farben wechseln die Seite und behalten den Farbton, Transparenz bleibt; Regeln mit mehreren Selektoren, Media-Abfragen, Zeichenketten mit Klammern, ausgenommene Flächen (Player, Hintergrundbild, Schatten, Keyframes); das echte Stylesheet ergibt ein ausgeglichenes Blatt mit hellem Grund und dunkler Schrift; Einstellung `theme` mit Standard „dunkel“; Arbeitsspeicher-Leser für Linux (auch alte Kernel) und macOS, Temperatur aus nachgebauten Thermalzonen, Hinweise (ruhig, ausgelastet, unbekannte Werte, zwei Ordner auf einem Laufwerk), Messung auf diesem Rechner; Verdrahtung; CI-Job für drei Browser.
- Klicktest `tests/browser/click_all.cjs` hier mit Chromium: alle Hauptansichten, zehn Bereiche der Verwaltung, neun Plattform-Reiter, Systemmonitor mit vier Werten, Umwandeln- und Nachweis-Block, Wechsel auf hell und zurück; ohne Befund.
- Im Browser (Chromium) angesehen: helles Design auf Dashboard (mit Netzkino-Kacheln ohne Bilder), Plattformen, Aufgaben, Status, Darstellung mit Vorschau-Kachel, Speicher, System, Einstellungen: lesbar, Akzentfarbe erhalten. Systemmonitor: Werte plausibel, Abruf alle fünf Sekunden nur bei offener Ansicht (nach dem Wechsel in eine andere Ansicht kein Abruf mehr).
- Nicht geprüft: Firefox und WebKit laufen erst in der CI (hier ist nur Chromium installiert); echtes Safari; helles Design mit echten Covern, Titelseite mit Hintergrundbild, Player und Live-TV-Logos (Anbieter aus der Bauumgebung gesperrt); Systemmonitor unter macOS und Windows (die Leser sind mit Beispieltexten getestet, der Windows-Aufruf gar nicht) und die Temperatur auf echter NAS-Hardware.

## 0.5.97 – Samsung TV Plus (13. November 2026)
- Automatisch: gesamte Python-Suite (1043 Tests, 4 übersprungen). Neu `tests/test_v0597_samsung_tvplus.py` (8 Tests): Parser (geschützte und ungültige Sender, nur https-Logos, abgelaufene Programmpunkte, fremdes Adressmuster abgelehnt), Speichern und Status, Fehler behält die Liste, Abrufregeln (erster Start, 12 h, Automatik aus, Region), „Jetzt/danach“-Text, Live-TV-Übersicht mit Abspiel-Verweis, Wiedergabe (Weiterleitung, DRM-Prüfung, Zwischenspeicher, gesperrte Sender), Verdrahtung.
- Mit der echten Senderliste (vom 13.11.2026, über GitHub geladen, weil i.mjh.nz aus der Bauumgebung gesperrt ist): 216 deutsche Sender, davon 16 mit Widevine → 200 aufgenommen, 14 Gruppen. Im Browser (Chromium, echter Server): Reiter Live-TV zeigt „Samsung TV Plus · 200“, Gruppenfilter, „Jetzt: … · danach …“; Klick auf „Live ansehen“ öffnet den Player, der wegen der gesperrten Umgebung „Samsung TV Plus ist nicht erreichbar“ meldet. Keine Skriptfehler.
- Nicht geprüft: Abruf von i.mjh.nz und jmp2.uk, echte Wiedergabe (Werbung, hls.js oder ffmpeg), Logos, macOS/NAS.
## 0.5.96 – Crunchyroll (13. November 2026)
- Automatisch: gesamte Python-Suite nach Zusammenführung mit 0.5.95 (1072 Tests, 3 übersprungen), alle Node-Smoke-Tests. Neu `tests/test_v0596_crunchyroll.py` (20 Tests): Felder von Serie/Film/Folge, Bilder nur von *.crunchyroll.com über https, „Kostenlos“ nur bei `is_premium_only: false`, Clips/Musik übersprungen, Cloudflare-Erkennung, feste Hosts; anonymer Zugang mit Rückfall auf den nächsten App-Zugang und erneutem Zugang bei HTTP 401; Katalog mit Seiten, Fehlschlag behält den Katalog, Filter Angebot/Sprache, Folgen bei Bedarf (zwischengespeichert, Serie wird bei Gratis-Folgen „Kostenlos“), Film-Eintrag lernt seine Seite; nie abspielbar (DRM); Titelseite, Registratur-Routen, gemeinsamer Index, YouTube-Vorschlag @CrunchyrollDE einmalig; Verdrahtung.
- Im Browser (Chromium, echter Server, mit nachgebildeten Antworten befüllter Katalog): Reiter „Crunchyroll“ (Katalogstatus, 3 Serien), Auswahl „Deutsche Synchronfassung“, Serienseite mit Staffeln/Folgen und „Bei Crunchyroll ansehen“, Dashboard-Quelle „Crunchyroll“. Keine Skriptfehler; nur Bilder von crunchyroll.com nicht ladbar (Host in der Bauumgebung gesperrt).
- Pakete: SPK, QPKG (QDK v2.5.3), macOS-ZIP, Windows-ZIP/-Setup, Linux tar.gz, .deb; jeweils `crunchyroll.py`, `crunchyroll_enrichment.py`, `web/crunchyroll.js` enthalten.
- Nicht geprüft: echte Antworten von crunchyroll.com (aus der Bauumgebung gesperrt), ob die bekannten App-Zugänge noch gelten und ob Cloudflare den Abruf aus Python durchlässt; Handle @CrunchyrollDE (youtube.com gesperrt); Chrome-Erweiterung auf der echten Crunchyroll-Seite.

## 0.5.95 – Archivnachweise (13. November 2026)
- Automatisch: gesamte Python-Suite (1052 Tests, 3 übersprungen), alle Node-Smoke-Tests. Neu `tests/test_v0595_archive_receipts.py` (17 Tests): Signatur gegen zwei Testvektoren aus RFC 8032, fehlerhafte Schlüssel und Signaturen; Prüfsummenvergleich (Treffer, Abweichung, keine Angabe); echter Download-Lauf mit ffmpeg: passende Prüfsumme wird vermerkt, abweichende verwirft den Download ohne Rest, andere Downloads werden nicht gemessen; Manifest und Auftrag tragen die Prüfsummen; Nachweis, Zweitkopie in beide Richtungen, sieben Arten gefälschter und neun Arten fehlerhafter Nachweise, geänderter Schlüssel, abweichende Quelle, Rückzug nach Löschen (auch bei falscher Uhr), erneute Prüfung (unverändert, verändert, fehlt), fehlende Nachweise, umgewandelte Kopie; Weg durch das Verbund-Journal; Verdrahtung.
- Im Browser (Chromium), zwei Installationen auf einem Rechner mit gemeinsamem Verbundordner („Mac mini“ und „NAS“): Nachweise auf A erstellt, B zeigt beide als „Nur auf anderem System“; nach dem Nachweis auf B zeigen beide Seiten „Zweitkopie belegt“ mit Namen des anderen Systems und „gleiche Quelldatei“; „Erneut prüfen“ meldet „unverändert“; nach dem Löschen auf A zeigt B wieder „Nur hier“. „Hier ebenfalls laden“ endet hier mit der Klartextmeldung, dass Archive.org nicht erreichbar ist. Keine Skriptfehler.
- Nicht geprüft: echte Downloads von Archive.org samt deren Prüfsummen (aus der Bauumgebung gesperrt; der Vergleich läuft im Test gegen einen nachgebauten Abruf), „Hier ebenfalls laden“ bis zum fertigen Download, zwei echte Geräte über MeshSync oder Direktverbindung, sehr große Dateien auf NAS-Hardware (Lesezeit), Zusammenspiel mit einem System älterer Version (laut Code werden unbekannte Ereignisse übersprungen, im Test nicht mit einer alten Version nachgestellt).

## 0.5.94 – Umwandeln (Encoder) (13. November 2026)
- Automatisch: gesamte Python-Suite (1035 Tests, 3 übersprungen), alle Node-Smoke-Tests. Neu `tests/test_v0594_encoder.py` (12 Tests): Plan und Ablehnung von Hochrechnen, Zielname, ffmpeg-Aufruf, Prüfregeln, Fortschritt; Warteschlange (fehlende Werkzeuge, doppelter Auftrag, Abbrechen, Liste leeren, Neustart); mit echtem ffmpeg (übersprungen ohne libx264): Kopie neben dem Original, Ersetzen nach bestandener Prüfung samt neuem Pfad im Download-Auftrag, abgelehntes Ergebnis lässt das Original stehen, Abbruch während des Laufs hinterlässt keine Teil-Datei; Verdrahtung von Server, Oberfläche und Paketliste.
- Im Browser (Chromium, echter Server, ffmpeg 6.1.1, zwei erzeugte Testvideos): Verwaltung → Speicher → „Umwandeln“. 1080p-Datei auf 720p: zweite Datei „Testfilm (2020) [720p].mkv“ (19,4 MB → 2,1 MB), Original unverändert. 720p-Datei auf 1080p: abgelehnt mit Klartext. 720p-Datei auf 480p mit „Original ersetzen“: Rückfrage, danach liegt unter demselben Namen die 480p-Datei (4,7 MB → 0,5 MB), die Speicherliste zeigt die neue Größe. Fortschritt läuft mit, „Liste leeren“ räumt die Einträge. Hauptansichten und alle Plattform-Reiter ohne Skriptfehler und ohne fehlgeschlagene Anfragen.
- Nicht geprüft: macOS, Windows, NAS-Hardware (Rechenzeit, Priorität), Filme in voller Länge, Quellen mit mehreren Ton- und Untertitelspuren aus echten Mediatheken-Downloads (nur erzeugte Testdateien), Safari und Firefox. Die zweite Datei neben dem Original erscheint nicht als eigener Eintrag in der Speicherliste, weil diese die Download-Aufträge zeigt.
## 0.5.93 – Videostart TOGGO/JustWatch, SAT.1 Joyn+ (13. November 2026)
- Automatisch: gesamte Python-Suite (1023 Tests, 4 übersprungen), alle Node-Smoke-Tests; neu `tests/test_v0593_videostart_plus.py` (SAT.1 Joyn+, Regionalfenster und Schwestersender frei, gespeicherter Katalog ohne neuen Abruf gekennzeichnet; Erweiterung).
- Chromium mit geladener Erweiterung, nachgebaute Seiten: TOGGO-artige Folge mit pinkem Kreis (div ohne Text, CSS-Modul-Klasse, reagiert nur auf pointerdown) → geklickt, Video läuft; Header-Links „TOGGO Plus“/„Merken“ nicht geklickt. JustWatch-artiger Mini-Player (video preload="none", kein Knopf) → läuft; Link „Bei Netflix ansehen“ nicht geklickt. Player mit unbeschriftetem Overlay → Klick in die Mitte, läuft. Ohne Kennung: nichts. Rakuten (Kostenlos ansehen + HDCP) und Joyn wie in 0.5.91 weiter grün.
- Nicht geprüft: echte Seiten von TOGGO und JustWatch, ob deren Player in einem fremden Rahmen liegt, und ob SAT.1 bei angemeldeten Joyn-Nutzern ohne Joyn+ läuft.
## 0.5.92 – Restliche Archive-Media-Module (13. November 2026)
- Automatisch: gesamte Python-Suite (1020 Tests, 3 übersprungen). Neu: `tests/test_v0592_scan_recovery.py` (15 Tests, gegen eine nachgebaute Archive.org-Suche mit Sortierung, Datumsbereichen und Treffergrenze: kleine Quelle, große Quelle in Zeitfenstern ohne Verlust oder Dublette an den Fenstergrenzen, 300 Uploads in einer Sekunde, wiederholte erste Seite, falsche Position, leere Seite, Fehlerarten und Wiederholungsgrenzen, Umstellung auf Zeitfenster nach Stillstand, „Neu durchsuchen“ mit Historie, Migration laufender Scans), `tests/test_v0592_archive_transfer.py` (5 Tests: Format und Inhalt des Exports, Import fügt nur Unbekanntes hinzu, Liste im ArchiveMedia-Format, neun Arten beschädigter Listen ändern nichts), `tests/test_v0592_archive_extras.py` (7 Tests: Blu-ray-Struktur, Playlists mit vollständigen und fehlenden Clips, Ablehnung fremder Dateinamen und zu großer Playlists, Einordnung weiterer Inhalte, Nachschlagen nur über die genannte Kennung).
- Im Browser (Chromium): Testbestand mit vier Scanquellen (fertig mit Lücke, große Quelle in Zeitfenstern, vor 0.5.92 begonnen, nach Fehler angehalten): Status, Abdeckung und Hinweise stimmen, „Neu durchsuchen“ setzt die Quelle auf Anfang. Liste gespeichert (Datei kommt als Download), Liste einer zweiten Datenbank eingelesen (1 neu, 1 bekannt), eine beschädigte Datei wird mit Klartext abgelehnt. Detailansicht eines Blu-ray-Uploads: Playlists, längster vollständiger Titel, weitere Inhalte mit Einordnung, ISBN-Zeile, „Dateibestand neu von Archive.org lesen“. Keine Skriptfehler.
- Nicht geprüft: gegen Archive.org selbst (aus der Bauumgebung gesperrt). Offen ist damit, ob Archive.org `response.start`, die Sortierung nach Kennung und `publicdate`-Bereiche so beantwortet wie in Archive Media beschrieben (dort im Einsatz), sowie echte Playlists, Open Library und MusicBrainz. Der Listen-Austausch ist nur zwischen zwei MediathekAtlas-Datenbanken und mit einer nachgebauten ArchiveMedia-Liste geprüft, nicht mit einer echten ArchiveMedia-Installation. Safari, Firefox, echtes Windows, NAS-Hardware wie bisher ungeprüft.

## 0.5.91 – Videostart bei Anbietern (13. November 2026)
- Automatisch: gesamte Python-Suite (993 Tests, 4 übersprungen), alle Node-Smoke-Tests; neu `tests/test_v0591_direct_start.py` (7 Tests: Manifest MV3 nur mit `storage` und den vier Hosts, ZIP-Inhalt und -Version, reproduzierbar, Versionsformat, Skript ohne Netz-/Lizenzzugriff, Route hinter dem Token, Verdrahtung aller Anbieter-Links, Pakete enthalten Erweiterung und Modul) und `tests/direct_start_smoke.cjs` (Joyn-Umschreibung, Kennung, fremde Hosts/`javascript:` unverändert, Schalter aus, Hosts = Manifest).
- Chromium mit geladener Erweiterung (aus dem heruntergeladenen ZIP), Anbieterseiten über Playwright-Routen nachgebaut (erfundene Inhalte, gleiche Hosts): Rakuten-Detailseite mit „Kaufen“, „Trailer ansehen“, „Alle akzeptieren“ und „Kostenlos ansehen“ → nur „Kostenlos ansehen“ geklickt, HDCP-Dialog mit „Weiter“ bestätigt („Abbrechen“ nicht), Video läuft (stumm, Autoplay-Sperre). Gleiche Seite ohne Kennung: nichts geklickt. Joyn-Player mit Play-Knopf: geklickt, Video läuft.
- MediathekAtlas im Browser (Chromium, echter Server): Einstellungen → „Videostart bei Anbietern“, ZIP-Download (7 Dateien), Schalter aus → Joyn-Link wieder Detailseite; Hauptansichten ohne Skriptfehler und ohne fehlgeschlagene Anfragen.
- Nicht geprüft: die echten Seiten von Rakuten TV, Joyn, TOGGO, JustWatch (aus der Bauumgebung gesperrt), also weder die tatsächlichen Knopf-Beschriftungen noch der echte HDCP-Dialog noch, ob Joyn `/play/…` ohne Anmeldung direkt abspielt. Die Joyn-Player-Routen stammen aus der Routentabelle im Mitschnitt. Edge/Brave nicht getestet; Safari/Firefox nicht unterstützt.

## 0.5.90 – Joyn-Live-Sender (13. November 2026)
- Automatisch: gesamte Python-Suite (980 Tests, 1 übersprungen); neu `tests/test_v0590_joyn_live_links.py` (5 Tests): jeder Sender bekommt seinen eigenen Player-Link (arte 1007, Naruto 1104, Sat.1 Bayern 1043, BBC Earth `bbc-earth`), keine zwei Sender teilen einen Link, nie die nackte Live-Seite; unbrauchbare Marken-IDs ergeben keinen Link; alter Katalog zeigt keinen falschen Link (Live-TV, Senderliste, Senderseite), Reparatur mit genau einer `Navigation`-Anfrage ändert nur die Senderlinks, nach Fehler eine Stunde Pause.
- Im Browser (Chromium, echter Server, Joyn-Katalog aus den 128 Sendern von Björns Mitschnitt): Reiter Live-TV zeigt 127 Joyn-Sender (ein Radio-Eintrag entfällt wie bisher) mit 127 verschiedenen Links, keiner auf die nackte Live-Seite; arte → `channel_id=1007`, Naruto → `1104`, SAT.1 → `2`, Hessischer Rundfunk unter „hr-fernsehen“. Mit künstlich gealterten Links: keine Links, Hinweis „Direktlink folgt nach dem nächsten Joyn-Abruf“. Keine Skriptfehler.
- Nicht geprüft: joyn.de selbst (aus der Bauumgebung gesperrt). Dass `channel_id` die Marken-ID erwartet, stammt aus dem JavaScript der Website im Mitschnitt, nicht aus einem Klick auf joyn.de.
## 0.5.89 – YouTube-Auflösung (13. November 2026)
- Automatisch: gesamte Python-Suite; neu `tests/test_v0589_youtube_resolution.py`: echte yt-dlp-Auswahl gegen gespeicherte Formatlisten (`--load-info-json`, übersprungen ohne yt-dlp), alte Angabe ergibt 480p, neue die höchste Stufe; Grenzen 1080/2160/480; Menü aus den angebotenen Höhen; HLS-Adressen bleiben auf dem Server.
- Manuell: VP9-Bild mit AAC-Ton als MP4 in Chromium nach dem Spulen (synchron).
- Nicht geprüft: welche Formate YouTube Björn für „Take My Breath Away“ wirklich anbietet (aus der Bauumgebung gesperrt). Bietet das Video selbst nur 480p an, bleibt es bei 480p; dann zeigt das Qualitätsmenü nur 480p und 360p.

## 0.5.88 – Staffel-Auswahl und Uploader (13. November 2026)
- Automatisch: gesamte Python-Suite (975 Tests, mit den Tests aus 0.5.86 und 0.5.87); neu `tests/test_v0588_archive_selection.py` (13 Tests): Wünsche und Ablehnung falscher Werte, eine Datei je Folge, Gründe bei fehlenden Folgen, belegte Tonspur vor Dateiname, Filme je Dateifamilie, nur Gewinner werden vorgemerkt (auch bei fremden Dateinamen in der Auswahl), Obergrenze 300, Bildhöhe und öffentliches Konto aus dem Manifest (E-Mail landet nicht im Ergebnis), Konten einmalig und pausiert, entfernte Konten bleiben weg, eigene Quellen behalten ihre Einstellungen, Hintergrundlauf gedrosselt.
- Im Browser (Chromium): Testbestand mit einem Serien-Upload (2 Staffeln, 14 Dateien). Detailansicht geöffnet, „Staffeln und Folgen auswählen“: 8 von 8 Folgen mit der 1080p-Originaldatei, Summe 5,2 GiB; mit „höchstens 480p“ und Staffel 2 drei Folgen mit der 480p-Fassung und bei Folge 3 der Grund „Auflösung zu hoch“; eine Folge abgewählt, zwei Dateien vorgemerkt (stehen in der Download-Liste). Uploader: drei erkannte Werke, drei Konten pausiert vorgemerkt, zweiter Lauf legt nichts doppelt an. Alle Plattform-Reiter und Hauptansichten geöffnet, keine Skriptfehler, keine fehlgeschlagenen Anfragen.
- Nicht geprüft: gegen Archive.org selbst (aus der Bauumgebung gesperrt). Offen ist damit, ob die Suche das Feld `_uploader_useritem` über `fl[]` tatsächlich liefert (Archive Media fragt es über die Scrape-Schnittstelle ab) und wie oft Archive.org die Bildhöhe je Datei angibt. Fehlt das Konto, wird nichts vorgemerkt; fehlt die Höhe, gilt die Auflösung als unbekannt. Safari, Firefox, echtes Windows, NAS-Hardware wie bisher ungeprüft.

## 0.5.87 – TOGGO nach dem Mitschnitt (13. November 2026)
- Grundlage: Björns HAR von www.toggo.de (Chrome, nicht angemeldet). Daraus abgelesen und umgesetzt: Katalog-Anfrage samt Kopfzeilen, Antwortfelder, Serien-Detail mit allen Folgen, Seitenadressen, Varianten-Auskunft der Wiedergabe. Im Mitschnitt tragen alle vier Varianten eines kostenlosen Films und einer kostenlosen Folge eine Lizenz; das MPD nennt Widevine und PlayReady.
- Automatisch: gesamte Python-Suite (952 Tests); neu `tests/test_v0587_toggo.py` (31 Tests) mit Antworten in den Formen des Mitschnitts und erfundenen Werten: Felder, Seitenadressen, nur feste Hosts, Kopfzeilen ohne Konto- oder Gerätedaten, Serien und Filme, kostenlos/Abo, Filter, Blättern per `offset`, Abbruch statt Schleife bei ignoriertem `offset`, Teilabruf, Ausfall behält den Bestand, Folgen in einer Anfrage mit 6-Stunden-Speicher, Ablösung des Bestands aus 0.5.79, Kopierschutz wird erkannt und gemerkt, Abo-Titel werden nicht angefragt, keine Anfrage an Entitlement oder Lizenzserver, Titelseiten, gemeinsamer Index.
- Im Browser (Chromium, Testdaten): Reiter TOGGO mit Serien und Filmen, Kacheln mit „kostenlos“/„Nur mit Abo“, Auswahl „Angebot“ (nur Kostenloses, TOGGOLINO), Serienseite mit Folgen und Links auf die Folgenseite bei toggo.de, kein Abspielknopf, Katalog-Quelle TOGGO, keine Skriptfehler.
- Nicht geprüft: ein Abruf gegen toggo.de selbst (aus der Bauumgebung gesperrt); das Blättern über 500 Titel (nicht im Mitschnitt, derzeit nicht nötig); Safari und Firefox; NAS-Pakete nur gebaut, nicht auf Geräten installiert.

## 0.5.86 – Flüssige Wiedergabe (13. November 2026)
- Automatisch: gesamte Python-Suite; neu `tests/test_v0586_smooth_playback.py` (Relay gegen gedrosselten Testserver: 12 MB vollständig und schnell, nur begrenzte Range-Anfragen, Range/Suffix/416/404, kein Wiederholen bei 403; echter ffmpeg-Lauf: nach dem Spulen beginnt das Bild nicht nach dem Ton; yt-dlp-JSON mit Headern ohne Cookies; Relay nur für `ranged`-Quellen, keine Header/Adressen an den Browser; Player/App/CSS/Diagnose).
- Manuell in Chromium (Playwright): Bild-/Uhrabgleich per requestVideoFrameCallback, Puffermeldung bei umgewandelten Streams, echte Seite mit Teststream vorher/nachher (Zahlen im CHANGELOG).
- Nicht geprüft: gegen YouTube selbst (aus der Bauumgebung gesperrt), Safari und Firefox (hier nur Chromium). Safari und Firefox beachten MP4-Editlisten ebenfalls; bestätigen muss das Björns Test.

## 0.5.85 – Joyn-Abruf (13. November 2026)
- Automatisch: gesamte Python-Suite (948 Tests); neu `JoynRetry` in `tests/test_v0565_joyn.py` (eine Seite fällt einmal aus, ein Genre fällt zweimal aus, dauerhafter Ausfall mit Grund und Wiederholung nach einer Stunde).
- Nicht geprüft: gegen Joyn selbst (aus der Bauumgebung gesperrt). Ob der Katalog bei Björn wieder vollständig lädt, zeigt sein nächster Abruf; warum Joyn am 12.11. langsam antwortete, ist aus der Diagnose nicht erkennbar.

## 0.5.84 – Plattform-Registratur (13. November 2026)
- TOGGO: nur gegen die Adressformen aus der Diagnose geprüft (`test_addresses_as_the_sitemap_lists_them`), **nicht gegen toggo.de selbst** (aus der Bauumgebung gesperrt). Ob danach Titel, Bilder und Wiedergabe stimmen, zeigt erst Björns nächster Abruf.
- Automatisch: gesamte Python-Suite (945 Tests, mit den Tests aus 0.5.83); neu `tests/test_v0584_platform_registry.py` (9 Tests): die Registratur beantwortet genau die 38 Adressen, die 0.5.82 ausgeschrieben hatte, und keine der plattformeigenen; Katalogseite, Folgen, Details mit 404, Offline-Liste auch ohne Offline-Kopien, Katalogabruf, täglicher Abruf, Werkzuordnung, Offline-Download trotz Anbieterfehler, Ereignisnamen, Hintergrund-Threads.
- Alt gegen neu: 0.5.82 und 0.5.84 mit demselben Testbestand gestartet und 106 Anfragen an alle Plattform-Routen gestellt (Katalogseiten mit Filtern, Folgen, Details, Offline-Listen, tägliche Abrufe ein/aus, Werkzuordnung und Offline-Download mit unbekanntem Titel, unbekannte Adressen). 104 Antworten sind Zeichen für Zeichen gleich (ohne Zeitstempel), 2 unterscheiden sich nur im Installationspfad des Testaufbaus.
- Im Browser (Chromium): alle Plattform-Reiter geöffnet, keine Skriptfehler.
- Nicht geprüft: echte Kataloge und Streams der Anbieter (aus der Bauumgebung gesperrt; die Plattformen außer Netzkino waren im Vergleich leer), Safari und Firefox, echtes Windows, NAS-Hardware.

## 0.5.83 – Einheitliche Kategorien (13. November 2026)
- Automatisch: gesamte Python-Suite (935 Tests, 1 übersprungen) auf dem Stand 0.5.82 + 0.5.83. Neu `tests/test_v0583_categories.py` (11 Tests): Dubletten aus Björns Screenshots fallen zusammen, Format- und Plattform-Labels ergeben keine Kategorie, jede Zuordnung liegt in der festen Liste, Kategorie erst nach dem Abgleich, alte Filterwerte („Unbekannt“, Roh-Labels), Reihenfolge der Chips, ARD/ZDF-Baum und -Filter (Serie einmal je Sendung, „Sonstige“, „Unklassifiziert“, klassischer Roh-Baum). Angepasst: Erwartungen der Kategorie-Tests aus 0.5.38/0.5.40/0.5.42/0.5.65/0.5.79 und des Katalogtests auf die neue Regel.
- Im Browser (Chromium, Testdaten: 10 ARD/ZDF-Werke mit gemischten Genres, Netzkino-Beispielkatalog): Chips „Drama, Fantasy, Horror, Kinder & Familie, Krieg, Krimi, Romantik, Science-Fiction, Unklassifiziert, Sonstige“ bei Filmen, „Komödie, Ratgeber & Lifestyle, Reality-TV, Unklassifiziert“ bei Serien; Filter „Krimi“ und „Unklassifiziert“ liefern die richtigen Titel; Genre-Auswahl zeigt nur die feste Liste. Keine Skriptfehler (nur nicht ladbare Poster ohne Netz).
- Nicht geprüft: Björns echter Bestand (wie groß „Unklassifiziert“ nach dem Update ist, hängt davon ab, wie weit der Abgleich je Plattform ist), Safari und Firefox, NAS-Hardware.

## 0.5.82 – Sammelstand und Werkerkennung für Archive.org (13. November 2026)
- Automatisch: gesamte Python-Suite auf dem zusammengeführten Stand (924 Tests, darunter die Tests aus 0.5.79, 0.5.80 und 0.5.81); neu `tests/test_v0582_archive_recognition.py` (15 Tests): Suchtitel, Jahr aus dem Titel, Namen wie „1984“ oder „007 Dr. No“ bleiben, Serie nur mit Folgenangabe, mehrere Uploads ein Werk, Prüfung und Liste, Jahresreparatur und ihr Ausbleiben, Zusammenführen über Titel und Kennung, entfernte Uploads, AniList (Treffer, kein Hinweis, Netzfehler, mehrdeutig), Abgleich mit der Hauptdatenbank.
- Im Browser (Chromium, 8 Test-Uploads mit nachgestellten Datenbankantworten): Werkzeile an jedem Upload (erkannt, Jahr aus der Datenbank, Staffel/Folge, AniList, kein Treffer), Ansicht „Werke“ mit 5 Werken, „Alle 3 Uploads zeigen“ filtert und lässt sich zurücknehmen, „Neu prüfen“ ohne erreichbare Datenbanken meldet „gerade nicht erreichbar“, Aufgabe „Internet Archive · Werkzuordnung“ in der Aufgabenliste. Keine Skriptfehler.
- Nicht geprüft: echte Antworten von IMDb/TVDB/TMDB und AniList (aus der Bauumgebung nicht erreichbar), ein großer echter Bestand an Archive.org-Uploads, Safari und Firefox, Windows-Paket auf echtem Windows, NAS-Hardware.

## 0.5.81 – Merkliste, Weiterschauen, Speicherübersicht (13. November 2026)
- Automatisch: gesamte Python-Suite; neu `tests/test_v0581_watch_storage.py` (18 Tests): Abspielstand und Merkliste, Abschluss in den letzten 45 Sekunden, ungültige Schlüssel und Werte, Schutzgründe, Reihenfolge und Umfang des Vorschlags, Einstellungen, Löschen genau einer Datei, Ablehnung bei Anheftung und bei Dateien außerhalb des Auftragsordners.
- Im Browser (Chromium, Testbestand mit 60 Mediathek-Filmen, 449 Netzkino-Titeln und 4 Download-Dateien): Merken in der Kachel, Merkliste und „Weiterschauen“ erscheinen, Stand bleibt nach geleertem Browserspeicher und Neuladen erhalten, „Fortsetzen“ öffnet den Player, „Öffnen“ die Titelseite, „Entfernen“ wirkt; Speicher: Belegung je Quelle, Budget setzt den Vorschlag, Anheften nimmt eine Datei aus dem Vorschlag und sperrt „Löschen“, Löschen entfernt Datei und Ordner, falsche Budget-Eingabe wird abgelehnt; schmale Ansicht (600 px). Keine Skriptfehler.
- Nicht geprüft: Safari und Firefox (hier läuft nur Chromium); die Rückfälle für ältere Browser sind nur gelesen, nicht in einem alten Browser angesehen. Fortsetzen eines echten Streams (Anbieter aus der Bauumgebung gesperrt). Speicherübersicht mit einer großen echten Bibliothek und auf NAS-Hardware.

## 0.5.80 – Offene Punkte (13. November 2026)
- Automatisch: gesamte Python-Suite; neu `tests/test_v0580_open_points.py` (Live-TV-Fehlalarm, Fotos über Titel-Credits und IMDb-Personen-ID, keine Namenssuche, Zwischenspeicher, Netzfehler nicht gemerkt, unsichere Bildpfade verworfen, Clips/Ausgaben bei ihrer Sendung, Erkennung je Medienart, Paketinhalt Windows/Linux).
- Linux: `.deb` mit `dpkg -i` installiert, `mediathekatlas --no-browser` gestartet, Oberfläche antwortet; `tar.gz` mit `install.sh` installiert und mit `uninstall.sh` entfernt (Daten bleiben).
- Windows: Setup.exe mit NSIS 3.09 gebaut, ZIP geprüft (start.ps1 mit BOM und CRLF). **Nicht auf echtem Windows getestet** (keine Windows-Umgebung): Start über PowerShell, Python-Suche, winget-Angebot, Verknüpfungen.
- Im Browser (Chromium): Titelseite mit nachgestellter TMDB-Antwort – Foto und Rolle erscheinen, ohne Foto bleiben Initialen; Tabelle „Nach Medienart“ vorhanden.
- Nicht geprüft: echte TMDB-Antworten (aus der Bauumgebung gesperrt), Formatdurchlauf auf Björns großem Katalog (Dauer).

## 0.5.79 – TOGGO (13. November 2026)
- Automatisch: gesamte Python-Suite (877 Tests); neu `tests/test_v0579_toggo.py` (26 Tests) mit nachgestellten Antworten in den dokumentierten Formaten: Adressmuster, Sitemap-Index, robots.txt, fremde Hosts werden nie abgerufen, Katalogaufbau, zweiter Lauf behält geladene Details, leere Sitemap und nicht erreichbare Seite, Folgen auf Abruf, Kopierschutz wird abgelehnt und gemerkt, keine `/clear/`-Adresse wird gebildet, ungeschützter Stream wird abgespielt, MP4-Auswahl, Policy-Key aus dem Player-Skript, Titelseitenmodell, Einbindung.
- Im Browser (Chromium, Testdaten): Reiter „TOGGO“ unter Plattformen (Kacheln, Kategorien TOGGO/TOGGOLINO, Statuszeile), Serienseite mit Staffeln und Folgen, Katalog-Quelle „TOGGO“ unter „Serien“, gemeinsamer Index „Alle“; Zustand „kopiergeschützt“ zeigt nur „Bei TOGGO ansehen“, Zustand „frei“ zeigt „▶ Abspielen“ und den Link; der Player meldet einen Netzfehler verständlich. Keine Skriptfehler.
- Nicht geprüft: alles gegen das echte toggo.de (aus der Bauumgebung gesperrt). Offen ist, ob die Sitemap die Folgen nennt, ob die Asset-API noch so antwortet und ob TOGGO ungeschützte Streams ausliefert. Safari und Firefox nicht geprüft. NAS-Pakete nur gebaut, nicht auf Geräten installiert.

## 0.5.78 – YouTube im eigenen Player, Musikvideos im Katalog (13. November 2026)
- Automatisch: gesamte Python-Suite; neu in `tests/test_v0571_youtube_music.py`: eigener Player nur mit Schalter (yt-dlp wird sonst nicht gestartet), Aufruf ohne Cookies, Zwischenspeicher, Altersbeschränkung, Fehlermeldung „kein Bot“, ffmpeg-Aufruf mit zwei Eingaben; Auswege im Player, Katalog-Eintrag.
- Mit echtem ffmpeg: Bild (H.264) und Ton (AAC) von zwei HTTP-Adressen werden beim Abspielen zusammengeführt, auch nach dem Spulen (beide Spuren starten gleich).
- Im Browser (Chromium, Testdaten): Katalog „Musikvideos“ zeigt Playlist und Einzelvideo, „Playlist öffnen“ führt in den YouTube-Bereich; eine nachgestellte Fehlermeldung des YouTube-Players löst den zweiten Versuch und dann den Hinweis mit den Auswegen aus; „Kurz laden“ startet den Auftrag.
- Nicht geprüft: echte Musikvideos gegen YouTube (aus der Bauumgebung gesperrt). Ob YouTube die Fehlermeldung des eingebetteten Players in jedem Fall sendet und ob yt-dlp für jedes Video H.264-Adressen ohne Anmeldung bekommt, zeigt erst Björns Test.

## 0.5.77 – Skripte in der Seite, Startpuffer, Sammelstand (13. November 2026)
- Automatisch: gesamte Python-Suite grün (849 Tests), davon 6 neu in `tests/test_v0577_inline_scripts_buffer.py`; `node --check`; Oberflächen-Kurztests.
- Im Browser (Chromium): alle Anfragen auf `*.js` abgewiesen – Seite vollständig (Player, Netzkino, Offline-Knopf, Pluto, YouTube vorhanden, keine Skriptfehler, keine Skript-Anfrage); Fehler nennen weiter die Datei. Puffer: hls.js-Stream läuft nach kurzem Sammeln an; gedrosselte Segmente (1,8 s Verzögerung) – Wiedergabe wartet sichtbar („Puffer wird gefüllt … 3 von 8 s“) und läuft danach ohne weiteres Stocken; kurze Datei über den ffmpeg-Weg – Warten endet nach 3 s ohne Zuwachs. Wiedergabe-Abläufe aus 0.5.70/0.5.72 erneut grün.
- Nicht geprüft: Firefox, Safari (nicht in der Bauumgebung). Ursache der gescheiterten Einzelanfragen bei Björn. Ob der Puffer die Wiedergabe bei Björn spürbar ruhiger macht (echte Anbieter-Streams, seine Leitung). YouTube- (0.5.75) und JustWatch-Änderungen (0.5.76) nur über die übernommenen Tests.

## 0.5.76 – JustWatch: Download nach Live-Auskunft (13. November 2026)
- Automatisch: gesamte Python-Suite grün (839 Tests), davon 6 neu in `tests/test_v0576_justwatch_download.py` (sofort bei Freigabe, Vormerkung ohne Freigabe trotz altem Katalogwert, keine Frage bei Titeln ohne Zeitfenster, Live-Frage wirft nie, Arbeiter fragt vor dem Verschieben, keine gemerkte Adresse beim Download); `.cjs`-Tests.
- Ausgewertet: Björns Diagnose vom 12.11.2026 23:09 UTC. JustWatch-Abruf dort vollständig (220 Filme, 18 Serien, 67 abspielbar, 38 nur im Zeitfenster, 129 kopiergeschützt); kein JustWatch-Download protokolliert.
- Nicht geprüft: Live-Abruf und echter Download gegen JustWatch (aus der Bauumgebung nicht erreichbar). Die Ursache von Björns Fehlversuch ist damit nicht bestätigt.

## 0.5.75 – YouTube-Abruf sofort, Fortschritt (12. November 2026)
- Grundlage: Björns Diagnose `MediathekAtlas_Diagnose_2026-11-12T23-09-56-456Z` (0.5.72): YouTube 9 Quellen, 3.806 Filme, `music: 0`, letzter Abruf 22:21, kein Abruf nach dem Eintragen; 3× `AttributeError` durch das Protokollfeld `level`.
- Automatisch: gesamte Python-Suite, davon 4 neu in `tests/test_v0575_youtube_progress.py` (Fortschritt während des Laufs und Lesen parallel dazu, WAL, Nachlauf bei Quelle während eines Laufs, Protokollfeld `level`).
- Nicht geprüft: echter API-Abruf (kein Schlüssel in der Bauumgebung).
## 0.5.73 – Skripte der Seite kommen zuverlässig an (12. November 2026)
- Automatisch: gesamte Python-Suite grün (833 Tests), davon 3 neu in `tests/test_v0573_script_loading.py`; `node --check`; Oberflächen-Kurztests.
- Im Browser (Chromium): `/player.js` einmal abgewiesen – wird über `/code/player` nachgeladen, Player vorhanden; alle Adressen mit „player“ abgewiesen – kommt über `/code/~reyalp`; 40 gleichzeitige Anfragen an den Server alle mit 200 beantwortet.
- Nicht geprüft: Der Fehler bei Björn ließ sich nicht nachstellen, die Ursache ist eine begründete Vermutung. Firefox und Safari stehen in der Bauumgebung nicht zur Verfügung; das Nachladen nutzt nur Standardfunktionen (Fehlerereignis am Skript, `fetch`), ein Lauf dort steht aus.

## 0.5.72 – Player startet zuverlässig, letzter Klick gewinnt (12. November 2026)
- Automatisch: gesamte Python-Suite grün (830 Tests), davon 4 neu in `tests/test_v0572_player_start.py`; `node --check` für alle eigenen Skripte; die sechs Oberflächen-Kurztests (`*.cjs`).
- Im Browser (Chromium, Test-Streams): zwei Klicks kurz nacheinander (erste Antwort 1,5 s verzögert) – es läuft der zuletzt gewählte Titel; `/hls.min.js` gesperrt – Wiedergabe läuft über ffmpeg, Stufen kommen über `probe=1`; Seite ohne Qualitätsfeld – Player startet; hls.js-Weg wie in 0.5.70 (drei Stufen, Umschalten auf 480p, Blitz/Piepton höchstens rund 100 ms, ohne CORS Rückfall auf ffmpeg), keine Skriptfehler.
- Nicht geprüft: Die Meldung „Der Player ist nicht geladen“ aus 0.5.70 ließ sich hier nicht nachstellen; ob 0.5.72 sie bei Björn behebt, ist offen. Safari, Firefox, echte Anbieter-Streams, Björns Rechner. YouTube-Musikvideos aus 0.5.71 nur über die übernommenen Tests.

## 0.5.71 – YouTube-Musikvideos (12. November 2026)
- Automatisch: gesamte Python-Suite (826 Tests), davon 5 neu in `tests/test_v0571_youtube_music.py`: Adressen, keine Längen- und Werbefilter, Filme unberührt, Wiedergabe, ganze Playlist und Auswahl offline, Ablagepfade, Schalter aus. `node --check` für die geänderten Skripte.
- Im Browser (Chromium, Testdaten): Reiter „Musikvideos“, Playlist öffnen, ein Video auswählen und speichern, ganze Playlist speichern (bereits eingereihte werden nicht doppelt angelegt), „▶ Playlist abspielen“ öffnet das erste Video mit „Nächstes Video“, keine Skriptfehler.
- Nicht geprüft: echter Abruf über die YouTube-API und yt-dlp gegen YouTube (aus der Bauumgebung gesperrt, kein Schlüssel).

## 0.5.70 – hls.js-Wiedergabe, einheitliche Kacheln, Fassungen (12. November 2026)
- Automatisch: gesamte Python-Suite grün (821 Tests), davon 7 neu in `tests/test_v0570_hls_tiles.py`; `node --check` für alle eigenen Skripte.
- Im Browser (Chromium) mit selbst erzeugten Test-Streams: hls.js spielt einen Stream mit drei Stufen und getrennter Tonspur, die Qualitätswahl schaltet auf 480p um, ohne ffmpeg-Anfrage; Blitz/Piepton-Stream: Ton und Bild höchstens rund 100 ms auseinander (Messgenauigkeit ca. 50 ms); Server ohne CORS-Freigabe: Rückfall auf ffmpeg, Stream läuft.
- Nicht geprüft: echte Streams der Anbieter (ob sie das direkte Laden von einer lokalen Seite erlauben, zeigt sich erst bei Björn; sonst greift der Rückfall), Safari, Firefox, Björns Rechner. Die Kacheln und Fassungs-Knöpfe sind mit Testdaten geprüft, echte Downloads nicht.

## 0.5.69 – Joyn-Abruf sichtbar (12. November 2026)
- Automatisch: gesamte Python-Suite grün (816 Tests), davon 2 neu in `tests/test_v0565_joyn.py` (Sender und Titel während des Abrufs sichtbar, ignorierter Offset beendet die Genre-Seite nach einer Wiederholung).
- Nicht geprüft: echte Laufzeit des Joyn-Abrufs und ob Joyn `offset` beachtet (aus der Cloud gesperrt); die Diagnose nach dem nächsten Abruf zeigt es über `joyn_sync_progress`.

## 0.5.67 – Live-TV-Reiter (12. November 2026)
- Automatisch: gesamte Python-Suite grün (814 Tests), davon 5 neu in `tests/test_v0567_live_tv_budget.py` (alle Anbieter antworten; langsamer Anbieter hält die anderen nicht auf und zeigt den letzten Stand; langsamer Anbieter ohne früheren Stand; fehlerhafte Anbieter werden benannt).
- Im Browser (Chromium, Testdaten): Reiter Live-TV zeigt die Sender.
- Nicht geprüft: ob dies die Ursache auf Björns Rechner war. Dort hilft die Statuszeile des Reiters oder eine Diagnose (Ereignisse `live_tv_overview`, `client_error`).

## 0.5.66 – Wiedergabe, Download-Auswahl, Dubletten, Live-TV (12. November 2026)
- Automatisch: gesamte Python-Suite grün (809 Tests), davon 23 neu in `tests/test_v0566_playback_downloads.py`; `node --check` für alle Skripte, 6 Node-Oberflächentests.
- Gemessen mit ffmpeg/ffprobe an einem selbst erzeugten HLS-Stream: Tonversatz 0,778 s bleibt erhalten (vorher 0), nach Spulen Bildversatz 1,0 s bleibt erhalten; Liste mit einer Stufe wird von ffmpeg gespielt (720p, 480p, 240p je nach Wunsch); Download mit „höchstens 480p“ ergibt eine 480p-Datei, „Beste“ 720p.
- Im Browser (Chromium, Testdaten, Stream und Anbieterantworten nachgestellt): Qualitätsauswahl erscheint und startet den Stream in der gewählten Stufe neu; nach 6 s Warten Reduzierung auf 480p mit Hinweis; Statistik wird gesendet; Download-Dialog zeigt Anbieter und Stufen und sendet Anbieter und Auflösung; Live-TV-Reiter zeigt die Sender des Testbestands.
- Nicht geprüft: echte Streams von Pluto TV, Rakuten TV, JustWatch TV und den Sendern (aus der Bauumgebung nicht erreichbar); Safari und die macOS-App; Wirkung auf Björns Rechner und Verbindung; YouTube-Download mit gewählter Stufe (yt-dlp nicht ausgeführt); Netzkino mit mehreren Dateien. Der leere Live-TV-Reiter aus 0.5.61 ließ sich nicht nachstellen, die Ursache ist offen.

## 0.5.65 – Joyn (12. November 2026)
- Automatisch: gesamte Python-Suite grün (777 Tests), davon 9 neu in `tests/test_v0565_joyn.py` (Abfrageadresse und Kopfzeilen wie im HAR, Abruf mit kostenlosen und Joyn+-Titeln, Seitenwechsel bei 32 Einträgen, Genre-Pfade dedupliziert und geprüft, Sammlungen/unbekannte Lizenzen verworfen, Kostenlos schlägt Joyn+, Filter „Joyn+“, Live-Sender mit Plus-Kennung, Radio/ohne Livestream verworfen, PersistedQueryNotFound, Teilabruf, Rotation, Wiedergabe abgelehnt, Titelseite mit Link und Hinweis, Live-TV-Zusammenführung mit ARD, Bild-/Link-Prüfung, Abgleich-Spec). Drei ältere Verdrahtungstests um Joyn ergänzt. `node --check` aller geänderten Skripte.
- Nicht geprüft: echte Joyn-Antworten (api.joyn.de aus der Cloud gesperrt; Antwortformen aus Björns HAR), ob die Persisted-Query-Hashes nach dem nächsten Joyn-Update noch gelten, Geo-Sperre außerhalb Deutschlands, Wiedergabe und DRM (kein Mitschnitt), Folgenlisten, Mediatheken-Seiten der einzelnen Sender.

## 0.5.61 – Archive.org-Downloads (12. November 2026)
- Automatisch: 9 neue Tests in `tests/test_v0561_archive_downloads.py` (Film-Auftrag mit Lizenz und Untertitel-Adresse, Worker nutzt die Archivadresse, keine Ablauffrist, keine Verbund-/Mediathek-Markierung, Dubletten, Folge mit Nummern, Folge ohne Nummer nur mit Angabe, nur Manifest-Dateien, Liste je Eintrag, Untertitel neben dem Video ohne Überschreiben, Verdrahtung). Gesamtsuite siehe PR.
- Nicht geprüft: echter Download von archive.org (aus der Bauumgebung gesperrt bzw. nicht getestet), Weiterleitung auf die ia*.archive.org-Spiegel bei Björn, Untertitel-Sprachkürzel bei ungewöhnlichen Dateinamen, NAS-Hardware.

## 0.5.60 – Gespeicherte Plattform-Ansichten, Titelseiten, Dubletten (12. November 2026)
- Automatisch: gesamte Python-Suite grün (768 Tests), davon 16 neue in `tests/test_v0560_platform_views.py` (Seiten aus einer gespeicherten Liste, Neustart mit Datei und Erneuerung im Hintergrund, gefilterte Ansichten nur im Speicher, Neuaufbau nach Katalogabruf und Nutzeraktion, gesperrte Datenbank zeigt gespeicherte Ansicht, defekte Datei; Upload-Titel mit Untertitel, Kennung, Laufzeit, Gegenbeispiele „Alien“/„Alien: Covenant“, Serien ausgenommen, alte Regeln; Oberflächen-Verträge). `node --check` und UI-Smoke-Tests grün. Enthält die Tests aus 0.5.59 und dem YouTube-Zweig.
- Browser (Chromium, Testbestand): Schalter „alle 24 Stunden“ auf allen fünf Plattformen umgestellt, neu geladen, Wert bleibt; Statuszeile über dem Katalog zeigt an/aus und Stand, „Verwalten“ öffnet den Bereich. Netzkino-Titelseite: ein Offline-Knopf, kein „IMDb Offline“, keine Zeile „Zuordnung“, „Technische Angaben“ zugeklappt mit Abgleich und Anbieterangaben. Klickdurchlauf aus 0.5.55 ohne Skriptfehler; Ordner `snapshots` wird angelegt.
- Nicht nachgestellt: dass die 24-Stunden-Einstellung verloren geht (in jedem Versuch blieb sie gespeichert). Behoben sind die zwei Stellen, an denen es so aussehen konnte; ob das Björns Beobachtung erklärt, zeigt erst sein Test.
- Nicht geprüft: Björns Mac mit echtem Bestand; ob „Ab ins Meer“ bei ihm zusammengeht, hängt vom Originaltitel des YouTube-Uploads bzw. von Kennung oder Laufzeit beider Einträge ab (Daten liegen hier nicht vor). Echte Rakuten-/Pluto-Streams, Safari, NAS-Hardware. Besetzung mit Fotos ist nicht umgesetzt (IMDb-Daten enthalten keine Bilder; bräuchte TMDB-Abrufe).

## 0.5.59 – Rakuten-TV-Livesender (12. November 2026)
- Automatisch: gesamte Python-Suite grün (737 Tests), davon `tests/test_v0559_rakuten_live.py` (4 neu: Anfrage wie die Website mit gleicher Sitzungskennung in Adresse und Body, ~2.000 Zeichen lange Adresse angenommen, fremder CDN-Host angenommen, Grund bei fehlendem Stream in vier Varianten, HTTP-Fehler mit Rakutens Text); `tests/test_v0551_rakuten.py` angepasst (keine IP/Werbe-IDs im Body, http- und Zugangsdaten-Adressen abgelehnt).
- Nicht geprüft: echte Rakuten-Antwort auf die neue Anfrage (gizmo.rakuten.tv ist aus der Cloud gesperrt). Falls es weiter scheitert, nennt die Meldung jetzt den Grund.
## 0.5.57 – Dashboard ohne Statusblöcke, Start ohne Warten (12. November 2026)
- Grundlage: Björns Bildschirmfoto vom 12.11.2026 (0.5.55/0.5.56): neue Navigation, aber Kennzahlen, „Aktuelle Erkennung“ und klassische Suchleiste im Dashboard, keine Kacheln, Knopf „Zur Plattform“ sichtbar. Das ist der Zustand der Seite, bevor `unified_catalog.js` gelaufen ist. Ob das Skript bei ihm nur spät oder gar nicht lief, ist aus dem Bild nicht zu entscheiden; eine Diagnose von 0.5.55/0.5.56 lag nicht vor.
- Automatisch: gesamte Python-Suite grün (745 Tests), davon 13 neue in `tests/test_v0557_start.py` (Dashboard-Abschnitt enthält keinen Status- oder Altkatalog-Block, Blöcke stehen ohne Skript in der Verwaltung, jede ID nur einmal, Liste übersteht den Neustart und wird erneuert, Suchen werden nicht gespeichert, defekte Datei wird übergangen, erste Gruppierung blockiert nicht, Fehler im Hintergrund wird gemeldet statt wiederholt, andere Quellen erscheinen vor ARD/ZDF, veralteter Index wird sofort geliefert, Sekunden je Quelle). `node --check` für alle Skripte und die UI-Smoke-Tests grün.
- Browser (Chromium, 607.000 Werke, Plattformen in der Größe aus Björns Diagnose: Netzkino 418, Pluto 1.130, JustWatch 215, Rakuten 1.899, YouTube 3.807; Gruppierung künstlich auf 8 s gebremst): erster Start zeigt nach 1,4 s Kacheln der Plattformen mit dem Hinweis „ARD, ZDF & Co. wird noch eingelesen …“, nach 11,6 s vollständig (12.685 Titel, 1.613 zusammengefasst) ohne Zutun; zweiter Start mit gespeicherter Liste vollständig nach 0,4 s trotz Bremse. Im Dashboard kein Status- oder Altkatalog-Block; Verwaltung → Status & Abgleich und Klassischer Katalog zeigen sie. Gesamter Klickdurchlauf aus 0.5.55 (Suche, zusammengeführte Kachel, Titelseite, Serien, alle Quellen, Aufgaben, Darstellung, Live-TV) ohne Skriptfehler. Ein absichtlich ausgelöster Skriptfehler erscheint als `client_error` im Protokoll.
- Nicht geprüft: Björns Mac mit dem echten Bestand und laufenden Hintergrundaufgaben (dort dauerte die Gruppierung vor 0.5.55 etwa 25 s; wie lange mit dem Index aus 0.5.55, ist unbekannt), Safari, NAS-Hardware. Der Reiter „ARD, ZDF & Co.“ im Dashboard und der klassische Katalog warten beim allerersten Start nach dem Update weiterhin auf die Gruppierung.

## 0.5.56 – Archive Media Stufe 1 (12. November 2026)
- Automatisch: gesamte Python-Suite grün (733 Tests, 1 übersprungen), davon 16 neue in `tests/test_v0556_archivemedia_stage1.py` (Prüfsummen in PROVENANCE, kein Abruf ohne Schlüssel, Film-Logo/Poster/Hintergrund per IMDb-ID, Schlüssel nicht in der Adresse, vorhandene Bilder bleiben, widersprüchliche ID sperrt Bilder, Serie über TVDB-ID, fremde Bildhosts abgelehnt, clearlogo-Export, Verdrahtung; Sicherung konsistent bei offener WAL-Verbindung, Rotation behält eigene und die vier neuesten automatischen, Intervall, Löschen nur mit Bestätigung und Fingerabdruck, aktive DB geschützt, zu wenig Speicher, Aufgabe steuerbar, Schleife auf Anforderung). `node --check` für alle geänderten Skripte.
- Browser (Chromium, leerer Bestand): Einstellungen zeigen die Fanart.tv-Felder; Datenbanksicherungen aufklappen, „Jetzt sichern“ legt `catalog-<Zeit>.db` an und listet sie; Verwaltung → Aufgaben zeigt „Datenbanksicherung“ mit „Jetzt starten“/„Pausieren“; keine Skriptfehler.
- Nicht geprüft: echter Fanart.tv-Abruf (kein Schlüssel in der Bauumgebung), Logo-Darstellung mit echten Bildern im Browser, Sicherungsdauer bei Björns großer Datenbank (~680.000 Werke) und auf NAS-Hardware.

## 0.5.55 – Dashboard, Verwaltung, zusammengeführter Index (12. November 2026)
- Grundlage: Björns Diagnose `MediathekAtlas_Diagnose_2026-11-12T20-45-42` (0.5.52/0.5.53, macOS arm64, Python 3.14, 677.729 Werke): 239 langsame `/api/catalog`-Abfragen (7–31 s, im Mittel 25,6 s), `catalog_tree_complete` 31–34 s; sonst 17 Fehler (Netz-Zeitüberschreitungen der Anbieter, 4× „Adresse nicht erkannt“ beim Eintragen von YouTube-Quellen, 2 abgebrochene/unvollständige Downloads).
- Automatisch: gesamte Python-Suite grün (716 Tests), davon 26 neue in `tests/test_v0555_dashboard_admin.py` (Aufgabensteuerung mit Neustart, Pause in der Abgleich-Schleife, Download-Reihenfolge, Titelschlüssel und Zusammenführungsregeln, zusammengeführte Seite mit ausgefallener Quelle, Seiten-Cache mit Erneuerung im Hintergrund, Index deckt die Gruppierung ab, Darstellungseinstellungen, Stream-Parameter, Aufbau der Oberfläche). `tests/unified_catalog_ui_smoke.cjs` an das neue Dashboard angepasst; `node --check` für alle Skripte.
- Messung (synthetischer Bestand, 607.000 Werke in 30.000 Serien und 7.000 Filmen, Cloud-Container): Serienliste 0,59 s → 0,34 s mit Index, Folgeseiten aus dem Speicher < 5 ms; zusammengeführter Index Filme 0,18 s, Serien 0,69 s, Blättern 3 ms. Die absolute Zeit auf Björns Mac (25 s vorher) ist hier nicht nachstellbar, weil der echte Bestand deutlich größere Datensätze je Werk hat.
- Browser (Chromium, Testbestand mit allen sechs Quellen): Dashboard startet mit „Alle“/Filme aus einer Abfrage; Suche nach einem Titel bei drei Anbietern ergibt eine Kachel „ARD, ZDF & Co. · Pluto TV · YouTube“ mit „Auch bei …“; Titelseite öffnet und kehrt zum Dashboard zurück; Serien, Blättern, jede Einzelquelle; Verwaltung → Aufgaben (17 Zeilen, Pausieren einzeln/Gruppe/alle, Priorität), Darstellung (Beschreibung aus, kompakt, zurücksetzen), Status & Abgleich, Zuordnung, Download-Abos, Werkkatalog, Protokoll, Einstellungen; Plattform-Reiter Rakuten/JustWatch/Pluto/Netzkino mit Katalog oben; Live-TV zeigt Sender. Keine Skriptfehler.
- Streams: ffmpeg 6.1 mit lokalem HLS (6-s-Segmente): vorher 6 Fragmente in 36 s, jetzt 37; Datei vollständig und abspielbar laut ffprobe.
- Nicht geprüft: Wirkung auf Björns echtem Bestand und Rechner; Wiedergabe echter Pluto-/Rakuten-Streams (aus der Bauumgebung nicht erreichbar), insbesondere warum Rakuten-Live gar nicht startet; Safari/WKWebView (spielt HLS selbst, nutzt den Umwandlungsweg nicht); NAS-Hardware.

## 0.5.53 – YouTube (12. November 2026)
- Automatisch: gesamte Python-Suite grün, davon 14 neue Tests in `tests/test_v0553_youtube.py` (Titelbereinigung, Adressen, Katalog mit Filtern und Regionssperre, Serien-Playlist, Wochen-Zwischenspeicher, fehlender Schlüssel, Kontingent, unbekannter Kanal, Quellenverwaltung, Einbettung nur bei abspielbaren Videos, Offline-Schalter mit Bestätigung, Auftrag in der gemeinsamen Warteschlange, yt-dlp-Aufruf mit Fortschritt, Prüfsumme beim Einrichten, gemeinsamer Abgleich, Verdrahtung).
- Browser (Chromium, Testbestand aus synthetischen API-Antworten): Katalog-Reiter „YouTube“ und Plattform-Reiter zeigen die Filme, Übersichtskarte, Einrichtung mit Quellenliste; „▶ Ansehen“ öffnet den Einbettungsplayer mit korrekter Adresse; Offline-Schalter fragt nach Bestätigung und blendet danach den Offline-Knopf ein (ohne yt-dlp gesperrt mit Hinweis); Titelseite mit „Angaben von YouTube“; keine Skriptfehler.
- YouTube-Nutzungsbedingungen (Bewertung an Björn, 12.11.2026): Herunterladen nur über YouTube-eigene Funktionen oder mit schriftlicher Erlaubnis von YouTube und Rechteinhaber. Björn hat „Offline als Schalter, Standard aus“ gewählt.
- Nicht geprüft: Live-Abruf der YouTube Data API (ohne Schlüssel in der Bauumgebung; youtube.com ist dort gesperrt), ob die vorgeschlagenen Handles existieren, Einbettung aus der lokalen App heraus (Referrer bei 127.0.0.1), yt-dlp-Download gegen echtes YouTube (kann Deno/Node.js oder eine Anmeldung verlangen; MediathekAtlas meldet sich nicht an).

## 0.5.52 – JustWatch: Zeitfenster und Kopierschutz (12. November 2026)
- Automatisch: 677 Python-Tests und alle `.cjs`-Tests grün, darunter 10 neue in `tests/test_v0552_justwatch_protected.py` (Zeitfenster aus `availableHours`, Rückfall auf die Altersfreigabe, Rückfall auf die Abfrage ohne das Feld, Migration alter Bestände, Ablehnung geschützter Titel, Titelseite, Kacheln).
- Browser (Chromium, Testbestand): Titel ohne Stream und ohne Zeitfenster zeigt in Katalog und Plattform-Reiter „Bei JustWatch ansehen“ und den Kopierschutz-Hinweis, kein Offline-Knopf; keine Skriptfehler.
- Grundlage: Björns Mitschnitt von justwatch.com/de/Serie/Andromeda (12.11.2026, 16:46 UTC), ausgewertet, nicht im Repository.
- Nicht geprüft: Live-Abruf gegen JustWatch (aus der Bauumgebung nicht erreichbar), insbesondere ob das neue Abfragefeld angenommen wird und ob Titel mit Zeitfenster nachts einen Stream für externe Player bekommen.

## 0.5.51 – Rakuten TV (12. November 2026)

- HAR-Auswertung (Björn, 12.11.2026, 802 Anfragen): Katalog-, Serien- und Live-Formate übernommen; vier `avod/streamings`: Film „Meet Dave“ und Folge „Z Nation 1-1“ → `web:DASH-CENC:WVM` mit `license_url` (prod-widevine.rakuten.tv), MPD mit Widevine-`ContentProtection`; Live „Top Movies“ → `web:HLS-NONE:NONE`, AES-128/identity.
- Neue Tests `tests/test_v0551_rakuten.py` (14): Gratislisten mit Seiten, Leihtitel verworfen, Live-Sender mit laufender Sendung, Fehlertexte, gespeicherter Bestand bleibt, Live-Fehler lässt Filme stehen, Adressprüfung; alle Staffeln einer Serie, Zwischenspeicher; Filme/Folgen ohne Netzanfrage abgelehnt; Live-Sender mit Prüfung, Lizenz bzw. geschützte Liste abgelehnt, AES-128/identity erlaubt; Offline-Ablehnungen und gemeinsame Warteschlange; gemeinsamer Abgleich, Titelseiten, Live-TV-Reiter; Verdrahtung. Gesamte Suite: 667 Tests grün.
- Browser-Durchlauf (Playwright, Testbestand in HAR-Form): Katalog-Reiter, Plattform-Reiter mit Übersichtskarte, Filme nur „Details · Bei Rakuten TV ansehen“, Live-Sender „▶ Live ansehen“, Titelseite mit Kopierschutz-Hinweis, Reiter Live-TV mit Rakuten-Sendern; keine JavaScript-Fehler.
- **Nicht geprüft:** echte Abrufe von rakuten.tv (aus der Cloud gesperrt), ob Rakuten die Live-Anfrage ohne die Werbe-/Einwilligungsfelder der Website annimmt, Wiedergabe der Live-Sender.

## 0.5.50 – Live-TV nach Sendern (12. November 2026)

- Neue Tests `tests/test_v0550_live_tv.py` (11): Sendernamen aus Filmlisten-Titeln, Schreibvarianten, Regionalfenster nur bei Sendern, Livestreams nicht im Werkabgleich (auch Bestandsdatenbanken, manuelle Entscheidungen bleiben), Reihenfolge und Gruppen, inaktive Angebote und Nicht-HTTP-Adressen ausgeschlossen, Wiedergabe als Live ohne Länge, normale Angebote nicht live, Pluto-Sender in der Übersicht, Diagnose nur Zähler. Gesamte Testsuite lokal grün (ein bekannt lastabhängiger Launcher-Test lief einzeln grün).
- Browser-Durchlauf (Playwright, echter Server mit Testbestand: 5 Sender-Livestreams + 1 Pluto-Sender): Reiter Live-TV mit Gruppen Öffentlich-rechtlich (Das Erste, ZDF, 3sat) · Regional (BR Nord, WDR) · Pluto TV; Favorit springt nach oben; Anbieterfilter; „Live ansehen“ bei Das Erste → Player „Live-Stream des Senders“, ohne „Von vorn“; Plattformen → Pluto → Live-TV → Sprung in den Reiter; Live-Leiste im Katalog bei „ARD, ZDF & Co.“; keine JavaScript-Fehler.
- **Nicht geprüft:** echte Filmliste (aus der Cloud gesperrt; Thema „Livestream“ aus dem MServer-Quellcode belegt, Titelform „<Sender> Livestream“ angenommen), echte Wiedergabe der Sender-Livestreams und der Pluto-Sender.

## 0.5.49 – Plattform-Ansicht, JustWatch-Folgen, geteilter Abgleich (12. November 2026)

- Neue Tests `tests/test_v0549_platform_view.py` (9): zweite Plattform fragt nicht erneut (auch bei anderer Schreibweise), kein Teilen ohne Jahr / bei anderem Jahr / anderer Art, unvollständige Antworten werden nicht gespeichert, Ablauf, „Jetzt abgleichen“ fragt neu; JustWatch-Folgen: abgelehnte und leere Sammelabfrage → Staffelseiten (mit Rückfall auf 20 Folgen je Abfrage, fremde Pfade verworfen), Netzausfall nur eine Anfrage; Übersicht in den Plattform-Reitern, Reitername.
- Browser-Durchlauf (Playwright, Testbestand): Reiter „Gesamt · ARD, ZDF & Co. · Netzkino · Pluto TV · JustWatch TV“; Pluto, JustWatch und Netzkino unter „Plattformen“ zeigen je genau eine Übersichtskarte mit Bestand und Werkzuordnung; „Im Katalog anzeigen“ öffnet den Katalog mit der Quelle; keine JavaScript-Fehler.
- **Nicht geprüft:** ob die Staffelabfrage bei JustWatch live Folgen liefert (Form aus dem Mitschnitt übernommen, Angebotsfilter wie in der Serienabfrage der Website); echte Überschneidungen zwischen den Plattformen.

## 0.5.48 – Geplanter Nacht-Download (12. November 2026)

- Neue Tests `tests/test_v0548_night_download.py` (7): Zeitfenster (17:25 → 00:10, 01:30 → sofort, 05:30 → nächste Nacht), Titel ohne Stream wird vorgemerkt, Titel mit Stream nicht, vorgemerkter Auftrag blockiert die Warteschlange nicht und startet nach der Startzeit, Listing zeigt die Startzeit nur solange gewartet wird, Verdrahtung.
- Browser-Durchlauf (Playwright, Testbestand): JustWatch-Kachel ohne Stream → „🌙 Heute Nacht offline speichern“ → „🌙 Vorgemerkt für … Uhr“ im Katalog und im Plattform-Reiter, „Geplant für …“ unter Downloads, „Abbrechen“ in der Kachel; keine JavaScript-Fehler.
- **Nicht geprüft:** ob JustWatch den Stream nachts tatsächlich über dieselbe Abfrage liefert (kein Anbieterzugang in der Testumgebung, kein Nacht-Mitschnitt). Erst Björns erster Nachtlauf zeigt das.

## 0.5.47 – Offline speichern in jeder Kachel (12. November 2026)

- Neue Tests `tests/test_v0547_offline_tiles.py` (4): ein Bedienelement für alle Anbieter, alle Kachelansichten nutzen es, keine zweite Umsetzung, Auslieferung und Ladereihenfolge.
- Browser-Durchlauf (Playwright, Testbestand mit drei eingespielten Aufträgen): Katalog- und Plattform-Kacheln zeigen denselben Zustand – JustWatch „✓ Offline verfügbar · bis 12.12.2026 · noch 30 Tage“, Pluto „Unterbrochen“ mit Wiederholen, Netzkino „Fehlgeschlagen: <Grund>“; Wiederholen in der Netzkino-Kachel → „Vorgemerkt“; freie Titel „⬇ Offline speichern (30 Tage)“; keine JavaScript-Fehler.
- **Nicht geprüft:** echte Downloads von Pluto TV und JustWatch TV (kein Anbieterzugang in der Testumgebung). Was bei Björn „nicht sauber“ lief, ist ohne Fehlermeldung/Diagnose offen.

## 0.5.46 – Katalogfehler mit Ursache (12. November 2026)

- Neue Tests `tests/test_v0546_network_cause.py` (6): Ursachen unterschieden (DNS, Zertifikat, Zeitüberschreitung, abgelehnt, Proxy), keine Adressen in der Meldung, Pluto-/JustWatch-Meldung mit Ursache, Netzprüfung meldet Fehler ohne Ausnahme, Verdrahtung.
- Lokaler Lauf ohne Anbieterzugang: Abruf aller drei Kataloge → „… nicht erreichbar – <Ursache>“, gespeicherter Bestand bleibt.
- **Nicht geprüft / Ursache offen:** Warum die Abrufe auf Björns Mac scheitern; dafür Diagnose-Export aus 0.5.46 nötig.

## 0.5.45 – Serienseiten mit allen Folgen (12. November 2026)

- Neue Tests `tests/test_v0545_series_pages.py` (8): Pluto-Serienmodell mit sortierten Folgen (S1E1, S1E2, S2E1) und Serienbild als Ersatz, gleiche Folgenfelder für alle Anbieter, Netzkino-Serien-ID für Folge und Gruppe identisch, unbekannte Netzkino-Serie abgelehnt, Downloadstatus für mehrere Folgen-IDs, Verdrahtung (Reiter, Katalog, Netzkino-Reiter, Server).
- Browser-Durchlauf (Playwright, Testbestand): Pluto „Folgen anzeigen“ → Serienseite mit Reitern „Alle · 3 / Staffel 1 · 2 / Staffel 2 · 1“, Reiterwechsel filtert; JustWatch-Serie mit „Beim Anbieter ansehen“ für nicht freigegebene Folge; Netzkino-Serie „Acapulco H.E.A.T.“ mit 20 Folgen → Folge → „Zur Serie“ → zurück; „Zurück zur Plattform“; keine JavaScript-Fehler.
- **Nicht geprüft:** echte Pluto-/JustWatch-Serien live (kein Zugriff aus der Testumgebung).

## 0.5.44 – IMDb-Zuordnung mit Erscheinungsjahr (12. November 2026)

- Neue Tests `tests/test_v0543_reference_year.py` (7): Björns „#Roxy“-Fall mit den sechs IMDb-IDs aus dem Screenshot → genau tt5646082 (2018), ±1 Jahr kein Widerspruch, zwei Treffer gleichen Jahres bleiben „zu prüfen“, ±1 schlägt „ohne Jahr“, ohne Plattformjahr unverändert, alte „zu prüfen“-Berichte werden erneut eingeplant (auch per SQL-Auswahl).
- Volllauf `python3 -m unittest discover -s tests` → 608 Tests OK (nach Neubau des Bundles); alle `tests/*.cjs` OK.
- **Nicht geprüft:** Neuabgleich mit Björns echtem Bestand (IMDb-Datensatz liegt nur auf seinem Mac).

## 0.5.43 – Dateinamen mit Auflösung und Codecs (12. November 2026)

- `tests/test_v0542_portal_title.py` um 4 Tests erweitert (11): Qualitätskennung (1080p/Cinemascope/720p/540p/2160p, Codecnamen), geplante und gemessene Namen für Film und Folge, Erkennung vorhandener Dateien (neues und altes Schema), Bilder mit Punkt im Titel („Mr. Robot“), Ablauf löscht -poster/-backdrop und den leeren Ordner, Bild-Hosts von Pluto/Netzkino.
- Bestehende Ende-zu-Ende-Downloads (echtes ffmpeg: Mediathek-MP4, Netzkino, Pluto-HLS, JustWatch-HLS) auf das neue Schema umgestellt und grün, z. B. `Test & Film - (2020) - 64p - MPEG4.mkv` mit `.nfo` und `.metadata.json`; MeshSync sieht vor der Veröffentlichung weiterhin nur `.partial`.
- Neue Tests `tests/test_v0543_download_queue.py` (5): Doppelungen bereinigen (Björns Fall: zweimal „006 am Wolfgangsee“), Erneut versuchen behält den Auftrag, Entfernen nur für erfolglose Aufträge, neuer Portal-Auftrag ersetzt fehlgeschlagenen, Pluto-Laufzeit ohne Werbung und 85-%-Toleranz.
- Browser-Durchlauf mit gebautem Bundle: zwei Aufträge für „006 am Wolfgangsee“ (unterbrochen + Fehler) → nach dem Start nur noch eine Karte (Ereignis `download_queue_deduplicated`), „Aus Liste entfernen“ löscht sie; keine JavaScript-Fehler.
- Volllauf `python3 -m unittest discover -s tests` → 601 Tests OK (nach Neubau des Bundles); alle `tests/*.cjs` OK.
- **Nicht geprüft:** echte Downloads auf Björns Mac; Darstellung in Kodi/Jellyfin.

## 0.5.42 – Titelseite für alle Plattformen, Netzkino-Download (12. November 2026)

- Neue Tests `tests/test_v0542_portal_title.py` (7): Leerzeichen in Netzkino-Adressen (auch über den ytdl-Resolver, Request-Zeile ohne Leerzeichen, vorhandene %-Kodierung bleibt), gleiche Modellfelder für Pluto und JustWatch mit getrennten Anbieterangaben, JustWatch-Titel ohne externen Stream (kein Player/Offline, offizielle Seite), Ablehnung unbekannter Quellen/Kennungen, Einbindung (keine alten Dialoge mehr, alle Wege öffnen die Titelseite).
- Browser-Durchlauf (Playwright/Chromium, eingespielter Bestand): Katalog → JustWatch-Serie → Titelseite mit Folgen, Werkzuordnung, Anbieterangaben, „Zurück zum Katalog“; Plattformen → Pluto-Film → gleiche Titelseite mit Abspielen/Offline, „Zurück zur Plattform“ landet wieder im Pluto-Reiter; JustWatch-Reiter → Serie → gleiche Seite; Netzkino → Titelseite (Detailabruf in der Cloud gesperrt → gespeicherte Angaben). Keine JavaScript-Fehler (nur gesperrte Bildadressen in der Cloud).
- Volllauf `python3 -m unittest discover -s tests` → 592 Tests OK (nach Neubau des Bundles); alle `tests/*.cjs` OK.
- **Nicht geprüft:** echter Netzkino-Download auf Björns Mac (CDN aus der Cloud gesperrt); Darstellung mit echten Covern.

## 0.5.41 – Kataloge nach Neustart (12. November 2026)

- Neustart-Test: Server mit eingespieltem Bestand zweimal gestartet und beendet; `/api/pluto`, `/api/justwatch`, `/api/netzkino-grouped` liefern jeweils denselben Bestand (1 / 2 / 420 Filme), ohne neuen Abruf.
- Neue Tests `tests/test_v0541_catalog_persistence.py` (5): unterbrochener Abruf → „interrupted“ mit erhaltenem Bestand (JustWatch, Pluto), Teilabruf blendet ältere Titel nicht aus, Regel für den einmaligen Erstabruf, UI-Texte.
- Tests ergänzt auf 7: Anfrage-Messung (laufend/langsam, keine Suchbegriffe, Protokoll-Drosselung, Streams ausgenommen) und Einbindung in Server/Oberfläche/Bundle.
- Browser-Durchlauf (Playwright/Chromium, eingespielter Bestand): Plattform-Reiter Pluto/JustWatch/Netzkino zeigen Bestand und Stand; künstlich um 9 s verzögerte Pluto-Antwort → Statuszeile „wartet seit 6 s auf den lokalen Dienst · noch offen: pluto 6 s“, danach regulärer Stand. Katalog: Pluto/JustWatch je eigene Karte ohne ARD/ZDF-Übersicht, „Gesamt“ mit allen Karten und ARD/ZDF-Übersicht, „Mediatheken“ nur ARD/ZDF; keine JavaScript-Fehler.
- Volllauf `python3 -m unittest discover -s tests` → 585 Tests OK; alle `tests/*.cjs` OK.
- **Nicht geprüft:** auf Björns Mac/NAS; die eigentliche Ursache des Hängens bei Björn ist nicht nachgestellt (mit eingespieltem Bestand antworten alle Endpunkte in unter 0,1 s) – die neue Wartezeit-Anzeige und der Diagnose-Abschnitt `http` sollen sie beim nächsten Auftreten zeigen.

## 0.5.40 – JustWatch TV (12. November 2026)

- Parser gegen Björns echten HAR-Mitschnitt geprüft (GetPopularTitles-Antwort): 22 von 40 Titeln als JustWatch-TV-Free erkannt (die übrigen gehörten zu Plus/Store), 1 mit Stream für externe Player, Cover- und Seitenadressen gültig.
- Neue Tests `tests/test_v0540_justwatch.py` (20, Antworten im HAR-Format): nur Paket `jwt`, Paging per Cursor, Kategorien/Bewertung/Großes Kino, Bestandsschutz bei Fehlern, GraphQL-Fehlermeldung, Folgen nur von JustWatch TV, Adressprüfung (fremde Hosts, http, Benutzerdaten), frische Stream-Adresse mit DRM-Prüfung, Ablehnung kopiergeschützter Streams (auch in der Varianten-Playlist), Titel ohne externen Stream, Offline-Auftrag (Benennung, 30 Tage, IMDb-ID in der NFO, keine Stream-Adresse im Auftrag), **echter HLS-Download mit ffmpeg** gegen lokalen Server, Referenzabgleich über die gemeinsame Engine, Server-/UI-/Bundle-Einbindung.
- Browser-Durchlauf (Playwright/Chromium) mit eingespieltem JustWatch-Katalog: Katalogquelle „JustWatch TV“ mit Kategorien und „Großes Kino“-Abzeichen, Dashboard-Karte, Plattform-Reiter mit Kategorien, „▶ Ansehen“/„⬇ Offline speichern (30 Tage)“ nur bei freigegebenen Titeln, sonst „Bei JustWatch ansehen“, Detailansicht, Serie → Folgen, Player und Download-Worker melden in der Cloud korrekt „JustWatch ist nicht erreichbar“; Pluto-Reiter funktioniert unverändert über das gemeinsame Panel; keine JavaScript-Fehler.
- Volllauf `python3 -m unittest discover -s tests` → 578 Tests OK.
- **Nicht geprüft:** echte Abfragen an apis.justwatch.com (aus der Build-Umgebung gesperrt) – insbesondere ob JustWatch die schlanken MediathekAtlas-Abfragen genauso beantwortet wie die der Website; ob die externen Streams Werbung/Kopierschutz enthalten (im HAR wurde keine Wiedergabe mitgeschnitten); Lauf auf macOS/NAS.

## 0.5.39 – Mediathek-Genres und Entdecken im Katalog (12. November 2026)

- Neue Tests `tests/test_v0539_catalog_genres.py` (5): Schwellen für Großes Kino/Serienfavoriten identisch zum Mediathek-Katalog (7,5; 10.000 IMDb / 1.000 TMDB), Filter `collection` für Pluto und Netzkino, UI-Einbindung, bestehender Smoke-Test des gemeinsamen Katalogs.
- Browser-Durchlauf (Playwright/Chromium) mit eingespielten Mediathek-Werken (2 Serien, 3 Filme mit Genres und Bewertungen) sowie Netzkino-/Pluto-Bestand: Genre-Leiste Serien „Drama · 1, Krimi · 2“, Filme inkl. „Unbekannt“, Filter „Komödie“, „Serienfavoriten“ → nur Babylon Berlin, „Großes Kino“ → nur Das Boot, Abzeichen und ★ auf den Karten, „Gesamt“ summiert die Kategorien aller Quellen; keine JavaScript-Fehler (nur in der Cloud gesperrte Coverbilder).
- **Nicht geprüft:** mit Björns echtem Mediathek-Bestand.

## 0.5.38 – Kategorien, Pluto-Details, Download-Metadaten (12. November 2026)

- Neue Tests `tests/test_v0538_portal_categories.py` (10): Genre-Vereinheitlichung (Referenz vor Anbieter, „Unbekannt“), Kategorien-Zähler und Filter, Bewertung nur aus gültiger Referenz, Download-Metadaten wie ARD (NFO mit `uniqueid imdb`, Genres, Besetzung, Bewertung; mehrdeutige Treffer ohne ID; Seriensynopsis nicht als Folgeninhalt), Pluto-Abgleich über die Anbieterkette (Folge → Serie), Verwerfen bei Titeländerung, Netzkino-Katalog mit Referenzkategorien und Bewertungs-Sortierung, Server-/UI-Einbindung, 30 Tage.
- Browser-Durchlauf (Playwright/Chromium) mit eingespieltem Pluto-Katalog, einer Pluto- und einer Netzkino-Referenz: Katalog → „Pluto TV“ und „Gesamt“, Plattformübersicht mit Netzkino-/Pluto-Karten, Pluto-Kategorienleiste und Filter, Detailansicht Film und Serie → Folgen, Netzkino-Kategorien (21 Genres aus dem HAR-Bestand); keine JavaScript-Fehler (nur in der Cloud gesperrte Coverbilder).
- `node --check web/*.js`, `node tests/*.cjs` OK. Volllauf `python3 -m unittest discover -s tests` → 553 Tests OK.
- **Nicht geprüft:** Abgleich mit echten IMDb/TVDB/TMDB-Zugängen für Pluto-/Netzkino-Titel (Anbieterkette in Tests simuliert), Pluto live.

## 0.5.37 – Pluto TV offline, 20 Tage (12. November 2026)

- Neue Tests `tests/test_v0537_pluto_offline.py` (12): Benennung identisch zu `core.target` (Film und Folge), 20-Tage-Frist, Ablauf und erneutes Speichern, „Jetzt löschen“, getrennte Netzkino-/Pluto-Listen, Ablehnung von Live-Sendern, ganzen Serien und unbekannten Kennungen, keine Stream-Adresse/Sitzungsschlüssel im Auftrag, Resolver mit frischer Sitzung, **echter HLS-Download mit ffmpeg** gegen einen lokalen HTTP-Server (MKV mit Video+Audio, NFO, metadata.json ohne Schlüssel, keine `.partial`-Reste), Abbruch beendet ffmpeg, zu kurzer Stream wird als unvollständig gemeldet.
- Browser-Durchlauf (Playwright/Chromium) mit eingespieltem Katalog und laufendem Worker: „⬇ Offline speichern (20 Tage)“ nur bei Filmen und Folgen, nicht bei Live-Sendern und Serien; Auftrag erscheint in „Offline-Kopien von Pluto TV“; der Worker meldet in der Cloud korrekt „Pluto TV ist nicht erreichbar“ und bietet „Erneut versuchen“; keine JavaScript-Fehler.
- `node --check web/*.js`, `node tests/*.cjs` OK. Volllauf `python3 -m unittest discover -s tests` → 543 Tests OK (nach Neubau des App-Bundles).
- **Nicht geprüft:** echter Download von pluto.tv (aus der Build-Umgebung gesperrt), Verhalten des Pluto-Stitchers mit Werbeunterbrechungen in ffmpeg, Lauf auf macOS/NAS-Hardware.

## 0.5.36 – Pluto TV (12. November 2026)

- Neue Tests `tests/test_v0536_pluto.py` (8): Sitzung mit Installations-ID, Filme/Serien/Live aus synthetischen Antworten im Format der Pluto-Website-API, Rotation und Bestandsschutz bei Fehlern, Folgen auf Abruf mit Zwischenspeicher, Stitcher-Adresse mit Sitzung, Ablehnung fremder Hosts/Pfade, Einbindung in `/api/play`.
- Browser-Durchlauf (Playwright/Chromium) mit eingespieltem Katalog: Reiter Pluto TV, Filme, Serie → Folgen, Live-TV, „▶ Live ansehen“ öffnet den Player (meldet in der Cloud korrekt „Pluto TV ist nicht erreichbar“), Wechsel zu Netzkino blendet Pluto aus; keine JavaScript-Fehler.
- Volllauf `python3 -m unittest discover -s tests` → 531 Tests OK.
- **Nicht geprüft:** echter Abruf von pluto.tv (aus der Build-Umgebung gesperrt). Die API-Formate folgen der öffentlichen Pluto-Website und sind tolerant ausgewertet, aber nicht live bestätigt.

## 0.5.35 – Netzkino-Kategoriebaum (12. November 2026)

- `python3 -m unittest discover -s tests` → 522 Tests OK. `test_launcher_with_python_outside_standard_paths` brach im Volllauf einmal mit einem Zeitlimit ab und läuft einzeln grün (bekannte Lastabhängigkeit). Neu: Kategorien aus Filmdetails werden gemerkt und beim nächsten Abgleich vollständig geladen (150 Titel aus einer Kategorie).
- Abgleich gegen die echten Antworten aus Björns Mitschnitt (lokal ausgewertet, nicht ins Repository übernommen): Kategorie-Struktur, `CmsCategory.parent` und unbegrenzte Kategorielisten (214 Titel) werden erkannt; aus 3 Filmdetails ergeben sich 30 Kategorien.
- **Nicht geprüft:** Abgleich gegen die Live-API (aus der Build-Umgebung gesperrt), insbesondere ob `AllContent` für die Baumwurzeln Unterkategorien liefert.

## 0.5.34 – Netzkino-Wiedergabe und Katalogerweiterung (12. November 2026)

- Ausgeführt (Linux, Python 3.13): `python3 -m unittest discover -s tests` → 521 Tests, alle grün nach Neubau des App-Bundles. Neu: 8 Wiedergabetests (Direktwiedergabe der MP4, Offlinekopie hat Vorrang, Zwischenspeicher fürs Spulen, ungültige Kennungen, DRM-Meldung über ytdl-nightly, ffmpeg-Fallback) und 6 Katalogtests (Kategorie-Entdeckung mit Obergrenze, Seitenhinweise, Titel aus Filmdetails, HAR-Import nur von netzkino.de, Diagnoseexport).
- `node --check web/*.js`, `node tests/*.cjs` OK. Browser-Durchlauf (Playwright/Chromium): Netzkino → „▶ In MediathekAtlas ansehen“ öffnet den App-Player und meldet in der Cloud-Umgebung korrekt „Netzkino ist nicht erreichbar“; HAR-Import einer Testdatei übernimmt den Titel, ignoriert fremde Hosts, keine JavaScript-Fehler.
- Netzkino-Sitemaps am 12.11.2026 geprüft: `/sitemap.xml` liefert die HTML-Startseite, `/api/sitemap` 4 Infoseiten ohne Filme.
- **Nicht geprüft:** echte Netzkino-Wiedergabe und Kategorie-Entdeckung gegen die Live-API (aus der Build-Umgebung gesperrt), Wiedergabe auf macOS/NAS-Hardware.

## 0.5.32 – Netzkino offline und Integrationsstand (11. November 2026)

- Ausgeführt (Linux, Python 3.13): `python3 -m unittest discover -s tests` → 499 Tests OK (1 übersprungen), darunter 16 neue Netzkino-Offline-Tests (ytdl-nightly-Import, Extraktor gegen synthetische Next.js-Seite, DRM/HLS-Ablehnung, Benennung identisch zu `core.target`, Ende-zu-Ende-Download mit echtem FFmpeg-Remux, 30-Tage-Ablauf, Schutz fremder Dateien, Altauftrags-Übernahme, NAS-Dateirechte) und 29 aus dem Integrationspaket übernommene Netzkino-Tests.
- UI-Smoke-Tests (`node tests/*.cjs`) und `node --check web/*.js` OK; Browser-Durchlauf (Playwright/Chromium) Detailfenster → Offline herunterladen → Auftrag sichtbar, ohne JavaScript-Fehler.
- QNAP-Dienstlebenszyklus-Test (`test_qdk_project_and_service_lifecycle`) wieder grün; war im 0.5.31.11-Integrationsstand rot (Dateirechte 0600).
- **Nicht geprüft:** echter Netzkino-Abruf (netzkino.de aus der Build-Umgebung nicht erreichbar), Wiedergabe auf macOS, Installation auf Synology/QNAP-Hardware.

## 0.5.25.1 – Release-Kandidatenprüfung (10. November 2026)

- `tests/test_meshpeer.py`: Konfiguration der Verbundpartner sowie bewusst rotierte Schlüssel, Ablehnung alter Schlüssel, bestehende Partnerschaften und Reconnect.
- `tests/test_imdb_archive.py`: Wiederaufnahme ab vorhandenem Byte-Offset, Zeitüberschreitung/Wiederholung, lokale Archiv-Downloads nach Neustart.
- Vollständige CI-Matrix mit Python 3.9/3.13/3.14 und macOS; NAS-Pakete in Actions. Nur grüne Hauptbranch-Builds für Installation verwenden.
- Praxistest: Synology und QNAP teilen ihre Codes, Mac fügt je einen hinzu; bei HTTP 403 die gespeicherte NAS-Adresse gegen den tatsächlichen Dienstport und die aktuelle Freigabe prüfen.
- IMDb: prüfe DNS/TLS und ausreichend freien Speicher auf dem Gerät; ein fehlgeschlagener Download belegt keine fiktiven Archivdatensätze.

## 0.5.25 – Worker-Pool und geplante Download-Abos (9. November 2026)

- `tests/test_v0525.py`: eindeutige SQLite-Auftragsreservierung, parallele Claims, Laufzeitende und Wiederaufnahme nach Absturz, Nutzerzustimmung, nur bestätigte Serienepisoden, Film-Abo bei Verfügbarkeit, wöchentlicher Check einschließlich 48-Stunden-Nachprüffenster, abgelaufene Angebote, Mehrfachdownloads und Persistenz über Neustarts.
- Der Worker-Pool zeigt die tatsächliche Parallelität; externe Anbieterabfragen dürfen gleichzeitig höchstens zweimal laufen.
- Ein Abo aktualisiert keine Quellen außerhalb des offiziellen Katalogimports und kann keine HLS/DASH- oder DRM-Streams herunterladen. Nur reguläre, rechtmäßig zugängliche Direktdateien.
- Alle Downloadjobs nutzen die bestehende Warteschlange; Benutzeraktionen (Pause/Fortsetzen/Löschen) wirken ausschließlich auf den Aboplan, nicht auf bereits erstellte Jobs.
- Vor stabiler Freigabe den Netto-Durchsatz und die 429-/SQLite-Fehlerraten mit dem vorherigen Diagnoseexport messen.

## 0.5.24 – Nachrichtenformat-Schnellpfad und Filmpriorität (9. November 2026)

- `tests/test_v0524.py` deckt eindeutige Nachrichtenformate, frühzeitige API-Umgehung, Film-/Serien-Titelkonflikte, ausdrücklich angeforderte Werkprüfungen, manuelle und verifizierte Episoden, bestehende Serie-mit-Nachrichtenbeiträgen, Filmhinweise und wiederaufnehmbaren Index-Backfill ab.
- Der Status „Sendungsbeitrag“ zählt nicht als abgeschlossene Metadatenanfrage oder als Erstprüfungsdurchsatz.
- Der Filmhinweis-Index dient ausschließlich der Sortierung, nicht der automatischen Bestätigung. Varianten ohne eindeutige Filmbelege bleiben unverändert.
- Katalogzählungen nach gruppiertem SQL werden gegen kleine deterministische Datensätze geprüft; für ~700.000 Angebote muss der nächste reale Diagnoseexport einen Vorher-/Nachher-Vergleich liefern.
- Regressionen: Python 3.9, 3.13, 3.14 und macOS; SPK/QPKG-Builds und Payload-Integrität über CI. Keine GitHub-Zusammenführung nach `main` ohne Freigabe.

## 0.5.23 · Status-Dashboard und resiliente lokale Downloadverwaltung (8. November 2026)

- Build 47: `tests/test_v0523_imdb_manifest.py` prüft persistierte Zeilenzahlen und Übernahmezeitpunkte aller sieben IMDb-Datensätze, Neustart, fehlgeschlagenes Update ohne Datenverlust und alte Snapshot-Datenbanken ohne erweitertes Metadatenfeld.
- IMDb-Status unterscheidet den letzten erfolgreichen Archivaufbau vom letzten Updateversuch und zeigt keine erfundenen historischen Einzelzeitstempel.
- Die Datenübersicht bleibt in der Katalogansicht zunächst eingeklappt, damit das verdichtete Dashboard nicht unnötig Höhe belegt.

- Build 46: Responsives CSS mit Container-Queries, acht Kennzahlen-Spalten bei Inhaltsbreiten ab 1320px, vier im mittleren und zwei im schmalen Fenster; keine festen Mindesthöhen. Anbieter-Status passt sich an den Platz an.

- `tests/test_v0523.py`: Datei umbenannt/verschoben, Ordner vorübergehend getrennt, Dateipfad wieder verknüpfen und Downloadhistorie beibehalten.
- Sicherheitsprüfungen: kein Datei-Zugriff außerhalb explizit erlaubter Bibliotheksordner; Symlink-Ausbruch verweigert; unerwartete Dateigröße blockiert; mehrdeutige Suchtreffer werden nicht automatisch verknüpft.
- Serverseitiger Dateistatus wird separat von dem dauerhaft gespeicherten Downloadauftrag geführt; fehlende Datei löscht keine Werkzuordnung.
- Statische JS-Syntaxprüfung und responsive HTML/CSS-Einbindung; alle Plattformtests und macOS/SPK/QPKG-Paketinhalt über GitHub CI.
- Feldtest: Benutzer verschiebt einen fertigen Film in einen anderen Bibliotheksordner und verknüpft ihn über die Downloads-Karte erneut. Der Status darf zu keinem Zeitpunkt den Katalog- oder Downloadbereich blockieren.

## 0.5.22 · Intelligenter Scheduler, Serienfokus und sichere Angebotsgruppen (8. November 2026)

- `tests/test_v0522.py` verifiziert Filme-zuerst/Serien-zuerst, Vorrang manueller Prüfaufträge, Erstprüfungen vor Wiederholungen, begrenzten Serienfokus und Netto-Erstprüfungsrate.
- Verifizierte Nichttreffer bleiben über einen Neustart erhalten. Ein anderer API-Schlüssel, ein anderes Produktionsjahr und ein manueller Refresh dürfen einen Nichttreffer nicht blind wiederverwenden. Fehler/Timeouts werden nicht negativ zwischengespeichert.
- Zwei Angebote mit exakt denselben Medien-URLs und Fassungsdaten erscheinen gemeinsam, ohne Angebote aus der Datenbank zu entfernen. Unterschiede bei Audiodeskription und signierten URL-Parametern verhindern Gruppierung.
- Die Serien-Detailansicht löst keine Massen-Neuabfrage beim Öffnen aus. Der Benutzerknopf bleibt erhalten.
- Ältere Tests zu Nichttreffern/Retry-Zeiten aktualisiert. Kompatibilitätsprüfungen für Python 3.9/3.13 und NAS-/macOS-Build via CI.
- Die tatsächliche Durchsatzsteigerung und Prognosegenauigkeit müssen mit einem vergleichbaren Nutzerdiagnoseexport geprüft werden.

## 0.5.21 · Sicheres Zusammenführen doppelter Filme (7. November 2026)

- `tests/test_v0521.py`: „Der Rausch“ wird bei unabhängigen verifizierten Quellen, identischem Jahr und passender Laufzeit zu einem Film mit beiden Genres. Sämtliche Senderangebote bleiben erhalten.
- Negativfälle: verschiedene Produktionsjahre, unterschiedliche IDs vom selben Anbieter, unvereinbare Laufzeiten oder nur vorläufig erkannte Titel werden nicht automatisch zusammengeführt.
- Manuell gepflegte Genres und gespeicherte Downloadverweise bleiben erhalten; beide manuell gepflegten Datensätze werden nicht ohne ausdrückliche Auswahl verschmolzen.
- Legacy-Dubletten werden transaktionsweise und mit persistiertem Cursor geprüft; der Nachlauf ist idempotent.
- GitHub CI führt Linux/macOS-Regressionen und NAS-Paketvalidierung aus. Performance auf dem vollständigen Nutzerkatalog muss im nächsten Diagnoseexport verglichen werden.

## 0.5.20 · Inkrementelles Archiv, Serienvorlage, Verfügbarkeit (7. November 2026)

- `tests/test_v0520.py`: Unveränderte Angebote werden nicht neu geschrieben; Neu-/Änderungs-/Reaktivierungs-/Entfallzähler sind korrekt; alte Angebote bleiben nach unvollständigem Import aktiv.
- Klassifizierung wird nur für neue/geänderte Werke wieder geöffnet; eine abgeschlossene vollständige Erstklassifizierung bleibt abgeschlossen.
- Serienidentität wird nur von einer eindeutigen und zum Sendungsthema passenden Vorlage übernommen; Staffel-/Folgenachweise werden nicht von einer anderen Episode kopiert.
- ARD-/ZDF-Daten werden ausschließlich bei ausdrücklichen Ablaufdatumsfeldern verwendet; Sendedatum und API-Token-Lebenszeit dürfen nicht als Ablaufdatum erscheinen.
- Verfügbarkeit ist angebotsbezogen und wird im Download-Dialog erst bei Bedarf abgefragt; bei unbekanntem Ablaufdatum klare Kennzeichnung.
- CI: Python 3.9/3.13 Linux, macOS 3.13 und SPK/QPKG-Build; echte Performance-Benchmarks folgen.

## 0.5.19 · Offline-Suche und früher Abschluss sicherer Zuordnungen (7. November 2026)

- `tests/test_v0519.py`: Hohe Konfidenz trotz fehlender Genres nur bei bestätigter IMDb-Laufzeit bzw. IMDb-Episode; negative Fälle und Konflikte bleiben unbestätigt.
- Staffel-/Folgenummer als Episodenbeleg: nur vollständig gescannte Anbieterlisten, eindeutige Staffel+Folge, keine automatische Bestätigung bei doppelten oder unvollständigen Ergebnissen. IMDb Offline kann eine eindeutig nummerierte Episode auch ohne passenden Episodentitel nachweisen.
- Der Diagnoseexport zeigt SQLite-Verbindungsöffnungen sowie Query-/Credits-Cache-Hits und -Misses, damit sich die Optimierung im Feld messen lässt.
- IMDb-Verbindungen bleiben pro Worker schreibgeschützt und werden nach atomarem Austausch automatisch geschlossen und neu geöffnet. Zwischengespeicherte SQL-Zeilen dürfen keine Laufzeit-/Episodenentscheidungen anderer Werke übernehmen.
- Test für frühzeitigen Abbruch eines Downloads bei zu wenig freiem Speicher. Vorhandene Teildateien und das bisherige Archiv sollen unangetastet bleiben.
- Warteschlangenregression: Vor dem Neustart `queued` bleibt `queued`, in Arbeit befindliche `downloading`/`tagging` werden `interrupted`; terminale Zustände bleiben bestehen.
- Gesamttest, Paketbuild und Tests auf realer Hardware: noch durch CI bzw. Installation zu prüfen.

## 0.5.18 · Wiedergabe im Browser (6. November 2026, Linux-Testumgebung)

- Neuer Test `test_streaming`: Quellenwahl (lokaler Download vor Online-Stream, MP4 vor HLS, höchstens 1080p, DASH und Nicht-HTTP-Adressen abgelehnt, unfertige Jobs abgelehnt, Suchergebnisse aus `records`), Abspielart je Video-/Audiocodec, ffmpeg-Aufruf (Suchen vor `-i`, Reconnect, ADTS→ASC). Endpunkt-Test mit echtem Server und ffmpeg: H.264/MP2-MKV wird ab Sekunde 2 als fragmentiertes MP4 mit H.264/AAC geliefert, falsches Token → 403.
- Manuell mit lokalem HLS-Server (ffmpeg 6.1): Stream ab 8 s liefert 12 s Restlaufzeit. Ohne `aac_adtstoasc` brach ffmpeg 6.1 nach 0,3 s ab, ohne Ausgabe-Start 0 lief die Uhr eine HLS-Segmentlänge vor; beides behoben.
- Chromium (Playwright): Katalog „▶ Serie abspielen“ startet S01E01 mit „Nächste Folge ▸ S01E02“; Download-Karte spielt die MKV-Datei; mit abgeschaltetem nativem HLS läuft der umgewandelte Stream, Springen auf 0:12 zeigt im Bild Sekunde 14 bei Anzeige 0:14, am Ende startet automatisch S01E02. Danach keine ffmpeg-Prozesse übrig, keine JavaScript-Fehler.
- Nicht getestet: Safari/iOS, Firefox, echte Sender-CDNs (Geosperren), Wiedergabe auf NAS-Hardware.

## 0.5.17 · Titelseiten für Serien und Filme (6. November 2026, Linux-Testumgebung)

- Feldbefund: Beim Öffnen einer Serie fehlten Titelbild und Beschreibung; es erschien nur das Folgenraster. Ursache: Die Serienbeschreibung wurde beim Folgenabgleich durch die Folgenhandlung ersetzt, und „Serie öffnen“ filterte lediglich den Katalog.
- Neue Tests `tests/test_title_view.py`: Staffeln und Reihenfolge, Seriendaten aus der besten Folge statt Folgenhandlung, Sendereihen-Text als Rückfall, unbekannte und archivierte Serien, Weitergabe der Serienbeschreibung, Bildabgleich überschreibt vorhandene Beschreibung nicht. Gesamtlauf bestanden.
- Chromium mit befülltem Testkatalog (Serie mit 2 Staffeln/12 Folgen, Folge mit 3 Fassungen inkl. Audiodeskription; Film mit 4 Fassungen; Serie ohne Metadaten), 1440 px und 420 px Breite, jeweils ohne und mit simuliertem Player (`playMedia`): Staffel-Reiter, Fassungsauswahl, Abspielaufrufe mit der gewählten Fassung, Zurück per Knopf und Browser. Keine JavaScript-Fehler. Bilder im Test lokal ersetzt, kein Abruf echter TMDB-Bilder.

## 0.5.16 · Diagnose vom 6. November (6. November 2026, Linux-Testumgebung)

- Feldbefund (Mac, 0.5.15, 06:07–08:20 UTC): 4.844 Prüfungen, davon 3.215 Ausgaben „Schleswig-Holstein Magazin“ (je eine ARD-Abfrage, Ergebnis unverändert). Von den übrigen 1.629 Prüfungen 82 % „Wiederholung“ (OMDb pausiert), 18 % „zu prüfen“, 0,4 % erkannt. Wikidata 5× „Antwort zu groß“, IMDb-Aktualisierung 2× abgebrochen (unter 512 MiB frei, Zeitüberschreitung bei 334/521 MB). Direktverbindung: einzige Gegenstelle lehnt ab, beide NAS seit rund 7 Tagen ohne Lebenszeichen.
- Neue Tests `test_v0516.py`: Magazin-Ausgaben mit Mediathek-Daten → Sendungsbeitrag, Serie ohne Formatwort bleibt erkannt, Nachsortierung läuft genau einmal; Titelzusätze entfernt; arte-Rubrik nicht als Serie, Reihentitel abgefragt; OMDb-Pause ohne Wiederholung nach IMDb-Offline-Prüfung; zu große Wikidata-Antwort ist kein Fehler; IMDb-Download setzt per Range fort, Rückzug 1 h → 2 h.

## 0.5.15 · Mehrere Direktverbindungen (29. Oktober 2026, Linux-Testumgebung)

- Feldbefund: Codes auf allen Systemen eingefügt, jede Eingabe ersetzte Verbindung und eigenen Schlüssel.
- Neuer Test `SeveralConnectionsTests`: zwei NAS-Server (Synology, QNAP) geben frei und verbinden sich gegenseitig, eigener Code wird abgelehnt, eigener Freigabeschlüssel bleibt gültig, Mac-Journal gleicht mit beiden ab und erreicht beide, Entfernen und Freigabe beenden wirken getrennt; alte Einzelverbindung (0.5.5–0.5.14) wird weiter gelesen.
- Chromium NAS-Modus mit zwei Servern: eigener Code → Fehlermeldung, fremder Code → Statuszeile „Verbunden mit …“ samt „Entfernen“, Entfernen leert die Liste; keine JavaScript-Fehler. Alle Tests bestanden.

## 0.5.14 · Direktverbindung Desktop (29. Oktober 2026, Linux-Testumgebung)

- Chromium Desktop-Modus: „Dieses System freigeben“ ausgeblendet, Hinweis sichtbar; Verbinden auf geschlossenen Port zeigt die neue Erklärung; keine JavaScript-Fehler. Server lehnt Freigabe im Desktop-Modus ab. Alle Tests bestanden.

## 0.5.13 · QNAP ohne nohup (29. Oktober 2026, Linux-Testumgebung)

- Feldbefund aus `MediathekAtlas-Startproblem.txt` (QTS 5.2.11, TS-932X, ARM Cortex-A57, Python 3.11.4 unter `/opt/QPython311`): `nohup: command not found`.
- Neuer Test `MinimalShellTests`: Dienst startet mit einem PATH ohne `nohup` und antwortet; schlägt mit dem alten Skript fehl. Alle Tests bestanden.

## 0.5.12 · Startproblem-Hinweis (29. Oktober 2026, Linux-Testumgebung)

- Feldbefund QNAP 0.5.10: Installation erfolgreich, Port 8730 „Verbindung abgelehnt“, Dienst also nicht gestartet; Ursache noch unbekannt (Protokoll liegt im versteckten `.qpkg`-Ordner).
- Neuer Test `StartProblemNoteTests`: belegter Port → Start schlägt fehl, Hinweisdatei mit Grund im Download-Ordner; nächster Start erfolgreich und Datei entfernt. Alle Tests bestanden.

## 0.5.11 · Große Bestände im Verbund (29. Oktober 2026, Linux-Testumgebung)

- Feldbefund (Mac 0.5.9 ↔ Synology 0.5.9 über Tailscale): Bestandsabgleich lief (6.059 geteilt, 82.605 offen, 225 übernommen), danach „Gegenstelle nicht erreichbar (timed out)“, Lebenszeichen der NAS 8 Minuten alt. Vermutete Ursache: unbegrenzte Übernahmerunden (5.000 Ereignisse je Transaktion, Schleife bis leer) auf der NAS. Nicht abschließend bestätigt (Diagnose der NAS ausstehend).
- Neuer Test `test_large_backlog_is_imported_in_bounded_rounds`: Übernahme in Teilmengen, Status „importing“, nach mehreren Runden identische Zustände. Alle Tests bestanden.

## 0.5.10 · QPKG-Prüffeld (29. Oktober 2026, Linux-Testumgebung)

- Feldfehler QTS: „Failed to install MediathekAtlas_0.5.9.qpkg due to a file format error“. Ursache: `qpkg_encrypt` fehlte beim Build (`qbuild: qpkg_encrypt: command not found`), das Größen-Prüffeld 60 Byte vor Dateiende blieb leer. Betraf auch alle CI-Builds.
- Neue Funktion `build_nas.qpkg_checksum`; Ergebnis byte-gleich mit dem aus QDK `src/qpkg_encrypt.c` kompilierten Werkzeug. Neuer Test `QpkgChecksumTests`, CI prüft das Feld. Paketinhalt (46 Dateien) kontrolliert. Alle Tests bestanden.
- Nicht geprüft: Installation auf echter QNAP.

## 0.5.9 · Bestand im Verbund teilen (29. Oktober 2026, Linux-Testumgebung)

- Neuer Test `test_results_from_before_joining_are_shared`: System A erkennt 30 Werke ohne Verbund (eins davon manuell), tritt danach bei; System B übernimmt alle 30 ohne eigene Anbieterabfrage, Zustände identisch, die manuelle Zuordnung bleibt manuell; zweiter Durchlauf teilt nichts doppelt, übernommene Ergebnisse werden nicht zurückgespiegelt. Alle automatisierten Tests bestanden.
- Werk-IDs vor der Zusammenführung werden aus den Angeboten neu berechnet (`catalog.origin_ids`, gleiche Logik wie beim Import, jetzt gemeinsame Funktion `origin_meta`).

## 0.5.8 · Katalogkarten mit mehreren Fassungen (29. Oktober 2026, Linux-Testumgebung)

- Ursache: In 0.5.3 landete die Zeile für den Aufklappzustand der Download-Karten in der Katalogkarte („Weitere Fassungen“), dort gibt es kein `j`. Die vorherigen Browserprüfungen liefen mit leerem Katalog bzw. ohne Mehrfachangebote.
- Chromium mit echtem Server und Katalog (ein Film in drei Fassungen, ein Film in einer): 4 Karten mit „Weitere Fassungen“, Serienansicht leer, keine JavaScript-Fehler. Alle automatisierten Tests bestanden.

## 0.5.7 · Fehlermeldungen Direktverbindung (29. Oktober 2026, Linux-Testumgebung)

- Ursache des Feldfehlers: `PeerError` ist ein `ValueError` und wurde beim Lesen des Index als „kein MediathekAtlas“ umetikettiert; jeder Netzwerk- oder Serverfehler sah deshalb gleich aus.
- Neuer Test `ErrorMessageTests`: 503 mit Grund, 403, fremde HTML-Antwort und nicht erreichbarer Port liefern je eine eigene Meldung. Alle Tests bestanden.

## 0.5.6 · Hinweise und Katalog-Wiederholung (29. Oktober 2026, Linux-Testumgebung)

- Alle automatisierten Tests bestanden.
- Chromium mit echtem Server und simulierten Katalogfehlern: zwei Fehler werden still wiederholt und der Katalog erscheint; „Einstellungen gespeichert“ verschwindet nach 7 s; dauerhafter Fehler bleibt mit Ursache und Schließen-Knopf stehen; keine JavaScript-Fehler.
- Ursache der gemeldeten Ladefehler auf dem NAS noch nicht bestätigt (Fehlertext bzw. Diagnose-ZIP ausstehend).

## 0.5.5 · Direktverbindung (29. Oktober 2026, Linux-Testumgebung)

- Alle automatisierten Tests bestanden, neu `tests/test_meshpeer.py`: Verbindungscode, Schreibregeln (eigenes Verzeichnis gesperrt, Segmente unveränderlich, ältere `node.json` ignoriert, Pfadangriffe abgelehnt), Abgleich gegen einen echten Server im NAS-Modus in beide Richtungen, zweiter Abgleich ohne Übertragung, falscher Schlüssel abgelehnt.
- Chromium mit zwei echten Serverprozessen (NAS-Modus mit Anmeldung und Desktop-Modus): auf dem NAS freigegeben, Code am „Mac“ eingefügt, beide sehen sich, Bereiche 128/128 verteilt, keine JavaScript-Fehler.
- Nicht geprüft: echte Verbindung Mac ↔ Synology über Tailscale.

## 0.5.4 · Python-Erkennung Synology (29. Oktober 2026, Linux-Testumgebung)

- SPK-INFO ohne `install_dep_packages`; `preinst` bricht ohne Python ≥ 3.9 mit Hinweis ab und akzeptiert ein Python aus einem beliebigen Paketordner (Test mit nachgebautem `python311`). Dienstskript sucht zusätzlich alle `/var/packages/*/target/...`-Pythons.
- Nicht geprüft: Installation im echten DSM-Paket-Zentrum.

## 0.5.3 · Genres, Download-Karten, Dateizugriff (29. Oktober 2026, Linux-Testumgebung)

- Alle automatisierten Tests bestanden (`python3 -m unittest discover -s tests`), neu `tests/test_v053.py`: Schreibvarianten aus dem Bildschirmfoto (Dokumentarfilm, Filmdrama, Filmkomödie, Kriminalfilm, Mysteryfilm, Liebesfilm, Biography, Familie) ergeben je ein Genre; einmalige Umstellung gespeicherter Genres, Werk-Metadaten und Serienvorlagen.
- Dateizugriff im NAS-Modus mit echtem Serverprozess: ohne Anmeldung 401, falscher Seiten-Token 403, nicht fertiger Download 404, vollständige Datei 200 mit UTF-8-Dateiname, Teilbereiche 206, ungültiger Bereich 416, verschobene Datei 404.
- Chromium (Desktop-Modus, 1500 px und 390 px): Downloads als Kartenraster, Details klappen auf und bleiben beim Aktualisieren offen, „Herunterladen“ liefert die Datei.
- Nicht geprüft: Download über den Browser von einer echten Synology/QNAP.

## 0.5.2 · Downloads im Verbund (29. Oktober 2026, Linux-Testumgebung)

- Alle automatisierten Tests bestanden (`python3 -m unittest discover -s tests`), darunter 6 neue Downloadtests in `tests/test_mesh.py`: Anspruch blockiert das andere System bis zur Freigabe, abgelaufener Anspruch blockiert nicht, geteilter Download wird erst bei vollständiger Datei als vorhanden gezählt, ungeteilter Download zählt ohne zu blockieren, `done` bleibt gegen späteren Anspruch und fremde Freigabe bestehen, Pfade mit `..` oder absolut werden abgelehnt.
- Durchgang mit zwei echten Serverprozessen (getrennte Datenordner, gemeinsamer Verbundordner, je ein Medienordner mit MeshSync-Marker): System A lädt per FFmpeg und meldet `download.done` mit Pfad, Größe und SHA-256; System B lehnt den gleichen Download ab („MeshSync überträgt“), nach Kopie der Datei zeigt B „hier vorhanden“.
- Nicht geprüft: echter MeshSync-Abgleich zwischen zwei NAS.

## Verbund mehrerer Systeme (Branch, 28. Oktober 2026, Linux-Testumgebung)

- Alle automatisierten Tests bestanden (`python3 -m unittest discover -s tests`), darunter 11 neue Verbundtests in `tests/test_mesh.py` und ein neuer Downloadtest.
- Zwei simulierte Instanzen mit getrennten Datenbanken und gemeinsamem Ordner: 60 Titel aufgeteilt, beide Instanzen am Ende identisch zugeordnet; höchstens die beim Zusammentreffen laufenden Titel werden doppelt geprüft (Test lässt maximal 2 zu, in 8 wiederholten Läufen bestanden).
- Geprüft: Markerprüfung ohne Anlegen fehlender Laufwerke, unveröffentlichte Segmente bleiben unsichtbar, abgerissene Zeile nach Absturz, gefälschte/fremde Zeilen, Gewichtung und Ausfall von Knoten, Übernahme ohne erneute Anbieterabfrage, Vorrang manueller Zuordnungen, Einzelbetrieb bei fehlendem Ordner.
- Download-Zwischendateien: Test schlägt mit dem alten Stand fehl (`original.bin` sichtbar) und besteht mit dem neuen.
- Chromium: Verbund-Einstellungen gespeichert, Fehlermeldung bei fehlendem Ordner, Statusanzeige mit eigenem System, keine JavaScript-Fehler.
- Nicht geprüft: echter MeshSync-Abgleich zwischen zwei NAS, Synology/QNAP-Laufzeit.

27. Oktober 2026, Linux-Testumgebung.

- 97 automatisierte Tests bestanden. Bestehende Katalog-, Serienpaket-, FFmpeg-, Diagnose-, OMDb- und Runtime-Prüfungen bleiben enthalten.
- TVDB mit kontrollierten API-Antworten: Login mit/ohne PIN, Bearer-Token und Cache, einmalige Neuanmeldung bei abgelaufenem Token, HTTP 401/429 mit Zugriffspause und erfolgreichem explizitem Wiederholungstest, fehlender Schlüssel, deutsche Episodentitel, Genre-Normalisierung, mehrdeutige bzw. abgeschnittene Episodenlisten, Serienidentität und TVDB-ID im NFO.
- Zuordnungsfilter berücksichtigt unbekannte Werke; expliziter Filmfilter schließt diese weiterhin aus.
- Chromium: bisherige Serienpaket-/Editor-/Protokoll-/OMDb-Prüfungen bestanden; fehlender TVDB-Schlüssel wird verständlich angezeigt. Verzögerte Filmantwort nach Wechsel auf Serien überschreibt die Auswahl nicht. Zuordnungsfilter, Zurücksetzen und Genre-Auswahl geprüft. Bei fehlerhaften Status-/Baumantworten bleibt die Mediennavigation bedienbar; Kategorie-Wiederholung lädt Genres nach. Keine JavaScript-Fehler.
- Screenshot der Genre-Auswahl visuell geprüft. Python-/JavaScript-/Shell-Syntax und Git-Diff geprüft. App-Bundle 0.4.0, Build 13.

Nicht verifiziert: TVDB-Liveabgleich mit echten Zugangsdaten, persönliche OMDb-Zugangsberechtigung und native Ausführung unter macOS/Finder. Kein TVDB-Projektschlüssel wird mitgeliefert. TVDB ist als Serienquelle angebunden; Filme nutzen die bisherigen Quellen.

Zusätzlich: Cache-Invalidierung während des Statuslesens und leerer Cache mit aktuellem Zeitstempel getestet. Chromium erhält gezielt Statusdaten ohne Angebotszahl und ohne Neuordnungszähler; die Anzeige bleibt ohne JavaScript-Abbruch bedienbar.

0.3.4: Zusätzlich Sperre gegen doppelte Instanzen, Freigabe nach Beenden, Ablehnung externer Wiederöffnungs-URLs und eine blockierte Genre-Berechnung geprüft: API-Aufruf bleibt unmittelbar verfügbar, keine zweite Berechnung, Ergebnis wird später ausgeliefert. Separater Test mit echten Serverprozessen: zweiter Start beendet sich ohne zweiten Server; authentifiziertes Shutdown beendet den ersten Prozess; Sperre anschließend wieder verfügbar. Chromium-Regression ohne JavaScript-Fehler bestanden.

Diagnosebasis: MediathekAtlas_Diagnose_2026-10-27T09-57-24-279Z.zip und image(20261027-095739).png. Version 0.3.2, 719.759 Angebote laut Screenshot, fehlgeschlagene Genre-Anzeige, zeitlich überlappende Protokolle dreier App-Kopien. Kein Beleg für einen vollständigen Erfolg auf diesem Originalkatalog; kein nativer macOS-Test.

0.3.5: 89 Tests erneut bestanden. Chromium prüft zusätzlich den Serientitel als Kartenüberschrift innerhalb einer Serie und direkt sichtbare Dateilinks. Keine automatische Netzwerkprüfung der Pixelauflösung hinzugefügt; vorhandene Dateinamenhinweise sind ausdrücklich als solche beschriftet.

0.3.6: 92 Tests bestanden. Zehn aufeinanderfolgende Titel während OMDb-Pause: kein OMDb-Anbieteraufruf oder OMDb-Log je Titel, TMDB arbeitet weiter. Kostenlose Wikidata-Rückfallquelle separat geprüft. Pause auf Datenträger, Wiederherstellung, anderer Schlüssel, Zeitablauf und nächste erfolgreiche Anfrage geprüft. Chromium zeigt den zentralen OMDb-Countdown nach simuliertem Kontingentfehler. Kein Live-Test mit persönlichem OMDb-Kontingent.

0.3.7: 93 Tests bestanden. Erster Kontingentfehler ergibt eine zentrale Pause statt Titelwarnung; Wikidata bleibt erreichbar. Chromium prüft das Ausblenden historischer OMDb-Warnungen während aktiver Pause sowie die Anzeige konkreter Anbieter-Trefferzahlen. Keine JavaScript-Fehler.

0.4.0: 97 Tests bestanden. Zusätzliche Prüfungen für ungegruppte offene Serienfolgen, Ausschluss bestätigter/inaktiver Werke, Statusfilter, gebundene Suchparameter und getrennte Anbieterzähler. Chromium prüft fünf einzeln sichtbare offene Folgen, Seitenauswahl, Sammelpriorisierung, Öffnen des Korrekturdialogs und vier Anbieterzeilen. Bestehende Katalog-/Serienpaket-/OMDb-Pausenprüfungen bestanden; keine JavaScript-Fehler. Zuordnungsansicht visuell bei 1512 × 1100 geprüft. Keine Live-Validierung mit persönlichen API-Zugängen oder nativ unter macOS.

0.4.1: 99 Tests bestanden. Freier Speicher auf dem Ziellaufwerk und fehlende Sprachangaben geprüft. Echter FFmpeg-Downloadtest prüft gemessene 64×64-Auflösung, Dateigröße und Metadaten. Browserprüfung der gemessenen Video-/Audiodetails sowie bisheriger Katalog-, Zuordnungs-, Serienpaket- und Anbieterfunktionen. Keine native macOS-Validierung. Vorabprüfung entfernter Medien und Pause/Fortsetzen bleiben offen.

0.4.2: 102 Tests bestanden. Teilmengen im Serien-Sammeldownload, ungültige/leere Auswahl und veraltete Vorschau geprüft. Echter FFmpeg-Serienexport prüft Episoden-NFO und tvshow.nfo mit korrekter Serien-ID; keine Serien-ID als Episoden-ID. Browserprüfungen: Serien als Startansicht, kompakte Folgenliste, Auswahlzähler, Sammelvorschau, Katalogfilter, Anbieterpause und Downloads bestanden. Folgenansicht bei 1512×1100 visuell geprüft. Keine native macOS- oder Kodi/Jellyfin-Importprüfung; bestehende Exporte bleiben unverändert.

0.4.3: 116 Tests bestanden. IMDb-Fixtures decken GZIP/TSV-Streaming, NULL, deutsche Aliasse, Bewertungen, Serien-/Episoden-ID, Nummerierungskonflikte, lokale Treffer ohne Netzaufruf, OMDb-identische Dublettenschlüssel, Sieben-Tage-Fälligkeit, manuellen Start, beschädigte Header/GZIP, Download-/Importfehler und Abbruch mit Erhalt des Altbestands ab. Browserprüfung: fünf Anbieterzeilen, IMDb-Status und manueller Aktualisierungsendpunkt sowie bestehende Abläufe bestanden. Kein vollständiger Live-Import der großen IMDb-Datensätze, kein nativer macOS-Test. IMDb-Archiv wird beim ersten Start lokal aufgebaut.

0.4.4: 127 Tests bestanden. Sieben Datensatz-Fixtures, internationale Aliasse, Personen/Besetzung/Regie, NFO-Export und Archiv-Schemawechsel geprüft. Anbieterreihenfolge TVDB→TMDB→OMDb nach lokaler Prüfung, Abbruch bei ausreichendem Treffer, Quellen ohne Schlüssel, ergänzte Genres mit Herkunft, Mehrdeutigkeit und Jahr-/Art-/Staffel-/Folgen-/Laufzeitkonflikte geprüft. Browserregression ohne JavaScript-Fehler bestanden. Kein vollständiger Live-Import, keine nativen macOS- oder Kodi/Jellyfin-Tests.

0.4.5: 132 Tests bestanden. Artwork-Abgleich über externe ID, Ablehnung mehrdeutiger Titel/falscher Jahre, unveränderte Werkidentität, Hintergrundergänzung bestätigter Werke, HTML-Abweisung, erlaubte Bildhosts und überschreibungsfreier Bildexport geprüft. Browserregression inklusive neuer Detailansicht bestanden; Detailansicht bei 1512×1100 visuell geprüft. Tests verwenden simulierte Bildanbieter. Kein nativer macOS-Test oder Live-Test mit persönlichen TVDB-/TMDB-Zugängen.

0.4.6: 134 Tests bestanden. Downloadflag blendet ein Werk aus mehreren Genreansichten aus, bleibt bei erneutem Import erhalten und erlaubt Anzeige ohne Datenlöschung. Stabile Laufzeitkopie überlebt Entfernen des ursprünglichen App-Verzeichnisses; benutzerdefinierter Python-Launcher funktioniert weiterhin. Browserregression mit Detail-Dateilinks, Bewertung/Stimmen und alternativen Angeboten bestanden; Detailansicht visuell geprüft. Syntax- und Diffprüfungen bestanden. Native macOS-AppTranslocation sowie Start des Standard-Videoplayers nicht direkt getestet.

## 0.4.7
138 Python-Tests: erfolgreich. Neue Tests prüfen zulässige Bewertungsskalen, Ablehnung abweichender IMDb-ID/Medienart, null OMDb-Aufrufe während Pause, Empfehlungen nach Stimmen und Bewertung sowie Downloadstatus. Bestehende Browser-Suite erfolgreich, keine JS-Fehler. Zusätzliche Browserprüfung: 2048px Hauptbreite, drei Karten füllen die komplette Zeile, 390px ohne horizontalen Überlauf, Rotten-Tomatoes-/Metacritic-Werte mit Quelle in Details. Screenshots intern visuell geprüft. Python-/JS-/Shell-Syntax geprüft. Anbieterantworten in Tests simuliert; kein Live-Test mit persönlichen Zugangsdaten. Native macOS-Ausführung weiterhin nicht testbar.

0.4.8 (28.10.2026, Linux-Testumgebung): 149 Tests bestanden (Python 3.13). Neu: Passwort-Hash, Sitzungen, Fehlversuchssperre, Einrichtungscode und Übernahme des Assistentenpassworts. SPK wird gebaut, entpackt und mit den echten DSM-Skripten (postinst, start-stop-status start/status/stop) gestartet: Anmeldung, beliebiger Host-Header nur mit Sitzung, Ablehnung von „App beenden“, Downloadpfad aus der Paketkonfiguration, Status 3 nach Stopp. QNAP-Dienstskript mit Ersteinrichtung über die Code-Datei und Rechteabgabe an einen unprivilegierten Benutzer (UID geprüft). Desktop-Modus behält Host-Prüfung ohne Anmeldung. Chromium: Anmelde- und Ersteinrichtungsseite, NAS-Zugangsbereich, ausgeblendetes „App beenden“ visuell geprüft. Das QPKG wird ausschließlich in der GitHub-Action mit dem offiziellen QDK gebaut und dort strukturell geprüft. Nicht verifiziert: Installation auf echter Synology/QNAP-Hardware.

Diagnose 0.4.7 vom 29.10.2026 (macOS arm64, Python 3.13, 2 h 47 min Protokoll, keine ERROR-Ereignisse): 148 Tests bestanden (Linux, Python 3.13), davon 9 neu. Geprüft: Rückstellung unaufgelöster Werke bei pausiertem OMDb mit wachsendem Abstand (1 h bis 24 h) statt stündlich, echte Anbieterfehler weiterhin stündlich; ein Protokollereignis je Anbieterprüfung mit Dauer (auch Wikidata); OMDb-Zugriffsfehler als WARNING; unveränderte Serienfolgen werden bei der Serienübernahme nicht neu geschrieben; ein Artwork-Abgleich gilt für alle Folgen derselben Serie, Fehler werden nicht übertragen; Genre-Baum wird bei langsamer Berechnung seltener neu ermittelt, Suche und Bearbeitung verwerfen den Cache sofort. Lokaler Serverstart mit authentifiziertem Genre-Baum-Abruf geprüft. Nicht verifiziert: Verhalten mit dem Originalkatalog (720.844 Angebote) und echten API-Schlüsseln, native Ausführung unter macOS.

## 0.5.0

29.10.2026, Linux-Testumgebung (Python 3.13): 186 Tests bestanden, 1 übersprungen. Enthält die Stände von 0.4.8 (NAS-Pakete, Anmeldung), Verbund mehrerer Systeme und die Diagnose-Fixes. Neu: 16 Tests für ARD-/ZDF-Senderdaten (Adresserkennung, Auswertung der Antworten, Sendereihe gegen Sammelrubrik, bestätigte Folgennummern, Zwischenspeicher, ZDF-Token als geschütztes Geheimnis, Pause bei HTTP 429, Rückstellung statt Warnung bei Ausfall, Überspringen der Filmdatenbanken für bekannte Sendereihen, erlaubte Bildadressen). Die Testdaten sind aus den Feldpfaden von yt-dlp (ard.py, zdf.py) nachgebildet, nicht live aufgezeichnet. SPK 0.5.0 gebaut und Paketinhalt geprüft (broadcaster.py, meshjournal.py, access.py, version.py enthalten); macOS-App gebaut. QPKG wird nur in CI mit dem QNAP QDK gebaut.

Nicht verifiziert: Live-Abfragen der ARD- und ZDF-Schnittstellen (aus der Testumgebung gesperrt), Verhalten mit dem Originalkatalog, native Ausführung unter macOS, Installation auf echter NAS-Hardware, Verbund mit echtem MeshSync.

## 0.5.1

29.10.2026, Linux-Testumgebung (Python 3.13): siehe Abschnitt unten für die Testzahl. Neu: 7 Tests für Sendungsbeiträge (Formatbegriffe nur im Thema, kurze Beiträge häufiger Themen, Filme/Serien/Trailer/Sammelrubriken ausgenommen, Einordnung unter eine gemeinsame Sendung, Abgleich-Warteschlange überspringt Beiträge, ausdrückliche Anforderung wird einmal abgeglichen und nicht erneut eingeordnet, Erkennungsquote je Sender, Neustart der Einordnung nach Import). Lasttest mit 60.000 synthetischen Werken: Einordnung 5,1 s für den vollständigen Durchlauf (im Hintergrund, in Blöcken zu 500), Erkennungsquote 0,3 s. Kartenansicht im Headless-Chromium bei 1600 px und 390 px Breite geprüft (feste Kartenbreite 240 px, gleiche Kartenhöhe je Reihe, einspaltig auf dem Telefon).

Nicht verifiziert: Einordnung und Laufzeit mit dem Originalkatalog (rund 720.000 Werke), native Ausführung unter macOS, Installation auf echter NAS-Hardware.
