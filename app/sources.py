import logging
from typing import Any

import requests

from app.settings import Settings

logger = logging.getLogger(__name__)


class SourceAPIError(RuntimeError):
    """Raised when a source cannot be fetched or its response is invalid."""


def _get_records(payload: Any, source: str, page: int) -> tuple[list[dict[str, Any]], int]:
    if not isinstance(payload, dict):
        raise SourceAPIError(f"{source} page {page}: response must be a JSON object")

    records = None
    for key in ("data", "results", "items", "clients"):
        candidate = payload.get(key)
        if isinstance(candidate, list):
            records = candidate
            break
        if isinstance(candidate, dict):
            nested = candidate.get("items", candidate.get("results"))
            if isinstance(nested, list):
                records = nested
                break
    if records is None or any(not isinstance(record, dict) for record in records):
        raise SourceAPIError(f"{source} page {page}: response has no valid records list")

    meta = payload.get("meta")
    total_pages = payload.get("total_pages")
    if total_pages is None and isinstance(meta, dict):
        total_pages = meta.get("total_pages")
    if isinstance(payload.get("data"), dict) and total_pages is None:
        total_pages = payload["data"].get("total_pages")
    if isinstance(total_pages, bool) or not isinstance(total_pages, int) or total_pages < 1:
        raise SourceAPIError(f"{source} page {page}: total_pages must be a positive integer")
    if page > total_pages:
        raise SourceAPIError(f"{source} page {page}: total_pages changed during pagination")
    return records, total_pages


def fetch_all(source: str, settings: Settings, session: requests.Session | None = None) -> list[dict[str, Any]]:
    http = session or requests.Session()
    endpoint = f"{settings.base_url.rstrip('/')}/{source}"
    headers = {"X-Auth-Token": settings.api_token}
    all_records: list[dict[str, Any]] = []
    total_pages: int | None = None

    try:
        page = 1
        while total_pages is None or page <= total_pages:
            logger.info("Fetching %s page %d", source, page)
            response = http.get(
                endpoint,
                params={"page": page},
                headers=headers,
                timeout=settings.timeout_seconds,
            )
            response.raise_for_status()
            try:
                payload = response.json()
            except (ValueError, requests.exceptions.JSONDecodeError) as exc:
                raise SourceAPIError(f"{source} page {page}: response is not valid JSON") from exc
            records, response_total_pages = _get_records(payload, source, page)
            if total_pages is None:
                total_pages = response_total_pages
            elif response_total_pages != total_pages:
                raise SourceAPIError(f"{source}: total_pages changed during pagination")
            all_records.extend(records)
            page += 1
    except requests.RequestException as exc:
        logger.exception("Request to %s failed", source)
        raise SourceAPIError(f"Request to {source} failed") from exc

    return all_records
