# Interface: parkapi

Befehl: `parkapi` (Python-Paket `parkapi`, Aufruf auch als
`python -m parkapi`). Version: `0.1.0`. Read-only, kein Login, keine
Credential-Env-Variablen. Alle Anfragen sind GET mit User-Agent
`parkapi-cli/0.1 (+https://github.com/smlfg/parkapi-cli)`.

## Globale Optionen

- `--json`: Ausgabe als genau ein JSON-Objekt auf stdout (bei Fehlern genau ein
  JSON-Objekt auf stderr, stdout bleibt leer). Funktioniert vor und nach dem
  Unterkommando: `parkapi --json suche …` und `parkapi suche … --json`.
  Implementierungshinweis: In Unterparsern `default=argparse.SUPPRESS` setzen,
  damit der globale Wert nicht überschrieben wird.
- `--version`: `parkapi 0.1.0`, Exit 0.
- `--help`: Hilfe mit allen Unterkommandos und Optionen, Exit 0. Ebenso
  `parkapi <unterkommando> --help`, Exit 0.

Ohne Unterkommando wird die Hilfe ausgegeben (Exit 0). Textausgabe ist deutsch
und für Menschen lesbar; ohne `--json` und mit stdout als TTY wird Text
ausgegeben. Ist stdout kein TTY, wird JSON ausgegeben (wie `--json`). Fehler
nennen immer einen nächsten Schritt und nie einen Traceback, auch nicht bei
Strg+C/EOF.

## Umgebungsvariablen und Config-Pfade

| Variable | Default | Bedeutung |
|---|---|---|
| `PARKAPI_BASE_URL` | `https://api.mobidata-bw.de/park-api/api/public/v3` | Basis-URL der ParkAPI v3 (für Tests/Fake-Server überschreibbar) |
| `PARKAPI_GEO_BASE_URL` | `https://nominatim.openstreetmap.org` | Basis-URL für Nominatim-Geocoding |
| `PARKAPI_STATE_DIR` | `~/.config/parkapi-cli` | Verzeichnis für Watch-Zustand (Verzeichnis 0700, Datei 0600) |

- Watch-Zustandsdatei: `<PARKAPI_STATE_DIR>/watch.json`, überschreibbar per
  `--state PFAD`. Übergeordnetes Verzeichnis wird mit 0700 angelegt, die Datei
  mit 0600 geschrieben.
- Env-Werte werden validiert: ungültige URLs, unparsebare Zahlen oder leere
  Pflichtwerte führen zu Exit 2 bzw. 1 mit nächstem Schritt, nie zu Traceback.
- Keine Secrets, keine Login-Config, keine Cookies.

## Exit-Codes

| Code | Bedeutung |
|---|---|
| `0` | Erfolg, auch echte leere Trefferliste (`"anzahl": 0`) und Watch ohne Änderung/erste Initialisierung |
| `1` | Nicht gefunden / Quellinhalt unbrauchbar: 404, 410, 3xx, 200 mit falschem Content-Type oder HTML statt JSON, 200 mit Fehler-/Hinweistext statt Ergebnissen, unbekannter Ort/Name, kaputte Zustandsdatei |
| `2` | Usage/Argumentfehler: unbekanntes Kommando/Flag, ungültiger Filterwert, mehrdeutige Namensauswahl (mehrere Treffer), Layout-/Wertefehler |
| `3` | Netzwerk-/Quellenfehler: Verbindung, DNS, Timeout, TLS, HTTP 400/401/403/429/5xx |
| `4` | Login nötig – bei `parkapi` nicht verwendet, da kein Login existiert |
| `130` | sauberer Abbruch per Strg+C |

Bei `--json` gehen Fehler als JSON auf stderr:
`{"error":{"code":"nicht_gefunden|usage|mehrdeutig|netzwerk|quelle","message":"…","next_step":"Nächster Schritt: …"}}`.
Bei Textausgabe steht die Fehlermeldung mit `Nächster Schritt: …` auf stderr.

## Fehlerklassifikation (vor dem Parsen)

1. Transportfehler/Timeout -> Exit 3.
2. HTTP-Status prüfen, dann parsen. 404 und 410 -> Exit 1 mit „nicht gefunden“
   und nächstem Schritt. 3xx (Redirect, z. B. auf Suche/Startseite) -> Exit 1
   „nicht gefunden“ (Redirects werden nicht verfolgt). 400/401/403/429/5xx ->
   Exit 3 mit nächstem Schritt.
