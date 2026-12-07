"""Custom exception hierarchy of the bank domain."""


class DomainError(Exception):
    """Base class for all domain errors."""


class InvalidValueError(DomainError):
    """A value object received an invalid value (amount, currency, number)."""


class CurrencyMismatchError(DomainError):
    """Money in different currencies cannot be combined."""


class InsufficientFundsError(DomainError):
    """A withdrawal would make the balance negative."""


class WithdrawalLimitError(DomainError):
    """A savings account exceeded the number of withdrawals per period."""


class EntityNotFoundError(DomainError):
    """No entity with the given key in a repository."""


class DuplicateEntityError(DomainError):
    """An entity with the same key already exists in a repository."""
