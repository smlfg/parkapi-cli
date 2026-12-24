# Pflicht-QA parkapi

- Datum: 24.12.2026
- Version: `parkapi 0.1.0`
- Commit geprüft: `5326717` (main, nicht gepusht)
- Installation: frische `pipx install git+https://github.com/smlfg/parkapi-cli` nach `./scratch/pipx`, Aufruf ausschließlich über `PATH=$PWD/scratch/pipx/bin:$PATH` (nicht `scratch/venv`).
- Protokoll: `scratch/qa/pipx-install.log`
- Hinweis: `parkapi` ist read-only und hat keinen Login; es gibt daher keine Login- oder Formularschritte zu tippen. `--help`, `--version`, EOF und Fehlerpfade enden sauber ohne Traceback.

## Prüftabelle

| Prüfung | Befehl | Erwartet | Ergebnis | Beleg (gekürzt) |
|---|---|---|---|---|
| Frische pipx-Installation | `scratch/qa/pipx-install.log` prüfen | installiert `parkapi 0.1.0` | OK | `installed package parkapi 0.1.0 ... - parkapi` |
| Aufruf über PATH statt venv | `PATH=$PWD/scratch/pipx/bin:$PATH command -v parkapi` | Pfad unter `scratch/pipx/bin` | OK | `/home/box/cli-daily/parkapi-cli/scratch/pipx/bin/parkapi` |
| Version | `PATH=$PWD/scratch/pipx/bin:$PATH parkapi --version` | `parkapi 0.1.0`, Exit 0 | OK | `parkapi 0.1.0` |
| README 1: Suche Koordinaten | `script -qec "parkapi suche 48.7758,9.1829 --zweck auto --limit 5" scratch/qa/live_1.log` | lesbare TTY-Liste, Exit 0 | OK | `Parkgarage Landesbibliothek`, 5 Treffer, `__EXIT=0` |
| README 2: Folgeseite/Filter | `script -qec "parkapi suche --quelle mannheim --echtzeit --frei-min 200 --limit 10" scratch/qa/live_2.log` | 10 Treffer, Echtzeit/Filter, Folgeseite | OK | `P20 ... Hauptbahnhof P5 552 frei / 584 Plätze`, 10 Treffer, `__EXIT=0` |
| README 3: Detail ID 402 | `script -qec "parkapi zeige 402" scratch/qa/live_3.log` | vollständige Detailausgabe | OK | `Parkgarage Landesbibliothek`, `Einfahrthöhe: 200 cm`, `Ladesäulen: 32`, `ID: 402` |
| README 4: Quellen Echtzeit | `script -qec "parkapi quellen --echtzeit --limit 10" scratch/qa/live_4.log` | 10 Echtzeitquellen, lesbar | OK | `kienzler_stuttgart`, `freiburg`, ... 10 Einträge, `__EXIT=0` |
| README 5: Fahrrad Ulm | `script -qec "parkapi suche 48.3985,9.9912 --zweck fahrrad --limit 5" scratch/qa/live_5.log` | Fahrradparkplätze in Ulm | OK | `Ulm, Hauptbahnhof, Sammelgarage B`, `5 frei / 16 Plätze` |
| UX-Sitzungen gegen Fake-Server | `python3 scratch/qa/run_fake_sessions.py` (nutzt `tests/harness/fake_server.py` + `ux-routes`) | alle 5 README-/UX-Befehle Exit 0, 9 Requests | OK | `[1]..[5] OK exit=0`, `requests=9`; Logs `scratch/qa/fake_1..5.log` |
| Hilfe global | `script -qec "parkapi --help" scratch/qa/help_tmp.log` | verständliche Hilfe, Exit 0 | OK | `usage: parkapi ... suche zeige quellen watch`, `__EXIT=0` |
| Hilfe Unterkommandos | `parkapi suche/zeige/quellen/watch --help` | je Exit 0 | OK | alle vier `__EXIT=0` |
| Kein Unterkommando | `parkapi` / `parkapi --help` | Hilfe, Exit 0 | OK | `rc=0`, Hilfe mit `suche`, `zeige`, `quellen`, `watch` |
| TTY-Text statt JSON | `script -qec "parkapi quellen --limit 1" scratch/qa/tty_quellen.log` | Textausgabe, kein JSON | OK | `esslingen` / `Esslingen`, `__EXIT=0` |
| JSON vor Unterkommando | `parkapi --json suche/zeige/quellen` | genau ein JSON-Objekt | OK | alle `dict` mit passendem `befehl` |
| JSON nach Unterkommando | `parkapi suche/zeige/quellen --json` | genau ein JSON-Objekt | OK | alle `dict` mit passendem `befehl` |
| Pipe-JSON stdout | `parkapi quellen --limit 1 > scratch/qa/pipe.json` | valides JSON auf stdout | OK | `JSON OK`, `{"befehl":"quellen","anzahl":1,...}` |
| Pipe-JSON stderr | `parkapi suche 48.7758,9.1829 --limit 1 2>scratch/qa/s_emit.err` | wie `--json`: keine Textausgabe auf stderr | FAIL | stderr enthält `Dorotheen-Quartier\n257 frei / 250 Plätze`, obwohl stdout JSON ist |
| Ungültiger Filter `--zweck` | `parkapi suche 48.7758,9.1829 --zweck schiff --json` | Exit 2, JSON-Fehler, nächster Schritt | OK | `rc=2`, stdout leer, `code: usage`, `Werte auto, fahrrad, alle` |
| Ungültiges `--typ` | `parkapi suche 48.7758,9.1829 --typ rakete --json` | Exit 2, erlaubte Werte | OK | `rc=2`, `Werte parkhaus, tiefgarage, parkplatz, alle` |
| Ungültiger `--radius` | `parkapi suche 48.7758,9.1829 --radius -5` | Exit 2, nächster Schritt | OK | `rc=2`, `ganze Zahl >= 1`, `Nächster Schritt: ...` |
| Ungültiges `--limit 0` | `script -qec "parkapi suche 48.7758,9.1829 --limit 0" scratch/qa/err_limit_tty.log` | Exit 2, kein Traceback | OK | `Fehler: ... '0' ...`, `__EXIT=2`, kein Traceback |
| Unbekannter Befehl JSON | `parkapi --json quatsch` | Exit 2, JSON auf stderr | OK | `rc=2`, stdout leer, `code: usage` |
| Fehlender Suchbegriff JSON | `parkapi --json suche` | Exit 2, nächster Schritt | OK | `code: usage`, `Nächster Schritt: ... parkapi suche Stuttgart ...` |
| Unbekannter Ort | `parkapi suche Atlantisxyz --json` | Exit 1, keine Fremdtreffer | OK | `rc=1`, stdout leer, `code: nicht_gefunden`, `Nächster Schritt: Schreibweise prüfen` |
| Netzfehler falsche Basis-URL | `PARKAPI_BASE_URL=http://127.0.0.1:9 parkapi suche 402 --json` | Exit 3, JSON, nächster Schritt, kein Traceback | OK | `rc=3`, stdout leer, `code: netzwerk`, `Nächster Schritt: Internetverbindung ...` |
| Netzfehler TTY | `script -qec "PARKAPI_BASE_URL=http://127.0.0.1:9 parkapi suche 402" scratch/qa/net_fail_tty.log` | lesbare Fehlermeldung, Exit 3 | OK | `Fehler: Netzwerkfehler ...`, `Nächster Schritt: ...`, `__EXIT=3` |
| Ungültige Env-URL | `PARKAPI_BASE_URL=ftp://bad parkapi --json quellen` | Exit 2, klare Meldung | OK | `code: usage`, `ftp://bad ... http oder https` |
| Ortssuche Stuttgart | `parkapi suche Stuttgart --limit 5 --json` | plausible Stuttgarter Treffer | OK | `Schillerplatz`, `Königsbau Passagen`, ... |
| PLZ-Suche 70173 | `parkapi suche 70173 --limit 3 --json` | Stuttgarter Innenstadt | OK | `Galeria Kaufhof (Unt. Königstr.)`, `Bülow Carre`, `Marquardtbau` |
| Radius 500 m | `parkapi suche 48.7758,9.1829 --radius 500 --limit 20 --json` | alle Treffer im Umkreis | OK | 14 Treffer, 0 außerhalb (max. Entfernung geprüft <= 550 m Toleranz) |
| Filter `--zweck fahrrad` | `parkapi suche 48.3985,9.9912 --zweck fahrrad --radius 10000 --limit 50 --json` | alle `purpose == BIKE` | OK | 25 Treffer, 0 Verletzungen |
| Filter `--typ parkhaus` | `parkapi suche 48.7758,9.1829 --typ parkhaus --radius 10000 --limit 50 --json` | alle `type == CAR_PARK` | OK | 39 Treffer, 0 Verletzungen |
| Filter `--typ tiefgarage` | `parkapi suche 48.7758,9.1829 --typ tiefgarage --radius 10000 --limit 50 --json` | alle `type == UNDERGROUND` | OK | 50 Treffer, 0 Verletzungen |
| Filter `--typ parkplatz` | `parkapi suche 48.7758,9.1829 --typ parkplatz --radius 10000 --limit 50 --json` | alle `OFF_STREET_PARKING_GROUND`/`ON_STREET` | OK | 50 Treffer, 0 Verletzungen |
| Filter `--echtzeit` | `parkapi suche 48.7758,9.1829 --echtzeit --radius 10000 --limit 50 --json` | alle `has_realtime_data == true` | OK | 34 Treffer, 0 Verletzungen |
| Filter `--frei-min 100` | `parkapi suche 48.7758,9.1829 --frei-min 100 --radius 10000 --limit 50 --json` | alle `realtime_free_capacity >= 100` | OK | 31 Treffer, 0 Verletzungen |
| Filter `--ladeplatz` | `parkapi suche 48.7758,9.1829 --ladeplatz --radius 10000 --limit 50 --json` | alle `CHARGING` mit Kapazität > 0 | OK | 33 Treffer, 0 Verletzungen |
| Filter `--barrierefrei` | `parkapi suche 48.7758,9.1829 --barrierefrei --radius 10000 --limit 50 --json` | alle `DISABLED` mit Kapazität > 0 | OK | 50 Treffer, 0 Verletzungen |
| Filter `--min-hoehe 200` | `parkapi suche 48.7758,9.1829 --min-hoehe 200 --radius 10000 --limit 50 --json` | alle `max_height >= 200` | OK | 45 Treffer, 0 Verletzungen |
| Kombinierte Filter | `parkapi suche 48.7758,9.1829 --typ tiefgarage --ladeplatz --barrierefrei --min-hoehe 180 --limit 20 --json` | alle Kriterien auf jedem Treffer | OK | 8 Treffer, 0 Verletzungen |
| Quelle + Echtzeit + Frei + Limit | `parkapi suche --quelle mannheim --echtzeit --frei-min 200 --limit 10 --json` | 10 Treffer, alle Filter erfüllt, Seite 2 geladen | OK | 10 Treffer, 0 Verletzungen, `Hauptbahnhof P5` enthalten |
| Limit über Seitengröße | `parkapi suche 48.7758,9.1829 --radius 10000 --limit 70 --json` | 70 eindeutige Treffer | OK | `anzahl 70 unique 70` |
| Echte leere Trefferliste | `parkapi suche 48.7758,9.1829 --frei-min 1000000 --json` | `"anzahl":0`, Exit 0 | OK | `{"befehl":"suche","anzahl":0,"items":[]}`, `rc=0` |
| Leere Treffer im TTY | `script -qec "parkapi suche Landesbibliothek --zweck fahrrad --limit 5" scratch/qa/empty_tty.log` | lesbare Meldung, Exit 0 | OK | `Keine Treffer gefunden.`, `__EXIT=0` |
| Quellenfilter Suchbegriff | `parkapi quellen stuttgart --limit 50 --json` | alle Treffer enthalten `stuttgart` | OK | 7 Treffer, 0 Verletzungen |
| Quellen Echtzeit + Limit | `parkapi quellen --echtzeit --limit 10 --json` | 10 Treffer, alle `realtime_status == ACTIVE` | OK | 10 Treffer, 0 Verletzungen |
| Quellen Umlaut/Stadt | `parkapi quellen freiburg --limit 50 --json` | alle Treffer passen | OK | 6 Treffer, 0 Verletzungen |
| Quellen Tippfehler | `parkapi quellen stutgart --json` | keine Fremdtreffer | OK | `"anzahl": 0` |
| Quellen vollständig | `parkapi quellen --limit 100 --json` | alle Quellen, eindeutig | OK | 71 Treffer, 71 eindeutige UIDs |
| Zeige ID 402 | `parkapi zeige 402 --json` | Detailobjekt ID 402 | OK | `Parkgarage Landesbibliothek`, `ID 402`, `104 frei / 266 Plätze`, `Einfahrthöhe: 200 cm` |
| Zeige eindeutiger Name | `parkapi zeige "Parkgarage Landesbibliothek" --json` | genau 1 Treffer -> Detail | OK | `rc=0`, `befehl: zeige`, `id: 402` |
| Zeige mehrdeutiger Name | `script -qec "parkapi zeige Landesbibliothek" scratch/qa/ambig_tty.log` | Liste mit IDs, Exit 2, nächster Schritt | OK | `1. ... ID 391`, `2. ... ID 402`, `3. ... ID 41798`, `__EXIT=2` |
| Zeige unbekannte ID | `parkapi zeige 999999999 --json` | Exit 1, nächster Schritt | OK | `code: nicht_gefunden`, `HTTP 404` |
| Zeige unbekannter Name | `parkapi zeige Atlantisxyz --json` | Exit 1, nächster Schritt | OK | `code: nicht_gefunden`, `Nächster Schritt: parkapi suche ...` |
| Zeige Groß-/Kleinschreibung | `parkapi zeige "parkgarage landesbibliothek" --json` und `parkapi zeige "LANDESBIBLIOTHEK" --json` | Namensauflösung unabhängig von Groß-/Kleinschreibung | FAIL | beide `rc=1`, `nicht_gefunden`; `"Parkgarage Landesbibliothek"` mit Original-Schreibweise `rc=0` |
| Suche Name klein geschrieben | `parkapi suche "parkgarage landesbibliothek" --json` | Treffer ID 402 | FAIL | `rc=1`, `Kein Ort oder Parkplatz ... gefunden` |
| Umlaut-Transliteration | `parkapi zeige "Buelow Carre" --json` | findet `Bülow Carre` (ID 41787) | FAIL | `rc=1`, `nicht_gefunden`; `parkapi zeige "Bülow" --json` -> `rc=0` |
| Watch Zustandsrechte | `parkapi watch 402` mit neuem `PARKAPI_STATE_DIR` | Verzeichnis 0700, Datei 0600 | OK | `700 scratch/qa/wdir`, `600 scratch/qa/wdir/watch.json` |
| Watch Initialisierung | `parkapi watch 402 --state ... --reset --json` | `changed:false`, Zustand gespeichert | OK | `False`, Signatur ohne Zeitstempel |
| Watch stabile Signatur | zweimal `parkapi watch 402 --state ... --json` | keine Änderung trotz neuer Server-Zeitstempel | OK | `changed False/False`, Signatur nur `id`, `opening_status`, `has_realtime_data`, `realtime_free_capacity`, `below_threshold` |
| Watch Schwelle unterschritten | `parkapi watch 402 --state ... --unter 500 --json` | `below_threshold:true`, Hinweis | OK | `Schwelle unterschritten: 184 < 500`, `below_threshold: true` |
| Watch Schwellenwechsel Anzeige | init ohne `--unter`, dann `watch 402 --unter 50` (184 frei) | verständliche Änderung (z. B. `nicht gesetzt -> nein`) | FAIL | `Änderung ... Schwellenstatus: nein -> nein` |
| Watch kaputte Zustandsdatei | `parkapi watch 402 --state scratch/qa/badstate.json --json` | Exit 1, Hinweis `--reset` | OK | `rc=1`, `code: quelle`, `Nächster Schritt: --reset ...` |
| Watch `--reset` bei kaputter Datei | `parkapi watch 402 --state scratch/qa/badstate2.json --reset --json` | Exit 0, neu initialisiert | OK | `rc=0`, `changed:false` |
| Watch unbekannter Standort | `parkapi watch 999999999 --state ... --json` | Exit 1, nächster Schritt | OK | `rc=1`, `nicht_gefunden`, `HTTP 404` |
| Bestehende Testsuite | `scratch/venv/bin/pytest -q` | alle Tests grün | OK | `104 passed in 80.52s` |

