"""Check test reports so a hollow run cannot pass the gate (R10.4).

Usage:
    python scripts/check_reports.py junit REPORT.xml [--require ID ...]
    python scripts/check_reports.py forge REPORT.json [--require ID ...]

Fails (exit 1) when the report has zero tests, any skipped, xfailed or failed
test, or when a required ID does not appear in any executed test name.
Standard library only, so it can check any environment.
"""

from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


@dataclass
class Summary:
    names: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def read_junit(path: str) -> Summary:
    summary = Summary()
    # Input is the JUnit file our own pytest run just wrote, never external data.
    root = ET.parse(path).getroot()  # noqa: S314
    for case in root.iter("testcase"):
        name = f"{case.get('classname', '')}::{case.get('name', '')}"
        summary.names.append(name)
        for tag in ("failure", "error"):
            if case.find(tag) is not None:
                summary.problems.append(f"{tag}: {name}")
        skipped = case.find("skipped")
        if skipped is not None:
            kind = "xfail" if "xfail" in (skipped.get("type", "") + skipped.get("message", "")) else "skipped"
            summary.problems.append(f"{kind}: {name}")
    return summary


def read_forge(path: str) -> Summary:
    summary = Summary()
    with open(path, encoding="utf-8") as handle:
        suites = json.load(handle)
    for suite, body in suites.items():
        for test, result in body.get("test_results", {}).items():
            name = f"{suite}::{test}"
            summary.names.append(name)
            status = result.get("status")
            if status != "Success":
                summary.problems.append(f"{str(status).lower()}: {name}")
    return summary


def check(summary: Summary, required: list[str]) -> list[str]:
    problems = list(summary.problems)
    if not summary.names:
        problems.append("no tests collected")
    for ident in required:
        if not any(ident in name for name in summary.names):
            problems.append(f"required ID not executed: {ident}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["junit", "forge"])
    parser.add_argument("report")
    parser.add_argument("--require", nargs="*", default=[])
    args = parser.parse_args(argv)
    summary = read_junit(args.report) if args.kind == "junit" else read_forge(args.report)
    problems = check(summary, args.require)
    for problem in problems:
        print(f"FAIL {problem}")
    print(f"{args.kind}: {len(summary.names)} tests, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