3. 200 mit Content-Type außerhalb `application/json` (z. B. `text/html`) ->
   Exit 1 „nicht gefunden“ mit nächstem Schritt.
4. 200 JSON ohne erwartete Struktur (`items` keine Liste, `error`-Objekt,
   `message`/Hinweis wie „zu viele Treffer“, „Suche einschränken“,
   `validation_error`/„Eingabefehler“) -> Fehler-Exit ≠ 0 mit nächstem Schritt,
   niemals eine leere Trefferliste mit `"anzahl": 0`.
5. Echte leere Trefferliste der Quelle (`{"items": [], "total_count": 0}` ohne
   Hinweis) -> Exit 0 und `"anzahl": 0`.

## Gemeinsame Such- und Filterregeln

### Auflösung von Ort, Name und Kennung

- Koordinaten `<lat>,<lon>` (z. B. `48.7758,9.1829`): beide Werte als
  Dezimalzahlen mit `-90 <= lat <= 90`, `-180 <= lon <= 180`; kein
  Geocoding-Aufruf.
- Ortsname/PLZ/Adresse: `GET <PARKAPI_GEO_BASE_URL>/search?q=<begriff>&format=json&limit=5&countrycodes=de`.
  Erster Treffer liefert `lat`/`lon`; damit Umkreissuche. Kein Treffer ->
  Fallback `GET /parking-sites?name=<begriff>`; auch dort keine Treffer oder
  komplett fremder Ort -> Exit 1 „nicht gefunden“ mit nächstem Schritt (keine
  falschen Fremdtreffer).
- Numerische Standort-ID: `GET /parking-sites/<id>`.
- Namenssuche: `GET /parking-sites?name=<begriff>`; Treffer clientseitig auf
  echte Namensübereinstimmung prüfen (Groß-/Kleinschreibung, Umlaute/ß
  normalisiert; erst exakt, dann Präfix/Teilwort; keine Ähnlichkeitstreffer,
  die das Stichwort nicht enthalten).

### Clientseitige Filter und Limit

- Filter werden IMMER clientseitig auf jeden Treffer angewendet, VOR Sortierung
  und `--limit`.
- Bei zu wenigen passenden Treffern werden Folgeseiten nachgeladen, bis
  `--limit` gefüllt ist oder die Quelle endet (kein `next_id`/`next_path` mehr,
  Cursor wiederholt sich oder eine Seite liefert keine neuen IDs).
- Paginierung: Antwort hat `items`, `total_count`, optional `next_id` und
  `next_path`. Folgeseite = gleicher Endpunkt mit allen ursprünglichen
  Query-Parametern plus `start=<next_id>` (bzw. `start=`-Wert aus `next_path`).
  Pro Seite wird `limit=50` angefragt. `page` ist nicht die Paginierung.
- Sortierung: Treffer mit Echtzeitdaten und bekannten freien Plätzen zuerst;
  innerhalb dieser Gruppe bei Koordinatensuche nach Entfernung aufsteigend,
  sonst nach freien Plätzen absteigend; danach übrige Treffer (bei
  Koordinatensuche nach Entfernung, sonst stabil in Quellreihenfolge). Erst
  danach wird auf `--limit` gekürzt.
- `--limit N`: positive ganze Zahl (`N >= 1`), Default 20; `0`, negativ oder
  unparsebar -> Exit 2.

## Unterkommandos

### `parkapi suche [ort_oder_name] [optionen]`

Positionaler Suchbegriff `ort_oder_name`: Ort/PLZ/Adresse, Koordinaten oder
Name. Optional, wenn `--quelle` gesetzt ist; mit `--quelle` und Positional wird
das Positional als Namensfilter (`name`-Teilstring) zusätzlich zur Quelle
behandelt.

