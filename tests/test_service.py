from decimal import Decimal

from app.normalization import normalize_email, normalize_phone
from app.service import ClientRecord, build_result, merge_records
from app.settings import Settings
from app.sources import fetch_all


def record(source, name, amount, phones=(), emails=(), date=None):
    from datetime import datetime

    return ClientRecord(
        source=source,
        name=name,
        amount=Decimal(str(amount)),
        phones=set(phones),
        emails=set(emails),
        updated_at=datetime.fromisoformat(date) if date else None,
    )


def test_normalize_phone_formats_and_rejects_invalid_values():
    assert normalize_phone("8 (912) 345-67-89") == "+79123456789"
    assert normalize_phone("+7-912-345-67-89") == "+79123456789"
    assert normalize_phone("9123456789") == "+79123456789"
    assert normalize_phone("12345") is None


def test_normalize_email_trims_and_lowercases():
    assert normalize_email("  User@Example.COM ") == "user@example.com"
    assert normalize_email("not-an-email") is None


def test_service_contacts_excluded_and_do_not_join_clients():
    records = [
        record("crm", "One", 1, ["+79110000001", "+79110000003"], ["shared@example.com"]),
        record("crm", "Two", 2, ["+79110000002", "+79110000003"], ["shared@example.com"]),
        record("erp", "Three", 3, ["+79110000003"], ["shared@example.com"]),
    ]
    clients, merged, service_only_dropped = merge_records(records)
    assert len(clients) == 2
    assert service_only_dropped == 1
    assert merged == 0
    assert all("+79110000003" not in client["phones"] for client in clients)
    assert all("shared@example.com" not in client["emails"] for client in clients)


def test_records_with_only_service_contacts_are_dropped_and_counted(monkeypatch):
    import app.service as service

    def fake_fetch(source, _settings):
        rows = [
            {"name": "A", "phone": "+79990000000", "email": "shared@example.com", "amount": 10},
            {"name": "B", "phone": "+79990000000", "email": "shared@example.com", "amount": 20},
        ]
        if source == "erp":
            return [{
                "full_name": "C",
                "contacts": {"phones": ["+79990000000"], "emails": ["shared@example.com"]},
                "balance": 30,
            }]
        return rows

    monkeypatch.setattr(service, "fetch_all", fake_fetch)
    result = build_result(Settings(api_token="token"))

    assert result == {
        "clients": [],
        "stats": {
            "crm_fetched": 2,
            "erp_fetched": 1,
            "records_dropped": 3,
            "duplicates_merged": 0,
            "unique_clients": 0,
        },
    }


def test_transitive_merge_latest_name_and_summed_amount():
    records = [
        record("crm", "Old", "10.25", ["+79110000001"], ["a@example.com"], "2024-01-01T00:00:00"),
        record("erp", "Middle", "20", ["+79110000002"], ["a@example.com"], "2024-02-01T00:00:00"),
        record("crm", "Newest", "3.75", ["+79110000002"], ["b@example.com"], "2024-03-01T00:00:00"),
    ]
    clients, merged, service_only_dropped = merge_records(records)
    assert len(clients) == 1
    assert merged == 2
    assert service_only_dropped == 0
    assert clients[0]["name"] == "Newest"
    assert clients[0]["amount"] == 34
    assert clients[0]["phones"] == ["+79110000001", "+79110000002"]
    assert clients[0]["emails"] == ["a@example.com", "b@example.com"]
    assert clients[0]["sources"] == ["crm", "erp"]


def test_build_result_counts_dropped_and_source_statistics(monkeypatch):
    import app.service as service

    def fake_fetch(source, _settings):
        if source == "crm":
            return [
                {"name": "CRM", "phone": "89123456789", "amount": 4},
                {"status": "spam", "phone": "89123456789", "amount": 200},
                {"name": "Empty", "phone": "bad"},
            ]
        return [{
            "full_name": "ERP",
            "contacts": {"phones": ["+7 912 345-67-89"], "emails": [" X@Example.com "]},
            "balance": 6,
            "changed": "2025-01-01T00:00:00Z",
        }]

    monkeypatch.setattr(service, "fetch_all", fake_fetch)
    result = build_result(Settings(api_token="token"))
    assert result["stats"] == {
        "crm_fetched": 3,
        "erp_fetched": 1,
        "records_dropped": 2,
        "duplicates_merged": 1,
        "unique_clients": 1,
    }
    assert result["clients"] == [{
        "name": "ERP",
        "phones": ["+79123456789"],
        "emails": ["x@example.com"],
        "amount": 10,
        "sources": ["crm", "erp"],
    }]
    assert set(result) == {"clients", "stats"}


def test_fetch_all_requests_every_page_with_auth_header():
    class Response:
        def __init__(self, page):
            self.page = page

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": [{"page": self.page}], "total_pages": 3}

    class Session:
        def __init__(self):
            self.calls = []

        def get(self, url, *, params, headers, timeout):
            self.calls.append((url, params["page"], headers, timeout))
            return Response(params["page"])

    session = Session()
    records = fetch_all("crm", Settings(api_token="secret"), session=session)
    assert [record["page"] for record in records] == [1, 2, 3]
    assert [call[1] for call in session.calls] == [1, 2, 3]
    assert all(call[2] == {"X-Auth-Token": "secret"} for call in session.calls)
