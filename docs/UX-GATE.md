# UX-Gate

Datum: 24.12.2026

## Aufrufe und Exit-Codes

| Prüfung | Befehl | Exit-Code | Ergebnis |
|---|---|---|---|
| UX-Gate | `python3 tests/harness/ux_check.py . --report scratch/ux_check.md` | 0 | PASS |
| UX-Sitzungen | `python3 tests/harness/ux_session.py . --report scratch/ux_session.md` | 0 | PASS |

## ux_check

- Repo: `/home/box/cli-daily/parkapi-cli`
- Tool: `parkapi`
- Modus: voll
- Ergebnis: PASS

| ID | Ergebnis | Befund |
|---|---|---|
| UX00 | PASS | 9 Request(s) am Fake-Server, keine Fremdverbindung |
| UX01 | PASS | docs/UX.md: 5 Sitzungen, 0 formsteps |
| UX02 | PASS | keine Credential-Env-Variablen gefunden |
| UX03 | PASS | --help, --version und 0 Unterkommandos mit Exit 0 |
| UX04 | PASS | 0 Unterkommandos ohne Pflicht-Option statt positional |
| UX05 | PASS | 5 Sitzungen ohne JSON/Traceback im TTY |
| UX06 | PASS | Schnellstart: 5 Tool-Befehle, Installation passt |
| UX07 | PASS | keine ux-formsteps, keine schreibende Aktion |
| UX08 | PASS | keine ux-formsteps, keine schreibende Aktion |
| UX09 | SKIP | keine schreibende Sitzung (read-only) |

## ux_session

- Tool: `parkapi`
- Repo: `/home/box/cli-daily/parkapi-cli`
- Ergebnis: PASS

| Sitzung | Lauf | Ergebnis | Befund |
|---|---|---|---|
| Installation und Parkhäuser in der Nähe finden | 1 | PASS | OK |
| Mit Echtzeit und Mindestplätzen die Folgeseite nachladen | 1 | PASS | OK |
| Detail eines Parkhauses anzeigen | 1 | PASS | OK |
| Datenquellen mit Echtzeitdaten auflisten | 1 | PASS | OK |
| Fahrradparkplätze in Ulm suchen | 1 | PASS | OK |
