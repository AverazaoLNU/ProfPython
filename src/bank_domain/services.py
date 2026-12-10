"""Application service layer: use cases of the bank built on domain objects."""

import logging
from collections.abc import Iterable
from typing import Any

from bank_domain.exceptions import DomainError
from bank_domain.factory import create_account
from bank_domain.generics import Result
from bank_domain.models import Account, Customer, SavingsAccount, Transaction
from bank_domain.protocols import Clock, Notifier
from bank_domain.repositories import Repository
from bank_domain.value_objects import AccountNumber, Money

LOW_BALANCE = Money.of("1000")

logger = logging.getLogger(__name__)


class BankService:
    """Coordinates repositories, notifications and time.

    All dependencies are injected through the constructor (Dependency
    Injection). The service depends on abstractions - Repository (ABC),
    Notifier and Clock (Protocol) - not on concrete classes (DIP), so tests
    can pass in-memory or fake implementations.
    """

    def __init__(
        self,
        accounts: Repository[str, Account],
        customers: Repository[int, Customer],
        notifier: Notifier,
        clock: Clock,
        low_balance: Money = LOW_BALANCE,
    ) -> None:
        self._accounts = accounts
        self._customers = customers
        self._notifier = notifier
        self._clock = clock
        self._low_balance = low_balance

    # ----- customers and accounts -----
    def register_customer(self, customer: Customer) -> Customer:
        self._customers.add(customer)
        return customer

    def open_account(
        self, kind: str, number: str, customer_id: int, opening: Money, **options: Any
    ) -> Account:
        owner = self._customers.get(customer_id)
        account = create_account(kind, AccountNumber(number), owner, opening, **options)
        self._accounts.add(account)
        self._notify(owner, f"{account.kind} account {account.number} opened")
        return account

    def get_account(self, number: str) -> Account:
        """Account by number; EntityNotFoundError if there is none."""
        return self._get(number)

    def find_account(self, number: str) -> Account | None:
        """Variant 4: search an account by number (None if absent)."""
        return self._accounts.find(AccountNumber(number).value)

    def accounts_of(self, customer_id: int) -> list[Account]:
        return self._accounts.filter(lambda account: account.owner.id == customer_id)

    # ----- operations -----
    def deposit(self, number: str, amount: Money) -> Transaction:
        account = self._get(number)
        transaction = account.deposit(amount, self._clock.now())
        self._notify(account.owner, f"+{amount} on {account.number}")
        return transaction

    def withdraw(self, number: str, amount: Money) -> list[Transaction]:
        """Variant 4: withdrawal that never makes the balance negative."""
        account = self._get(number)
        transactions = account.withdraw(amount, self._clock.now())
        self._notify(account.owner, f"-{amount} from {account.number}")
        if account.balance < self._low_balance:
            self._notify(
                account.owner, f"low balance on {account.number}: {account.balance}"
            )
        return transactions

    def try_withdraw(self, number: str, amount: Money) -> Result[list[Transaction]]:
        """Same as withdraw, but returns an error instead of raising it."""
        try:
            return Result(value=self.withdraw(number, amount))
        except DomainError as error:
            return Result(error=str(error))

    def transfer(self, source: str, target: str, amount: Money) -> None:
        """Both accounts are resolved before any money moves (found by lab 6
        tests: a missing target used to leave the source already debited)."""
        self._get(target)
        self.withdraw(source, amount)
        self.deposit(target, amount)

    def balance(self, number: str) -> Money:
        """Variant 4: balance check."""
        return self._get(number).balance

    def total_funds(self, accounts: Iterable[Account] | None = None) -> Money:
        """Variant 4: total money on all (or given) accounts."""
        selected = self._accounts.all() if accounts is None else list(accounts)
        return sum((account.balance for account in selected), Money.zero())

    def apply_interest(self) -> list[Transaction]:
        now = self._clock.now()
        added = []
        for account in self._accounts.all():
            if isinstance(account, SavingsAccount) and (
                record := account.add_interest(now)
            ):
                self._notify(account.owner, f"interest {record.amount}")
                added.append(record)
        return added

    def _notify(self, customer: Customer, message: str) -> None:
        """A notification is secondary to the operation that already happened:
        if the channel fails, the failure is logged and the operation stands
        (found by lab 6 tests: an SMS error used to look like a failed withdrawal)."""
        try:
            self._notifier.notify(customer, message)
        except Exception:
            logger.warning(
                "Notification to customer %s failed", customer.id, exc_info=True
            )

    def _get(self, number: str) -> Account:
        return self._accounts.get(AccountNumber(number).value)
