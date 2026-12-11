"""POST/GET/PATCH/DELETE /clients."""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_create_client_returns_201_and_body(client: TestClient) -> None:
    response = client.post(
        "/clients", json={"name": "  Iryna  Bondar ", "email": "i@ex.com"}
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert (body["name"], body["email"]) == ("Iryna Bondar", "i@ex.com")
    assert "created_at" in body


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": ""},
        {"name": "x" * 101},
        {"name": "Ok", "email": "not-an-email"},
        {"name": "Ok", "role": "admin"},
    ],
    ids=["missing-name", "empty-name", "too-long", "bad-email", "extra-field"],
)
def test_invalid_client_is_422(client: TestClient, payload: dict[str, str]) -> None:
    response = client.post("/clients", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][0] == "body"


def test_get_and_list_clients_with_query_parameters(
    client: TestClient, seeded: dict[str, int]
) -> None:
    assert client.get(f"/clients/{seeded['taras']}").json()["name"] == "Taras Melnyk"
    assert [
        c["name"] for c in client.get("/clients", params={"name": "mel"}).json()
    ] == ["Taras Melnyk"]
    assert len(client.get("/clients", params={"limit": 1}).json()) == 1
    assert client.get("/clients", params={"limit": 0}).status_code == 422


def test_missing_client_has_structured_404(client: TestClient) -> None:
    response = client.get("/clients/99")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "client 99 not found"}
    }


def test_patch_changes_only_sent_fields(
    client: TestClient, seeded: dict[str, int]
) -> None:
    response = client.patch(
        f"/clients/{seeded['olena']}", json={"email": "new@example.com"}
    )

    assert response.status_code == 200
    assert response.json()["email"] == "new@example.com"
    assert response.json()["name"] == "Olena Kovalenko"


def test_duplicate_email_is_409(client: TestClient, seeded: dict[str, int]) -> None:
    response = client.post(
        "/clients", json={"name": "Copy", "email": "olena@example.com"}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "duplicate"


def test_delete_client_cascades(client: TestClient, seeded: dict[str, int]) -> None:
    response = client.delete(f"/clients/{seeded['olena']}")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/clients/{seeded['olena']}").status_code == 404
    assert client.get("/accounts/1").status_code == 404
    assert client.delete(f"/clients/{seeded['olena']}").status_code == 404
