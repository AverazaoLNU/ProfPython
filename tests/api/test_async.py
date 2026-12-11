"""Asynchronous part: AsyncClient, Task + gather, Semaphore, timeout, retry.

The external service is replaced by httpx.MockTransport (no network); the
waiting function of the retry is injected, so the tests do not sleep.
"""

import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI

from bank_api.external_api import BankApiClient, RequestFailedError

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def account(account_id: int) -> dict[str, object]:
    return {"id": account_id, "number": f"UA{account_id:08d}", "balance": "10.00"}


class FakeBankService:
    """Mock of the remote API with scripted failures and a concurrency counter."""

    def __init__(
        self, failures: dict[str, list[object]] | None = None, delay: float = 0.0
    ):
        self.failures = failures or {}
        self.delay = delay
        self.calls: list[str] = []
        self.active = 0
        self.peak = 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(path)
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
            scripted = self.failures.get(path)
            if scripted:
                outcome = scripted.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return httpx.Response(int(outcome))  # type: ignore[call-overload]
            account_id = int(path.split("/")[2])
            if account_id == 404:
                return httpx.Response(404, json={"error": {"code": "not_found"}})
            if path.endswith("/transactions"):
                return httpx.Response(200, json=[{"id": 1, "kind": "deposit"}])
            return httpx.Response(200, json=account(account_id))
        finally:
            self.active -= 1


def make_client(
    service: FakeBankService, **options: object
) -> tuple[BankApiClient, list[float]]:
    pauses: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        pauses.append(seconds)

    http = httpx.AsyncClient(
        transport=httpx.MockTransport(service), base_url="http://bank"
    )
    api = BankApiClient(http, sleep=fake_sleep, **options)  # type: ignore[arg-type]
    return api, pauses


async def test_api_through_async_client(async_client: httpx.AsyncClient) -> None:
    created = await async_client.post("/clients", json={"name": "Olena"})
    account_created = await async_client.post(
        "/accounts",
        json={
            "client_id": created.json()["id"],
            "number": "UA00000001",
            "initial_balance": "100.00",
        },
    )
    balance = await async_client.get(f"/accounts/{account_created.json()['id']}")

    assert (created.status_code, account_created.status_code) == (201, 201)
    assert balance.json()["balance"] == "100.00"


async def test_gather_keeps_order_and_semaphore_limits_concurrency() -> None:
    service = FakeBankService(delay=0.01)
    api, _ = make_client(service, max_concurrency=2)

    snapshots = await api.snapshots(list(range(1, 11)), history=True)

    assert [s.account_id for s in snapshots] == list(range(1, 11))
    assert all(s.account and s.transactions for s in snapshots)
    assert len(service.calls) == 20  # balance + history for each account
    assert service.peak == 2 == api.peak  # never more than the Semaphore allows


async def test_concurrency_is_faster_than_sequential() -> None:
    service = FakeBankService(delay=0.05)
    api, _ = make_client(service, max_concurrency=10)
    loop = asyncio.get_running_loop()

    start = loop.time()
    await api.snapshots(list(range(1, 11)), history=False)
    parallel = loop.time() - start

    assert parallel < 0.05 * 10 / 2  # ten 50 ms requests took far less than 500 ms


async def test_retry_with_exponential_backoff() -> None:
    service = FakeBankService({"/accounts/1": [503, httpx.ConnectError("refused")]})
    api, pauses = make_client(service, retries=3, backoff=0.2)

    data, attempts = await api.get_json("/accounts/1")

    assert data["number"] == "UA00000001"
    assert attempts == 3
    assert pauses == [0.2, 0.4]  # 0.2 * 2**0, 0.2 * 2**1


async def test_all_attempts_fail() -> None:
    service = FakeBankService({"/accounts/1": [500, 502, 503, 200]})
    api, pauses = make_client(service, retries=3)

    with pytest.raises(RequestFailedError, match="HTTP 503") as info:
        await api.get_json("/accounts/1")

    assert info.value.attempts == 3
    assert len(service.calls) == 3
    assert len(pauses) == 2


async def test_client_error_is_not_retried() -> None:
    service = FakeBankService()
    api, pauses = make_client(service)

    snapshot = await api.snapshot(404, history=True, limit=5)

    assert snapshot.error == "HTTP 404"
    assert pauses == []
    assert len(service.calls) == 2  # balance and history, one attempt each


async def test_timeout_of_one_request_is_retried() -> None:
    service = FakeBankService({"/accounts/5": [httpx.ReadTimeout("slow")] * 3})
    api, _ = make_client(service, retries=3)

    snapshot = await api.snapshot(5, history=False, limit=1)

    assert snapshot.error is not None and "timeout (ReadTimeout)" in snapshot.error
    assert snapshot.attempts == 3


async def test_real_timeout_of_httpx_client() -> None:
    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, json={})

    # MockTransport ignores httpx timeouts, so the limit is applied by wait_for
    http = httpx.AsyncClient(
        transport=httpx.MockTransport(slow), base_url="http://bank"
    )
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(http.get("/accounts/1"), timeout=0.05)
    await http.aclose()


async def test_batch_endpoint(async_client: httpx.AsyncClient) -> None:
    await async_client.post("/clients", json={"name": "Olena"})
    for number, initial in (("UA00000001", "100.00"), ("UA00000002", "50.00")):
        await async_client.post(
            "/accounts",
            json={"client_id": 1, "number": number, "initial_balance": initial},
        )

    response = await async_client.post(
        "/accounts/batch", json={"account_ids": [1, 2, 77], "history_limit": 1}
    )

    body = response.json()
    assert response.status_code == 200
    assert (body["succeeded"], body["failed"]) == (2, 1)
    assert [i["balance"] for i in body["items"]] == ["100.00", "50.00", None]
    assert body["items"][2]["error"] == "HTTP 404"
    assert body["items"][0]["transactions"][0]["kind"] == "deposit"


async def test_batch_timeout_returns_504(
    app: FastAPI, async_client: httpx.AsyncClient
) -> None:
    async def hanging(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(200, json={})

    app.state.settings = app.state.settings.__class__(
        database_url=app.state.settings.database_url, batch_timeout=0.1
    )
    app.state.http = httpx.AsyncClient(
        transport=httpx.MockTransport(hanging), base_url="http://x"
    )

    response = await async_client.post("/accounts/batch", json={"account_ids": [1]})

    assert response.status_code == 504
    assert response.json() == {"detail": "Batch operation timed out"}
    await app.state.http.aclose()


async def test_batch_validation(async_client: httpx.AsyncClient) -> None:
    empty = await async_client.post("/accounts/batch", json={"account_ids": []})
    too_many = await async_client.post(
        "/accounts/batch", json={"account_ids": list(range(51))}
    )

    assert (empty.status_code, too_many.status_code) == (422, 422)
    assert json.loads(empty.text)["detail"][0]["type"] == "too_short"
