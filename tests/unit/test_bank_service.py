"""BankService with test doubles: fake repositories, Mock notifier, Mock repository."""

from unittest.mock import Mock, call, create_autospec

import pytest

from bank_domain.exceptions import (
    EntityNotFoundError,
    InsufficientFundsError,
    InvalidValueError,
)
from bank_domain.models import Account, Customer
from bank_domain.notifiers import FixedClock
from bank_domain.repositories import InMemoryRepository, Repository
from bank_domain.services import BankService
from bank_domain.value_objects import Money
from tests.support import AccountFactory

# ---------- search, balance, total (state testing with fakes) ----------


def test_find_existing_and_missing_account(
    bank: BankService, make_account: AccountFactory
) -> None:
    account = make_account("500")

    assert bank.find_account("ua00000001") is account  # number is normalized
    assert bank.find_account("UA99999999") is None


def test_balance_of_missing_account_raises(bank: BankService) -> None:
    with pytest.raises(EntityNotFoundError):
        bank.balance("UA99999999")


def test_balance_reflects_operations(
    bank: BankService, make_account: AccountFactory
) -> None:
    make_account("1000.00")

    bank.deposit("UA00000001", Money.of("250.50"))
    bank.withdraw("UA00000001", Money.of("50.50"))

    assert bank.balance("UA00000001") == Money.of("1200.00")


def test_total_funds_of_no_accounts_is_zero(bank: BankService) -> None:
    assert bank.total_funds() == Money.zero()


def test_total_funds_of_several_accounts(
    bank: BankService, make_account: AccountFactory
) -> None:
    first = make_account("100.10")
    make_account("200.20", kind="savings")
    make_account("0")

    assert bank.total_funds() == Money.of("300.30")
    assert bank.total_funds([first]) == Money.of("100.10")


# ---------- notifier: interaction testing ----------


def test_deposit_notifies_owner_once(
    bank: BankService, make_account: AccountFactory, notifier: Mock, customer: Customer
) -> None:
    make_account("100")

    bank.deposit("UA00000001", Money.of("25"))

    notifier.notify.assert_called_once_with(customer, "+25.00 UAH on UA00000001")


def test_withdraw_below_threshold_sends_low_balance_warning(
    bank: BankService, make_account: AccountFactory, notifier: Mock, customer: Customer
) -> None:
    make_account("1200")

    bank.withdraw("UA00000001", Money.of("300"))

    assert notifier.notify.call_args_list == [
        call(customer, "-300.00 UAH from UA00000001"),
        call(customer, "low balance on UA00000001: 900.00 UAH"),
    ]


def test_refused_withdrawal_sends_no_notification(
    bank: BankService, make_account: AccountFactory, notifier: Mock
) -> None:
    make_account("10")

    with pytest.raises(InsufficientFundsError):
        bank.withdraw("UA00000001", Money.of("10.01"))

    notifier.notify.assert_not_called()


def test_notifier_failure_does_not_break_completed_withdrawal(
    bank: BankService, make_account: AccountFactory, notifier: Mock
) -> None:
    """Failure path: the SMS service is down (side_effect). The money has
    already left the account, so the operation must not be reported as failed,
    otherwise the caller may repeat it and withdraw twice."""
    make_account("5000")
    notifier.notify.side_effect = ConnectionError("SMS gateway unavailable")

    transactions = bank.withdraw("UA00000001", Money.of("100"))

    assert len(transactions) == 1
    assert bank.balance("UA00000001") == Money.of("4900")
    notifier.notify.assert_called_once()


def test_try_withdraw_returns_error_instead_of_raising(
    bank: BankService, make_account: AccountFactory
) -> None:
    make_account("10")

    result = bank.try_withdraw("UA00000001", Money.of("20"))

    assert not result.ok
    assert "requested 20.00 UAH" in (result.error or "")


# ---------- transfer ----------


def test_transfer_moves_money(bank: BankService, make_account: AccountFactory) -> None:
    make_account("300")
    make_account("0")

    bank.transfer("UA00000001", "UA00000002", Money.of("120"))

    assert bank.balance("UA00000001") == Money.of("180")
    assert bank.balance("UA00000002") == Money.of("120")


def test_transfer_to_missing_account_keeps_source_balance(
    bank: BankService, make_account: AccountFactory
) -> None:
    make_account("300")

    with pytest.raises(EntityNotFoundError):
        bank.transfer("UA00000001", "UA09999999", Money.of("120"))

    assert bank.balance("UA00000001") == Money.of("300")  # money is not lost


# ---------- repository as Mock (return_value, interaction) ----------


def make_service(accounts: Repository[str, Account], notifier: Mock) -> BankService:
    return BankService(accounts, InMemoryRepository(), notifier, FixedClock(Mock()))


def test_find_account_asks_repository_with_normalized_key(notifier: Mock) -> None:
    repository = create_autospec(Repository, instance=True)  # autospec: real signatures
    repository.find.return_value = None
    service = make_service(repository, notifier)

    assert service.find_account(" ua00000007 ") is None

    repository.find.assert_called_once_with("UA00000007")
    repository.add.assert_not_called()


def test_total_funds_uses_accounts_returned_by_repository(notifier: Mock) -> None:
    accounts = [
        Mock(spec=Account, balance=Money.of("10.00")),
        Mock(spec=Account, balance=Money.of("2.50")),
    ]
    repository = create_autospec(Repository, instance=True)
    repository.all.return_value = accounts
    service = make_service(repository, notifier)

    assert service.total_funds() == Money.of("12.50")
    repository.all.assert_called_once_with()


def test_invalid_number_never_reaches_repository(notifier: Mock) -> None:
    repository = create_autospec(Repository, instance=True)
    service = make_service(repository, notifier)

    with pytest.raises(InvalidValueError, match="Invalid account number"):
        service.find_account("12345")

    assert repository.mock_calls == []


def test_mock_with_spec_rejects_unknown_method(notifier: Mock) -> None:
    with pytest.raises(AttributeError):
        notifier.send_sms("hello")  # Notifier has only notify()