## Zählung

- Prüfungen gesamt: 66
- OK: 61
- FAIL: 5 (4 Fehlerklassen; Groß-/Kleinschreibung betrifft `zeige` und `suche`)
- Offene FAILs: 5

## Offene FAILs

1. **Groß-/Kleinschreibung bei Namensauflösung**: `parkapi zeige "parkgarage landesbibliothek"`, `parkapi zeige "LANDESBIBLIOTHEK"` und `parkapi suche "parkgarage landesbibliothek"` finden den Standort ID 402 nicht (Exit 1), obwohl die Original-Schreibweise funktioniert. Ursache: Der Name wird roh an `GET /parking-sites?name=` gesendet; die clientseitige Normalisierung greift erst nach der Serverantwort, die live case-sensitiv filtert. Beleg: `scratch/qa/fails.out`.
2. **Umlaut-Transliteration bei Namensauflösung**: `parkapi zeige "Buelow Carre"` liefert Exit 1, obwohl `Bülow Carre` (ID 41787) existiert und `normalize_text` `ü -> ue` vorsieht. Beleg: `scratch/qa/fails.out`.
3. **Watch-Schwellenanzeige**: Wird nach einem Lauf ohne `--unter` die Schwelle `--unter 50` ergänzt und nicht unterschritten (184 frei), meldet Watch `Schwellenstatus: nein -> nein` statt des tatsächlichen Übergangs von „nicht gesetzt“ auf „nein“. Beleg: `scratch/qa/fails.out`, `scratch/qa/w_repro_tty.log`.
4. **Text auf stderr bei automatischer JSON-Ausgabe**: Bei Pipe (stdout kein TTY) schreibt erfolgreiches `parkapi` zwar JSON auf stdout, legt aber zusätzlich die komplette Textausgabe auf stderr (z. B. `parkapi suche ... 2>err`). Das weicht von „wie `--json`“ ab und kann Agenten/Pipelines mit stderr-als-Fehler stören. Beleg: `scratch/qa/s_emit.out`, `scratch/qa/s_emit.err`.
