"""Fixtures: the application on a separate test database, sync and async clients."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bank_api.api import create_app
from bank_api.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'api.db').as_posix()}",
        http_timeout=1.0,
        batch_timeout=5.0,
        retries=3,
        backoff=0.0,
        max_concurrency=3,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    """`with` runs the lifespan: migrations, engine, shared AsyncClient."""
    with TestClient(app) as test_client:
        yield test_client


@pytest_asyncio.fixture
async def async_client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """httpx.AsyncClient talking to the ASGI app directly (no network)."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


@pytest.fixture
def seeded(client: TestClient) -> dict[str, int]:
    """Client 1 with accounts 1 (1000.00, current) and 2 (500.00, savings),
    client 2 with account 3 (0.00)."""
    olena = client.post(
        "/clients", json={"name": "Olena Kovalenko", "email": "olena@example.com"}
    )
    taras = client.post("/clients", json={"name": "Taras Melnyk"})
    for body in (
        {"client_id": 1, "number": "UA00000001", "initial_balance": "1000.00"},
        {
            "client_id": 1,
            "number": "UA00000002",
            "initial_balance": "500.00",
            "account_type": "savings",
        },
        {"client_id": 2, "number": "UA00000003"},
    ):
        assert client.post("/accounts", json=body).status_code == 201
    return {"olena": olena.json()["id"], "taras": taras.json()["id"]}
