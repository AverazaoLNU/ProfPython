"""Deposit, withdraw, transfer: business rules over HTTP."""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_deposit_and_withdraw(client: TestClient, seeded: dict[str, int]) -> None:
    deposit = client.post("/accounts/1/deposit", json={"amount": "250.50"})
    withdraw = client.post("/accounts/1/withdraw", json={"amount": "50.50"})

    assert deposit.status_code == 200
    assert deposit.json() == {
        "account_id": 1,
        "number": "UA00000001",
        "balance": "1250.50",
    }
    assert withdraw.json()["balance"] == "1200.00"


def test_negative_balance_is_refused_with_409(
    client: TestClient, seeded: dict[str, int]
) -> None:
    response = client.post("/accounts/2/withdraw", json={"amount": "500.01"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "insufficient_funds"
    assert client.get("/accounts/2").json()["balance"] == "500.00"


@pytest.mark.parametrize(
    "amount",
    ["0", "-1", "0.001", "1000000.01", "abc", None],
    ids=["zero", "negative", "3-decimals", "over-limit", "text", "null"],
)
def test_invalid_amount_is_422(
    client: TestClient, seeded: dict[str, int], amount: str | None
) -> None:
    assert (
        client.post("/accounts/1/deposit", json={"amount": amount}).status_code == 422
    )


def test_operation_on_missing_account_is_404(client: TestClient) -> None:
    assert (
        client.post("/accounts/7/deposit", json={"amount": "1.00"}).status_code == 404
    )


def test_transfer(client: TestClient, seeded: dict[str, int]) -> None:
    response = client.post(
        "/transfers", json={"source_id": 1, "target_id": 3, "amount": "400.00"}
    )

    assert response.status_code == 201
    assert response.json() == {
        "source": {"account_id": 1, "number": "UA00000001", "balance": "600.00"},
        "target": {"account_id": 3, "number": "UA00000003", "balance": "400.00"},
        "amount": "400.00",
    }
    assert client.get("/accounts/total").json()["total"] == "1500.00"
    assert (
        client.get("/accounts/3/transactions").json()[0]["counterparty"] == "UA00000001"
    )


def test_failed_transfer_changes_nothing(
    client: TestClient, seeded: dict[str, int]
) -> None:
    history_before = len(client.get("/accounts/2/transactions").json())

    response = client.post(
        "/transfers", json={"source_id": 2, "target_id": 1, "amount": "500.01"}
    )

    assert response.status_code == 409
    assert client.get("/accounts/2").json()["balance"] == "500.00"
    assert client.get("/accounts/1").json()["balance"] == "1000.00"
    assert len(client.get("/accounts/2/transactions").json()) == history_before


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"source_id": 1, "target_id": 1, "amount": "1.00"}, 422),
        ({"source_id": 1, "target_id": 99, "amount": "1.00"}, 404),
        ({"source_id": 1, "amount": "1.00"}, 422),
    ],
    ids=["same-account", "missing-target", "missing-field"],
)
def test_invalid_transfer(
    client: TestClient, seeded: dict[str, int], payload: dict[str, object], status: int
) -> None:
    assert client.post("/transfers", json=payload).status_code == status
