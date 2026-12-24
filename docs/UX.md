# UX-Spec: parkapi

`parkapi` zeigt live Parkhausbelegung, freie Stellplätze, Fahrradparkplätze und Datenquellen in Deutschland über die offene ParkAPI v3 von MobiData BW im Terminal. Das Tool ist read-only und braucht keinen Login: es gibt keine schreibende Aktion, keine Zugangsdaten und keine Formularschritte.

Standard-Basis-URL der ParkAPI v3 ist `https://api.mobidata-bw.de/park-api/api/public/v3`, überschreibbar über `PARKAPI_BASE_URL`. Ortsnamen/PLZ löst das Tool über Nominatim auf (`PARKAPI_GEO_BASE_URL`, Standard `https://nominatim.openstreetmap.org`); direkte Koordinaten wie `48.7758,9.1829` vermeiden den Geocoding-Aufruf. Für die Sitzungen gegen den Fake-Server werden Koordinaten bzw. `--quelle` genutzt, damit kein externer Geocoding-Dienst nötig ist.

## Meta

`base_url_env` ist `PARKAPI_BASE_URL`; die Harness setzt sie auf den Fake-Server. Es gibt keinen Login und damit kein `credential_env` und kein `login`-Unterkommando.

```ux-meta
{"tool": "parkapi",
 "install": "pipx install git+https://github.com/smlfg/parkapi-cli",
 "base_url_env": "PARKAPI_BASE_URL",
 "env": {}}
```

## Sitzungen

Jede Sitzung ist eine typische Nutzer-Aufgabe. `$` ist ein Befehl, `<` eine erwartete Ausgabe und `!` der erwartete Exit-Code. Die Installation wird von der Harness durch eine lokale Installation in ein frisches venv ersetzt.

### Installation und Parkhäuser in der Nähe finden

Nach der Installation der erste Befehl: Umkreissuche per Koordinaten, nur Autoparkhäuser, höchstens fünf Treffer. Ausgabe nennt Name und freie/gesamte Plätze, Echtzeit-Treffer zuerst.

```ux-session
$ pipx install git+https://github.com/smlfg/parkapi-cli
$ parkapi suche 48.7758,9.1829 --zweck auto --limit 5
< Parkgarage Landesbibliothek
< 104 frei / 266 Plätze
! exit 0
```

### E-Ladesäulen und Behindertenparkplätze mit Folgeseite filtern

Mehrere clientseitige Filter: nur Echtzeitdaten, mindestens 200 freie Plätze, Quelle Mannheim, zehn Treffer. Seite 1 der Quelle liefert nur fünf passende Treffer, deshalb lädt das Tool die echte Folgeseite über `start` nach, bis `--limit 10` gefüllt ist. "Hauptbahnhof P5" steht erst auf Seite 2.

```ux-session
$ parkapi suche --quelle mannheim --echtzeit --frei-min 200 --limit 10
< Hauptbahnhof P5
< 548 frei / 584 Plätze
! exit 0
```

### Detail eines Parkhauses anzeigen

Numerische ID positional: Name, Adresse, Betreiber, freie/gesamte Plätze, Einfahrthöhe, Sonderplätze (Ladesäulen, Behinderten-, Frauenparkplätze), Aktualisierung, Koordinaten und Web-Link.

```ux-session
$ parkapi zeige 402
< Parkgarage Landesbibliothek
< 104 frei / 266 Plätze
< Einfahrthöhe: 200 cm
< Ladesäulen: 32
< Behindertenparkplätze: 4
< Frauenparkplätze: 33
! exit 0
```

### Datenquellen mit Echtzeitdaten auflisten

Quellen/Städte der ParkAPI, gefiltert auf `realtime_status == ACTIVE`, höchstens zehn Treffer, Filter vor dem Limit.

```ux-session
$ parkapi quellen --echtzeit --limit 10
< freiburg
< Stadt Freiburg
! exit 0
```

### Fahrradparkplätze in Ulm suchen

Zweck Fahrrad per Koordinaten in Ulm, höchstens fünf Treffer. Ausgabe zeigt auch Fahrradsammelgaragen mit Echtzeitbelegung.

```ux-session
$ parkapi suche 48.3985,9.9912 --zweck fahrrad --limit 5
< Ulm, Hauptbahnhof, Sammelgarage B
< 5 frei / 16 Plätze
! exit 0
```

## Lesende Routen

Alle Routen sind GET-Anfragen relativ zur Basis-URL. Die Fixtures sind echte, gekürzte Live-Antworten vom 24.12.2026 (Rohfassungen in `scratch/live/`). Die Folgeseite der Mannheim-Suche wird über den echten Cursor `start=` aus `next_path` geladen; die Route mit `start=` steht deshalb vor der Seite-1-Route. `query_contains` unterscheidet die Queries mit gleichem Pfad.

```ux-routes
[{"method":"GET","path":"/parking-sites","query_contains":"start=","response":"tests/fixtures/ux/sites_mannheim_page2.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/parking-sites/402","response":"tests/fixtures/ux/site_402.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/parking-sites","query_contains":"source_uid=mannheim","response":"tests/fixtures/ux/sites_mannheim_page1.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/parking-sites","query_contains":"lat=48.7758","response":"tests/fixtures/ux/sites_stuttgart.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/parking-sites","query_contains":"lat=48.3985","response":"tests/fixtures/ux/sites_ulm_bike.json","status":200,"content_type":"application/json"},
 {"method":"GET","path":"/sources","response":"tests/fixtures/ux/sources.json","status":200,"content_type":"application/json"}]
```

## Formularschritte der schreibenden Aktion

Es gibt keine schreibende Aktion: `parkapi` ist ausschließlich lesend (kein Login, keine Buchung, keine Änderung). Deshalb gibt es keinen `ux-formsteps`-Block.
