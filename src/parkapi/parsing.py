from __future__ import annotations

import math
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any

from .errors import UsageError

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    BERLIN = ZoneInfo("Europe/Berlin")
except Exception:  # pragma: no cover - System ohne tzdata
    BERLIN = None
    ZoneInfoNotFoundError = Exception

_UMLAUT_MAP = str.maketrans(
    {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "ß": "ss",
        "Ä": "ae",
        "Ö": "oe",
        "Ü": "ue",
    }
)

_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_ID_RE = re.compile(r"^\d+$")
_PARKING_NAME_HINTS = (
    "parkhaus",
    "parkgarage",
    "tiefgarage",
    "parkplatz",
    "parkdeck",
    "stellplatz",
    "sammelgarage",
    "fahrradgarage",
    "fahrradbox",
    "park and ride",
)


def normalize_text(value: Any) -> str:
    text = "" if value is None else str(value)
    text = text.translate(_UMLAUT_MAP)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold()
    text = re.sub(r"[^0-9a-z]+", " ", text)
    return " ".join(text.split())


def _title_case(text: str) -> str:
    return text.title()


def _restore_umlauts(text: str) -> str:
    mapping = {"ae": "ä", "oe": "ö", "ue": "ü", "ss": "ß"}

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        target = mapping[token.lower()]
        return target.upper() if token[0].isupper() else target

    return re.sub(r"ae|oe|ue|ss", replace, text, flags=re.IGNORECASE)


def _ascii_translit(text: str) -> str:
    translated = text.translate(_UMLAUT_MAP)
    decomposed = unicodedata.normalize("NFKD", translated)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def name_query_variants(term: str) -> list[str]:
    raw = str(term).strip()
    if not raw:
        return []
    restored = _restore_umlauts(raw)
    ascii_text = _ascii_translit(raw)
    candidates = [
        raw,
        _title_case(raw),
        restored,
        _title_case(restored),
        ascii_text,
        _title_case(ascii_text),
        raw.lower(),
        raw.upper(),
    ]
    variants: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        text = candidate.strip()
        if not text or text in seen:
            continue
        seen.add(text)
        variants.append(text)
    return variants


def name_matches(query: str, name: Any) -> bool:
    tokens = normalize_text(query).split()
    if not tokens:
        return True
    haystack = normalize_text(name)
    return all(token in haystack for token in tokens)


def source_matches(query: str | None, item: dict[str, Any]) -> bool:
    if not query:
        return True
    tokens = normalize_text(query).split()
    if not tokens:
        return True
    haystacks = (
        normalize_text(item.get("uid")),
        normalize_text(item.get("name")),
    )
    return all(any(token in hay for hay in haystacks) for token in tokens)


def looks_like_parking_name(value: str) -> bool:
    normalized = normalize_text(value)
    padded = f" {normalized} "
    return any(
        (f" {hint} " in padded) if " " in hint else (hint in normalized)
        for hint in _PARKING_NAME_HINTS
    )


def is_numeric_id(value: str) -> bool:
    return bool(_ID_RE.match(str(value).strip()))


def parse_coordinates(value: str) -> tuple[float, float, str, str] | None:
    parts = value.split(",")
    if len(parts) != 2:
        return None
    first, second = parts[0].strip(), parts[1].strip()
    first_numeric = bool(_NUMBER_RE.match(first))
    second_numeric = bool(_NUMBER_RE.match(second))
    if not first_numeric and not second_numeric:
        return None
    if not (first_numeric and second_numeric):
        raise UsageError(
            f"Ungültige Koordinaten: {value!r}. Erwartet werden zwei Zahlen <lat>,<lon>.",
            next_step="Nächster Schritt: z. B. `parkapi suche 48.7758,9.1829` verwenden.",
        )
    lat = float(first)
    lon = float(second)
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise UsageError(
            f"Ungültige Koordinaten: {value!r}.",
            next_step="Nächster Schritt: endliche Dezimalzahlen <lat>,<lon> angeben.",
        )
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise UsageError(
            f"Koordinaten außerhalb des gültigen Bereichs: {value!r} "
            "(lat -90..90, lon -180..180).",
            next_step="Nächster Schritt: z. B. `parkapi suche 48.7758,9.1829` verwenden.",
        )
    return lat, lon, repr(lat), repr(lon)


