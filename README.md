# parkapi-cli

Live-Parkhausbelegung, freie Stellplätze, Fahrradparkplätze und Datenquellen in Deutschland über die offene ParkAPI v3 von MobiData BW — als Terminal-Befehl `parkapi`. Read-only, kein Login.

Standard-Basis-URL: `https://api.mobidata-bw.de/park-api/api/public/v3` (per `PARKAPI_BASE_URL` überschreibbar).

## Schnellstart

```bash
pipx install git+https://github.com/smlfg/parkapi-cli
parkapi suche 48.7758,9.1829 --zweck auto --limit 5
parkapi zeige 402
parkapi quellen --echtzeit --limit 10
```

Orte und PLZ löst `parkapi` über OpenStreetMap/Nominatim auf (`PARKAPI_GEO_BASE_URL`); direkte Koordinaten wie `48.7758,9.1829` sparen den Geocoding-Aufruf. Weitere Befehle: `parkapi suche`, `parkapi zeige`, `parkapi quellen`, `parkapi watch` — Details mit `parkapi --help` und `parkapi <befehl> --help`.

## Hinweise

- Ausgabe im Terminal ist für Menschen lesbar; `--json` liefert maschinenlesbares JSON und funktioniert vor oder nach dem Unterkommando.
- Fehler nennen den nächsten Schritt und liefern keine Tracebacks.
- Watch-Zustand liegt unter `~/.config/parkapi-cli/` (überschreibbar per `PARKAPI_STATE_DIR` bzw. `--state`).
