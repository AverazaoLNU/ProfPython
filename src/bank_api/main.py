"""Command line: `bank-api` (server) and `bank-api client` (async HTTPX demo)."""

import argparse
import asyncio
import json
import sys
import time
from collections.abc import Sequence

import httpx

from bank_api.external_api import BankApiClient


async def client_demo(base_url: str, ids: list[int], concurrency: int) -> None:
    """Real HTTP over the network to a running server."""
    async with httpx.AsyncClient(base_url=base_url, timeout=httpx.Timeout(2.0)) as http:
        api = BankApiClient(http, max_concurrency=concurrency, retries=3, backoff=0.2)
        health, _ = await api.get_json("/health")
        print(f"GET /health -> {health}")
        start = time.perf_counter()
        snapshots = await api.snapshots(ids, history=True, limit=3)
        elapsed = (time.perf_counter() - start) * 1000
        for snap in snapshots:
            if snap.error:
                print(f"  account {snap.account_id}: ERROR {snap.error}")
                continue
            assert snap.account is not None and snap.transactions is not None
            kinds = ", ".join(f"{t['kind']} {t['amount']}" for t in snap.transactions)
            print(
                f"  account {snap.account_id}: {snap.account['number']} "
                f"balance {snap.account['balance']} | last: {kinds}"
            )
        print(
            f"{len(ids)} accounts, {2 * len(ids)} requests in {elapsed:.0f} ms, "
            f"at most {api.peak} at once (Semaphore {concurrency})"
        )
        batch = await http.post(
            "/accounts/batch", json={"account_ids": ids, "history_limit": 2}
        )
        body = batch.json()
        request_body = json.dumps({"account_ids": ids})
        print(f"POST /accounts/batch {request_body} -> {batch.status_code}")
        for item in body["items"]:
            history = len(item["transactions"] or [])
            fields = {k: item[k] for k in ("account_id", "balance", "error")}
            print(f"  {json.dumps(fields)} + {history} transactions")
        print(
            f"  succeeded={body['succeeded']} failed={body['failed']} "
            f"elapsed_ms={body['elapsed_ms']}"
        )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bank-api")
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="run the API with Uvicorn (default)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    client = sub.add_parser("client", help="concurrent requests to a running API")
    client.add_argument("--url", default="http://127.0.0.1:8000")
    client.add_argument("--ids", type=int, nargs="+", default=[1, 2, 3])
    client.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args(argv)
    if args.command == "client":
        asyncio.run(client_demo(args.url, args.ids, args.concurrency))
        return 0
    import uvicorn

    uvicorn.run(
        "bank_api.api:app",
        host=getattr(args, "host", "127.0.0.1"),
        port=getattr(args, "port", 8000),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
