"""Tests for the business logic of variant 4 (bank accounts)."""

from decimal import Decimal

import pytest

from bank_manager.exceptions import (
    AccountNotFoundError,
    DuplicateAccountError,
    InsufficientFundsError,
    InvalidAccountDataError,
    InvalidAmountError,
)
from bank_manager.models import Account
from bank_manager.services import (
    calculate_statistics,
    calculate_total_balance,
    deposit,
    find_account,
    get_balance,
    open_account,
    parse_amount,
    search_accounts,
    sort_accounts,
    withdraw,
)


@pytest.fixture
def accounts() -> list[Account]:
    return [
        Account("Olena Kovalenko", "UA00000001", Decimal("12500.00")),
        Account("Taras Melnyk", "UA00000002", Decimal("850.50")),
        Account("Iryna Bondar", "UA00000003", Decimal("43200.00")),
    ]


def test_account_stores_client_number_and_balance() -> None:
    account = Account(" Ivan Petrenko ", "ua00000010", Decimal(100))
    assert account.client_name == "Ivan Petrenko"
    assert account.number == "UA00000010"
    assert account.balance == Decimal("100.00")


@pytest.mark.parametrize("number", ["UA123", "US00000001", "UA0000000X", ""])
def test_account_rejects_invalid_number(number: str) -> None:
    with pytest.raises(InvalidAccountDataError):
        Account("Client", number)


def test_account_rejects_negative_initial_balance() -> None:
    with pytest.raises(InvalidAccountDataError):
        Account("Client", "UA00000010", Decimal("-0.01"))


def test_deposit_increases_balance(accounts: list[Account]) -> None:
    assert deposit(accounts[1], Decimal("149.50")) == Decimal("1000.00")


def test_withdraw_decreases_balance(accounts: list[Account]) -> None:
    assert withdraw(accounts[0], Decimal(2500)) == Decimal("10000.00")


def test_withdraw_whole_balance_is_allowed(accounts: list[Account]) -> None:
    assert withdraw(accounts[1], Decimal("850.50")) == Decimal("0.00")


def test_withdraw_never_makes_balance_negative(accounts: list[Account]) -> None:
    account = accounts[1]
    with pytest.raises(InsufficientFundsError):
        withdraw(account, Decimal("850.51"))
    assert account.balance == Decimal("850.50")


@pytest.mark.parametrize(
    "amount", ["0", "-5", "abc", "NaN", "Infinity", "0.001", "1000000.01", "1e400"]
)
def test_invalid_amounts_are_rejected(amount: str) -> None:
    with pytest.raises(InvalidAmountError):
        parse_amount(amount)


def test_parse_amount_accepts_comma() -> None:
    assert parse_amount("12,5") == Decimal("12.50")


def test_get_balance(accounts: list[Account]) -> None:
    assert get_balance(accounts, "UA00000003") == Decimal("43200.00")


def test_find_account_is_case_insensitive(accounts: list[Account]) -> None:
    assert find_account(accounts, " ua00000002 ") is accounts[1]


def test_find_account_raises_when_missing(accounts: list[Account]) -> None:
    with pytest.raises(AccountNotFoundError):
        find_account(accounts, "UA99999999")


def test_total_balance(accounts: list[Account]) -> None:
    assert calculate_total_balance(accounts) == Decimal("56550.50")
    assert calculate_total_balance([]) == Decimal("0.00")


def test_open_account_rejects_duplicates(accounts: list[Account]) -> None:
    opened = open_account(accounts, "Petro Ivanenko", "UA00000004")
    assert opened.balance == Decimal("0.00")
    with pytest.raises(DuplicateAccountError):
        open_account(accounts, "Someone", "UA00000004")


def test_no_float_rounding_errors() -> None:
    account = Account("Client", "UA00000010")
    for _ in range(10):
        deposit(account, Decimal("0.1"))
    assert account.balance == Decimal("1.00")


def test_search_and_sort(accounts: list[Account]) -> None:
    found = search_accounts(accounts, client_name="melnyk")
    assert [a.number for a in found] == ["UA00000002"]
    rich = search_accounts(accounts, min_balance=Decimal(10000))
    assert len(rich) == 2
    ordered = sort_accounts(accounts, key="balance", descending=True)
    assert [a.number for a in ordered] == ["UA00000003", "UA00000001", "UA00000002"]


def test_statistics(accounts: list[Account]) -> None:
    stats = calculate_statistics(accounts)
    assert stats.count == 3
    assert stats.maximum == Decimal("43200.00")
    assert stats.minimum == Decimal("850.50")
    assert stats.low_balance_count == 1
    assert calculate_statistics([]).count == 0