| Option | Werte/Default | Bedeutung |
|---|---|---|
| `--radius M` | Ganzzahl > 0, Default `3000` | Umkreis in Metern |
| `--zweck W` | `auto`\|`fahrrad`\|`alle`, Default `auto` | `auto` -> `purpose=CAR`, `fahrrad` -> `purpose=BIKE`, `alle` -> kein `purpose` |
| `--typ T` | `parkhaus`\|`tiefgarage`\|`parkplatz`\|`alle`, Default `alle` | `parkhaus` -> `CAR_PARK`; `tiefgarage` -> `UNDERGROUND`; `parkplatz` -> `OFF_STREET_PARKING_GROUND` oder `ON_STREET`; `alle` -> alle |
| `--quelle UID` | Quellen-UID (z. B. `mannheim`) | setzt `source_uid=<UID>` |
| `--echtzeit` | Flag | nur `has_realtime_data == true` |
| `--frei-min N` | Ganzzahl >= 0 | nur `realtime_free_capacity >= N` (nicht `None`) |
| `--ladeplatz` | Flag | nur Restriction `CHARGING` mit `capacity > 0` |
| `--barrierefrei` | Flag | nur Restriction `DISABLED` mit `capacity > 0` |
| `--min-hoehe CM` | Ganzzahl >= 0 | nur `max_height >= CM` (nicht `None`) |
| `--limit N` | Ganzzahl >= 1, Default `20` | maximale Trefferzahl nach Filtern |
| `--json` | Flag | JSON-Ausgabe |

Ungültige Werte (z. B. `--zweck schiff`, `--typ rakete`, `--radius -5`,
`--limit 0`, `--frei-min -1`, `--min-hoehe abc`) -> Exit 2 mit erlaubten Werten
als nächstem Schritt, nie `"anzahl": 0`.

Quell-Query für Umkreissuche: `lat`, `lon`, `radius`, optional `purpose`,
optional `source_uid`, `limit=50`; Folgeanfragen zusätzlich `start=<next_id>`.
Bei Namens-Fallback: `name=<begriff>`, optional `source_uid`, `limit=50`.

Textausgabe pro Treffer:
```
<Name>
<frei> frei / <capacity> Plätze
```
Ohne bekannte Echtzeitplätze: `keine Echtzeitdaten / <capacity> Plätze`
(ohne Kapazität: `keine Echtzeitdaten / Kapazität unbekannt`). Leere
Trefferliste: `Keine Treffer gefunden.` Exit 0.

JSON:
`{"befehl":"suche","anzahl":<N>,"items":[<Parkplatz-Objekte>]}`.
Bei Mehrdeutigkeit/Fehler stderr-Fehlerobjekt, stdout leer.

### `parkapi zeige <id_oder_name>`

Akzeptiert numerische Standort-ID oder Namen/Suchbegriff.

- Numerische ID: `GET /parking-sites/<id>`.
- Name: Suche über `/parking-sites?name=<begriff>` mit Teilstring-Prüfung.
  - genau 1 Treffer: Detail per `/parking-sites/<id>` laden und anzeigen.
  - 0 Treffer: Exit 1 „nicht gefunden“ mit nächstem Schritt (`parkapi suche
    <begriff>` oder andere ID).
  - mehrere Treffer: klare nummerierte Liste mit IDs und Namen, Exit 2 mit
    Hinweis `Nächster Schritt: parkapi zeige <ID>`. Mit `--json` Fehlerobjekt
    mit `code: "mehrdeutig"` und `kandidaten` auf stderr.

Textausgabe (stabile Labels, Zeilen mindestens):
```
<Name>
Adresse: <address>
Betreiber: <operator_name>
Typ: <type> (Zweck: <purpose>)
Kapazität: <capacity> Plätze
<frei> frei / <capacity> Plätze
Auslastung: <belegt> %
Öffnungsstatus: <OPEN|CLOSED|UNKNOWN>
Einfahrthöhe: <max_height> cm
Ladesäulen: <CHARGING-Kapazität>
Behindertenparkplätze: <DISABLED-Kapazität>
Frauenparkplätze: <WOMEN-Kapazität>
Aktualisiert: <TT.MM.JJJJ HH:MM:SS> (Europe/Berlin)
Koordinaten: <lat>, <lon>
Web: <public_url>
ID: <id>
```
Fehlende optionale Felder: `unbekannt` bzw. `0` bei Sonderplätzen.
Auslastung = `round((capacity - free) / capacity * 100)` bei bekannten Werten,
sonst `unbekannt`. Aktualisierung nutzt `realtime_data_updated_at`, sonst
`static_data_updated_at`; ISO-Zeit wird nach Europe/Berlin umgerechnet.

JSON: `{"befehl":"zeige","item":<Detailobjekt>}`.

### `parkapi quellen [suchbegriff] [optionen]`

