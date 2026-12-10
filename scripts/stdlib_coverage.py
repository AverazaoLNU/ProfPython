"""Statement + branch coverage without third-party packages (Python 3.12+).

A fallback for machines where pytest-cov cannot be installed (no network).
It follows the method of coverage.py: executed lines and line-to-line arcs are
recorded with sys.monitoring; statements and branch points come from the AST.
Branch points are `if`, `while` and `for`; each has two destinations (into the
body / past it). Numbers can differ slightly from coverage.py.

    python scripts/stdlib_coverage.py --source src/bank_domain src/reliable_importer
        --omit __main__.py --html htmlcov_stdlib -- [pytest arguments]
"""

import argparse
import ast
import html
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from types import CodeType, FrameType
from typing import Any

import pytest

EXCLUDE = [
    re.compile(r"if __name__ == .__main__.:"),
    re.compile(r"raise AssertionError\(.unreachable.\)"),
    re.compile(r"^\s*\.\.\.\s*$"),
    re.compile(r"#\s*pragma: no cover"),
]
TOOL = sys.monitoring.COVERAGE_ID


@dataclass
class Branch:
    line: int
    header: set[int]
    body: tuple[int, int]
    taken_in: bool = False
    taken_out: bool = False
    out_targets: set[int] = field(default_factory=set)


@dataclass
class FileReport:
    path: Path
    statements: dict[int, set[int]]
    branches: list[Branch]
    executed: set[int]

    @property
    def missing(self) -> list[int]:
        return sorted(
            first
            for first, lines in self.statements.items()
            if not lines & self.executed
        )

    @property
    def branch_total(self) -> int:
        return 2 * len(self.branches)

    @property
    def branch_hit(self) -> int:
        return sum(b.taken_in + b.taken_out for b in self.branches)

    @property
    def partial(self) -> list[Branch]:
        return [
            b
            for b in self.branches
            if (b.taken_in or b.taken_out) and not (b.taken_in and b.taken_out)
        ]

    def percent(self, *, branches: bool = True) -> float:
        total = len(self.statements) + (self.branch_total if branches else 0)
        hit = len(self.statements) - len(self.missing)
        hit += self.branch_hit if branches else 0
        return 100.0 * hit / total if total else 100.0


class Recorder:
    def __init__(self, roots: list[Path], omit: list[str]) -> None:
        self.roots = [str(root.resolve()) for root in roots]
        self.omit = omit
        self.lines: dict[str, set[int]] = defaultdict(set)
        self.arcs: dict[str, set[tuple[int, int]]] = defaultdict(set)
        self.last: dict[int, int] = {}

    def wanted(self, filename: str) -> bool:
        return filename.startswith(tuple(self.roots)) and not filename.endswith(
            tuple(self.omit)
        )

    def on_line(self, code: CodeType, line: int) -> Any:
        if not self.wanted(code.co_filename):
            return sys.monitoring.DISABLE
        frame: FrameType = sys._getframe(1)
        self.lines[code.co_filename].add(line)
        previous = self.last.get(id(frame))
        if previous is not None:
            self.arcs[code.co_filename].add((previous, line))
        self.last[id(frame)] = line
        return None

    def on_exit(self, code: CodeType, offset: int, *args: object) -> Any:
        if not self.wanted(code.co_filename):
            return sys.monitoring.DISABLE
        self._close(code)
        return None

    def on_unwind(self, code: CodeType, offset: int, *args: object) -> Any:
        # PY_UNWIND cannot be disabled per location
        if self.wanted(code.co_filename):
            self._close(code)
        return None

    def _close(self, code: CodeType) -> None:
        frame = sys._getframe(2)
        previous = self.last.pop(id(frame), None)
        if previous is not None:
            self.arcs[code.co_filename].add((previous, -code.co_firstlineno))

    def start(self) -> None:
        sys.monitoring.use_tool_id(TOOL, "stdlib_coverage")
        events = sys.monitoring.events
        sys.monitoring.register_callback(TOOL, events.LINE, self.on_line)
        for event in (events.PY_RETURN, events.PY_YIELD):
            sys.monitoring.register_callback(TOOL, event, self.on_exit)
        sys.monitoring.register_callback(TOOL, events.PY_UNWIND, self.on_unwind)
        sys.monitoring.set_events(
            TOOL, events.LINE | events.PY_RETURN | events.PY_YIELD | events.PY_UNWIND
        )

    def stop(self) -> None:
        sys.monitoring.set_events(TOOL, 0)
        sys.monitoring.free_tool_id(TOOL)


def excluded_lines(source: list[str], tree: ast.Module) -> set[int]:
    hits = {
        n for n, text in enumerate(source, 1) if any(p.search(text) for p in EXCLUDE)
    }
    result = set(hits)
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and node.lineno in hits:
            result.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return result


