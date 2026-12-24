from __future__ import annotations

import json
import os
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

import httpx

from .errors import NetworkError, NotFoundError, SourceError, UsageError
from .parsing import name_matches, name_query_variants

USER_AGENT = "parkapi-cli/0.1 (+https://github.com/smlfg/parkapi-cli)"
DEFAULT_BASE_URL = "https://api.mobidata-bw.de/park-api/api/public/v3"
DEFAULT_GEO_BASE_URL = "https://nominatim.openstreetmap.org"
DEFAULT_TIMEOUT = 20.0
PAGE_LIMIT = 50

_NEXT_RETRY = (
    "Nächster Schritt: Internetverbindung und PARKAPI_BASE_URL prüfen und "
    "den Befehl erneut ausführen."
)
_NEXT_SEARCH = (
    "Nächster Schritt: Suchbegriff prüfen und `parkapi suche <Ort>` erneut "
    "ausführen."
)
_NEXT_SOURCE = (
    "Nächster Schritt: Filter prüfen oder den Befehl später erneut ausführen."
)


def _validated_url(value: str, env_name: str) -> str:
    text = value.strip()
    if not text or any(char.isspace() for char in text):
        raise UsageError(
            f"Ungültige URL für {env_name}: {value!r}.",
            next_step=(
                f"Nächster Schritt: {env_name} auf eine gültige http(s)-URL "
                "setzen oder die Variable entfernen."
            ),
        )
    try:
        parsed = urlsplit(text)
        _ = parsed.port
    except ValueError:
        raise UsageError(
            f"Ungültige URL für {env_name}: {value!r}.",
            next_step=(
                f"Nächster Schritt: {env_name} auf eine gültige http(s)-URL "
                "setzen oder die Variable entfernen."
            ),
        ) from None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise UsageError(
            f"Ungültige URL für {env_name}: {value!r} (http oder https mit Host nötig).",
            next_step=(
                f"Nächster Schritt: {env_name} auf eine gültige http(s)-URL "
                "setzen oder die Variable entfernen."
            ),
        )
    return text.rstrip("/")


def configured_base_url(name: str, default: str) -> str:
    raw = os.environ.get(name)
    if raw is None:
        return _validated_url(default, name)
    if not raw.strip():
        raise UsageError(
            f"Umgebungsvariable {name} ist leer.",
            next_step=(
                f"Nächster Schritt: {name} auf eine gültige http(s)-URL setzen "
                "oder die Variable entfernen."
            ),
        )
    return _validated_url(raw, name)


def _hint_text(value: Any) -> str:
    if isinstance(value, dict):
        parts: list[str] = []
        for key in ("code", "message"):
            if value.get(key):
                parts.append(str(value[key]))
        if parts:
            return ": ".join(parts)
        try:
            return json.dumps(value, ensure_ascii=False)[:240]
        except (TypeError, ValueError):
            return str(value)[:240]
    if isinstance(value, list):
        try:
            return json.dumps(value, ensure_ascii=False)[:240]
        except (TypeError, ValueError):
            return str(value)[:240]
    return str(value)[:240]


def extract_error_hint(data: Any) -> str | None:
    if not isinstance(data, dict):
        return None
    for key in ("error", "validation_error"):
        if key in data:
            return _hint_text(data[key])
    for key in ("message", "hint", "detail", "hinweis"):
        if key in data:
            return _hint_text(data[key])
    return None


def extract_next_cursor(data: dict[str, Any]) -> str | None:
    next_id = data.get("next_id")
    if next_id is not None and str(next_id).strip():
        return str(next_id).strip()
    next_path = data.get("next_path")
    if isinstance(next_path, str) and next_path.strip():
        try:
            query = urlsplit(next_path).query
        except ValueError:
            return None
        params = parse_qs(query)
        for key in ("start", "next_id"):
            values = params.get(key)
            if values and str(values[0]).strip():
                return str(values[0]).strip()
    return None


def validate_site_list(data: Any, context: str = "Standortliste") -> dict[str, Any]:
    hint = extract_error_hint(data)
    if hint is not None:
        raise SourceError(
            f"{context}: Quelle meldet einen Hinweis statt Ergebnissen ({hint}).",
            next_step=_NEXT_SOURCE,
        )
    if not isinstance(data, dict):
        raise SourceError(
            f"{context}: Antwort ist kein JSON-Objekt.",
            next_step=_NEXT_SOURCE,
        )
    items = data.get("items")
    if not isinstance(items, list):
        raise SourceError(
            f"{context}: Antwort enthält keine Trefferliste.",
            next_step=_NEXT_SOURCE,
        )
    for item in items:
        if not isinstance(item, dict):
            raise SourceError(
                f"{context}: Trefferliste enthält ein ungültiges Element.",
                next_step=_NEXT_SOURCE,
            )
    return data


