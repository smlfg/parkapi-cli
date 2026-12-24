from __future__ import annotations

from typing import Any

from .client import PAGE_LIMIT, ParkapiClient, validate_site_detail
from .errors import AmbiguousError, NotFoundError, SourceError, UsageError
from .parsing import (
    format_detail_lines,
    format_free_line,
    format_number,
    is_numeric_id,
    looks_like_parking_name,
    name_matches,
    name_query_variants,
    parse_coordinates,
    site_matches,
    sort_sites,
    source_matches,
)
from .state import read_state, resolve_state_path, write_state


def _site_predicate(
    args: Any, name_filter: str | None = None
) -> Any:
    def predicate(item: dict[str, Any]) -> bool:
        if name_filter and not name_matches(name_filter, item.get("name")):
            return False
        return site_matches(
            item,
            zweck=args.zweck,
            typ=args.typ,
            echtzeit=args.echtzeit,
            frei_min=args.frei_min,
            ladeplatz=args.ladeplatz,
            barrierefrei=args.barrierefrei,
            min_hoehe=args.min_hoehe,
        )

    return predicate


def _purpose_param(zweck: str) -> str | None:
    if zweck == "auto":
        return "CAR"
    if zweck == "fahrrad":
        return "BIKE"
    return None


def _umkreis_params(
    lat_value: Any, lon_value: Any, radius: int, zweck: str
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "lat": lat_value,
        "lon": lon_value,
        "radius": radius,
        "limit": PAGE_LIMIT,
    }
    purpose = _purpose_param(zweck)
    if purpose is not None:
        params["purpose"] = purpose
    return params


def _name_search(
    client: ParkapiClient,
    term: str,
    args: Any,
    *,
    source_uid: str | None = None,
    strict_empty: bool = False,
) -> list[dict[str, Any]]:
    predicate = _site_predicate(args, name_filter=term)
    for query in name_query_variants(term):
        params: dict[str, Any] = {"name": query, "limit": PAGE_LIMIT}
        if source_uid is not None:
            params["source_uid"] = source_uid
        matches = client.collect_sites(params, None, predicate)
        if matches:
            return matches
    if strict_empty:
        raise NotFoundError(
            f"Kein Ort oder Parkplatz für {term!r} gefunden.",
            next_step=(
                f"Nächster Schritt: Schreibweise prüfen oder `parkapi suche {term}` "
                "mit PLZ bzw. Koordinaten versuchen."
            ),
        )
    return []


def run_suche(args: Any, client: ParkapiClient) -> tuple[dict[str, Any], list[str]]:
    term = args.suchbegriff
    source_uid = args.quelle
    predicate = _site_predicate(args)
    reference: tuple[float, float] | None = None

    if source_uid:
        if term:
            items = _name_search(
                client, term, args, source_uid=source_uid, strict_empty=False
            )
        else:
            params: dict[str, Any] = {
                "source_uid": source_uid,
                "limit": PAGE_LIMIT,
            }
            items = client.collect_sites(params, None, predicate)
    else:
        if not term:
            raise UsageError(
                "Suchbegriff fehlt. Ohne --quelle wird ein Ort, eine PLZ, "
                "ein Name oder <lat>,<lon> benötigt.",
                next_step=(
                    "Nächster Schritt: z. B. `parkapi suche Stuttgart` oder "
                    "`parkapi suche 48.7758,9.1829` ausführen."
                ),
            )
        coords = parse_coordinates(term)
        if coords is not None:
            lat, lon, lat_s, lon_s = coords
            reference = (lat, lon)
            params = _umkreis_params(lat_s, lon_s, args.radius, args.zweck)
            items = client.collect_sites(params, None, predicate)
        elif looks_like_parking_name(term):
            items = _name_search(client, term, args, strict_empty=True)
        else:
            geo_entries: list[dict[str, Any]]
            try:
                geo_entries = client.geocode(term)
            except NotFoundError:
                geo_entries = []
            geo_point: tuple[float, float] | None = None
            geo_lat: str = ""
            geo_lon: str = ""
            if geo_entries:
                first = geo_entries[0]
                raw_lat = first.get("lat")
                raw_lon = first.get("lon")
                try:
                    lat = float(str(raw_lat))
                    lon = float(str(raw_lon))
                except (TypeError, ValueError):
                    lat = lon = float("nan")
                if lat == lat and lon == lon and -90 <= lat <= 90 and -180 <= lon <= 180:
                    geo_point = (lat, lon)
                    geo_lat = str(raw_lat)
                    geo_lon = str(raw_lon)
            if geo_point is not None:
                reference = geo_point
                params = _umkreis_params(geo_lat, geo_lon, args.radius, args.zweck)
                items = client.collect_sites(params, None, predicate)
            else:
                items = _name_search(client, term, args, strict_empty=True)

    ordered = sort_sites(items, reference)
    limited = ordered[: args.limit]
    lines: list[str] = []
    if not limited:
        lines.append("Keine Treffer gefunden.")
    else:
        for item in limited:
            lines.append(str(item.get("name") or "unbekannt"))
            lines.append(format_free_line(item))
    payload = {"befehl": "suche", "anzahl": len(limited), "items": limited}
    return payload, lines