def is_docstring(node: ast.stmt, parent: ast.AST) -> bool:
    body = getattr(parent, "body", [])
    return (
        bool(body)
        and body[0] is node
        and isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def analyse(path: Path) -> tuple[dict[int, set[int]], list[Branch]]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text)
    skip = excluded_lines(text.splitlines(), tree)
    statements: dict[int, set[int]] = {}
    branches: list[Branch] = []
    for parent in ast.walk(tree):
        for name in ("body", "orelse", "finalbody", "handlers"):
            nodes = getattr(parent, name, None)
            if not isinstance(nodes, list):
                continue
            for node in nodes:
                if not isinstance(node, ast.stmt) or is_docstring(node, parent):
                    continue
                if node.lineno in skip:
                    continue
                inner = getattr(node, "body", None)
                start = node.lineno
                decorators = getattr(node, "decorator_list", [])
                if decorators:
                    start = min(d.lineno for d in decorators)
                if inner:
                    end = inner[0].lineno - 1
                    end = max(end, node.lineno)
                else:
                    end = node.end_lineno or node.lineno
                statements[start] = set(range(start, end + 1))
                if isinstance(node, ast.If | ast.While | ast.For | ast.AsyncFor):
                    test = getattr(node, "test", None) or getattr(node, "iter", None)
                    if isinstance(node, ast.While) and isinstance(test, ast.Constant):
                        continue  # `while True:` has no "false" branch
                    header_end = test.end_lineno if test is not None else node.lineno
                    body = (node.body[0].lineno, node.body[-1].end_lineno or 0)
                    branches.append(
                        Branch(
                            node.lineno,
                            set(range(start, (header_end or start) + 1)),
                            body,
                        )
                    )
    return statements, branches


def build_reports(recorder: Recorder, files: list[Path]) -> list[FileReport]:
    reports = []
    for path in files:
        key = str(path.resolve())
        statements, branches = analyse(path)
        arcs = recorder.arcs.get(key, set())
        for branch in branches:
            low, high = branch.body
            for src, dst in arcs:
                if src not in branch.header:
                    continue
                if low <= dst <= high:
                    branch.taken_in = True
                elif dst not in branch.header:
                    branch.taken_out = True
                    branch.out_targets.add(dst)
        reports.append(
            FileReport(path, statements, branches, recorder.lines.get(key, set()))
        )
    return reports


def ranges(numbers: list[int]) -> str:
    parts: list[str] = []
    for n in numbers:
        if parts and "-" not in parts[-1].split(",")[-1] and int(parts[-1]) == n - 1:
            parts[-1] = f"{parts[-1]}-{n}"
        elif parts and "-" in parts[-1] and int(parts[-1].split("-")[1]) == n - 1:
            parts[-1] = f"{parts[-1].split('-')[0]}-{n}"
        else:
            parts.append(str(n))
    return ", ".join(parts)


def missing_text(report: FileReport) -> str:
    items = report.missing[:]
    text = ranges(items)
    # coverage.py style: the arc that never happened, "->exit" = past the body
    partial = [
        f"{b.line}->{b.body[0]}" if not b.taken_in else f"{b.line}->exit"
        for b in report.partial
    ]
    return ", ".join(x for x in (text, ", ".join(partial)) if x)


def table(reports: list[FileReport], base: Path, *, branches: bool = True) -> str:
    if not branches:
        return statement_table(reports, base)
    rows = [("Name", "Stmts", "Miss", "Branch", "BrPart", "Cover", "Missing")]
    totals = [0, 0, 0, 0]
    for r in reports:
        name = r.path.resolve().relative_to(base).as_posix()
        miss = len(r.missing)
        rows.append(
            (
                name,
                str(len(r.statements)),
                str(miss),
                str(r.branch_total),
                str(len(r.partial)),
                f"{r.percent():.0f}%",
                missing_text(r),
            )
        )
        totals[0] += len(r.statements)
        totals[1] += miss
        totals[2] += r.branch_total
        totals[3] += r.branch_total - r.branch_hit
    stmts, miss, br, br_miss = totals
    cover = 100.0 * (stmts - miss + br - br_miss) / (stmts + br)
    partial = sum(len(r.partial) for r in reports)
    rows.append(
        ("TOTAL", str(stmts), str(miss), str(br), str(partial), f"{cover:.0f}%", "")
    )
    width = [max(len(row[i]) for row in rows) for i in range(6)]
    lines = []
    for index, row in enumerate(rows):
        cells = [row[0].ljust(width[0])] + [row[i].rjust(width[i]) for i in range(1, 6)]
        lines.append("   ".join(cells) + ("   " + row[6] if row[6] else ""))
        if index == 0 or index == len(rows) - 2:
            lines.append("-" * len(lines[0]))
    return "\n".join(lines)


