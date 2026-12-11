"""Asynchronous HTTP client of the bank API (variant 4: balances and history of
several accounts concurrently, limited by a Semaphore, with timeout and retry).
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx

logger = logging.getLogger(__name__)
T = TypeVar("T")

RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class RequestFailedError(Exception):
    """All attempts of one request failed."""

    def __init__(self, message: str, attempts: int) -> None:
        super().__init__(message)
        self.attempts = attempts


@dataclass
class Snapshot:
    account_id: int
    account: dict[str, Any] | None = None
    transactions: list[dict[str, Any]] | None = None
    error: str | None = None
    attempts: int = 0


@dataclass
class BankApiClient:
    """Wraps one shared httpx.AsyncClient (connection pool is reused)."""

    client: httpx.AsyncClient
    max_concurrency: int = 5
    retries: int = 3
    backoff: float = 0.2
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    semaphore: asyncio.Semaphore = field(init=False)
    active: int = field(default=0, init=False)
    peak: int = field(default=0, init=False)  # the highest number of parallel requests

    def __post_init__(self) -> None:
        self.semaphore = asyncio.Semaphore(self.max_concurrency)

    async def get_json(
        self, url: str, params: dict[str, Any] | None = None
    ) -> tuple[Any, int]:
        """GET with Semaphore, timeout (set on the client) and retry with
        exponential backoff: 0.2 s, 0.4 s, 0.8 s ... Returns (json, attempts)."""
        last_error = "no attempt"
        for attempt in range(1, self.retries + 1):
            async with self.semaphore:  # at most max_concurrency requests at once
                self.active += 1
                self.peak = max(self.peak, self.active)
                try:
                    response = await self.client.get(url, params=params)
                except httpx.TimeoutException as error:
                    last_error = f"timeout ({type(error).__name__})"
                except httpx.TransportError as error:
                    last_error = f"connection error ({type(error).__name__})"
                else:
                    if response.status_code not in RETRYABLE_STATUS:
                        response.raise_for_status()  # 4xx: retrying will not help
                        return response.json(), attempt
                    last_error = f"HTTP {response.status_code}"
                finally:
                    self.active -= 1
            if attempt < self.retries:
                delay = self.backoff * 2 ** (attempt - 1)
                logger.warning(
                    "GET %s failed (%s), retry in %.2f s", url, last_error, delay
                )
                await self.sleep(delay)  # waiting outside the semaphore
        raise RequestFailedError(f"GET {url}: {last_error}", self.retries)

    async def snapshot(self, account_id: int, *, history: bool, limit: int) -> Snapshot:
        """Balance and history of one account: two requests at the same time."""
        result = Snapshot(account_id)
        requests = [self.get_json(f"/accounts/{account_id}")]
        if history:
            requests.append(
                self.get_json(f"/accounts/{account_id}/transactions", {"limit": limit})
            )
        outcomes = await asyncio.gather(*requests, return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, httpx.HTTPStatusError):
                result.error = f"HTTP {outcome.response.status_code}"
                result.attempts = max(result.attempts, 1)
            elif isinstance(outcome, RequestFailedError):
                result.error = str(outcome)
                result.attempts = max(result.attempts, outcome.attempts)
            elif isinstance(outcome, BaseException):
                raise outcome  # a programming error is not hidden
            else:
                data, attempts = outcome
                result.attempts = max(result.attempts, attempts)
                if isinstance(data, list):
                    result.transactions = data
                else:
                    result.account = data
        if result.error is not None:
            result.account = result.transactions = None
        return result

    async def snapshots(
        self, account_ids: list[int], *, history: bool = True, limit: int = 5
    ) -> list[Snapshot]:
        """All accounts concurrently: one Task per account + asyncio.gather."""
        tasks = [
            asyncio.create_task(self.snapshot(i, history=history, limit=limit))
            for i in account_ids
        ]
        return list(await asyncio.gather(*tasks))


async def timed(coroutine: Awaitable[T], timeout: float) -> tuple[T, float]:
    """asyncio.wait_for for the whole operation; returns (result, milliseconds)."""
    start = time.perf_counter()
    result = await asyncio.wait_for(coroutine, timeout)
    return result, (time.perf_counter() - start) * 1000
