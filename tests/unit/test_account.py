"""Accounts: creation, deposit, withdraw, balance invariant (variant 4)."""

from datetime import UTC, datetime

import pytest

from bank_domain.exceptions import (
    InsufficientFundsError,
    InvalidValueError,
    WithdrawalLimitError,
)
from bank_domain.factory import create_account
from bank_domain.models import (
    Account,
    CurrentAccount,
    Customer,
    SavingsAccount,
    TransactionKind,
)
from bank_domain.value_objects import AccountNumber, Money
from tests.support import AccountFactory

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def new_account(kind: str, balance: str = "100.00", **options: object) -> Account:
    owner = Customer(1, "Taras Melnyk")
    return create_account(
        kind, AccountNumber("UA00000002"), owner, Money.of(balance), **options
    )


# ---------- creation ----------


def test_new_account_has_opening_balance_and_empty_log(account_kind: str) -> None:
    account = new_account(account_kind, "250.00")

    assert account.balance == Money.of("250.00")
    assert account.number.value == "UA00000002"
    assert len(account.transactions) == 0


def test_account_cannot_be_opened_with_negative_balance() -> None:
    with pytest.raises(InvalidValueError):
        new_account("current", "-0.01")


def test_account_can_be_opened_with_zero_balance() -> None:
    assert new_account("current", "0").balance == Money.zero()


def test_unknown_account_type_is_rejected_with_chained_key_error() -> None:
    with pytest.raises(InvalidValueError, match="Unknown account type") as info:
        new_account("deposit-box")

    assert isinstance(info.value.__cause__, KeyError)


# ---------- deposit ----------


def test_deposit_increases_balance_and_records_transaction(account_kind: str) -> None:
    account = new_account(account_kind, "100.00")

    transaction = account.deposit(Money.of("50.25"), NOW)

    assert account.balance == Money.of("150.25")
    assert transaction.kind is TransactionKind.DEPOSIT
    assert transaction.balance_after == Money.of("150.25")
    assert list(account) == [transaction]


@pytest.mark.parametrize(
    "amount", ["0", "-1", "-0.01"], ids=["zero", "negative", "minus-cent"]
)
def test_deposit_of_non_positive_amount_is_rejected(amount: str) -> None:
    account = new_account("current")

    with pytest.raises(InvalidValueError, match="greater than zero"):
        account.deposit(Money.of(amount), NOW)
    assert account.balance == Money.of("100.00")


def test_minimal_deposit_of_one_cent_is_accepted() -> None:
    account = new_account("current", "0")

    account.deposit(Money.of("0.01"), NOW)

    assert account.balance == Money.of("0.01")


# ---------- withdraw ----------


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("0.01", "99.99"), ("40.00", "60.00"), ("100.00", "0.00")],
    ids=["min-amount", "normal", "whole-balance"],
)
def test_withdraw_within_balance(account_kind: str, amount: str, expected: str) -> None:
    account = new_account(account_kind, "100.00")

    account.withdraw(Money.of(amount), NOW)

    assert account.balance == Money.of(expected)


def test_withdraw_one_cent_more_than_balance_is_refused(account_kind: str) -> None:
    account = new_account(account_kind, "100.00")

    with pytest.raises(InsufficientFundsError, match="requested 100.01"):
        account.withdraw(Money.of("100.01"), NOW)

    assert account.balance == Money.of("100.00")  # nothing changed
    assert len(account.transactions) == 0


def test_current_account_fee_is_part_of_the_check() -> None:
    account = new_account("current", "100.00", fee=Money.of("5.00"))

    assert account.can_withdraw(Money.of("95.00"))
    assert not account.can_withdraw(Money.of("95.01"))

    records = account.withdraw(Money.of("95.00"), NOW)

    assert [r.kind for r in records] == [
        TransactionKind.WITHDRAWAL,
        TransactionKind.FEE,
    ]
    assert account.balance == Money.zero()


def test_balance_is_read_only(account_kind: str) -> None:
    account = new_account(account_kind)

    with pytest.raises(AttributeError):
        account.balance = Money.of("1000000")  # type: ignore[misc]


# ---------- savings: state transitions ----------


def test_savings_withdrawal_limit_and_new_period() -> None:
    account = new_account("savings", "100.00", max_withdrawals=2)
    assert isinstance(account, SavingsAccount)
    account.withdraw(Money.of("1"), NOW)
    account.withdraw(Money.of("1"), NOW)

    with pytest.raises(WithdrawalLimitError, match="only 2 withdrawals"):
        account.withdraw(Money.of("1"), NOW)
    assert not account.can_withdraw(Money.of("1"))

    account.start_new_period()
    account.withdraw(Money.of("1"), NOW)
    assert account.balance == Money.of("97.00")


def test_current_account_has_no_withdrawal_limit() -> None:
    account = new_account("current", "10.00")
    assert isinstance(account, CurrentAccount)

    for _ in range(10):  # repeated operation
        account.withdraw(Money.of("1"), NOW)

    assert account.balance == Money.zero()
    assert len(account) == 10


def test_accounts_from_factory_fixture_have_unique_numbers(
    make_account: AccountFactory,
) -> None:
    first, second = make_account("10"), make_account("20", kind="savings")

    assert first.number != second.number
    assert sorted([second, first]) == [first, second]  # ordered by balance
