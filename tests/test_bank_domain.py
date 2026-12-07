"""Tests for the bank domain model (laboratory work 4, variant 4)."""

import dataclasses
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from bank_domain.container import Container
from bank_domain.dto import AccountPayload, account_from_payload, account_to_payload
from bank_domain.exceptions import (
    CurrencyMismatchError,
    DuplicateEntityError,
    EntityNotFoundError,
    InsufficientFundsError,
    InvalidValueError,
    WithdrawalLimitError,
)
from bank_domain.experiments import (
    CsvStatementProcessor,
    HardcodedAlertService,
    InjectedAlertService,
    StatementProcessor,
    parse_csv,
    plain_format,
    positive_amount,
)
from bank_domain.factory import create_account
from bank_domain.generics import Result, percent_of
from bank_domain.models import (
    Account,
    CurrentAccount,
    Customer,
    SavingsAccount,
    TransactionKind,
)
from bank_domain.notifiers import ConsoleNotifier, FixedClock, InMemoryNotifier
from bank_domain.policies import FixedRateInterest, NoInterest, TieredInterest
from bank_domain.protocols import Notifier
from bank_domain.repositories import InMemoryRepository
from bank_domain.services import BankService
from bank_domain.value_objects import AccountNumber, Money

NOW = datetime(2026, 12, 7, tzinfo=UTC)
OWNER = Customer(1, "Olena Kovalenko")


def uah(amount: str) -> Money:
    return Money.of(amount)


def current(opening: str = "100", fee: str = "0") -> CurrentAccount:
    return CurrentAccount(AccountNumber("UA00000001"), OWNER, uah(opening), uah(fee))


@pytest.fixture
def notifier() -> InMemoryNotifier:
    return InMemoryNotifier()


@pytest.fixture
def bank(notifier: InMemoryNotifier) -> BankService:
    service = Container(notifier=notifier, clock=FixedClock(NOW)).bank_service()
    service.register_customer(Customer(1, "Olena Kovalenko"))
    service.register_customer(Customer(2, "Taras Melnyk"))
    service.open_account("current", "UA00000001", 1, uah("1000"), fee=uah("5"))
    service.open_account(
        "savings",
        "UA00000002",
        2,
        uah("5000"),
        policy=FixedRateInterest(Decimal("0.01")),
    )
    return service


# ---------- value objects ----------


def test_money_is_immutable_and_normalized() -> None:
    money = Money.of("10.5", "uah")
    assert (money.amount, money.currency) == (Decimal("10.50"), "UAH")
    with pytest.raises(dataclasses.FrozenInstanceError):
        money.amount = Decimal(1)  # type: ignore[misc]
    assert hash(money) == hash(Money.of("10.50"))


def test_money_arithmetic_and_ordering() -> None:
    assert uah("10") + uah("2.5") == uah("12.5")
    assert uah("10") - uah("12") == uah("-2")
    assert uah("10") * 3 == uah("30")
    assert uah("1") < uah("2") <= uah("2") and uah("3") >= uah("2")
    assert max([uah("1"), uah("7"), uah("3")]) == uah("7")
    assert not Money.zero() and bool(uah("0.01"))
    assert str(uah("12500")) == "12 500.00 UAH"


def test_money_rejects_mixed_currency_and_bad_code() -> None:
    with pytest.raises(CurrencyMismatchError):
        _ = uah("1") + Money.of("1", "USD")
    with pytest.raises(InvalidValueError):
        Money.of("1", "US")


@pytest.mark.parametrize("number", ["UA123", "US00000001", ""])
def test_account_number_validation(number: str) -> None:
    with pytest.raises(InvalidValueError):
        AccountNumber(number)
    assert AccountNumber(" ua00000001 ").value == "UA00000001"


# ---------- entities ----------


def test_account_is_abstract() -> None:
    with pytest.raises(TypeError):
        Account(AccountNumber("UA00000001"), OWNER, uah("1"))  # type: ignore[abstract]


def test_customer_validation() -> None:
    assert Customer(5, "  Iryna   Bondar ").name == "Iryna Bondar"
    with pytest.raises(InvalidValueError):
        Customer(0, "X")


