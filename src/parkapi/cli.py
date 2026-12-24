from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import __version__
from .client import ParkapiClient
from .commands import run_quellen, run_suche, run_watch, run_zeige
from .errors import ParkapiError, UsageError

_DEFAULT_NEXT = (
    "Nächster Schritt: `parkapi --help` prüfen und den Befehl erneut ausführen."
)


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        next_step = _DEFAULT_NEXT
        if "\nNEXT:" in message:
            message, next_step = message.split("\nNEXT:", 1)
        raise UsageError(message, next_step=next_step)


def _choice_type(allowed: tuple[str, ...], label: str):
    joined = ", ".join(allowed)

    def parse(value: str) -> str:
        if value not in allowed:
            raise argparse.ArgumentTypeError(
                f"Ungültiger Wert für {label}: {value!r}.\n"
                f"NEXT:Nächster Schritt: {label} auf einen der Werte {joined} setzen."
            )
        return value

    return parse


def _int_type(minimum: int, label: str):
    def parse(value: str) -> int:
        try:
            number = int(str(value).strip(), 10)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f"Ungültiger Wert für {label}: {value!r} (ganze Zahl >= {minimum} erwartet).\n"
                f"NEXT:Nächster Schritt: {label} als ganze Zahl >= {minimum} angeben."
            ) from None
        if number < minimum:
            raise argparse.ArgumentTypeError(
                f"Ungültiger Wert für {label}: {value!r} (ganze Zahl >= {minimum} erwartet).\n"
                f"NEXT:Nächster Schritt: {label} als ganze Zahl >= {minimum} angeben."
            )
        return number

    return parse


def _add_json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="Ausgabe als JSON-Objekt",
    )


