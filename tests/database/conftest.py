"""Fixtures of the test database: a separate SQLite file for every test."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from bank_db.database import make_engine, make_session_factory
from bank_db.migrations import upgrade
from bank_db.services import BankDbService


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Test database: never the working data/bank.db."""
    return tmp_path / "test_bank.db"


@pytest.fixture
def db_url(db_path: Path) -> str:
    return f"sqlite:///{db_path.as_posix()}"


@pytest.fixture
def engine(db_url: str) -> Iterator[Engine]:
    """Schema is created by the real migrations (alembic upgrade head)."""
    upgrade(db_url)
    engine = make_engine(db_url)
    yield engine
    engine.dispose()  # release the file (Windows cannot delete an open database)


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def service(session_factory: sessionmaker[Session]) -> BankDbService:
    return BankDbService(session_factory)


@dataclass(frozen=True)
class Seed:
    olena: int
    taras: int


@pytest.fixture
def seeded(service: BankDbService) -> Seed:
    """Two clients, three accounts: UA00000001 1000.00, UA00000002 500.00
    (savings, both Olena), UA00000003 0.00 (Taras)."""
    olena = service.create_client("Olena Kovalenko", "olena@example.com")
    taras = service.create_client("Taras Melnyk", "taras@example.com")
    service.open_account(olena.id, "UA00000001", "1000.00")
    service.open_account(olena.id, "UA00000002", "500.00", "savings")
    service.open_account(taras.id, "UA00000003")
    return Seed(olena.id, taras.id)
