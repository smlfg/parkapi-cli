from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .errors import SourceError, UsageError

STATE_VERSION = 1


def resolve_state_path(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    raw = os.environ.get("PARKAPI_STATE_DIR")
    if raw is not None:
        if not raw.strip():
            raise UsageError(
                "Umgebungsvariable PARKAPI_STATE_DIR ist leer.",
                next_step=(
                    "Nächster Schritt: PARKAPI_STATE_DIR auf ein Verzeichnis setzen "
                    "oder die Variable entfernen."
                ),
            )
        base = Path(raw).expanduser()
    else:
        base = Path("~/.config/parkapi-cli").expanduser()
    return base / "watch.json"


def empty_state() -> dict[str, Any]:
    return {"version": STATE_VERSION, "sites": {}}


def read_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return empty_state()
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        raise SourceError(
            f"Zustandsdatei {path} konnte nicht gelesen werden.",
            next_step=(
                "Nächster Schritt: `--reset` verwenden, Datei löschen oder "
                "--state auf einen beschreibbaren Pfad setzen."
            ),
        ) from None
    try:
        data = json.loads(raw)
    except (ValueError, json.JSONDecodeError):
        data = None
    if (
        not isinstance(data, dict)
        or data.get("version") != STATE_VERSION
        or not isinstance(data.get("sites"), dict)
    ):
        raise SourceError(
            f"Zustandsdatei {path} ist beschädigt oder hat ein unbekanntes Format.",
            next_step="Nächster Schritt: `--reset` verwenden oder die Datei löschen.",
        )
    return data


def write_state(path: Path, data: dict[str, Any]) -> None:
    parent = path.parent
    existed = parent.exists()
    try:
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not existed:
            os.chmod(parent, 0o700)
        else:
            try:
                os.chmod(parent, 0o700)
            except OSError:
                pass
        payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        os.chmod(path, 0o600)
    except OSError:
        raise SourceError(
            f"Zustandsdatei {path} konnte nicht geschrieben werden.",
            next_step=(
                "Nächster Schritt: Schreibrechte prüfen oder --state auf einen "
                "anderen Pfad setzen."
            ),
        ) from None