def validate_site_detail(data: Any, context: str = "Standort") -> dict[str, Any]:
    hint = extract_error_hint(data)
    if hint is not None:
        raise SourceError(
            f"{context}: Quelle meldet einen Hinweis statt Standortdaten ({hint}).",
            next_step="Nächster Schritt: Standort-ID prüfen oder `parkapi suche <Ort>` ausführen.",
        )
    if not isinstance(data, dict):
        raise SourceError(
            f"{context}: Antwort ist kein JSON-Objekt.",
            next_step="Nächster Schritt: Standort-ID prüfen oder `parkapi suche <Ort>` ausführen.",
        )
    if "items" in data and not any(key in data for key in ("id", "name")):
        raise SourceError(
            f"{context}: Antwort enthält Standortdaten statt eines einzelnen Standorts.",
            next_step="Nächster Schritt: Standort-ID prüfen oder `parkapi suche <Ort>` ausführen.",
        )
    if "id" not in data and "name" not in data:
        raise SourceError(
            f"{context}: Antwort enthält keine nutzbaren Standortdaten.",
            next_step="Nächster Schritt: Standort-ID prüfen oder `parkapi suche <Ort>` ausführen.",
        )
    return data


class ParkapiClient:
    def __init__(
        self,
        *,
        base_url: str | None = None,
        geo_base_url: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        self.base_url = (
            _validated_url(base_url, "PARKAPI_BASE_URL")
            if base_url is not None
            else configured_base_url("PARKAPI_BASE_URL", DEFAULT_BASE_URL)
        )
        self.geo_base_url = (
            _validated_url(geo_base_url, "PARKAPI_GEO_BASE_URL")
            if geo_base_url is not None
            else configured_base_url("PARKAPI_GEO_BASE_URL", DEFAULT_GEO_BASE_URL)
        )
        self._http = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            trust_env=False,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
            },
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "ParkapiClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def _get_json(
        self,
        path: str,
        params: dict[str, Any] | None,
        *,
        geo: bool = False,
        context: str,
        not_found_context: str | None = None,
    ) -> Any:
        base = self.geo_base_url if geo else self.base_url
        url = f"{base}{path}"
        try:
            response = self._http.get(url, params=params)
        except httpx.TimeoutException:
            raise NetworkError(
                f"Zeitüberschreitung beim Abruf von {context}.",
                next_step=_NEXT_RETRY,
            ) from None
        except httpx.HTTPError as exc:
            raise NetworkError(
                f"Netzwerkfehler beim Abruf von {context}: {type(exc).__name__}.",
                next_step=_NEXT_RETRY,
            ) from None
        except OSError as exc:
            raise NetworkError(
                f"Netzwerkfehler beim Abruf von {context}: {type(exc).__name__}.",
                next_step=_NEXT_RETRY,
            ) from None

        status = response.status_code
        label = not_found_context or context
        if status in (404, 410):
            raise NotFoundError(
                f"{label} nicht gefunden (HTTP {status}).",
                next_step=_NEXT_SEARCH,
            )
        if 300 <= status < 400:
            raise NotFoundError(
                f"{label} nicht gefunden (HTTP {status}, Weiterleitung wird nicht verfolgt).",
                next_step=_NEXT_SEARCH,
            )
        if 200 <= status < 300:
            raw_type = response.headers.get("content-type", "")
            content_type = raw_type.split(";")[0].strip().lower()
            if content_type != "application/json":
                raise NotFoundError(
                    f"{label} nicht gefunden: Antwort ist kein JSON "
                    f"(Content-Type: {content_type or 'unbekannt'}).",
                    next_step=_NEXT_SEARCH,
                )
            try:
                return response.json()
            except (ValueError, json.JSONDecodeError):
                raise SourceError(
                    f"{context}: Antwort ist kein gültiges JSON.",
                    next_step=_NEXT_SOURCE,
                ) from None
        raise NetworkError(
            f"{context}: Quelle antwortet mit HTTP {status}.",
            next_step=_NEXT_RETRY,
        )

    def get_site_list(self, params: dict[str, Any]) -> dict[str, Any]:
        data = self._get_json(
            "/parking-sites",
            params,
            context="Standortliste",
            not_found_context="Standortliste",
        )
        return validate_site_list(data, "Standortliste")

    def get_site(self, site_id: Any) -> dict[str, Any]:
        context = f"Standort {site_id}"
        data = self._get_json(
            f"/parking-sites/{site_id}",
            None,
            context=context,
            not_found_context=context,
        )
        return validate_site_detail(data, context)

    def get_sources_page(self, params: dict[str, Any]) -> dict[str, Any]:
        data = self._get_json(
            "/sources",
            params,
            context="Datenquelle",
            not_found_context="Datenquelle",
        )
        return validate_site_list(data, "Datenquelle")

    def fetch_sources(self) -> list[dict[str, Any]]:
        base_params: dict[str, Any] = {"limit": 100}
        params = dict(base_params)
        items: list[dict[str, Any]] = []
        seen_keys: set[Any] = set()
        seen_cursors: set[str] = set()
        pages = 0
        while True:
            data = self.get_sources_page(params)
            new_items = 0
            for item in data["items"]:
                key = item.get("uid")
                if key is None:
                    key = item.get("id")
                if key is not None:
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                new_items += 1
                items.append(item)
            cursor = extract_next_cursor(data)
            if cursor is None or cursor in seen_cursors:
                break
            seen_cursors.add(cursor)
            params = dict(base_params)
            params["start"] = cursor
            pages += 1
            if pages > 100:
                break
            if data["items"] and new_items == 0:
                break
        return items

    def collect_sites(
        self,
        base_params: dict[str, Any],
        limit: int | None,
        predicate: Callable[[dict[str, Any]], bool] | None = None,
    ) -> list[dict[str, Any]]:
        params = dict(base_params)
        items: list[dict[str, Any]] = []
        seen_ids: set[Any] = set()
        seen_cursors: set[str] = set()
        pages = 0
        while True:
            data = self.get_site_list(params)
            page_items = data["items"]
            new_items = 0
            for item in page_items:
                ident = item.get("id")
                if ident is not None:
                    if ident in seen_ids:
                        continue
                    seen_ids.add(ident)
                new_items += 1
                if predicate is None or predicate(item):
                    items.append(item)
            if limit is not None and len(items) >= limit:
                break
            cursor = extract_next_cursor(data)
            if cursor is None or cursor in seen_cursors:
                break
            seen_cursors.add(cursor)
            params = dict(base_params)
            params["start"] = cursor
            pages += 1
            if pages >= 1000:
                break
            if page_items and new_items == 0:
                break
        return items

    def _fetch_name_matches_query(
        self,
        query: str,
        term: str,
        *,
        source_uid: str | None = None,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        base_params: dict[str, Any] = {"name": query, "limit": PAGE_LIMIT}
        if source_uid is not None:
            base_params["source_uid"] = source_uid
        params = dict(base_params)
        items: list[dict[str, Any]] = []
        seen_ids: set[Any] = set()
        seen_cursors: set[str] = set()
        pages = 0
        while True:
            data = self.get_site_list(params)
            page_items = data["items"]
            new_items = 0
            for item in page_items:
                ident = item.get("id")
                if ident is not None:
                    if ident in seen_ids:
                        continue
                    seen_ids.add(ident)
                new_items += 1
                if name_matches(term, item.get("name")):
                    items.append(item)
            cursor = extract_next_cursor(data)
            if cursor is None or cursor in seen_cursors:
                break
            seen_cursors.add(cursor)
            params = dict(base_params)
            params["start"] = cursor
            pages += 1
            if pages >= max_pages:
                break
            if page_items and new_items == 0:
                break
        return items

    def fetch_name_matches(
        self,
        term: str,
        *,
        source_uid: str | None = None,
        max_pages: int = 100,
    ) -> list[dict[str, Any]]:
        for query in name_query_variants(term):
            items = self._fetch_name_matches_query(
                query,
                term,
                source_uid=source_uid,
                max_pages=max_pages,
            )
            if items:
                return items
        return []

    def geocode(self, term: str) -> list[dict[str, Any]]:
        data = self._get_json(
            "/search",
            {
                "q": term,
                "format": "json",
                "limit": 5,
                "countrycodes": "de",
            },
            geo=True,
            context="Ortssuche",
            not_found_context="Ortssuche",
        )
        if isinstance(data, dict):
            hint = extract_error_hint(data)
            if hint is not None:
                raise SourceError(
                    f"Ortssuche: Quelle meldet einen Hinweis ({hint}).",
                    next_step=_NEXT_SEARCH,
                )
            raise SourceError(
                "Ortssuche: Antwort ist kein JSON-Array.",
                next_step=_NEXT_SEARCH,
            )
        if not isinstance(data, list):
            raise SourceError(
                "Ortssuche: Antwort ist kein JSON-Array.",
                next_step=_NEXT_SEARCH,
            )
        return [entry for entry in data if isinstance(entry, dict)]
