"""Accounts: creation, search, filters, PATCH, DELETE, history, total funds."""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_create_account_normalizes_number(
    client: TestClient, seeded: dict[str, int]
) -> None:
    response = client.post(
        "/accounts", json={"client_id": seeded["taras"], "number": " ua00000009"}
    )

    assert response.status_code == 201
    assert response.json()["number"] == "UA00000009"
    assert response.json()["balance"] == "0.00"
    assert response.json()["account_type"] == "current"


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"client_id": 1, "number": "UA123"}, 422),
        ({"client_id": 0, "number": "UA00000009"}, 422),
        ({"client_id": 1, "number": "UA00000009", "initial_balance": "-1"}, 422),
        ({"client_id": 1, "number": "UA00000009", "account_type": "gold"}, 422),
        ({"client_id": 99, "number": "UA00000009"}, 404),
        ({"client_id": 1, "number": "UA00000001"}, 409),
    ],
    ids=[
        "bad-number",
        "bad-client-id",
        "negative",
        "bad-type",
        "missing-client",
        "duplicate",
    ],
)
def test_invalid_account(
    client: TestClient, seeded: dict[str, int], payload: dict[str, object], status: int
) -> None:
    assert client.post("/accounts", json=payload).status_code == status


def test_get_account_by_id(client: TestClient, seeded: dict[str, int]) -> None:
    body = client.get("/accounts/2").json()

    assert (body["number"], body["balance"], body["account_type"]) == (
        "UA00000002",
        "500.00",
        "savings",
    )
    assert client.get("/accounts/99").status_code == 404
    assert client.get("/accounts/abc").status_code == 422


def test_list_with_filters_sorting_and_pagination(
    client: TestClient, seeded: dict[str, int]
) -> None:
    first = client.get(
        "/accounts", params={"sort": "balance", "order": "desc", "size": 2}
    )
    second = client.get(
        "/accounts", params={"sort": "balance", "order": "desc", "size": 2, "page": 2}
    )
    filtered = client.get(
        "/accounts", params={"client_id": seeded["olena"], "min_balance": "600"}
    )

    assert [a["number"] for a in first.json()["items"]] == ["UA00000001", "UA00000002"]
    assert (first.json()["total"], first.json()["pages"]) == (3, 2)
    assert [a["number"] for a in second.json()["items"]] == ["UA00000003"]
    assert [a["number"] for a in filtered.json()["items"]] == ["UA00000001"]
    found = client.get("/accounts", params={"number": "ua0000000"}).json()
    assert found["total"] == 3
    assert client.get("/accounts", params={"sort": "owner"}).status_code == 422


def test_patch_account_type(client: TestClient, seeded: dict[str, int]) -> None:
    response = client.patch("/accounts/1", json={"account_type": "savings"})

    assert response.status_code == 200
    assert response.json()["account_type"] == "savings"
    assert client.patch("/accounts/1", json={"account_type": "gold"}).status_code == 422


def test_delete_account_requires_zero_balance(
    client: TestClient, seeded: dict[str, int]
) -> None:
    refused = client.delete("/accounts/1")

    assert refused.status_code == 400
    assert "still holds 1000.00" in refused.json()["error"]["message"]
    assert client.delete("/accounts/3").status_code == 204
    assert client.get("/accounts/3").status_code == 404


def test_total_funds(client: TestClient, seeded: dict[str, int]) -> None:
    assert client.get("/accounts/total").json() == {"total": "1500.00", "accounts": 3}


def test_history_with_limit(client: TestClient, seeded: dict[str, int]) -> None:
    client.post("/accounts/1/deposit", json={"amount": "10.00"})
    client.post("/accounts/1/withdraw", json={"amount": "5.00"})

    history = client.get("/accounts/1/transactions").json()
    last = client.get("/accounts/1/transactions", params={"limit": 1}).json()

    assert [t["kind"] for t in history] == ["withdraw", "deposit", "deposit"]
    assert last == history[:1]
    assert last[0]["balance_after"] == "1005.00"
