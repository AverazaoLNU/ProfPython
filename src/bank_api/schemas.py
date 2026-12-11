"""Pydantic schemas: what the API accepts (…Create/…Update) and returns (…Read)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)


def _normalize_number(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


Money = Annotated[
    Decimal,
    Field(
        gt=0,
        le=Decimal("1000000.00"),
        max_digits=9,
        decimal_places=2,
        examples=["250.00"],
    ),
]
AccountNumber = Annotated[
    str,
    BeforeValidator(_normalize_number),  # " ua00000001" -> "UA00000001", then pattern
    StringConstraints(pattern=r"^UA\d{8}$"),
    Field(examples=["UA00000001"]),
]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    ),
]
AccountType = Literal["current", "savings"]


class ApiModel(BaseModel):
    # extra="forbid": an unknown field is a client error, not silently ignored
    model_config = ConfigDict(extra="forbid")


# ---------- clients ----------
class ClientCreate(ApiModel):
    name: Name = Field(examples=["Olena Kovalenko"])
    email: Email | None = Field(default=None, examples=["olena@example.com"])


class ClientUpdate(ApiModel):
    """PATCH: only the fields that are sent are changed."""

    name: Name | None = None
    email: Email | None = None


class ClientRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str | None
    created_at: datetime


# ---------- accounts ----------
class AccountCreate(ApiModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "client_id": 1,
                    "number": "UA00000001",
                    "initial_balance": "12500.00",
                    "account_type": "current",
                }
            ]
        }
    )

    client_id: int = Field(gt=0, examples=[1])
    number: AccountNumber
    initial_balance: Decimal = Field(
        default=Decimal("0.00"), ge=0, le=Decimal("1000000.00"), decimal_places=2
    )
    account_type: AccountType = "current"


class AccountUpdate(ApiModel):
    account_type: AccountType


class AccountRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "examples": [
                {
                    "id": 1,
                    "number": "UA00000001",
                    "client_id": 1,
                    "balance": "14000.00",
                    "account_type": "current",
                    "created_at": "2026-12-11T18:56:26",
                }
            ]
        },
    )

    id: int
    number: str
    client_id: int
    balance: Decimal
    account_type: str
    created_at: datetime


class AccountPage(BaseModel):
    items: list[AccountRead]
    total: int
    page: int
    size: int
    pages: int


# ---------- operations ----------
class MoneyOperation(ApiModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"amount": "250.00"}]})

    amount: Money


class TransactionRead(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "examples": [
                {
                    "id": 7,
                    "kind": "transfer_in",
                    "amount": "5000.00",
                    "balance_after": "5550.50",
                    "counterparty": "UA00000002",
                    "created_at": "2026-12-11T18:56:26",
                }
            ]
        },
    )

    id: int
    kind: str
    amount: Decimal
    balance_after: Decimal
    counterparty: str | None
    created_at: datetime


class OperationResult(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"account_id": 3, "number": "UA00000003", "balance": "5550.50"}
            ]
        }
    )

    account_id: int
    number: str
    balance: Decimal


class TransferCreate(ApiModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"source_id": 2, "target_id": 3, "amount": "5000.00"}]
        }
    )

    source_id: int = Field(gt=0)
    target_id: int = Field(gt=0)
    amount: Money

    @model_validator(mode="after")
    def different_accounts(self) -> "TransferCreate":
        if self.source_id == self.target_id:
            raise ValueError("source_id and target_id must be different accounts")
        return self


class TransferRead(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "source": {
                        "account_id": 2,
                        "number": "UA00000002",
                        "balance": "35000.00",
                    },
                    "target": {
                        "account_id": 3,
                        "number": "UA00000003",
                        "balance": "5550.50",
                    },
                    "amount": "5000.00",
                }
            ]
        }
    )

    source: OperationResult
    target: OperationResult
    amount: Decimal


class TotalFunds(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"total": "54550.50", "accounts": 3}]}
    )

    total: Decimal
    accounts: int


# ---------- asynchronous batch ----------
class BatchRequest(ApiModel):
    account_ids: list[int] = Field(min_length=1, max_length=50, examples=[[1, 2, 3]])
    include_history: bool = True
    history_limit: int = Field(default=5, ge=1, le=100)


class BatchItem(BaseModel):
    account_id: int
    balance: Decimal | None = None
    number: str | None = None
    transactions: list[TransactionRead] | None = None
    error: str | None = None
    attempts: int = 1


class BatchResult(BaseModel):
    items: list[BatchItem]
    succeeded: int
    failed: int
    elapsed_ms: float


class ErrorBody(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    """Structured error: {"error": {"code": "...", "message": "..."}}."""

    error: ErrorBody
