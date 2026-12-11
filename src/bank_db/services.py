"""Service layer: business operations of lab 1 on top of the database.

Every public method is one Unit of Work: it commits only after all its steps
succeeded; any exception leaves the database exactly as it was.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from bank_db.exceptions import (
    BankDbError,
    DuplicateError,
    InsufficientFundsError,
    InvalidDataError,
    NotFoundError,
)
from bank_db.models import (
    Account,
    AccountType,
    Client,
    Transaction,
    TransactionKind,
    to_cents,
)
from bank_db.repositories import TypeStatistics
from bank_db.unit_of_work import UnitOfWork
from bank_manager.config import MAX_OPERATION_AMOUNT
from bank_manager.models import is_valid_account_number

MAX_NAME_LENGTH = 100


def parse_amount(value: Decimal | str | int) -> Decimal:
    """Amount of one operation: a number with at most 2 decimals in (0; limit]."""
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation as error:
        raise InvalidDataError(f"'{value}' is not a number") from error
    if not amount.is_finite() or amount <= 0:
        raise InvalidDataError("amount must be a positive number")
    if amount > MAX_OPERATION_AMOUNT:  # checked before quantize (lesson of lab 1)
        raise InvalidDataError(f"amount exceeds the limit {MAX_OPERATION_AMOUNT}")
    if amount != amount.quantize(Decimal("0.01")):
        raise InvalidDataError("amount has more than two decimal places")
    return amount.quantize(Decimal("0.01"))


def check_number(number: str) -> str:
    normalized = number.strip().upper()
    if not is_valid_account_number(normalized):
        raise InvalidDataError(
            f"invalid account number {number!r}: expected UA + 8 digits"
        )
    return normalized


def translate_integrity_error(error: IntegrityError) -> BankDbError:
    """Database constraint -> domain error (the original stays in __cause__)."""
    message = str(error.orig)
    if "UNIQUE" in message:
        return DuplicateError(f"already exists: {message.split(':')[-1].strip()}")
    if "non_negative_balance" in message:
        return InsufficientFundsError("balance cannot become negative")
    if "FOREIGN KEY" in message:
        return NotFoundError("referenced row does not exist")
    return InvalidDataError(f"constraint violated: {message}")


class BankDbService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    @contextmanager
    def _work(self) -> Iterator[UnitOfWork]:
        try:
            with UnitOfWork(self._factory) as uow:
                yield uow
        except IntegrityError as error:
            raise translate_integrity_error(error) from error

    # ---------- clients: CRUD ----------
    def create_client(self, name: str, email: str | None = None) -> Client:
        name = " ".join(name.split())
        if not name or len(name) > MAX_NAME_LENGTH:
            raise InvalidDataError("client name must contain 1-100 characters")
        with self._work() as uow:
            client = uow.clients.add(Client(name=name, email=email))
            uow.commit()
            return client

    def get_client(self, client_id: int) -> Client:
        with self._work() as uow:
            client = uow.clients.get(client_id)
            if client is None:
                raise NotFoundError(f"client {client_id} not found")
            return client

    def update_client(
        self, client_id: int, *, name: str | None = None, email: str | None = None
    ) -> Client:
        with self._work() as uow:
            client = uow.clients.get(client_id)
            if client is None:
                raise NotFoundError(f"client {client_id} not found")
            if name is not None:
                client.name = " ".join(name.split()) or client.name
            if email is not None:
                client.email = email
            uow.session.flush()
            uow.commit()
            return client

    def delete_client(self, client_id: int) -> None:
        """Deletes the client with accounts and history (ON DELETE CASCADE)."""
        with self._work() as uow:
            client = uow.clients.get(client_id)
            if client is None:
                raise NotFoundError(f"client {client_id} not found")
            uow.clients.delete(client)
            uow.commit()

    # ---------- accounts: CRUD ----------
    def open_account(
        self,
        client_id: int,
        number: str,
        initial: Decimal | str = "0",
        account_type: str = AccountType.CURRENT,
    ) -> Account:
        number = check_number(number)
        opening = (
            Decimal(0)
            if str(initial).strip() in ("0", "0.00")
            else parse_amount(initial)
        )
        if account_type not in tuple(AccountType):
            raise InvalidDataError(f"unknown account type {account_type!r}")
        with self._work() as uow:
            if uow.clients.get(client_id) is None:
                raise NotFoundError(f"client {client_id} not found")
            account = uow.accounts.add(
                Account(
                    number=number,
                    client_id=client_id,
                    balance_cents=to_cents(opening),
                    account_type=str(account_type),
                )
            )
            if opening:
                self._record(uow, account, TransactionKind.DEPOSIT, opening)
            uow.commit()
            return account

    def find_account(self, number: str) -> Account | None:
        with self._work() as uow:
            return uow.accounts.get_by_number(check_number(number))

    def get_account(self, number: str) -> Account:
        account = self.find_account(number)
        if account is None:
            raise NotFoundError(f"account {number} not found")
        return account

    def change_account_type(self, number: str, account_type: str) -> Account:
        with self._work() as uow:
            account = self._load(uow, number)
            account.account_type = account_type
            uow.session.flush()  # CHECK constraint decides
            uow.commit()
            return account

    def close_account(self, number: str) -> None:
        with self._work() as uow:
            account = self._load(uow, number)
            if account.balance_cents:
                raise InvalidDataError(
                    f"account {account.number} still holds {account.balance}"
                )
            uow.accounts.delete(account)
            uow.commit()

    # ---------- operations of lab 1 ----------
    def deposit(self, number: str, amount: Decimal | str) -> Decimal:
        value = parse_amount(amount)
        with self._work() as uow:
            account = self._load(uow, number)
            account.balance_cents += to_cents(value)
            self._record(uow, account, TransactionKind.DEPOSIT, value)
            uow.commit()
            return account.balance

    def withdraw(self, number: str, amount: Decimal | str) -> Decimal:
        value = parse_amount(amount)
        with self._work() as uow:
            account = self._load(uow, number)
            if to_cents(value) > account.balance_cents:
                raise InsufficientFundsError(
                    f"{account.number}: balance {account.balance}, requested {value}"
                )
            account.balance_cents -= to_cents(value)
            self._record(uow, account, TransactionKind.WITHDRAW, value)
            uow.commit()
            return account.balance

    def balance(self, number: str) -> Decimal:
        return self.get_account(number).balance

    def total_funds(self) -> Decimal:
        with self._work() as uow:
            return uow.accounts.total_funds()

    def history(self, number: str, limit: int | None = None) -> list[Transaction]:
        with self._work() as uow:
            return uow.transactions.history(self._load(uow, number).id, limit=limit)

    def statistics(self) -> list[TypeStatistics]:
        with self._work() as uow:
            return uow.accounts.statistics_by_type()

    def transfer_money(self, source: str, target: str, amount: Decimal | str) -> None:
        """Atomic transfer: debit + credit + two history rows, or nothing at all."""
        value = parse_amount(amount)
        cents = to_cents(value)
        with self._work() as uow:
            src = self._load(uow, source)
            dst = self._load(uow, target)
            if src.id == dst.id:
                raise InvalidDataError("source and target must be different accounts")
            if cents > src.balance_cents:
                raise InsufficientFundsError(
                    f"{src.number}: balance {src.balance}, requested {value}"
                )
            src.balance_cents -= cents
            self._record(uow, src, TransactionKind.TRANSFER_OUT, value, dst.number)
            dst.balance_cents += cents
            self._record(uow, dst, TransactionKind.TRANSFER_IN, value, src.number)
            uow.commit()  # the only point where the changes become permanent

    # ---------- helpers ----------
    @staticmethod
    def _load(uow: UnitOfWork, number: str) -> Account:
        account = uow.accounts.get_by_number(check_number(number))
        if account is None:
            raise NotFoundError(f"account {number} not found")
        return account

    @staticmethod
    def _record(
        uow: UnitOfWork,
        account: Account,
        kind: TransactionKind,
        amount: Decimal,
        counterparty: str | None = None,
    ) -> Transaction:
        return uow.transactions.add(
            Transaction(
                account_id=account.id,
                kind=kind.value,
                amount_cents=to_cents(amount),
                balance_after_cents=account.balance_cents,
                counterparty=counterparty,
            )
        )
