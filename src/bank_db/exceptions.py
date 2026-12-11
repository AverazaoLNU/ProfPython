"""Errors of the persistence/service layer."""


class BankDbError(Exception):
    """Base class of expected errors of the bank database application."""


class NotFoundError(BankDbError):
    """A client or an account does not exist."""


class InvalidDataError(BankDbError):
    """A value does not satisfy the business rules (number format, amount, name)."""


class InsufficientFundsError(BankDbError):
    """The operation would make a balance negative."""


class DuplicateError(BankDbError):
    """A UNIQUE constraint was violated (account number or e-mail already used)."""
