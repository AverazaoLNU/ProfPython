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
│   └── data_processor/     # laboratory work 2
│       ├── data.py         # account records, account types
│       ├── decorators.py   # measure_time, record_operation
│       ├── processors.py   # search, index, grouping, filtering, sorting
│       ├── analytics.py    # aggregation, statistics, export, pipeline
│       ├── benchmark.py    # list vs dict vs set search
│       └── main.py         # entry point
├── tests/
│   ├── test_services.py    # tests of bank_manager (lab 1)
│   └── test_data_processor.py  # tests of data_processor (lab 2)
└── reports/
    ├── Lab_01_report.docx  # laboratory work 1 report
    ├── Lab_01_screenshots/
    ├── Lab_02_report.docx  # laboratory work 2 report
    └── Lab_02_screenshots/
```

## Author

Student: Liubomyr Pylypchuk

Group: FEP-33
