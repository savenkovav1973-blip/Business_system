import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from app.normalization import normalize_email, normalize_phone
from app.settings import Settings
from app.sources import SourceAPIError, fetch_all
from app.union_find import UnionFind

logger = logging.getLogger(__name__)

_PHONE_FIELDS = ("phone", "phones", "telephone", "phone_number", "phone_numbers")
_EMAIL_FIELDS = ("email", "emails", "e_mail")


@dataclass
class ClientRecord:
    source: str
    name: str
    amount: Decimal
    phones: set[str]
    emails: set[str]
    updated_at: datetime | None


def _values(value: Any) -> list[object]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [item for entry in value for item in _values(entry)]
    if isinstance(value, dict):
        for key in ("value", "phone", "email"):
            if key in value:
                return _values(value[key])
        return []
    return [value]


def _contacts(raw: dict[str, Any], keys: tuple[str, ...], normalizer) -> set[str]:
    values: list[object] = []
    for key in keys:
        values.extend(_values(raw.get(key)))
    contacts = raw.get("contacts")
    if isinstance(contacts, dict):
        nested_keys = ("phones", "phone") if normalizer is normalize_phone else ("emails", "email")
        for key in nested_keys:
            values.extend(_values(contacts.get(key)))
    elif isinstance(contacts, list):
        for contact in contacts:
            if not isinstance(contact, dict):
                continue
            kind = str(contact.get("type", contact.get("kind", ""))).lower()
            if normalizer is normalize_phone and kind in ("phone", "telephone", "mobile"):
                values.extend(_values(contact))
            elif normalizer is normalize_email and kind == "email":
                values.extend(_values(contact))
    return {normalized for value in values if (normalized := normalizer(value)) is not None}


def _updated_at(raw: dict[str, Any]) -> datetime | None:
    value = raw.get("updated_at") or raw.get("changed")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Ignoring invalid updated_at/changed date")
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _amount(raw: dict[str, Any], key: str) -> Decimal:
    value = raw.get(key, 0)
    if value is None:
        return Decimal("0")
    if isinstance(value, bool):
        raise ValueError(f"{key} must be a numeric value")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{key} must be a numeric value") from exc
    if not amount.is_finite():
        raise ValueError(f"{key} must be finite")
    return amount


def _make_record(raw: dict[str, Any], source: str) -> ClientRecord | None:
    if source == "crm" and str(raw.get("status", "")).strip().lower() == "spam":
        return None
    phones = _contacts(raw, _PHONE_FIELDS, normalize_phone)
    emails = _contacts(raw, _EMAIL_FIELDS, normalize_email)
    if not phones and not emails:
        return None
    amount_key = "amount" if source == "crm" else "balance"
    name = raw.get("name") if source == "crm" else raw.get("full_name")
    if name is None:
        name = ""
    return ClientRecord(
        source=source,
        name=str(name).strip(),
        amount=_amount(raw, amount_key),
        phones=phones,
        emails=emails,
        updated_at=_updated_at(raw),
    )


def merge_records(records: list[ClientRecord]) -> tuple[list[dict[str, Any]], int, int]:
    phone_frequency: Counter[str] = Counter()
    email_frequency: Counter[str] = Counter()
    for record in records:
        phone_frequency.update(record.phones)
        email_frequency.update(record.emails)
    service_phones = {phone for phone, count in phone_frequency.items() if count >= 3}
    service_emails = {email for email, count in email_frequency.items() if count >= 3}
    mergeable_records = [
        record
        for record in records
        if record.phones - service_phones or record.emails - service_emails
    ]
    service_only_dropped = len(records) - len(mergeable_records)

    union_find = UnionFind(len(mergeable_records))
    contact_owner: dict[str, int] = {}
    for index, record in enumerate(mergeable_records):
        contacts = (record.phones - service_phones) | (record.emails - service_emails)
        for contact in contacts:
            previous = contact_owner.setdefault(contact, index)
            union_find.union(index, previous)

    groups: dict[int, list[ClientRecord]] = defaultdict(list)
    for index, record in enumerate(mergeable_records):
        groups[union_find.find(index)].append(record)

    clients: list[dict[str, Any]] = []
    duplicates_merged = 0
    for group in groups.values():
        duplicates_merged += len(group) - 1
        newest = max(
            group,
            key=lambda record: (
                record.updated_at or datetime.min.replace(tzinfo=timezone.utc),
                record.name.casefold(),
                record.source,
            ),
        )
        phones = sorted(set().union(*(record.phones for record in group)) - service_phones)
        emails = sorted(set().union(*(record.emails for record in group)) - service_emails)
        clients.append({
            "name": newest.name,
            "amount": _json_amount(sum((record.amount for record in group), Decimal("0"))),
            "phones": phones,
            "emails": emails,
            "sources": sorted({record.source for record in group}),
        })
    clients.sort(key=lambda client: (client["name"].casefold(), client["phones"], client["emails"], client["sources"]))
    return clients, duplicates_merged, service_only_dropped


def _json_amount(value: Decimal) -> int | float:
    if value == value.to_integral_value():
        return int(value)
    return float(value)


def build_result(settings: Settings) -> dict[str, Any]:
    crm_raw = fetch_all("crm", settings)
    erp_raw = fetch_all("erp", settings)
    dropped = 0
    records: list[ClientRecord] = []
    for source, raw_records in (("crm", crm_raw), ("erp", erp_raw)):
        for raw in raw_records:
            try:
                record = _make_record(raw, source)
            except ValueError as exc:
                raise SourceAPIError(f"{source} contains a record with invalid numeric data") from exc
            if record is None:
                dropped += 1
            else:
                records.append(record)
    clients, duplicates_merged, service_only_dropped = merge_records(records)
    dropped += service_only_dropped
    return {
        "clients": clients,
        "stats": {
            "crm_fetched": len(crm_raw),
            "erp_fetched": len(erp_raw),
            "records_dropped": dropped,
            "duplicates_merged": duplicates_merged,
            "unique_clients": len(clients),
        },
    }
