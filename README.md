# Bank Manager

Laboratory project for the course **"Professional Python"**
(Ivan Franko National University of Lviv).

Variant 4 — **bank accounts accounting system**. The project is developed
through all ten laboratory works: from a structured console application
(lab 1) to a tested, containerised REST service with CI/CD (lab 10).

## Features

- account model: client name, account number (`UA` + 8 digits), balance
- deposit and withdrawal; **the balance can never become negative**
- balance check and search of an account by number
- total amount of funds on all accounts
- search by several criteria (client name, balance range)
- sorting by client, number or balance
- statistics: average, minimum, maximum, low-balance accounts
- menu-driven interface with input validation and custom exceptions

## Requirements

Python 3.11+

## Installation

```bash
python -m venv .venv
```

Activate the virtual environment:

```bash
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate
```

Install the package in editable mode:

```bash
python -m pip install -e .
```

Install together with development tools (pytest, ruff, mypy):

```bash
python -m pip install -e ".[dev]"
```

## Run

Interactive menu:

```bash
python -m bank_manager.main
# or
python -m bank_manager
# or console command
bank-manager
```

Non-interactive demonstration of all operations:

```bash
bank-manager --demo
```

Example output (fragment):

```text
All accounts:
  Number      Client                             Balance
  ------------------------------------------------------
  UA00000001  Olena Kovalenko              12 500.00 UAH
  UA00000002  Taras Melnyk                    850.50 UAH
  UA00000003  Iryna Bondar                 43 200.00 UAH

Withdraw 5 000.00 rejected: Insufficient funds on UA00000002: balance 350.00, requested 5000.00.

Total funds on all accounts: 63 350.75 UAH
```

## Laboratory work 2: data processor

Package `data_processor` analyses structured bank account data
(number, client, balance, account type):

- search by account number: linear search in a `list` and a dict-index;
- grouping by account type (`defaultdict`) and nested grouping by balance tier;
- total funds, average balance, account with the largest balance;
- filtering by minimum balance (closure) and by any fields (`**kwargs`);
- sorting by balance (`lambda` key), `Counter` statistics by type;
- `deque` history of the last operations (parametrized decorator);
- summary export to JSON, pipeline processing, benchmark list vs dict.

```bash
python -m data_processor.main                        # full demo
python -m data_processor.main --section grouping     # one part only
python -m data_processor.main --benchmark            # list vs dict search
python -m data_processor.main --export summary.json  # save summary
# or the console command: data-processor
```

Sections: `structures`, `search`, `grouping`, `aggregation`, `functions`.

### Complexity of the main operations

| Operation | Structure | Complexity |
| --- | --- | --- |
| search by number | `list` (`find_account_linear`) | O(n) |
| building the index | dict comprehension | O(n) |
| search by number | `dict` (`index.get`) | O(1) average |
| membership test | `set` | O(1) average |
| grouping by type | `defaultdict` | O(n) |
| sorting by balance | `sorted` | O(n log n) |

## Laboratory work 3: stream processor

Package `stream_processor` processes a CSV stream of bank operations
(`account_number,client,balance,operation,amount`) lazily, record by record:

```
CSV file(s) -> read_lines() -> clean_lines() -> parse_csv_rows()
            -> validate_rows() -> normalize_clients() -> filter (client / balance)
            -> apply_operations() -> batch_summaries() / aggregate() -> report
```

- streaming validation of account numbers, balances and amounts (invalid rows counted);
- deposits and withdrawals applied one by one, a negative balance is never allowed;
- search by account number with early termination, first N matching accounts;
- streaming total funds, fixed-size and dynamic batches, export to a new CSV;
- custom iterable/iterator, recursive generator over folders, `yield from`,
  `itertools` (`islice`, `chain`, `count`, `accumulate`, `pairwise`, `groupby`,
  `takewhile`);
- eager vs lazy experiment: time, peak memory, time to first result.

```bash
python -m stream_processor.main                          # demo on data/input.csv
python -m stream_processor.main --input data/branches    # several files (chain)
python -m stream_processor.main --client melnyk --first 10
python -m stream_processor.main --export output/applied.csv
python -m stream_processor.main --generate 100000 --input data/generated/ops.csv
python -m stream_processor.main --experiment             # takes about 1-2 minutes
# or the console command: stream-processor
```

## Laboratory work 4: bank domain

Package `bank_domain` is a typed object model of the bank:

- value objects `Money` and `AccountNumber` (`frozen=True` dataclasses);
- entities `Customer`, `Transaction`, abstract `Account` (ABC) with subclasses
  `CurrentAccount` (fee per withdrawal) and `SavingsAccount` (interest strategy,
  limited withdrawals); the balance is a read-only property and never negative;