def format_number(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return "unbekannt"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return "unbekannt"
        if value.is_integer():
            return str(int(value))
        return ("%f" % value).rstrip("0").rstrip(".")
    if isinstance(value, str):
        return value
    return str(value)


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    elif isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
    else:
        return None
    return number if math.isfinite(number) else None


def restriction_capacity(item: dict[str, Any], kind: str) -> int:
    total = 0.0
    restrictions = item.get("restrictions")
    if not isinstance(restrictions, list):
        return 0
    for entry in restrictions:
        if not isinstance(entry, dict) or entry.get("type") != kind:
            continue
        capacity = _numeric(entry.get("capacity"))
        if capacity is not None and capacity > 0:
            total += capacity
    return int(round(total))


def _has_restriction(item: dict[str, Any], kind: str) -> bool:
    return restriction_capacity(item, kind) > 0


def site_matches(
    item: dict[str, Any],
    *,
    zweck: str = "alle",
    typ: str = "alle",
    echtzeit: bool = False,
    frei_min: int | None = None,
    ladeplatz: bool = False,
    barrierefrei: bool = False,
    min_hoehe: int | None = None,
) -> bool:
    if zweck == "auto":
        if item.get("purpose") != "CAR":
            return False
    elif zweck == "fahrrad":
        if item.get("purpose") != "BIKE":
            return False

    if typ != "alle":
        wanted = {
            "parkhaus": {"CAR_PARK"},
            "tiefgarage": {"UNDERGROUND"},
            "parkplatz": {"OFF_STREET_PARKING_GROUND", "ON_STREET"},
        }.get(typ)
        if wanted is not None and item.get("type") not in wanted:
            return False

    if echtzeit and item.get("has_realtime_data") is not True:
        return False

    if frei_min is not None:
        free = _numeric(item.get("realtime_free_capacity"))
        if free is None or free < frei_min:
            return False

    if ladeplatz and not _has_restriction(item, "CHARGING"):
        return False
    if barrierefrei and not _has_restriction(item, "DISABLED"):
        return False

    if min_hoehe is not None:
        height = _numeric(item.get("max_height"))
        if height is None or height < min_hoehe:
            return False
    return True


def distance_m(lat1: float, lon1: float, lat2: Any, lon2: Any) -> float:
    other_lat = _numeric(lat2)
    other_lon = _numeric(lon2)
    if other_lat is None or other_lon is None:
        return math.inf
    radius = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(other_lat)
    dphi = math.radians(other_lat - lat1)
    dlambda = math.radians(other_lon - lon1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(a)))


def sort_sites(
    items: list[dict[str, Any]],
    reference: tuple[float, float] | None = None,
) -> list[dict[str, Any]]:
    def key(entry: tuple[int, dict[str, Any]]):
        index, item = entry
        free = _numeric(item.get("realtime_free_capacity"))
        realtime_known = item.get("has_realtime_data") is True and free is not None
        if realtime_known:
            primary = 0
        else:
            primary = 1
        if reference is not None:
            lat, lon = reference
            secondary = distance_m(lat, lon, item.get("lat"), item.get("lon"))
            if not realtime_known:
                return (primary, secondary, index)
            return (primary, secondary, index)
        if realtime_known:
            return (primary, -(free or 0.0), index)
        return (primary, index, index)

    return [item for _, item in sorted(enumerate(items), key=key)]


def format_free_line(item: dict[str, Any]) -> str:
    free = item.get("realtime_free_capacity")
    capacity = item.get("capacity")
    if free is None:
        left = "keine Echtzeitdaten"
    else:
        left = f"{format_number(free)} frei"
    if capacity is None:
        right = "Kapazität unbekannt"
    else:
        right = f"{format_number(capacity)} Plätze"
    return f"{left} / {right}"


def format_timestamp(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        return "unbekannt"
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return "unbekannt"
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if BERLIN is not None:
        moment = moment.astimezone(BERLIN)
    else:  # pragma: no cover
        moment = moment.astimezone(timezone.utc)
    return moment.strftime("%d.%m.%Y %H:%M:%S")


def format_detail_lines(item: dict[str, Any]) -> list[str]:
    name = item.get("name") or "unbekannt"
    address = item.get("address") or "unbekannt"
    operator = item.get("operator_name") or "unbekannt"
    site_type = item.get("type") or "unbekannt"
    purpose = item.get("purpose") or "unbekannt"
    capacity = item.get("capacity")
    free = item.get("realtime_free_capacity")

    if isinstance(capacity, bool) or capacity is None:
        capacity_line = "Kapazität: unbekannt"
    else:
        capacity_line = f"Kapazität: {format_number(capacity)} Plätze"

    capacity_number = _numeric(capacity)
    free_number = _numeric(free)
    if (
        capacity_number is not None
        and capacity_number > 0
        and free_number is not None
    ):
        occupancy = round((capacity_number - free_number) / capacity_number * 100)
        occupancy_line = f"Auslastung: {format_number(occupancy)} %"
    else:
        occupancy_line = "Auslastung: unbekannt"

    opening = item.get("realtime_opening_status") or "UNKNOWN"
    height = item.get("max_height")
    height_line = (
        f"Einfahrthöhe: {format_number(height)} cm"
        if height is not None
        else "Einfahrthöhe: unbekannt"
    )

    updated_raw = item.get("realtime_data_updated_at") or item.get(
        "static_data_updated_at"
    )
    updated = format_timestamp(updated_raw)
    updated_line = (
        f"Aktualisiert: {updated} (Europe/Berlin)"
        if updated != "unbekannt"
        else "Aktualisiert: unbekannt"
    )

    lat = item.get("lat")
    lon = item.get("lon")
    if lat is not None and lon is not None:
        coordinates_line = f"Koordinaten: {lat}, {lon}"
    else:
        coordinates_line = "Koordinaten: unbekannt"

    return [
        str(name),
        f"Adresse: {address}",
        f"Betreiber: {operator}",
        f"Typ: {site_type} (Zweck: {purpose})",
        capacity_line,
        format_free_line(item),
        occupancy_line,
        f"Öffnungsstatus: {opening}",
        height_line,
        f"Ladesäulen: {restriction_capacity(item, 'CHARGING')}",
        f"Behindertenparkplätze: {restriction_capacity(item, 'DISABLED')}",
        f"Frauenparkplätze: {restriction_capacity(item, 'WOMEN')}",
        updated_line,
        coordinates_line,
        f"Web: {item.get('public_url') or 'unbekannt'}",
        f"ID: {item.get('id') if item.get('id') is not None else 'unbekannt'}",
    ]