def statement_table(reports: list[FileReport], base: Path) -> str:
    rows = [("Name", "Stmts", "Miss", "Cover", "Missing")]
    stmts = miss = 0
    for r in reports:
        name = r.path.resolve().relative_to(base).as_posix()
        rows.append(
            (
                name,
                str(len(r.statements)),
                str(len(r.missing)),
                f"{r.percent(branches=False):.0f}%",
                ranges(r.missing),
            )
        )
        stmts += len(r.statements)
        miss += len(r.missing)
    rows.append(
        ("TOTAL", str(stmts), str(miss), f"{100 * (stmts - miss) / stmts:.0f}%", "")
    )
    width = [max(len(row[i]) for row in rows) for i in range(4)]
    lines = []
    for index, row in enumerate(rows):
        cells = [row[0].ljust(width[0])] + [row[i].rjust(width[i]) for i in range(1, 4)]
        lines.append("   ".join(cells) + ("   " + row[4] if row[4] else ""))
        if index == 0 or index == len(rows) - 2:
            lines.append("-" * len(lines[0]))
    return "\n".join(lines)


def write_html(reports: list[FileReport], base: Path, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    style = (
        "body{font-family:Segoe UI,Arial,sans-serif;margin:24px;color:#222}"
        "table{border-collapse:collapse}"
        "td,th{padding:4px 12px;border-bottom:1px solid #ddd}"
        "th{background:#f3f3f3;text-align:left}.n{text-align:right}"
        "pre{margin:0;font:13px Consolas,monospace}.run{background:#ddffdd}"
        ".mis{background:#ffdddd}.par{background:#ffffcc}"
        ".ln{color:#999;padding-right:12px}"
    )
    index = [
        "<html><head><meta charset='utf-8'><title>Coverage report</title>",
        f"<style>{style}</style></head><body><h1>Coverage report</h1>",
        "<p>statements + branches, scripts/stdlib_coverage.py (sys.monitoring)</p>",
        "<table><tr><th>Module</th><th>statements</th><th>missing</th>",
        "<th>branches</th><th>partial</th><th>coverage</th></tr>",
    ]
    for r in reports:
        name = r.path.resolve().relative_to(base).as_posix()
        page = name.replace("/", "_") + ".html"
        index.append(
            f"<tr><td><a href='{page}'>{name}</a></td>"
            f"<td class=n>{len(r.statements)}</td>"
            f"<td class=n>{len(r.missing)}</td><td class=n>{r.branch_total}</td>"
            f"<td class=n>{len(r.partial)}</td><td class=n>{r.percent():.0f}%</td></tr>"
        )
        missing = {line for first in r.missing for line in r.statements[first]}
        partial = {b.line for b in r.partial}
        body = []
        for number, text in enumerate(
            r.path.read_text(encoding="utf-8").splitlines(), 1
        ):
            css = (
                "mis"
                if number in missing
                else "par"
                if number in partial
                else ("run" if number in r.executed else "")
            )
            body.append(
                f"<tr class='{css}'><td class=ln>{number}</td>"
                f"<td><pre>{html.escape(text) or ' '}</pre></td></tr>"
            )
        (directory / page).write_text(
            f"<html><head><meta charset='utf-8'><style>{style}</style></head><body>"
            f"<h2>{name}: {r.percent():.0f}%</h2><p>{len(r.statements)} statements, "
            f"{len(r.missing)} missing, {r.branch_total} branches, "
            f"{len(r.partial)} partial"
            f"</p><table>{''.join(body)}</table></body></html>",
            encoding="utf-8",
        )
    index.append("</table></body></html>")
    (directory / "index.html").write_text("".join(index), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", nargs="+", type=Path, required=True)
    parser.add_argument("--omit", nargs="*", default=[])
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", type=Path)
    parser.add_argument("--no-branch", action="store_true", help="statements only")
    parser.add_argument("pytest_args", nargs="*")
    args = parser.parse_args()

    recorder = Recorder(args.source, args.omit)
    recorder.start()
    try:
        code = pytest.main(args.pytest_args)
    finally:
        recorder.stop()
    files = sorted(
        p
        for root in args.source
        for p in ([root] if root.is_file() else root.rglob("*.py"))
        if not str(p).endswith(tuple(args.omit))
    )
    base = Path.cwd()
    reports = build_reports(recorder, files)
    kind = "statements" if args.no_branch else "statements + branches"
    print(f"\nCoverage ({kind}, sys.monitoring):")
    print(table(reports, base, branches=not args.no_branch))
    if args.html:
        write_html(reports, base, args.html)
    if args.json:
        args.json.write_text(
            json.dumps(
                {
                    r.path.resolve().relative_to(base).as_posix(): {
                        "statements": len(r.statements),
                        "missing": r.missing,
                        "branches": r.branch_total,
                        "branch_hit": r.branch_hit,
                        "partial": [b.line for b in r.partial],
                        "partial_detail": [
                            {"line": b.line, "in": b.taken_in, "out": b.taken_out}
                            for b in r.partial
                        ],
                        "percent": round(r.percent(), 2),
                        "percent_statements": round(r.percent(branches=False), 2),
                    }
                    for r in reports
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return int(code)


if __name__ == "__main__":
    sys.exit(main())
