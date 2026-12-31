# parkapi-cli

Live-Parkhausbelegung, freie Stellplätze, Fahrradparkplätze und Datenquellen in
Deutschland über die offene ParkAPI v3 von MobiData BW — als Terminal-Befehl
`parkapi`. Read-only, kein Login.

## Schnellstart

```bash
pipx install git+https://github.com/smlfg/parkapi-cli
parkapi suche 48.7758,9.1829 --zweck auto --limit 5
parkapi suche --quelle mannheim --echtzeit --frei-min 200 --limit 10
parkapi zeige 402
parkapi quellen --echtzeit --limit 10
parkapi suche 48.3985,9.9912 --zweck fahrrad --limit 5
```

Orte und PLZ löst `parkapi` über OpenStreetMap/Nominatim auf; direkte
Koordinaten wie `48.7758,9.1829` sparen den Geocoding-Aufruf.

## Befehle

### `parkapi suche`

Sucht Parkhäuser, Parkplätze und Fahrradabstellanlagen per Ort, PLZ, Adresse,
Koordinaten oder Name und lädt bei clientseitigen Filtern Folgeseiten nach,
bis `--limit` erfüllt ist.

```bash
parkapi suche Stuttgart
parkapi suche 70173 --echtzeit --frei-min 50
parkapi suche 48.7758,9.1829 --typ tiefgarage --ladeplatz --barrierefrei
parkapi suche 48.7758,9.1829 --min-hoehe 200 --limit 10
parkapi suche --quelle heilbronn_goldbeck --frei-min 100
parkapi suche Ulm --zweck fahrrad --json
```

Optionen: `--radius M` (Default 3000), `--zweck auto|fahrrad|alle`,
`--typ parkhaus|tiefgarage|parkplatz|alle`, `--quelle UID`, `--echtzeit`,
`--frei-min N`, `--ladeplatz`, `--barrierefrei`, `--min-hoehe CM`,
`--limit N` (Default 20), `--json`.

### `parkapi zeige`

Zeigt Details zu einem Standort per numerischer ID oder Name: Adresse,
Betreiber, Typ, freie/gesamte Plätze, Auslastung, Öffnungsstatus,
Einfahrthöhe, Ladesäulen, Behinderten- und Frauenparkplätze,
Aktualisierungszeit, Koordinaten und Web-Link.

```bash
parkapi zeige 402
parkapi zeige "Parkgarage Landesbibliothek"
parkapi zeige 402 --json
```

Bei mehreren Namenstreffern erscheint eine nummerierte Liste mit IDs und dem
Hinweis, `parkapi zeige <ID>` zu verwenden (Exit 2).

### `parkapi quellen`

Listet die ParkAPI-Datenquellen/Städte, optional gefiltert nach Suchbegriff
und Echtzeitverfügbarkeit; Filter greifen vor `--limit`.

```bash
parkapi quellen
parkapi quellen stuttgart
parkapi quellen --echtzeit --limit 10
parkapi quellen --json
```

### `parkapi watch`

Einmaliger Prüfaufruf mit Zustandsdatei (z. B. für Cron/Timer): meldet
Änderungen an freien Plätzen, Öffnungsstatus, Echtzeitverfügbarkeit oder
Schwellenwert. Volatile Server-Zeitstempel lösen keine Änderung aus.

```bash
parkapi watch 402
parkapi watch 402 --unter 50
parkapi watch "Parkgarage Landesbibliothek" --state ./watch.json --json
parkapi watch 402 --reset
```

### Globale Optionen

```bash
parkapi --version
parkapi --help
parkapi suche --help
parkapi --json quellen --echtzeit
parkapi quellen --echtzeit --json
```

`--json` funktioniert vor und nach dem Unterkommando und liefert genau ein
JSON-Objekt. Im Fehlerfall steht bei `--json` ein JSON-Fehlerobjekt auf stderr
und stdout bleibt leer.

## Konfiguration

| Variable | Default | Bedeutung |
|---|---|---|
| `PARKAPI_BASE_URL` | `https://api.mobidata-bw.de/park-api/api/public/v3` | Basis-URL der ParkAPI v3 |
| `PARKAPI_GEO_BASE_URL` | `https://nominatim.openstreetmap.org` | Basis-URL für Nominatim-Geocoding |
| `PARKAPI_STATE_DIR` | `~/.config/parkapi-cli` | Verzeichnis für den Watch-Zustand (0700/0600) |

Der Watch-Zustand liegt standardmäßig unter
`~/.config/parkapi-cli/watch.json` und kann per `--state PFAD` oder
`PARKAPI_STATE_DIR` umgelenkt werden. Wenn stdout kein Terminal ist, gibt
`parkapi` automatisch JSON aus.

## Exit-Codes

| Code | Bedeutung |
|---|---|
| `0` | Erfolg (auch echte leere Trefferliste mit `"anzahl": 0`) |
| `1` | Nicht gefunden / unbrauchbare Antwort (404, 410, Redirect, HTML statt JSON, Hinweis im 200-Body) |
| `2` | Usage-Fehler, ungültiger Filterwert oder mehrdeutige Namensauswahl |
| `3` | Netzwerk-/Quellenfehler (Verbindung, Timeout, HTTP 4xx/5xx) |
| `4` | Reserve für Login – wird nicht verwendet, das Tool hat keinen Login |

Fehler nennen immer den nächsten Schritt und erzeugen keine Tracebacks, auch
nicht bei Strg+C oder EOF.

## Hinweise

`parkapi` ist ein inoffizielles Community-Tool und nicht von MobiData BW oder
den Betreibern der Parkhäuser herausgegeben. Es ist ausschließlich lesend:
keine Buchung, keine Reservierung, kein Login, keine schreibenden Aufrufe.
Daten stammen aus der offenen ParkAPI v3 und können unvollständig oder
verzögert sein. Bitte die Nutzungsbedingungen der Datenquellen und von
Nominatim beachten.

## Verifikation

Offline-Gate (pytest unit/acceptance/harness, pii_guard), JSON-Verdict auf stdout:

```bash
python3 scripts/verify_gate.py
```

Git-Hook aktivieren: `git config core.hooksPath .githooks`

## Lizenz

MIT, Copyright smlfg. Siehe [`LICENSE`](LICENSE).
