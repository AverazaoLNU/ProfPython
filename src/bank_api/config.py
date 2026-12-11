"""Settings of the API and of the asynchronous HTTP client (environment variables)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Settings:
    database_url: str = "sqlite:///data/bank.db"
    # base URL the batch endpoint calls; empty = the same application in-process
    self_url: str = ""
    http_timeout: float = 2.0  # seconds for one HTTP request
    batch_timeout: float = 10.0  # seconds for the whole batch
    retries: int = 3  # attempts for one request
    backoff: float = 0.2  # first pause; doubled after every failed attempt
    max_concurrency: int = 5  # Semaphore: simultaneous requests

    @classmethod
    def from_env(cls) -> "Settings":
        env, default = os.environ, cls()
        return cls(
            database_url=env.get("BANK_DB_URL", default.database_url),
            self_url=env.get("BANK_API_SELF_URL", default.self_url),
            http_timeout=float(env.get("BANK_API_HTTP_TIMEOUT", default.http_timeout)),
            batch_timeout=float(
                env.get("BANK_API_BATCH_TIMEOUT", default.batch_timeout)
            ),
            retries=int(env.get("BANK_API_RETRIES", default.retries)),
            backoff=float(env.get("BANK_API_BACKOFF", default.backoff)),
            max_concurrency=int(
                env.get("BANK_API_CONCURRENCY", default.max_concurrency)
            ),
        )
