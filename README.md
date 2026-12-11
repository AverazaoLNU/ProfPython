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

## Laboratory work 5: reliable importer

Package `reliable_importer` imports bank operations
(`account_number, client, balance, operation, amount`), validates them and
exports valid records to JSON:

- custom exception hierarchy (`ApplicationError` -> `ConfigurationError`,
  `DataError` -> `DataImportError`, `RecordValidationError`, `DataExportError`)
  and exception chaining (`raise ... from error`);
- YAML configuration (`config.yaml`) with fail-fast validation, schema version
  and environment-variable overrides (`BANK_IMPORTER_SKIP_INVALID`,
  `BANK_IMPORTER_LOG_LEVEL`, `BANK_IMPORTER_INPUT`, `BANK_IMPORTER_OUTPUT`);
- streaming readers for CSV, JSON Lines, JSON and YAML behind one `Importer`
  Protocol, format chosen by extension, transparent `.gz` support;
- strict mode (first invalid record stops the import) and tolerant mode
  (invalid records are logged, counted and written to `output/errors.csv`);
- a withdrawal may not make the balance negative; amount limit from lab 1;
- atomic export: `<name>.tmp` -> replace, backup of the previous result,
  the temporary file is removed on any error;
- logging to console and a rotating file `logs/importer.log`; account numbers
  and client names are masked (`UA****0001`, `O. K.`).

```bash
python -m pip install -e ".[dev]"            # installs PyYAML
python -m reliable_importer                 # or: bank-importer (tolerant mode)
bank-importer --strict                      # stop at the first invalid record
python -m reliable_importer.experiments     # experiments, about 1 minute
```

Exit codes: 0 success, 1 data error, 2 configuration error,
3 invalid record in strict mode, 70 unexpected error.

## Laboratory work 6: automated testing

The test suite is split into `tests/unit` and `tests/integration`
(marker `integration`); shared fixtures are in `tests/conftest.py`
(fixture factory, parameterized fixture, autouse fixture, fixture with
teardown). Test doubles: `Mock` with `spec`/`create_autospec`, `AsyncMock`
for the async payment gateway (`bank_domain/gateway.py`), fakes
(`InMemoryRepository`, `FakeGateway`). Coverage settings (branch coverage,
`fail_under = 80`) are in `pyproject.toml`.

```bash
python -m pip install -e ".[dev]"            # pytest, pytest-cov, ...
python -m pytest                            # all tests
python -m pytest -m "not integration"       # unit tests only
python -m pytest --cov --cov-branch --cov-report=term-missing --cov-report=html
python scripts/lab6_coverage.py             # coverage + experiments -> coverage_output/
```

Without pytest-cov (no network) `scripts/lab6_coverage.py` falls back to
`scripts/stdlib_coverage.py`: statement + branch coverage measured with
`sys.monitoring` from the standard library (Python 3.12+).

Experiments (weak vs strong tests, coverage without assertions, branch
coverage, mock vs fake, flaky test, `tmp_path` isolation) are in
`examples/lab6`.

## Laboratory work 7: database (SQLite, SQLAlchemy, Alembic)

Package `bank_db` keeps clients, accounts and transactions in SQLite:

- ORM models `Client` 1-* `Account` 1-* `Transaction` (money as integer cents),
  constraints PRIMARY KEY, FOREIGN KEY ... ON DELETE CASCADE, UNIQUE, CHECK
  (`balance_cents >= 0`), `PRAGMA foreign_keys = ON` for every connection;
- Repository Pattern (generic repository with pagination and sorting,
  filters, JOIN, COUNT/SUM/AVG/MIN/MAX + GROUP BY) and Unit of Work;
- service layer with the operations of lab 1, CRUD, history and the atomic
  `transfer_money()` (commit of everything or rollback of everything);
- direct DB-API (`sqlite3`) parameterized search by account number;
- Alembic migrations: `0001` creates the tables, `0002` adds `account_type`.

```bash
python -m pip install -e ".[dev]"     # SQLAlchemy, Alembic
alembic upgrade head                  # migrate data/bank.db (or bank-db migrate)
bank-db demo                          # demo scenario on data/bank.db
python -m pytest tests/database -v    # integration tests on a temporary database
```

## Laboratory work 8: REST API and asynchronous programming

Package `bank_api` is a FastAPI service over the database layer of lab 7:

- resources `clients`, `accounts`, `transactions`, `transfers`; endpoints
  `POST /clients`, `POST /accounts`, `GET /accounts/{id}`,
  `GET /accounts/{id}/transactions`, `POST /accounts/{id}/deposit`,
  `POST /accounts/{id}/withdraw`, `POST /transfers` (atomic), plus GET lists
  with query parameters (filters, sorting, pagination), PATCH and DELETE;
- Pydantic schemas with validation (account number, amounts with two
  decimals, different accounts in a transfer), structured errors
  `{"error": {"code", "message"}}` with 400/404/409, 422 for invalid input;
- `POST /accounts/batch` and `bank-api client`: balances and history of
  several accounts concurrently through `httpx.AsyncClient`
  (`asyncio.Task` + `gather`, `Semaphore`, timeout, retry with exponential
  backoff); one shared AsyncClient is created in the lifespan of the app.

