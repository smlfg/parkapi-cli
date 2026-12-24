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
    parse_coordinates,
    site_matches,
    sort_sites,
    source_matches,
)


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
    params: dict[str, Any] = {"name": term, "limit": PAGE_LIMIT}
    if source_uid is not None:
        params["source_uid"] = source_uid
    matches = client.collect_sites(
        params, None, _site_predicate(args, name_filter=term)
    )
    if not matches and strict_empty:
        raise NotFoundError(
            f"Kein Ort oder Parkplatz für {term!r} gefunden.",
            next_step=(
                f"Nächster Schritt: Schreibweise prüfen oder `parkapi suche {term}` "
                "mit PLZ bzw. Koordinaten versuchen."
            ),
        )
    return matches


def run_suche(args: Any, client: ParkapiClient) -> tuple[dict[str, Any], list[str]]:
    term = args.suchbegriff
    source_uid = args.quelle
    predicate = _site_predicate(args)
    reference: tuple[float, float] | None = None

    if source_uid:
        params: dict[str, Any] = {"source_uid": source_uid, "limit": PAGE_LIMIT}
        if term:
            params["name"] = term
            predicate = _site_predicate(args, name_filter=term)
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
