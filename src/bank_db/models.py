"""ORM models: clients 1 -- * accounts 1 -- * transactions.

Money is stored as integer cents (SQLite has no exact DECIMAL type: a NUMERIC
column would be kept as a float); the models expose Decimal properties.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from bank_db.database import Base

CENT = Decimal("0.01")


def to_cents(amount: Decimal) -> int:
    return int((amount / CENT).to_integral_value())


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) * CENT).quantize(CENT)


class AccountType(StrEnum):
    CURRENT = "current"
    SAVINGS = "savings"


class TransactionKind(StrEnum):
    DEPOSIT = "deposit"
    WITHDRAW = "withdraw"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(120), unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp()
    )

    accounts: Mapped[list["Account"]] = relationship(
        back_populates="client",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Account.id",
    )

    def __repr__(self) -> str:
        return f"Client(id={self.id}, name={self.name!r})"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("balance_cents >= 0", name="non_negative_balance"),
        CheckConstraint("account_type IN ('current', 'savings')", name="account_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    number: Mapped[str] = mapped_column(String(10), unique=True)
    client_id: Mapped[int] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), index=True
    )
    balance_cents: Mapped[int] = mapped_column(Integer, default=0)
    # added by migration 0002 (variant 4: "add created_at or account_type")
    account_type: Mapped[str] = mapped_column(
        String(20), default=AccountType.CURRENT.value, server_default="current"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp()
    )

    client: Mapped[Client] = relationship(back_populates="accounts")
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="account",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Transaction.id",
    )

    @property
    def balance(self) -> Decimal:
        return from_cents(self.balance_cents)

    def __repr__(self) -> str:
        return f"Account({self.number!r}, balance={self.balance})"


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_cents > 0", name="positive_amount"),
        CheckConstraint(
            "kind IN ('deposit', 'withdraw', 'transfer_in', 'transfer_out')",
            name="kind",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    amount_cents: Mapped[int] = mapped_column(Integer)
    balance_after_cents: Mapped[int] = mapped_column(Integer)
    counterparty: Mapped[str | None] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.current_timestamp()
    )

    account: Mapped[Account] = relationship(back_populates="transactions")

    @property
    def amount(self) -> Decimal:
        return from_cents(self.amount_cents)

    @property
    def balance_after(self) -> Decimal:
        return from_cents(self.balance_after_cents)

    def __repr__(self) -> str:
        return f"Transaction({self.kind}, {self.amount})"
