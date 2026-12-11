"""FastAPI application: REST resources clients, accounts, transactions, transfers.

Database endpoints are plain `def`: SQLAlchemy and SQLite are synchronous, so
FastAPI runs them in its thread pool and the event loop is never blocked.
Network-bound endpoints are `async def`.
"""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Annotated, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse

from bank_api import __version__
from bank_api.config import Settings
from bank_api.external_api import BankApiClient, timed
from bank_api.schemas import (
    AccountCreate,
    AccountPage,
    AccountRead,
    AccountUpdate,
    BatchItem,
    BatchRequest,
    BatchResult,
    ClientCreate,
    ClientRead,
    ClientUpdate,
    ErrorResponse,
    MoneyOperation,
    OperationResult,
    TotalFunds,
    TransactionRead,
    TransferCreate,
    TransferRead,
)
from bank_api.services import BankApiService
from bank_db.database import make_engine, make_session_factory
from bank_db.exceptions import (
    BankDbError,
    DuplicateError,
    InsufficientFundsError,
    InvalidDataError,
    NotFoundError,
)
from bank_db.migrations import upgrade
from bank_db.models import Account

ERRORS: dict[type[BankDbError], tuple[int, str]] = {
    NotFoundError: (status.HTTP_404_NOT_FOUND, "not_found"),
    DuplicateError: (status.HTTP_409_CONFLICT, "duplicate"),
    InsufficientFundsError: (status.HTTP_409_CONFLICT, "insufficient_funds"),
    InvalidDataError: (status.HTTP_400_BAD_REQUEST, "invalid_data"),
}
ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    404: {"model": ErrorResponse, "description": "Resource not found"},
    409: {"model": ErrorResponse, "description": "Conflict with the current state"},
    400: {"model": ErrorResponse, "description": "Business rule violated"},
}


def create_app(settings: Settings | None = None, *, migrate: bool = True) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # start-up: database (migrations) and ONE shared AsyncClient
        if migrate:
            upgrade(settings.database_url)
        engine = make_engine(settings.database_url)
        app.state.service = BankApiService(make_session_factory(engine))
        transport = None if settings.self_url else httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            base_url=settings.self_url or "http://bank-api.internal",
            transport=transport,
            timeout=httpx.Timeout(settings.http_timeout),
        ) as client:
            app.state.http = client
            yield
        # shutdown: the client is closed by `async with`, the pool is released here
        engine.dispose()

    app = FastAPI(
        title="Bank Accounts API",
        version=__version__,
        description=(
            "Laboratory work 8, variant 4: clients, accounts, transactions and "
            'transfers. Amounts are decimal strings with two places, e.g. "250.00".'
        ),
        lifespan=lifespan,
        openapi_tags=[
            {"name": "clients", "description": "Clients of the bank (CRUD)"},
            {"name": "accounts", "description": "Accounts, balance, history"},
            {"name": "operations", "description": "Deposit, withdraw, transfer"},
            {"name": "async", "description": "Concurrent requests via HTTPX"},
        ],
    )
    app.state.settings = settings

    @app.exception_handler(BankDbError)
    async def domain_error(request: Request, error: BankDbError) -> JSONResponse:
        code, name = next(
            (value for kind, value in ERRORS.items() if isinstance(error, kind)),
            (status.HTTP_400_BAD_REQUEST, "error"),
        )
        return JSONResponse(
            status_code=code, content={"error": {"code": name, "message": str(error)}}
        )

    register_routes(app)
    return app


def get_service(request: Request) -> BankApiService:
    """Dependency injection: the service created at start-up."""
    service: BankApiService = request.app.state.service
    return service


Service = Annotated[BankApiService, Depends(get_service)]


def result(account: Account) -> OperationResult:
    return OperationResult(
        account_id=account.id, number=account.number, balance=account.balance
    )


