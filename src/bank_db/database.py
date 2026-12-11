"""Engine, session factory and the declarative base."""

import os
from typing import Any

from sqlalchemy import Engine, MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_URL = "sqlite:///bank.db"
ENV_URL = "BANK_DB_URL"

# Stable constraint names: Alembic migrations and error messages refer to them.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    # fetch server defaults (created_at) right after INSERT via RETURNING
    __mapper_args__ = {"eager_defaults": True}  # noqa: RUF012 - SQLAlchemy API


def database_url() -> str:
    return os.environ.get(ENV_URL, DEFAULT_URL)


def _enable_foreign_keys(dbapi_connection: Any, _record: Any) -> None:
    # SQLite ignores FOREIGN KEY constraints unless this is set per connection
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


def make_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    url = url or database_url()
    # the web server (lab 8) uses sessions from a thread pool
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, echo=echo, connect_args=connect_args)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _enable_foreign_keys)
    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    # expire_on_commit=False: objects stay readable after the unit of work ends
    return sessionmaker(bind=engine, expire_on_commit=False)
