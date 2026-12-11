"""Application service of the API: identifiers of the REST resources -> lab 7 layer.

The REST API addresses accounts by id; the business operations of lab 7
(BankDbService) work with account numbers and keep every operation in one
database transaction, including the atomic transfer.
"""

from decimal import Decimal

from sqlalchemy.orm import Session, sessionmaker

from bank_db.exceptions import NotFoundError
from bank_db.models import Account, Client, Transaction
from bank_db.repositories import Page
from bank_db.services import BankDbService
from bank_db.unit_of_work import UnitOfWork


class BankApiService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory
        self.bank = BankDbService(session_factory)

    # ---------- clients ----------
    def create_client(self, name: str, email: str | None) -> Client:
        return self.bank.create_client(name, email)

    def get_client(self, client_id: int) -> Client:
        return self.bank.get_client(client_id)

    def list_clients(self, name: str | None, limit: int, offset: int) -> list[Client]:
        with UnitOfWork(self._factory) as uow:
            clients = uow.clients.search(name) if name else uow.clients.list()
            end = offset + limit
            return clients[offset:end]

    def update_client(
        self, client_id: int, name: str | None, email: str | None
    ) -> Client:
        return self.bank.update_client(client_id, name=name, email=email)

    def delete_client(self, client_id: int) -> None:
        self.bank.delete_client(client_id)

    # ---------- accounts ----------
    def create_account(
        self, client_id: int, number: str, initial: Decimal, account_type: str
    ) -> Account:
        return self.bank.open_account(client_id, number, f"{initial:.2f}", account_type)

    def get_account(self, account_id: int) -> Account:
        with UnitOfWork(self._factory) as uow:
            account = uow.accounts.get(account_id)
        if account is None:
            raise NotFoundError(f"account {account_id} not found")
        return account

    def list_accounts(self, **filters: object) -> Page[Account]:
        with UnitOfWork(self._factory) as uow:
            return uow.accounts.search(**filters)  # type: ignore[arg-type]

    def update_account(self, account_id: int, account_type: str) -> Account:
        number = self.get_account(account_id).number
        return self.bank.change_account_type(number, account_type)

    def delete_account(self, account_id: int) -> None:
        self.bank.close_account(self.get_account(account_id).number)

    def history(self, account_id: int, limit: int | None) -> list[Transaction]:
        return self.bank.history(self.get_account(account_id).number, limit)

    # ---------- operations of lab 1 ----------
    def deposit(self, account_id: int, amount: Decimal) -> Account:
        account = self.get_account(account_id)
        self.bank.deposit(account.number, amount)
        return self.get_account(account_id)

    def withdraw(self, account_id: int, amount: Decimal) -> Account:
        account = self.get_account(account_id)
        self.bank.withdraw(account.number, amount)
        return self.get_account(account_id)

    def transfer(
        self, source_id: int, target_id: int, amount: Decimal
    ) -> tuple[Account, Account]:
        source = self.get_account(source_id)
        target = self.get_account(target_id)
        self.bank.transfer_money(
            source.number, target.number, amount
        )  # one transaction
        return self.get_account(source_id), self.get_account(target_id)

    def total_funds(self) -> tuple[Decimal, int]:
        with UnitOfWork(self._factory) as uow:
            return uow.accounts.total_funds(), uow.accounts.count()