def register_routes(app: FastAPI) -> None:
    # ---------------- clients ----------------
    @app.post(
        "/clients",
        response_model=ClientRead,
        status_code=201,
        tags=["clients"],
        responses=ERROR_RESPONSES,
    )
    def create_client(data: ClientCreate, service: Service) -> object:
        return service.create_client(data.name, data.email)

    @app.get("/clients", response_model=list[ClientRead], tags=["clients"])
    def list_clients(
        service: Service,
        name: Annotated[
            str | None, Query(max_length=100, description="part of the name")
        ] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> object:
        return service.list_clients(name, limit, offset)

    @app.get(
        "/clients/{client_id}",
        response_model=ClientRead,
        tags=["clients"],
        responses=ERROR_RESPONSES,
    )
    def get_client(client_id: int, service: Service) -> object:
        return service.get_client(client_id)

    @app.patch(
        "/clients/{client_id}",
        response_model=ClientRead,
        tags=["clients"],
        responses=ERROR_RESPONSES,
    )
    def update_client(client_id: int, data: ClientUpdate, service: Service) -> object:
        return service.update_client(client_id, data.name, data.email)

    @app.delete(
        "/clients/{client_id}",
        status_code=204,
        tags=["clients"],
        responses=ERROR_RESPONSES,
    )
    def delete_client(client_id: int, service: Service) -> Response:
        service.delete_client(client_id)
        return Response(status_code=204)

    # ---------------- accounts ----------------
    @app.post(
        "/accounts",
        response_model=AccountRead,
        status_code=201,
        tags=["accounts"],
        responses=ERROR_RESPONSES,
    )
    def create_account(data: AccountCreate, service: Service) -> object:
        return service.create_account(
            data.client_id, data.number, data.initial_balance, data.account_type
        )

    @app.get("/accounts", response_model=AccountPage, tags=["accounts"])
    def list_accounts(
        service: Service,
        client_id: Annotated[int | None, Query(gt=0)] = None,
        account_type: Literal["current", "savings"] | None = None,
        min_balance: Annotated[Decimal | None, Query(ge=0)] = None,
        number: Annotated[
            str | None, Query(max_length=10, description="number prefix")
        ] = None,
        sort: Literal["id", "number", "balance", "created_at"] = "id",
        order: Literal["asc", "desc"] = "asc",
        page: Annotated[int, Query(ge=1)] = 1,
        size: Annotated[int, Query(ge=1, le=100)] = 10,
    ) -> AccountPage:
        found = service.list_accounts(
            client_id=client_id,
            account_type=account_type,
            min_balance=min_balance,
            number_prefix=number,
            order_by="balance_cents" if sort == "balance" else sort,
            descending=order == "desc",
            page=page,
            size=size,
        )
        return AccountPage(
            items=[AccountRead.model_validate(a) for a in found.items],
            total=found.total,
            page=found.page,
            size=found.size,
            pages=found.pages,
        )

    @app.get("/accounts/total", response_model=TotalFunds, tags=["accounts"])
    def total_funds(service: Service) -> TotalFunds:
        total, count = service.total_funds()
        return TotalFunds(total=total, accounts=count)

    @app.get(
        "/accounts/{account_id}",
        response_model=AccountRead,
        tags=["accounts"],
        responses=ERROR_RESPONSES,
    )
    def get_account(account_id: int, service: Service) -> object:
        return service.get_account(account_id)

    @app.patch(
        "/accounts/{account_id}",
        response_model=AccountRead,
        tags=["accounts"],
        responses=ERROR_RESPONSES,
    )
    def update_account(
        account_id: int, data: AccountUpdate, service: Service
    ) -> object:
        return service.update_account(account_id, data.account_type)

    @app.delete(
        "/accounts/{account_id}",
        status_code=204,
        tags=["accounts"],
        responses=ERROR_RESPONSES,
    )
    def delete_account(account_id: int, service: Service) -> Response:
        service.delete_account(account_id)
        return Response(status_code=204)

    @app.get(
        "/accounts/{account_id}/transactions",
        response_model=list[TransactionRead],
        tags=["accounts"],
        responses=ERROR_RESPONSES,
    )
    def account_history(
        account_id: int,
        service: Service,
        limit: Annotated[int | None, Query(ge=1, le=100)] = None,
    ) -> object:
        return service.history(account_id, limit)

    # ---------------- operations ----------------
    @app.post(
        "/accounts/{account_id}/deposit",
        response_model=OperationResult,
        tags=["operations"],
        responses=ERROR_RESPONSES,
    )
    def deposit(
        account_id: int, data: MoneyOperation, service: Service
    ) -> OperationResult:
        return result(service.deposit(account_id, data.amount))

    @app.post(
        "/accounts/{account_id}/withdraw",
        response_model=OperationResult,
        tags=["operations"],
        responses=ERROR_RESPONSES,
    )
    def withdraw(
        account_id: int, data: MoneyOperation, service: Service
    ) -> OperationResult:
        return result(service.withdraw(account_id, data.amount))

    @app.post(
        "/transfers",
        response_model=TransferRead,
        status_code=201,
        tags=["operations"],
        responses=ERROR_RESPONSES,
    )
    def transfer(data: TransferCreate, service: Service) -> TransferRead:
        source, target = service.transfer(data.source_id, data.target_id, data.amount)
        return TransferRead(
            source=result(source), target=result(target), amount=data.amount
        )

    # ---------------- asynchronous ----------------
    @app.get("/health", tags=["async"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.post(
        "/accounts/batch",
        response_model=BatchResult,
        tags=["async"],
        responses={504: {"model": ErrorResponse, "description": "Batch timed out"}},
    )
    async def batch(data: BatchRequest, request: Request) -> BatchResult:
        """Balances and history of several accounts fetched concurrently through
        HTTPX (Semaphore + timeout + retry with exponential backoff)."""
        settings: Settings = request.app.state.settings
        client = BankApiClient(
            request.app.state.http,
            max_concurrency=settings.max_concurrency,
            retries=settings.retries,
            backoff=settings.backoff,
        )
        start = time.perf_counter()
        try:
            snapshots, _ = await timed(
                client.snapshots(
                    data.account_ids,
                    history=data.include_history,
                    limit=data.history_limit,
                ),
                settings.batch_timeout,
            )
        except TimeoutError as error:
            raise HTTPException(
                status_code=504, detail="Batch operation timed out"
            ) from error
        items = [
            BatchItem(
                account_id=s.account_id,
                number=s.account["number"] if s.account else None,
                balance=Decimal(s.account["balance"]) if s.account else None,
                transactions=(
                    [TransactionRead.model_validate(t) for t in s.transactions]
                    if s.transactions is not None
                    else None
                ),
                error=s.error,
                attempts=s.attempts,
            )
            for s in snapshots
        ]
        failed = sum(item.error is not None for item in items)
        return BatchResult(
            items=items,
            succeeded=len(items) - failed,
            failed=failed,
            elapsed_ms=round((time.perf_counter() - start) * 1000, 1),
        )


app = create_app()