Listet ParkAPI-Datenquellen/Städte über `GET /sources?limit=100`.

| Option | Werte/Default | Bedeutung |
|---|---|---|
| `suchbegriff` | optional positional | Filter in `uid` oder `name` (Groß-/Kleinschreibung und Umlaute/ß normalisiert, Teilstring; keine Ähnlichkeits-Fremdtreffer) |
| `--echtzeit` | Flag | nur `realtime_status == "ACTIVE"` |
| `--limit N` | Ganzzahl >= 1, Default `20` | maximale Trefferzahl nach Filtern |
| `--json` | Flag | JSON-Ausgabe |

Filter vor `--limit`; `--limit`-Validierung wie bei `suche`. Antwort ohne
`items`-Liste oder mit Fehler-/Hinweistext im 200-Body -> Fehler-Exit mit
nächstem Schritt, nie `"anzahl": 0`. Echte leere Liste -> Exit 0.

Textausgabe pro Quelle:
```
<uid>
<name>
```
Leere Liste: `Keine Quellen gefunden.` Exit 0.

JSON: `{"befehl":"quellen","anzahl":<N>,"items":[<Quellen-Objekte>]}`.

### `parkapi watch <id_oder_name> [optionen]`

Einmaliger Prüfaufruf (für Cron/Timer wiederholt aufrufbar), kein Endlos-Loop.
Löst `<id_oder_name>` wie `zeige` auf (Mehrdeutigkeit Exit 2, 0 Treffer Exit 1)
und lädt das Standort-Detail.

| Option | Werte/Default | Bedeutung |
|---|---|---|
| `--unter N` | Ganzzahl >= 0 | meldet `below_threshold`, wenn `realtime_free_capacity < N`; unvalidiert/negativ -> Exit 2 |
| `--state PFAD` | Dateipfad | überschreibt `<PARKAPI_STATE_DIR>/watch.json` |
| `--reset` | Flag | ignoriert/ersetzt vorhandenen Zustand dieses Standorts (keine Änderungsmeldung beim Aufruf) |
| `--json` | Flag | JSON-Ausgabe |

Zustandsdatei: JSON-Objekt mit Version und pro Standort-ID stabiler Signatur.
Die Signatur enthält KEINE volatilen Server-Zeitstempel (`realtime_data_updated_at`,
`modified_at`, `static_data_updated_at`, `created_at` etc.). Sie enthält nur
fachliche Zustände:
`id`, `opening_status` (`realtime_opening_status` oder `UNKNOWN`),
`has_realtime_data`, `realtime_free_capacity` (Zahl oder `null`) und
`below_threshold` (Boolean, wenn `--unter` gesetzt, sonst `null`).

- Erster Aufruf/`--reset`: Zustand speichern, keine Änderung melden
  (`changed: false`, Text `Watch initialisiert: …`).
- Zwei identische Aufrufe direkt hintereinander mit identischen fachlichen
  Werten, aber neuem Server-Zeitstempel: KEINE Änderung (`changed: false`).
- Änderung an freien Plätzen, Öffnungsstatus, Echtzeitverfügbarkeit oder
  Schwellenstatus: Änderungen auflisten, Zustand aktualisieren, Exit 0.
- Zustandsdatei wird nur nach erfolgreichem Detailabruf geschrieben; bei
  Fehler/Hinweis im 200-Body Exit ≠ 0 und keine Meldung „keine Änderungen“.
- Kaputte Zustandsdatei: Exit 1 mit Hinweis `--reset` oder Datei löschen.

Textausgabe: `Watch initialisiert: <Name> (ID <id>)` bzw.
`Keine Änderungen für <Name> (ID <id>).` bzw. `Änderung bei <Name> (ID <id>):`
mit Zeilen je Änderung; bei unterschrittener Schwelle zusätzlich
`Schwelle unterschritten: <frei> < <unter>`.

JSON:
`{"befehl":"watch","id":<id>,"name":"<Name>","changed":<bool>,"changes":["…"],"signatur":{…}}`.

## Read-only-Zusicherung

Es werden ausschließlich GET-Anfragen an `PARKAPI_BASE_URL`,
`PARKAPI_GEO_BASE_URL` und den lokalen Watch-Zustand gesendet. Keine POST/PUT/
PATCH/DELETE-Aufrufe, kein Login, keine Cookies, keine Zugangsdaten.