def resolve_site(client: ParkapiClient, identifier: str) -> dict[str, Any]:
    text = str(identifier).strip()
    if not text:
        raise UsageError(
            "Standort-ID oder Name fehlt.",
            next_step="Nächster Schritt: z. B. `parkapi zeige 402` oder `parkapi zeige Landesbibliothek` ausführen.",
        )
    if is_numeric_id(text):
        return client.get_site(int(text))
    matches = client.fetch_name_matches(text)
    if not matches:
        raise NotFoundError(
            f"Kein Standort für {text!r} gefunden.",
            next_step=(
                f"Nächster Schritt: `parkapi suche {text}` ausführen oder eine "
                "andere Schreibweise bzw. Standort-ID versuchen."
            ),
        )
    if len(matches) == 1:
        match = matches[0]
        if match.get("id") is not None:
            return client.get_site(match["id"])
        return validate_site_detail(match, "Standort")
    candidates = [
        {"id": item.get("id"), "name": item.get("name")}
        for item in matches[:20]
    ]
    rows = [f"Mehrere Standorte passen zu {text!r}:"]
    for index, candidate in enumerate(candidates, start=1):
        rows.append(f"{index}. {candidate['name']} (ID {candidate['id']})")
    raise AmbiguousError(
        "\n".join(rows),
        candidates=candidates,
        next_step="Nächster Schritt: `parkapi zeige <ID>` mit einer der genannten IDs ausführen.",
    )


def run_zeige(args: Any, client: ParkapiClient) -> tuple[dict[str, Any], list[str]]:
    item = resolve_site(client, args.id_oder_name)
    lines = format_detail_lines(item)
    payload = {"befehl": "zeige", "item": item}
    return payload, lines


def run_quellen(args: Any, client: ParkapiClient) -> tuple[dict[str, Any], list[str]]:
    items = client.fetch_sources()
    selected: list[dict[str, Any]] = []
    for item in items:
        if args.echtzeit and item.get("realtime_status") != "ACTIVE":
            continue
        if not source_matches(args.suchbegriff, item):
            continue
        if len(selected) >= args.limit:
            break
        selected.append(item)
    lines: list[str] = []
    if not selected:
        lines.append("Keine Quellen gefunden.")
    else:
        for item in selected:
            lines.append(str(item.get("uid") or "unbekannt"))
            lines.append(str(item.get("name") or "unbekannt"))
    payload = {"befehl": "quellen", "anzahl": len(selected), "items": selected}
    return payload, lines


def _clean_free(value: Any) -> int | float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return None
        return int(number) if number.is_integer() else number
    return None


def build_signature(item: dict[str, Any], unter: int | None) -> dict[str, Any]:
    free = _clean_free(item.get("realtime_free_capacity"))
    below: bool | None = None
    if unter is not None:
        below = free is not None and free < unter
    return {
        "id": item.get("id"),
        "opening_status": item.get("realtime_opening_status") or "UNKNOWN",
        "has_realtime_data": bool(item.get("has_realtime_data") is True),
        "realtime_free_capacity": free,
        "below_threshold": below,
    }


def _yes_no(value: Any) -> str:
    return "ja" if value else "nein"


def _threshold_label(value: Any) -> str:
    if value is None:
        return "nicht gesetzt"
    return "ja" if value else "nein"


def _describe_changes(
    previous: dict[str, Any], current: dict[str, Any]
) -> list[str]:
    changes: list[str] = []
    if previous.get("opening_status") != current.get("opening_status"):
        changes.append(
            f"Öffnungsstatus: {previous.get('opening_status')} -> "
            f"{current.get('opening_status')}"
        )
    if previous.get("has_realtime_data") != current.get("has_realtime_data"):
        changes.append(
            f"Echtzeitdaten: {_yes_no(previous.get('has_realtime_data'))} -> "
            f"{_yes_no(current.get('has_realtime_data'))}"
        )
    old_free = previous.get("realtime_free_capacity")
    new_free = current.get("realtime_free_capacity")
    if old_free != new_free:
        changes.append(
            f"Freie Plätze: {format_number(old_free)} -> {format_number(new_free)}"
        )
    if previous.get("below_threshold") != current.get("below_threshold"):
        changes.append(
            f"Schwellenstatus: {_threshold_label(previous.get('below_threshold'))} -> "
            f"{_threshold_label(current.get('below_threshold'))}"
        )
    return changes


def run_watch(args: Any, client: ParkapiClient) -> tuple[dict[str, Any], list[str]]:
    item = resolve_site(client, args.id_oder_name)
    site_id = item.get("id")
    name = str(item.get("name") or "unbekannt")
    signature = build_signature(item, args.unter)
    state_path = resolve_state_path(args.state)

    if args.reset:
        try:
            state = read_state(state_path)
        except SourceError:
            state = {"version": 1, "sites": {}}
    else:
        state = read_state(state_path)

    sites = state["sites"]
    key = str(site_id)
    previous = sites.get(key)
    if previous is not None and not isinstance(previous, dict):
        raise SourceError(
            f"Zustandsdatei {state_path} enthält einen beschädigten Eintrag für ID {site_id}.",
            next_step="Nächster Schritt: `--reset` verwenden oder die Datei löschen.",
        )

    lines: list[str] = []
    changes: list[str] = []
    if args.reset or previous is None:
        changed = False
        sites[key] = signature
        write_state(state_path, state)
        lines.append(f"Watch initialisiert: {name} (ID {site_id})")
    else:
        changes = _describe_changes(previous, signature)
        changed = bool(changes)
        if changed:
            sites[key] = signature
            write_state(state_path, state)
            lines.append(f"Änderung bei {name} (ID {site_id}):")
            lines.extend(changes)
        else:
            lines.append(f"Keine Änderungen für {name} (ID {site_id}).")

    if args.unter is not None and signature.get("below_threshold") is True:
        free = signature.get("realtime_free_capacity")
        lines.append(
            f"Schwelle unterschritten: {format_number(free)} < {args.unter}"
        )

    payload = {
        "befehl": "watch",
        "id": site_id,
        "name": name,
        "changed": changed,
        "changes": changes,
        "signatur": signature,
    }
    return payload, lines
