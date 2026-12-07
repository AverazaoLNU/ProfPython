"""Design experiments: hard-coded dependency vs DI, inheritance vs composition."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from bank_domain.models import Customer
from bank_domain.notifiers import ConsoleNotifier
from bank_domain.protocols import Notifier

# ===================== Experiment 1: DI =====================


class HardcodedAlertService:
    """Variant A: the service creates its concrete dependency itself.

    To test it without printing, or to send SMS instead, the class itself
    has to be changed: it depends on ConsoleNotifier, a concrete class.
    """

    def __init__(self) -> None:
        self.notifier = ConsoleNotifier()

    def alert(self, customer: Customer, message: str) -> None:
        self.notifier.notify(customer, message)


class InjectedAlertService:
    """Variant B: the dependency is passed in and typed by a Protocol (DIP)."""

    def __init__(self, notifier: Notifier) -> None:
        self.notifier = notifier

    def alert(self, customer: Customer, message: str) -> None:
        self.notifier.notify(customer, message)


# ============ Experiment 2: inheritance vs composition ============
# Task: turn statement lines "UA00000001;deposit;100.00" into readable text.

Row = tuple[str, str, Decimal]


class BaseStatementProcessor(ABC):
    """Inheritance: the algorithm is fixed, steps are overridden in subclasses."""

    def process(self, lines: list[str]) -> list[str]:
        rows = [self.parse(line) for line in lines]
        return [self.format(row) for row in rows if self.is_valid(row)]

    @abstractmethod
    def parse(self, line: str) -> Row: ...

    def is_valid(self, row: Row) -> bool:
        return row[2] > 0

    def format(self, row: Row) -> str:
        return f"{row[0]} {row[1]} {row[2]}"


class CsvStatementProcessor(BaseStatementProcessor):
    def parse(self, line: str) -> Row:
        number, operation, amount = line.split(";")
        return number, operation, Decimal(amount)


class CsvUpperStatementProcessor(CsvStatementProcessor):
    """Changing only the output format already needs a new subclass."""

    def format(self, row: Row) -> str:
        return super().format(row).upper()


class Parser(Protocol):
    def __call__(self, line: str) -> Row: ...


class Validator(Protocol):
    def __call__(self, row: Row) -> bool: ...


class Formatter(Protocol):
    def __call__(self, row: Row) -> str: ...


def parse_csv(line: str) -> Row:
    number, operation, amount = line.split(";")
    return number, operation, Decimal(amount)


def positive_amount(row: Row) -> bool:
    return row[2] > 0


def plain_format(row: Row) -> str:
    return f"{row[0]} {row[1]} {row[2]}"


@dataclass
class StatementProcessor:
    """Composition: the processor HAS a parser, a validator and a formatter.

    Each part can be replaced or tested on its own; new combinations need no
    new classes: StatementProcessor(parse_csv, positive_amount, str.upper ...).
    """

    parser: Parser
    validator: Validator
    formatter: Formatter

    def process(self, lines: list[str]) -> list[str]:
        rows = (self.parser(line) for line in lines)
        return [self.formatter(row) for row in rows if self.validator(row)]