def build_parser() -> _ArgumentParser:
    parser = _ArgumentParser(
        prog="parkapi",
        description=(
            "Live-Parkhausbelegung, freie Stellplätze, Fahrradparkplätze und "
            "Datenquellen in Deutschland über die ParkAPI v3."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"parkapi {__version__}",
        help="Version anzeigen",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Ausgabe als JSON-Objekt (auch wenn stdout kein Terminal ist)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="<befehl>")

    suche = subparsers.add_parser(
        "suche",
        help="Parkplätze und Parkhäuser nach Ort, PLZ, Koordinaten oder Name suchen",
        description="Sucht Parkplätze und Parkhäuser im Umkreis oder nach Name.",
    )
    suche.add_argument(
        "suchbegriff",
        nargs="?",
        metavar="ORT_ODER_NAME",
        help="Ort, PLZ, Adresse, Koordinaten <lat>,<lon> oder Name; optional mit --quelle",
    )
    suche.add_argument(
        "--radius",
        type=_int_type(1, "--radius"),
        default=3000,
        metavar="M",
        help="Umkreis in Metern (Default: 3000)",
    )
    suche.add_argument(
        "--zweck",
        type=_choice_type(("auto", "fahrrad", "alle"), "--zweck"),
        default="auto",
        metavar="W",
        help="auto, fahrrad oder alle (Default: auto)",
    )
    suche.add_argument(
        "--typ",
        type=_choice_type(
            ("parkhaus", "tiefgarage", "parkplatz", "alle"), "--typ"
        ),
        default="alle",
        metavar="T",
        help="parkhaus, tiefgarage, parkplatz oder alle (Default: alle)",
    )
    suche.add_argument("--quelle", metavar="UID", help="Quellen-UID, z. B. mannheim")
    suche.add_argument("--echtzeit", action="store_true", help="nur Echtzeitdaten")
    suche.add_argument(
        "--frei-min",
        type=_int_type(0, "--frei-min"),
        default=None,
        metavar="N",
        help="nur Treffer mit mindestens N freien Plätzen",
    )
    suche.add_argument(
        "--ladeplatz", action="store_true", help="nur mit E-Ladesäulen"
    )
    suche.add_argument(
        "--barrierefrei", action="store_true", help="nur mit Behindertenparkplätzen"
    )
    suche.add_argument(
        "--min-hoehe",
        type=_int_type(0, "--min-hoehe"),
        default=None,
        metavar="CM",
        help="nur mit Einfahrthöhe >= CM",
    )
    suche.add_argument(
        "--limit",
        type=_int_type(1, "--limit"),
        default=20,
        metavar="N",
        help="maximale Trefferzahl (Default: 20)",
    )
    _add_json_option(suche)

    zeige = subparsers.add_parser(
        "zeige",
        help="Details eines Parkhauses anzeigen",
        description="Zeigt Details eines Standorts per ID oder Name.",
    )
    zeige.add_argument("id_oder_name", metavar="ID_ODER_NAME")
    _add_json_option(zeige)

    quellen = subparsers.add_parser(
        "quellen",
        help="ParkAPI-Datenquellen und Städte auflisten",
        description="Listet Datenquellen der ParkAPI.",
    )
    quellen.add_argument(
        "suchbegriff", nargs="?", metavar="SUCHBEGRIFF", help="Filter in UID oder Name"
    )
    quellen.add_argument(
        "--echtzeit", action="store_true", help="nur Quellen mit aktiven Echtzeitdaten"
    )
    quellen.add_argument(
        "--limit",
        type=_int_type(1, "--limit"),
        default=20,
        metavar="N",
        help="maximale Trefferzahl (Default: 20)",
    )
    _add_json_option(quellen)

    watch = subparsers.add_parser(
        "watch",
        help="Änderungen an freien Plätzen, Status oder Schwelle prüfen",
        description=(
            "Einmaliger Prüfaufruf mit Zustandsdatei; zum Überwachen per "
            "Cron/Timer wiederholt aufrufen."
        ),
    )
    watch.add_argument("id_oder_name", metavar="ID_ODER_NAME")
    watch.add_argument(
        "--unter",
        type=_int_type(0, "--unter"),
        default=None,
        metavar="N",
        help="meldet, wenn weniger als N Plätze frei sind",
    )
    watch.add_argument("--state", metavar="PFAD", help="Pfad zur Zustandsdatei")
    watch.add_argument(
        "--reset", action="store_true", help="vorhandenen Zustand dieses Standorts ersetzen"
    )
    _add_json_option(watch)

    return parser


def _emit_success(payload: dict[str, Any], lines: list[str], json_flag: bool) -> None:
    text = "\n".join(lines) + "\n"
    if json_flag:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return
    if sys.stdout.isatty():
        sys.stdout.write(text)
        return
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stderr.write(text)


def _emit_error(error: ParkapiError, json_flag: bool) -> None:
    if json_flag:
        sys.stderr.write(json.dumps(error.to_dict(), ensure_ascii=False) + "\n")
        return
    sys.stderr.write(f"Fehler: {error.message}\n{error.next_step}\n")


def _json_requested(argv: list[str]) -> bool:
    return "--json" in argv


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    json_flag = _json_requested(raw_argv)
    parser = build_parser()
    try:
        args = parser.parse_args(raw_argv)
        if getattr(args, "command", None) is None:
            parser.print_help()
            return 0
        json_flag = bool(getattr(args, "json", False))
        with ParkapiClient() as client:
            if args.command == "suche":
                payload, lines = run_suche(args, client)
            elif args.command == "zeige":
                payload, lines = run_zeige(args, client)
            elif args.command == "quellen":
                payload, lines = run_quellen(args, client)
            elif args.command == "watch":
                payload, lines = run_watch(args, client)
            else:  # pragma: no cover - argparse verhindert unbekannte Befehle
                raise UsageError(
                    f"Unbekannter Befehl: {args.command!r}.",
                    next_step=_DEFAULT_NEXT,
                )
        _emit_success(payload, lines, json_flag)
        return 0
    except ParkapiError as error:
        _emit_error(error, json_flag)
        return error.exit_code
    except KeyboardInterrupt:
        if json_flag:
            payload = {
                "error": {
                    "code": "abbruch",
                    "message": "Abgebrochen durch Strg+C.",
                    "next_step": "Nächster Schritt: Befehl erneut ausführen, wenn gewünscht.",
                }
            }
            sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(
                "Abgebrochen durch Strg+C.\n"
                "Nächster Schritt: Befehl erneut ausführen, wenn gewünscht.\n"
            )
        return 130
    except EOFError:
        payload = {
            "error": {
                "code": "abbruch",
                "message": "Eingabe abgebrochen (EOF).",
                "next_step": "Nächster Schritt: Befehl erneut ausführen.",
            }
        }
        if json_flag:
            sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(
                "Eingabe abgebrochen (EOF).\n"
                "Nächster Schritt: Befehl erneut ausführen.\n"
            )
        return 1
    except BrokenPipeError:
        return 0
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        return 2
    except Exception as exc:  # pragma: no cover - letzte Schutzschicht ohne Traceback
        payload = {
            "error": {
                "code": "quelle",
                "message": f"Unerwarteter Fehler: {type(exc).__name__}: {exc}",
                "next_step": "Nächster Schritt: `parkapi --help` prüfen und es erneut versuchen.",
            }
        }
        if json_flag:
            sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
        else:
            sys.stderr.write(
                f"Fehler: {payload['error']['message']}\n"
                f"{payload['error']['next_step']}\n"
            )
        return 1