- `Notifier` and `Clock` Protocols, generic `Repository[K, E]` (ABC) and
  `InMemoryRepository`, `TypedDict` payloads, account factory, `Result[T]`;
- `BankService` with dependency injection: deposit, withdraw, balance check,
  search, total funds, transfer, interest;
- experiments: hard-coded dependency vs DI, inheritance vs composition;
- type-checking experiment: `examples/type_errors.py` (3 deliberate errors)
  and `examples/type_errors_fixed.py`.

```bash
python -m bank_domain.main          # or: bank-domain
python -m mypy --strict examples/type_errors.py         # shows 3 errors
python -m mypy --strict examples/type_errors_fixed.py   # success
python scripts/check.py             # ruff + mypy --strict + pytest
```

## Tests and checks

```bash
python -m pytest
python -m mypy src tests
python -m ruff check src tests
```

## Project structure

```text
ProfPython/
├── pyproject.toml          # project metadata and build configuration
├── README.md
├── .gitignore
├── src/
│   ├── bank_manager/       # laboratory work 1
│   │   ├── __init__.py     # package marker, version
│   │   ├── __main__.py     # `python -m bank_manager`
│   │   ├── config.py       # configuration constants
│   │   ├── exceptions.py   # custom exceptions
│   │   ├── models.py       # data models (Account, BalanceStatistics)
│   │   ├── services.py     # business logic
│   │   ├── cli.py          # console input/output and menu
│   │   └── main.py         # application entry point
│   ├── data_processor/     # laboratory work 2
│   │   ├── data.py         # account records, account types
│   │   ├── decorators.py   # measure_time, record_operation
│   │   ├── processors.py   # search, index, grouping, filtering, sorting
│   │   ├── analytics.py    # aggregation, statistics, export, pipeline
│   │   ├── benchmark.py    # list vs dict vs set search
│   │   └── main.py         # entry point
│   ├── stream_processor/   # laboratory work 3
│   │   ├── models.py       # OperationRecord, AppliedOperation, BatchSummary
│   │   ├── readers.py      # streaming readers, recursive file search, chain
│   │   ├── parsers.py      # CSV parsing
│   │   ├── filters.py      # validation, filtering, search
│   │   ├── transformations.py  # normalization, applying operations
│   │   ├── batches.py      # fixed and dynamic batches
│   │   ├── analytics.py    # streaming aggregation, itertools helpers
│   │   ├── iterators.py    # custom iterable/iterator, infinite generators
│   │   ├── pipeline.py     # building the lazy pipeline
│   │   ├── export.py       # streaming CSV export
│   │   ├── generate.py     # large test data sets
│   │   ├── experiment.py   # eager vs lazy experiment
│   │   └── main.py         # entry point
│   └── bank_domain/        # laboratory work 4
│       ├── value_objects.py    # Money, AccountNumber (frozen)
│       ├── models.py       # Customer, Transaction, Account, CurrentAccount, SavingsAccount
│       ├── policies.py     # interest strategies
│       ├── protocols.py    # Notifier, Clock, Identifiable
│       ├── notifiers.py    # concrete notifiers and clocks
│       ├── repositories.py # Repository ABC, generic InMemoryRepository
│       ├── factory.py      # account factory
│       ├── dto.py          # TypedDict payloads
│       ├── generics.py     # Result[T], constrained TypeVar
│       ├── services.py     # BankService (application layer)
│       ├── container.py    # manual DI container
│       ├── experiments.py  # DI and inheritance vs composition
│       └── main.py         # demo scenario
├── examples/               # type errors for the lab 4 experiment
├── scripts/check.py        # ruff + mypy + pytest
├── data/
│   ├── input.csv           # sample operations (lab 3)
│   └── branches/           # several CSV files in sub-folders
├── tests/
│   ├── test_services.py    # tests of bank_manager (lab 1)
│   ├── test_data_processor.py  # tests of data_processor (lab 2)
│   ├── test_stream_processor.py  # tests of stream_processor (lab 3)
│   └── test_bank_domain.py # tests of bank_domain (lab 4)
└── reports/
    ├── Lab_01_report.docx  # laboratory work 1 report
    ├── Lab_01_screenshots/
    ├── Lab_02_report.docx  # laboratory work 2 report
    ├── Lab_03_report.docx  # laboratory work 3 report
    └── Lab_04_report.docx  # laboratory work 4 report
```

## Author

Student: Liubomyr Pylypchuk

Group: FEP-33