```bash
python -m pip install -e ".[dev]"            # FastAPI, Uvicorn, HTTPX, pytest-asyncio
uvicorn bank_api.api:app --reload            # or: bank-api serve; docs at /docs
bank-api client --ids 1 2 3 --concurrency 3  # async client against the server
python -m pytest tests/api -v                # API tests on a temporary database
```

Settings (environment): `BANK_DB_URL`, `BANK_API_SELF_URL`,
`BANK_API_HTTP_TIMEOUT`, `BANK_API_BATCH_TIMEOUT`, `BANK_API_RETRIES`,
`BANK_API_BACKOFF`, `BANK_API_CONCURRENCY`.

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
├── config.yaml             # configuration of the importer (lab 5)
├── alembic.ini             # Alembic configuration (lab 7)
├── migrations/             # Alembic environment and revisions 0001, 0002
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
│   ├── bank_domain/        # laboratory work 4
│   │   ├── value_objects.py    # Money, AccountNumber (frozen)
│   │   ├── models.py       # Customer, Transaction, Account, CurrentAccount, SavingsAccount
│   │   ├── policies.py     # interest strategies
│   │   ├── protocols.py    # Notifier, Clock, Identifiable
│   │   ├── notifiers.py    # concrete notifiers and clocks
│   │   ├── repositories.py # Repository ABC, generic InMemoryRepository
│   │   ├── factory.py      # account factory
│   │   ├── dto.py          # TypedDict payloads
│   │   ├── generics.py     # Result[T], constrained TypeVar
│   │   ├── services.py     # BankService (application layer)
│   │   ├── container.py    # manual DI container
│   │   ├── gateway.py      # async payment gateway, AsyncWithdrawalService
│   │   ├── experiments.py  # DI and inheritance vs composition
│   │   └── main.py         # demo scenario
│   ├── bank_api/           # laboratory work 8
│   │   ├── api.py          # FastAPI application, endpoints, error handlers
│   │   ├── schemas.py      # Pydantic request/response models
│   │   ├── services.py     # REST ids -> lab 7 service layer
│   │   ├── external_api.py # httpx.AsyncClient, Semaphore, timeout, retry
│   │   ├── config.py       # settings from environment variables
│   │   └── main.py         # bank-api serve | client
│   ├── bank_db/            # laboratory work 7
│   │   ├── database.py     # engine, session factory, Base, PRAGMA foreign_keys
│   │   ├── models.py       # Client, Account, Transaction
│   │   ├── repositories.py # generic + client/account/transaction repositories
│   │   ├── unit_of_work.py # one session = one transaction
│   │   ├── services.py     # CRUD, operations, transfer_money()
│   │   ├── dbapi.py        # sqlite3: parameterized query
│   │   ├── migrations.py   # alembic upgrade/downgrade from Python
│   │   └── main.py         # bank-db demo
│   └── reliable_importer/  # laboratory work 5
│       ├── exceptions.py   # exception hierarchy
│       ├── models.py       # BankRecord, Operation, masking of bank details
│       ├── config.py       # YAML configuration, validation, env overrides
│       ├── logging_config.py   # rotating log file, masking filter
│       ├── utils.py        # logged_operation, retry, gzip-aware open
│       ├── readers.py      # Importer Protocol: CSV, JSON Lines, JSON, YAML
│       ├── validators.py   # ValidationPolicy, parse_record
│       ├── services.py     # strict/tolerant streaming import, statistics
│       ├── exporters.py    # JSON/JSON Lines export, atomic output, error CSV
│       ├── ledger.py       # applying imported records to BankService
│       ├── experiments.py  # experiments 1-5
│       └── main.py         # entry point
├── examples/               # type errors (lab 4), test experiments (lab6/)
├── scripts/
│   ├── check.py            # ruff + mypy + pytest (+ coverage)
│   ├── lab6_coverage.py    # coverage reports and experiments of lab 6
│   └── stdlib_coverage.py  # coverage without third-party packages
├── data/
│   ├── input.csv           # sample operations (lab 3)
│   ├── bank_accounts.csv   # input of the importer (lab 5)
│   └── branches/           # several CSV files in sub-folders
├── tests/
│   ├── test_services.py    # tests of bank_manager (lab 1)
│   ├── test_data_processor.py  # tests of data_processor (lab 2)
│   ├── test_stream_processor.py  # tests of stream_processor (lab 3)
│   ├── test_bank_domain.py # tests of bank_domain (lab 4)
│   ├── test_reliable_importer.py  # tests of reliable_importer (lab 5)
│   ├── conftest.py         # shared fixtures (lab 6)
│   ├── support.py          # type aliases and constants for tests
│   ├── unit/               # unit tests (lab 6)
│   ├── integration/        # integration tests (lab 6)
│   ├── database/           # database integration tests (lab 7)
│   └── api/                # REST API tests (lab 8)
└── reports/
    ├── Lab_01_report.docx  # laboratory work 1 report
    ├── Lab_01_screenshots/
    ├── Lab_02_report.docx  # laboratory work 2 report
    ├── Lab_03_report.docx  # laboratory work 3 report
    ├── Lab_04_report.docx  # laboratory work 4 report
    ├── Lab_05_report.docx  # laboratory work 5 report
    ├── Lab_06_report.docx  # laboratory work 6 report
    ├── Lab_07_report.docx  # laboratory work 7 report
    └── Lab_08_report.docx  # laboratory work 8 report
```

## Author

Student: Liubomyr Pylypchuk

Group: FEP-33
