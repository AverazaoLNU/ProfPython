"""Demonstration scenario of the bank domain model (laboratory work 4, variant 4)."""

import argparse
from datetime import UTC, datetime
from decimal import Decimal

from bank_domain.container import Container
from bank_domain.dto import AccountPayload, account_from_payload, account_to_payload
from bank_domain.exceptions import DomainError
from bank_domain.experiments import (
    CsvUpperStatementProcessor,
    InjectedAlertService,
    StatementProcessor,
    parse_csv,
    positive_amount,
)
from bank_domain.models import Customer, TransactionKind
from bank_domain.notifiers import ConsoleNotifier, FixedClock, InMemoryNotifier
from bank_domain.policies import FixedRateInterest, TieredInterest
from bank_domain.protocols import Notifier
from bank_domain.services import BankService
from bank_domain.value_objects import Money

DEMO_TIME = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


def build_demo_bank(notifier: Notifier | None = None) -> BankService:
    container = Container(
        notifier=notifier or ConsoleNotifier(), clock=FixedClock(DEMO_TIME)
    )
    bank = container.bank_service()
    for customer in (
        Customer(1, "Olena Kovalenko", "olena@example.com"),
        Customer(2, "Taras Melnyk"),
        Customer(3, "Iryna Bondar"),
    ):
        bank.register_customer(customer)
    bank.open_account("current", "UA00000001", 1, Money.of("12500"), fee=Money.of("5"))
    bank.open_account("current", "UA00000002", 2, Money.of("850.50"))
    bank.open_account(
        "savings",
        "UA00000003",
        3,
        Money.of("43200"),
        policy=TieredInterest(Money.of("20000"), Decimal("0.005"), Decimal("0.01")),
        max_withdrawals=2,
    )
    bank.open_account(
        "savings",
        "UA00000007",
        1,
        Money.of("30000"),
        policy=FixedRateInterest(Decimal("0.008")),
    )
    return bank


def run_demo() -> None:
    print("=== Opening accounts ===")
    bank = build_demo_bank()

    print("\n=== Operations ===")
    bank.deposit("UA00000002", Money.of("1500"))
    bank.withdraw("UA00000001", Money.of("2000"))  # + fee 5.00
    bank.withdraw("UA00000002", Money.of("1800"))  # low balance notification
    for number, amount in (("UA00000002", "5000"), ("UA00000003", "-10")):
        try:
            bank.withdraw(number, Money.of(amount))
        except DomainError as error:
            print(f"  rejected: {type(error).__name__}: {error}")
    bank.withdraw("UA00000003", Money.of("1000"))
    bank.withdraw("UA00000003", Money.of("1000"))
    result = bank.try_withdraw("UA00000003", Money.of("1000"))  # 3rd: limit 2
    print(f"  try_withdraw -> ok={result.ok}, error={result.error}")
    bank.transfer("UA00000007", "UA00000002", Money.of("2500"))
    bank.apply_interest()

    print("\n=== Accounts (sorted by balance, __lt__ + total_ordering) ===")
    accounts = [
        a
        for a in (
            bank.find_account(n)
            for n in ("UA00000001", "UA00000002", "UA00000003", "UA00000007")
        )
        if a
    ]
    for account in sorted(accounts, reverse=True):
        print(f"  {account}")
    print(f"Balance of UA00000002: {bank.balance('UA00000002')}")
    print(f"find_account('ua00000009'): {bank.find_account('ua00000009')}")
    print(f"Accounts of customer 1: {[str(a.number) for a in bank.accounts_of(1)]}")
    print(f"Total funds: {bank.total_funds()}")

    current = bank.find_account("UA00000001")
    assert current is not None
    print("\n=== Dunder methods ===")
    print(f"repr: {current!r}")
    print(
        f"len(account) = {len(current)} transactions; "
        f"FEE in log: {TransactionKind.FEE in current.transactions}"
    )
    print(f"first transaction: {current.transactions[0]}")
    print(
        f"Money: {Money.of('10') + Money.of('2.5')}, "
        f"{Money.of('10') > Money.of('2.5')}, {Money.of('100') * 3}"
    )

    print("\n=== TypedDict payload <-> domain object ===")
    payload: AccountPayload = {
        "number": "ua00000010",
        "owner_id": 2,
        "type": "savings",
        "balance": "500.00",
        "interest_rate": "0.01",
    }
    restored = account_from_payload(payload, Customer(2, "Taras Melnyk"))
    print(f"from payload: {restored!r}")
    print(f"to payload:   {account_to_payload(current)}")

    print("\n=== Experiments ===")
    fake = InMemoryNotifier()
    InjectedAlertService(fake).alert(Customer(9, "Test User"), "hello")
    print(f"DI: InjectedAlertService with InMemoryNotifier collected {fake.sent}")
    lines = [
        "UA00000001;deposit;100.00",
        "UA00000002;withdraw;0",
        "UA00000003;fee;5.00",
    ]
    print(f"inheritance: {CsvUpperStatementProcessor().process(lines)}")
    composed = StatementProcessor(
        parse_csv, positive_amount, lambda r: f"{r[0]}: {r[2]}"
    )
    print(f"composition: {composed.process(lines)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="bank-domain",
        description="Typed object model of bank accounts (Professional Python, lab 4).",
    )
    parser.parse_args(argv)
    run_demo()


if __name__ == "__main__":
    main()
