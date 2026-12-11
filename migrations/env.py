"""Alembic environment: runs the migrations of migrations/versions."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import bank_db.models  # noqa: F401 - registers the tables in Base.metadata
from bank_db.database import ENV_URL, Base

config = context.config
if config.config_file_name is not None and config.attributes.get(
    "configure_logger", True
):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def url() -> str:
    """Explicit URL from Python code > BANK_DB_URL > alembic.ini."""
    return (
        config.attributes.get("url")
        or os.environ.get(ENV_URL)
        or config.get_main_option("sqlalchemy.url")
        or ""
    )


def run_offline() -> None:
    """alembic upgrade head --sql: print the SQL instead of executing it."""
    context.configure(
        url=url(),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    # a plain engine: PRAGMA foreign_keys stays OFF while batch mode rebuilds
    # a table, otherwise dropping the old copy would cascade to child rows
    engine = create_engine(url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