def test_balance_is_read_only_property() -> None:
    account = current()
    with pytest.raises(AttributeError):
        account.balance = uah("1000000")  # type: ignore[misc]


def test_deposit_and_withdraw_with_fee() -> None:
    account = current("100", fee="5")
    account.deposit(uah("50"), NOW)
    records = account.withdraw(uah("100"), NOW)
    assert [r.kind for r in records] == [
        TransactionKind.WITHDRAWAL,
        TransactionKind.FEE,
    ]
    assert account.balance == uah("45")
    assert len(account) == 3 and TransactionKind.FEE in account.transactions


def test_withdraw_never_makes_balance_negative() -> None:
    account = current("100", fee="5")
    assert not account.can_withdraw(uah("96"))
    with pytest.raises(InsufficientFundsError):
        account.withdraw(uah("96"), NOW)  # 96 + 5 > 100
    assert account.balance == uah("100") and len(account) == 0
    account.withdraw(uah("95"), NOW)
    assert account.balance == Money.zero()


@pytest.mark.parametrize("amount", ["0", "-5"])
def test_amount_must_be_positive(amount: str) -> None:
    with pytest.raises(InvalidValueError):
        current().deposit(uah(amount), NOW)


def test_savings_withdrawal_limit_and_interest() -> None:
    savings = SavingsAccount(
        AccountNumber("UA00000002"),
        OWNER,
        uah("1000"),
        FixedRateInterest(Decimal("0.02")),
        max_withdrawals=1,
    )
    savings.withdraw(uah("100"), NOW)
    assert not savings.can_withdraw(uah("1"))
    with pytest.raises(WithdrawalLimitError):
        savings.withdraw(uah("1"), NOW)
    savings.start_new_period()
    assert savings.can_withdraw(uah("1"))
    record = savings.add_interest(NOW)
    assert record is not None and record.amount == uah("18")
    assert savings.balance == uah("918")


def test_polymorphism_liskov() -> None:
    """Every Account subtype keeps the invariant: the balance is never negative."""
    accounts: list[Account] = [
        current("10", fee="1"),
        SavingsAccount(AccountNumber("UA00000002"), OWNER, uah("10")),
    ]
    for account in accounts:
        with pytest.raises(InsufficientFundsError):
            account.withdraw(uah("10.01"), NOW)
        assert not account.balance.is_negative


def test_account_dunders() -> None:
    a = current("100")
    b = CurrentAccount(AccountNumber("UA00000001"), OWNER, uah("5"))
    c = CurrentAccount(AccountNumber("UA00000003"), OWNER, uah("50"))
    assert a == b and hash(a) == hash(b) and a != c  # equality by number
    assert sorted([a, c]) == [c, a]  # ordering by balance
    assert "UA00000001" in repr(a) and "Olena Kovalenko" in str(a)
    a.deposit(uah("1"), NOW)
    assert next(iter(a)).kind == TransactionKind.DEPOSIT
    assert a.transactions[0:1][0].amount == uah("1")


def test_policies() -> None:
    assert NoInterest().interest_for(uah("100")) == Money.zero()
    tiered = TieredInterest(uah("1000"), Decimal("0.01"), Decimal("0.02"))
    assert tiered.interest_for(uah("500")) == uah("5")
    assert tiered.interest_for(uah("1000")) == uah("20")
    with pytest.raises(ValueError):
        FixedRateInterest(Decimal("1.5"))


# ---------- repository, factory, DTO, generics ----------


def test_generic_repository() -> None:
    repo: InMemoryRepository[int, Customer] = InMemoryRepository()
    repo.add(Customer(1, "A"))
    assert 1 in repo and len(repo) == 1 and repo[1].name == "A"
    assert repo.find(2) is None
    with pytest.raises(DuplicateEntityError):
        repo.add(Customer(1, "B"))
    with pytest.raises(EntityNotFoundError):
        repo.get(2)
    assert [c.name for c in repo] == ["A"]


