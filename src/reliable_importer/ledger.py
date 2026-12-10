"""Applying imported records to the bank domain model (labs 4 + 5 together)."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field

from bank_domain.exceptions import DomainError
from bank_domain.models import Customer
from bank_domain.services import BankService
from bank_domain.value_objects import Money
from reliable_importer.models import BankRecord, Operation, mask_account

logger = logging.getLogger(__name__)


@dataclass
class LedgerReport:
    opened: int = 0
    applied: int = 0
    rejected: list[str] = field(default_factory=list)


def apply_to_bank(records: Iterable[BankRecord], bank: BankService) -> LedgerReport:
    """Open missing accounts (current, with the imported balance) and apply
    every operation through BankService, so all domain rules are enforced again.

    A record rejected by the domain is reported, the rest continue.
    """
    report = LedgerReport()
    customers: dict[str, Customer] = {}
    for record in records:
        if bank.find_account(record.account_number) is None:
            customer = customers.get(record.client)
            if customer is None:
                customer = Customer(len(customers) + 1, record.client)
                customers[record.client] = customer
                bank.register_customer(customer)
            bank.open_account(
                "current",
                record.account_number,
                customer.id,
                Money(record.balance, record.currency),
            )
            report.opened += 1
        amount = Money(record.amount, record.currency)
        try:
            if record.operation is Operation.DEPOSIT:
                bank.deposit(record.account_number, amount)
            else:
                bank.withdraw(record.account_number, amount)
        except DomainError as error:
            masked = mask_account(record.account_number)
            logger.warning("Operation on %s rejected: %s", masked, type(error).__name__)
            report.rejected.append(record.account_number)
            continue
        report.applied += 1
    return report
