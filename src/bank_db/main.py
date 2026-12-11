"""Entry point: bank-db [--db PATH] {demo,migrate,report}."""

import argparse
import sys
from collections.abc import Callable, Sequence
from decimal import Decimal
from pathlib import Path

from sqlalchemy import inspect

from bank_db import dbapi
from bank_db.database import make_engine, make_session_factory
from bank_db.exceptions import BankDbError
from bank_db.migrations import upgrade
from bank_db.repositories import AccountRepository, ClientRepository
from bank_db.services import BankDbService

DEFAULT_DB = Path("data/bank.db")


def title(text: str) -> None:
    print(f"\n=== {text} ===")


def attempt(label: str, action: Callable[[], object]) -> None:
    """Run an operation that is expected to fail and show the domain error."""
    try:
        action()
    except BankDbError as error:
        print(f"  {label}: rejected - {type(error).__name__}: {error}")
    else:
        print(f"  {label}: done")


def show_balances(service: BankDbService, *numbers: str) -> None:
    print("  " + ", ".join(f"{n} = {service.balance(n)}" for n in numbers))


def run_demo(path: Path) -> None:
    if path.exists():
        path.unlink()  # the demo always starts from an empty database
    path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{path.as_posix()}"

    title("Migrations (alembic upgrade head)")
    upgrade(url)
    engine = make_engine(url)
    columns = [c["name"] for c in inspect(engine).get_columns("accounts")]
    print(f"  tables: {', '.join(sorted(inspect(engine).get_table_names()))}")
    print(f"  accounts columns: {', '.join(columns)}")
    service = BankDbService(make_session_factory(engine))

    title("CRUD: clients and accounts")
    olena = service.create_client("Olena Kovalenko", "olena@example.com")
    taras = service.create_client("Taras Melnyk", "taras@example.com")
    iryna = service.create_client("Iryna Bondar")
    print(f"  created: {olena}, {taras}, {iryna}")
    service.open_account(olena.id, "UA00000001", "12500.00")
    service.open_account(olena.id, "UA00000002", "40000.00", "savings")
    service.open_account(taras.id, "UA00000003", "850.50")
    service.open_account(iryna.id, "UA00000004", "300.00")
    print("  opened: UA00000001, UA00000002 (savings), UA00000003, UA00000004")
    service.update_client(taras.id, email="t.melnyk@example.com")
    print(f"  updated: {service.get_client(taras.id).email}")
    attempt(
        "duplicate account UA00000003",
        lambda: service.open_account(iryna.id, "UA00000003"),
    )
    attempt(
        "duplicate e-mail", lambda: service.create_client("Copy", "olena@example.com")
    )
    attempt("account of missing client", lambda: service.open_account(99, "UA00000099"))
    service.delete_client(iryna.id)
    print(
        f"  deleted client {iryna.id}; "
        f"UA00000004 now: {service.find_account('UA00000004')}"
    )

    title("Operations of laboratory work 1")
    print(f"  deposit 1500.00 -> {service.deposit('UA00000001', '1500.00')}")
    print(f"  withdraw 300.00 -> {service.withdraw('UA00000003', '300.00')}")
    attempt(
        "withdraw 600.00 from UA00000003", lambda: service.withdraw("UA00000003", "600")
    )
    attempt("deposit -5", lambda: service.deposit("UA00000001", "-5"))
    account = service.get_account("ua00000002")
    print(
        f"  find UA00000002: {account.number}, {account.account_type}, "
        f"{account.balance}"
    )
    print(f"  total funds: {service.total_funds()}")

    title("Transaction transfer_money()")
    service.transfer_money("UA00000002", "UA00000003", "5000.00")
    print("  transfer 5000.00 UA00000002 -> UA00000003: committed")
    show_balances(service, "UA00000002", "UA00000003")
    attempt(
        "transfer 99999.00 (more than balance)",
        lambda: service.transfer_money("UA00000003", "UA00000001", "99999"),
    )
    attempt(
        "transfer to missing UA00000077",
        lambda: service.transfer_money("UA00000001", "UA00000077", "10"),
    )
    show_balances(service, "UA00000001", "UA00000002", "UA00000003")
    print(f"  total funds unchanged by transfers: {service.total_funds()}")

    title("History of UA00000003 (newest first)")
    for item in service.history("UA00000003"):
        other = f" ({item.counterparty})" if item.counterparty else ""
        print(
            f"  #{item.id} {item.kind:<12} {item.amount:>10} "
            f"-> {item.balance_after}{other}"
        )

    title("Aggregates: GROUP BY account_type, JOIN clients")
    for row in service.statistics():
        print(
            f"  {row.account_type:<8} count={row.accounts} sum={row.total} "
            f"avg={row.average} min={row.minimum} max={row.maximum}"
        )
    session = make_session_factory(engine)()
    for name, count, total in AccountRepository(session).clients_with_totals():
        print(f"  {name:<16} accounts={count} total={total}")
    page = AccountRepository(session).page(
        1, 2, order_by="balance_cents", descending=True
    )
    print(f"  page 1/{page.pages} by balance: {[a.number for a in page.items]}")
    rich = AccountRepository(session).filter(
        min_balance=Decimal(5000), client_name="olena"
    )
    print(f"  filter balance >= 5000 and client ~ 'olena': {[a.number for a in rich]}")
    print(
        f"  search clients 'mel': "
        f"{[c.name for c in ClientRepository(session).search('mel')]}"
    )
    session.close()

    title("DB-API (sqlite3): parameterized query")
    print(f"  find_account('UA00000001') -> {dbapi.find_account(path, 'UA00000001')}")
    injection = "' OR '1'='1"
    print(f"  find_account({injection!r}) -> {dbapi.find_account(path, injection)}")
    print(
        f"  unsafe f-string query with the same input -> "
        f"{len(dbapi.find_account_unsafe(path, injection))} rows (SQL injection!)"
    )
    print(f"  rows: {dbapi.table_counts(path)}")
    engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="bank-db", description="Bank database (lab 7)"
    )
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument(
        "command", nargs="?", choices=["demo", "migrate"], default="demo"
    )
    args = parser.parse_args(argv)
    if args.command == "migrate":
        args.db.parent.mkdir(parents=True, exist_ok=True)
        upgrade(f"sqlite:///{args.db.as_posix()}")
        print(f"{args.db}: migrated to head")
        return 0
    run_demo(args.db)
    return 0


if __name__ == "__main__":
    sys.exit(main())
