"""Unit of Work: one session = one database transaction for a business operation."""

from types import TracebackType
from typing import Self

from sqlalchemy.orm import Session, sessionmaker

from bank_db.repositories import (
    AccountRepository,
    ClientRepository,
    TransactionRepository,
)


class UnitOfWork:
    """with UnitOfWork(factory) as uow: ... ; uow.commit()

    Leaving the block without commit() - normally or through an exception -
    rolls the transaction back, so a half-done operation is never stored.
    """

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._factory = session_factory

    def __enter__(self) -> Self:
        self.committed = False
        self.session = self._factory()
        self.clients = ClientRepository(self.session)
        self.accounts = AccountRepository(self.session)
        self.transactions = TransactionRepository(self.session)
        return self

    def commit(self) -> None:
        self.session.commit()
        self.committed = True

    def rollback(self) -> None:
        self.session.rollback()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if exc_type is not None and not self.committed:
            self.rollback()  # explicit ROLLBACK of everything done in the block
        # close() ends the transaction too: changes without commit() are
        # discarded, already loaded objects stay readable (detached)
        self.session.close()
