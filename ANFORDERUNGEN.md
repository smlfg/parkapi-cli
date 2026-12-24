# Anforderungen: parkapi-cli

## Zweck

`parkapi` ist ein Terminal-Befehl für Live-Parkhausbelegung, freie Stellplätze,
Fahrradparkplätze und Datenquellen in Deutschland. Datenquelle ist die offene
ParkAPI v3 von MobiData BW (`https://api.mobidata-bw.de/park-api/api/public/v3/`),
der Nachfolger von ParkenDD/ParkAPI. Das Tool ist ausschließlich lesend, braucht
keinen Login und gibt im Terminal menschenlesbare Ausgaben aus; JSON gibt es mit
`--json` oder wenn stdout kein Terminal ist. Ein MCP-Server ist nicht Teil dieses
Repos.

## Nutzer-Aufgaben

- „Wo finde ich gerade ein freies Parkhaus in Stuttgart oder Heilbronn?“
  (`parkapi suche Stuttgart`, `parkapi suche Heilbronn`, `parkapi suche 48.7758,9.1829`)
- „Welche Parkhäuser haben E-Ladesäulen, Behindertenparkplätze oder mindestens
  2 m Einfahrthöhe?“ (`--ladeplatz`, `--barrierefrei`, `--min-hoehe 200`)
- „Wie viele Plätze sind im Parkhaus Landesbibliothek gerade frei?“
  (`parkapi zeige 402` oder `parkapi zeige Landesbibliothek`)
- „Welche Fahrradparkhäuser gibt es in Ulm?“ (`parkapi suche Ulm --zweck fahrrad`)
- „Welche Städte liefern Echtzeitdaten?“ (`parkapi quellen --echtzeit`)
- „Gib mir Bescheid, wenn im Parkhaus Landesbibliothek weniger als 50 Plätze
  frei sind oder sich der Status ändert.“
  (`parkapi watch 402 --unter 50`, wiederholt aufrufbar mit Zustandsdatei)

## Nachfrage

Demand-Gate vom 24.12.2026 (Quelle:
`/home/box/cli-daily/demand-1224/demand.md`): starke GitHub-Nachfrage mit 42
Repos, u. a. `offenesdresden/ParkAPI` (★91), `kiliankoe/ParkenDD` (★52),
`jklmnn/ParkenDD` (★27), `sibbl/ParkenDD` (★19),
`ParkenDD/parkapi-sources-v3` (★2, 12/2026) und
`mobidata-bw/ipl-orchestration` (★2, 12/2026). Die Lücke: 0 CLI auf
GitHub/PyPI/npm (`parkapi-cli`/`parkendd-cli`/`parkhaus-cli` 404), 0 MCP, 0 bei
`maschinenlesbar-org`, 0 deutscher ParkAPI-Server auf Glama/Smithery.

## Datenquelle

- ParkAPI v3, öffentlich und lesend: `GET <base_url>/parking-sites`,
  `GET <base_url>/parking-sites/<id>`, `GET <base_url>/sources`.
- Standard-Basis-URL: `https://api.mobidata-bw.de/park-api/api/public/v3`,
  überschreibbar per `PARKAPI_BASE_URL`.
- Ortsnamen/PLZ löst Nominatim auf: `GET <geo_base_url>/search?q=<ort>&format=json&limit=5&countrycodes=de`
  mit Standard `https://nominatim.openstreetmap.org`, überschreibbar per
  `PARKAPI_GEO_BASE_URL`. Direkte Koordinaten wie `48.7758,9.1829` umgehen das
  Geocoding.
- Eigener User-Agent bei jeder Anfrage:
  `parkapi-cli/0.1 (+https://github.com/smlfg/parkapi-cli)`.
- `robots.txt` von `api.mobidata-bw.de` erlaubt `User-Agent: * Allow: /`.
- Paginierung der Standortliste ist cursor-basiert über `next_id`/`start=`
  (nicht `page`); `sources` liefert alle Quellen in einer Antwort.
- Live-Erkundung und Rohantworten: `scratch/live/NOTIZEN.md` und
  `scratch/live/`.

## Grenzen

- Inoffizielles Community-Tool, nicht von MobiData BW oder einem Betreiber
  herausgegeben; keine Gewähr für Vollständigkeit oder Richtigkeit der Daten.
- Ausschließlich lesend: keine schreibenden API-Aufrufe, keine Buchung, keine
  Reservierung, kein Login, keine Cookies, keine Zugangsdaten.
- Live getestet wurden nur lesende GET-Requests auf öffentliche Endpunkte am
  24.12.2026. Filter und Folgeseiten werden clientseitig korrekt angewendet;
  Änderungen der API können das Tool brechen.
- Echtzeitwerte sind Momentaufnahmen der jeweiligen Betreiber; fehlende
  Echtzeitdaten werden nicht geschätzt.
- Watch ist ein einmaliger Prüfaufruf mit Zustandsdatei, kein Hintergrunddienst;
  zum periodischen Prüfen muss der Befehl z. B. per Cron/Timer wiederholt
  werden.
- Keine echten Personendaten in Repo, Fixtures, Logs oder Ausgaben.

## Akzeptanzkriterien

- `docs/UX.md` ist die verbindliche UX-Spec; jeder der fünf Sitzungen hat
  mindestens einen Akzeptanztest in `tests/acceptance/test_ux_sessions.py`.
- `INTERFACE.md` beschreibt Unterkommandos, Argumente, Flags, Exit-Codes,
  Ausgabeformate, Env-Variablen und Config-Pfade.
- README beginnt mit `## Schnellstart` und den wörtlichen Sitzungsbefehlen.
- `tests/acceptance/test_fehlerpfade.py` prüft 404, 410, 302-Redirect und 200
  mit falschem Inhaltstyp (HTML statt JSON) für Befehle mit Detailabruf: Exit 1
  mit „nicht gefunden“ und nächstem Schritt, nie Exit 0 oder Traceback.
- `tests/acceptance/test_filter_limit.py` beweist für jeden clientseitigen
  Filter über mindestens zwei Seiten: Filter vor Sortierung/Limit, Folgeseiten
  werden nachgeladen, `--limit N` liefert genau N passende Treffer.
- `tests/acceptance/test_json_position.py` beweist `<tool> --json <cmd>` und
  `<tool> <cmd> --json` für jedes Unterkommando, mindestens einmal im TTY.
- `tests/acceptance/test_leere_treffer.py` unterscheidet echte leere
  Trefferlisten (Exit 0, `"anzahl": 0`) von Quellhinweisen im 200-Body
  (Fehler-Exit mit nächstem Schritt, nie `"anzahl": 0`, auch nicht bei Watch).
- `tests/acceptance/test_leere_treffer.py` prüft außerdem ungültige Filterwerte
  mit fester Wertemenge/Format: Exit 2 mit erlaubten Werten, nie `"anzahl": 0`.
- `python tests/harness/ux_check.py . --spec-only` endet mit Exit 0.

## Lizenz

MIT, Copyright smlfg. Siehe `LICENSE`.