def test_factory() -> None:
    account = create_account("savings", AccountNumber("UA00000009"), OWNER, uah("1"))
    assert isinstance(account, SavingsAccount)
    with pytest.raises(InvalidValueError):
        create_account("credit", AccountNumber("UA00000009"), OWNER, uah("1"))


def test_typed_dict_round_trip() -> None:
    payload: AccountPayload = {
        "number": "ua00000004",
        "owner_id": 1,
        "type": "current",
        "balance": "250.00",
        "fee": "2.50",
    }
    account = account_from_payload(payload, OWNER)
    assert isinstance(account, CurrentAccount)
    assert account_to_payload(account) == {
        "number": "UA00000004",
        "owner_id": 1,
        "type": "current",
        "balance": "250.00",
        "currency": "UAH",
        "fee": "2.50",
    }
    with pytest.raises(InvalidValueError):
        account_from_payload({**payload, "balance": "lots"}, OWNER)


def test_generics() -> None:
    assert Result(value=5).unwrap() == 5
    failed: Result[int] = Result(error="boom")
    assert not failed.ok
    with pytest.raises(ValueError):
        failed.unwrap()
    assert percent_of(200, 5) == 10
    assert percent_of(Decimal(200), Decimal("1.5")) == Decimal(3)


def test_runtime_checkable_protocol() -> None:
    assert isinstance(ConsoleNotifier(), Notifier)
    assert isinstance(InMemoryNotifier(), Notifier)
    assert not isinstance(object(), Notifier)


# ---------- service ----------


def test_service_operations(bank: BankService, notifier: InMemoryNotifier) -> None:
    bank.deposit("UA00000001", uah("500"))
    bank.withdraw("ua00000001", uah("1000"))  # + fee 5 -> 495, low balance
    assert bank.balance("UA00000001") == uah("495")
    assert any("low balance" in message for _, message in notifier.sent)
    assert bank.total_funds() == uah("5495")
    found = bank.find_account("UA00000002")
    assert found is not None and found.owner.name == "Taras Melnyk"
    assert bank.find_account("UA00000099") is None
    assert [str(a.number) for a in bank.accounts_of(1)] == ["UA00000001"]


def test_service_rejects_overdraft(bank: BankService) -> None:
    with pytest.raises(InsufficientFundsError):
        bank.withdraw("UA00000001", uah("1000"))  # 1000 + 5 fee > 1000
    result = bank.try_withdraw("UA00000001", uah("1000"))
    assert not result.ok and "balance" in (result.error or "")
    assert bank.balance("UA00000001") == uah("1000")


def test_transfer_and_interest(bank: BankService) -> None:
    bank.transfer("UA00000002", "UA00000001", uah("1000"))
    assert bank.balance("UA00000001") == uah("2000")
    with pytest.raises(InsufficientFundsError):
        bank.transfer("UA00000001", "UA00000002", uah("5000"))
    assert bank.balance("UA00000002") == uah("4000")  # nothing deposited
    added = bank.apply_interest()
    assert [t.amount for t in added] == [uah("40")]


def test_service_unknown_entities(bank: BankService) -> None:
    with pytest.raises(EntityNotFoundError):
        bank.open_account("current", "UA00000005", 99, uah("1"))
    with pytest.raises(EntityNotFoundError):
        bank.balance("UA00000077")


# ---------- experiments ----------


def test_di_makes_testing_easy(capsys: pytest.CaptureFixture[str]) -> None:
    fake = InMemoryNotifier()
    InjectedAlertService(fake).alert(OWNER, "hi")
    assert fake.sent == [("Olena Kovalenko", "hi")]
    HardcodedAlertService().alert(OWNER, "hi")  # can only print
    assert "hi" in capsys.readouterr().out


def test_inheritance_and_composition_give_same_result() -> None:
    lines = ["UA00000001;deposit;100.00", "UA00000002;withdraw;0"]
    composed = StatementProcessor(parse_csv, positive_amount, plain_format)
    assert CsvStatementProcessor().process(lines) == composed.process(lines)
    assert composed.process(lines) == ["UA00000001 deposit 100.00"]
