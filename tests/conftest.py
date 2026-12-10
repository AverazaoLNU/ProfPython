"""Shared fixtures of the test suite (pytest finds them automatically)."""

import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest

from bank_domain.models import Account, Customer
from bank_domain.notifiers import FixedClock
from bank_domain.protocols import Notifier
from bank_domain.repositories import InMemoryRepository
from bank_domain.services import BankService
from bank_domain.value_objects import Money
from tests.support import CSV_HEADER, FIXED_MOMENT, AccountFactory, FileFactory


@pytest.fixture(autouse=True)
def clean_importer_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """autouse: BANK_IMPORTER_* variables of the developer's shell never leak
    into a test, so every test starts from the same configuration."""
    for name in list(os.environ):
        if name.startswith("BANK_IMPORTER_"):
            monkeypatch.delenv(name)


@pytest.fixture
def clock() -> FixedClock:
    """Deterministic time instead of datetime.now()."""
    return FixedClock(FIXED_MOMENT)


@pytest.fixture
def notifier() -> Mock:
    """Mock with spec: calling a method that Notifier does not have fails."""
    return Mock(spec=Notifier)


@pytest.fixture
def customer() -> Customer:
    return Customer(1, "Olena Kovalenko", "olena@example.com")


@pytest.fixture
def bank(notifier: Mock, clock: FixedClock, customer: Customer) -> BankService:
    """BankService with fake (in-memory) repositories and a mocked notifier."""
    service = BankService(InMemoryRepository(), InMemoryRepository(), notifier, clock)
    service.register_customer(customer)
    return service


@pytest.fixture
def make_account(
    bank: BankService, customer: Customer, notifier: Mock
) -> AccountFactory:
    """Fixture factory: every call opens a new account with the next number."""
    numbers = iter(range(1, 1000))

    def factory(
        balance: str = "1000.00", kind: str = "current", **options: object
    ) -> Account:
        number = f"UA{next(numbers):08d}"
        account = bank.open_account(
            kind, number, customer.id, Money.of(balance), **options
        )
        notifier.reset_mock()  # the "opened" notification is not part of the test
        return account

    return factory


@pytest.fixture(params=["current", "savings"])
def account_kind(request: pytest.FixtureRequest) -> str:
    """Parameterized fixture: a test using it runs once for each account type."""
    kind: str = request.param
    return kind


@pytest.fixture
def write_csv(tmp_path: Path) -> FileFactory:
    """Factory of CSV files inside the temporary directory of the test."""

    def factory(
        *rows: str, name: str = "accounts.csv", header: str = CSV_HEADER
    ) -> Path:
        path = tmp_path / name
        path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
        return path

    return factory


@pytest.fixture
def project_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Run the test inside tmp_path (relative paths of config.yaml resolve there).

    Teardown (after yield) checks that the code under test did not leave
    temporary files behind - a cleanup guarantee of atomic export.
    """
    monkeypatch.chdir(tmp_path)
    yield tmp_path
    leftovers = sorted(p.name for p in tmp_path.rglob("*.tmp"))
    assert leftovers == [], f"temporary files left: {leftovers}"


@pytest.fixture
def write_config(project_dir: Path) -> FileFactory:
    """Writes config.yaml for the importer; keyword arguments change the defaults."""

    def factory(
        *,
        input_path: str = "accounts.csv",
        skip_invalid: bool = True,
        operations: str = "[deposit, withdraw]",
        currency: str = "UAH",
        extra: str = "",
    ) -> Path:
        path = project_dir / "config.yaml"
        path.write_text(
            f"""schema_version: 1
input: {{path: {input_path}}}
output:
  path: out/accounts.json
  errors_path: out/errors.csv
  summary_path: out/summary.json
processing:
  skip_invalid: {str(skip_invalid).lower()}
  allowed_operations: {operations}
  currency: {currency}
logging: {{level: INFO, path: logs/importer.log}}
{extra}""",
            encoding="utf-8",
        )
        return path

    return factory
