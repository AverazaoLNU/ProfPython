"""Repository Pattern: the only place that builds queries.

Repositories work inside a Session given to them by the Unit of Work and never
commit: the decision to commit or roll back belongs to the service layer.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, ClassVar, Generic, TypeVar

from sqlalchemy import Select, asc, desc, func, inspect, select
from sqlalchemy.orm import Session

from bank_db.database import Base
from bank_db.models import Account, Client, Transaction, from_cents, to_cents

M = TypeVar("M", bound=Base)


@dataclass(frozen=True, slots=True)
class Page(Generic[M]):
    items: list[M]
    total: int
    page: int
    size: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.size))


class SqlAlchemyRepository(Generic[M]):
    """Generic CRUD repository; subclasses set `model` and `sortable`."""

    model: type[M]
    sortable: ClassVar[frozenset[str]] = frozenset({"id"})

    def __init__(self, session: Session) -> None:
        self.session = session

    # ---------- Create / Delete ----------
    def add(self, entity: M) -> M:
        self.session.add(entity)
        self.session.flush()  # assigns the primary key, checks constraints
        return entity

    def delete(self, entity: M) -> None:
        self.session.delete(entity)
        self.session.flush()

    # ---------- Read ----------
    def get(self, entity_id: int) -> M | None:
        return self.session.get(self.model, entity_id)

    def list(self, *, order_by: str = "id", descending: bool = False) -> list[M]:
        return list(
            self.session.scalars(
                self._ordered(select(self.model), order_by, descending)
            )
        )

    def count(self) -> int:
        return self.session.scalar(select(func.count()).select_from(self.model)) or 0

    def page(
        self,
        page: int = 1,
        size: int = 10,
        *,
        order_by: str = "id",
        descending: bool = False,
    ) -> Page[M]:
        if page < 1 or size < 1:
            raise ValueError("page and size must be positive")
        query = self._ordered(select(self.model), order_by, descending)
        items = list(self.session.scalars(query.offset((page - 1) * size).limit(size)))
        return Page(items, self.count(), page, size)

    def _ordered(
        self, query: Select[Any], order_by: str, descending: bool
    ) -> Select[Any]:
        if order_by not in self.sortable:  # never put user text into ORDER BY
            raise ValueError(f"cannot sort by {order_by!r}")
        column = getattr(self.model, order_by)
        tiebreak = inspect(self.model).primary_key[0]  # stable order for pages
        return query.order_by(desc(column) if descending else asc(column), tiebreak)


class ClientRepository(SqlAlchemyRepository[Client]):
    model = Client
    sortable = frozenset({"id", "name", "created_at"})

    def find_by_email(self, email: str) -> Client | None:
        return self.session.scalar(select(Client).where(Client.email == email))

    def search(self, name_part: str) -> list[Client]:
        pattern = f"%{name_part}%"  # bound parameter, not string formatting
        return list(
            self.session.scalars(
                select(Client).where(Client.name.ilike(pattern)).order_by(Client.name)
            )
        )


@dataclass(frozen=True, slots=True)
class TypeStatistics:
    account_type: str
    accounts: int
    total: Decimal
    average: Decimal
    minimum: Decimal
    maximum: Decimal


class AccountRepository(SqlAlchemyRepository[Account]):
    model = Account
    sortable = frozenset({"id", "number", "balance_cents", "created_at"})

    def get_by_number(self, number: str) -> Account | None:
        return self.session.scalar(select(Account).where(Account.number == number))

    def list_by_client(self, client_id: int) -> list[Account]:
        query = (
            select(Account).where(Account.client_id == client_id).order_by(Account.id)
        )
        return list(self.session.scalars(query))

    def filter(
        self,
        *,
        min_balance: Decimal | None = None,
        max_balance: Decimal | None = None,
        account_type: str | None = None,
        client_name: str | None = None,
    ) -> list[Account]:
        """Combinable filters; client_name needs a JOIN with clients."""
        query = select(Account)
        if min_balance is not None:
            query = query.where(Account.balance_cents >= to_cents(min_balance))
        if max_balance is not None:
            query = query.where(Account.balance_cents <= to_cents(max_balance))
        if account_type is not None:
            query = query.where(Account.account_type == account_type)
        if client_name is not None:
            query = query.join(Client).where(Client.name.ilike(f"%{client_name}%"))
        return list(self.session.scalars(query.order_by(Account.number)))

    def search(
        self,
        *,
        client_id: int | None = None,
        account_type: str | None = None,
        min_balance: Decimal | None = None,
        number_prefix: str | None = None,
        order_by: str = "id",
        descending: bool = False,
        page: int = 1,
        size: int = 10,
    ) -> Page[Account]:
        """Filters + sorting + pagination in one query (used by the REST API)."""
        query = select(Account)
        if client_id is not None:
            query = query.where(Account.client_id == client_id)
        if account_type is not None:
            query = query.where(Account.account_type == account_type)
        if min_balance is not None:
            query = query.where(Account.balance_cents >= to_cents(min_balance))
        if number_prefix:
            query = query.where(Account.number.startswith(number_prefix.upper()))
        total = self.session.scalar(select(func.count()).select_from(query.subquery()))
        ordered = self._ordered(query, order_by, descending)
        window = ordered.offset((page - 1) * size).limit(size)
        items = list(self.session.scalars(window))
        return Page(items, total or 0, page, size)

    def total_funds(self) -> Decimal:
        cents = self.session.scalar(
            select(func.coalesce(func.sum(Account.balance_cents), 0))
        )
        return from_cents(int(cents or 0))

    def statistics_by_type(self) -> list[TypeStatistics]:
        """COUNT, SUM, AVG, MIN, MAX with GROUP BY."""
        query = (
            select(
                Account.account_type,
                func.count(Account.id),
                func.sum(Account.balance_cents),
                func.avg(Account.balance_cents),
                func.min(Account.balance_cents),
                func.max(Account.balance_cents),
            )
            .group_by(Account.account_type)
            .order_by(Account.account_type)
        )
        return [
            TypeStatistics(
                kind,
                count,
                from_cents(int(total)),
                (Decimal(str(average)) / 100).quantize(Decimal("0.01")),
                from_cents(int(minimum)),
                from_cents(int(maximum)),
            )
            for kind, count, total, average, minimum, maximum in self.session.execute(
                query
            )
        ]

    def clients_with_totals(self) -> Sequence[tuple[str, int, Decimal]]:
        """JOIN + GROUP BY: every client with the number of accounts and total."""
        query = (
            select(
                Client.name,
                func.count(Account.id),
                func.coalesce(func.sum(Account.balance_cents), 0),
            )
            .select_from(Client)
            .outerjoin(Account)
            .group_by(Client.id)
            .order_by(
                func.coalesce(func.sum(Account.balance_cents), 0).desc(), Client.name
            )
        )
        return [
            (name, count, from_cents(int(total)))
            for name, count, total in self.session.execute(query)
        ]


class TransactionRepository(SqlAlchemyRepository[Transaction]):
    model = Transaction
    sortable = frozenset({"id", "created_at", "amount_cents"})

    def history(
        self, account_id: int, *, limit: int | None = None
    ) -> list[Transaction]:
        query = (
            select(Transaction)
            .where(Transaction.account_id == account_id)
            .order_by(Transaction.id.desc())
        )
        if limit is not None:
            query = query.limit(limit)
        return list(self.session.scalars(query))

    def turnover_by_kind(self) -> dict[str, Decimal]:
        query = select(Transaction.kind, func.sum(Transaction.amount_cents)).group_by(
            Transaction.kind
        )
        return {
            kind: from_cents(int(total)) for kind, total in self.session.execute(query)
        }
