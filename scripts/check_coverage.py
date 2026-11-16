"""Enforce coverage thresholds from design §11 (R10.4).

Usage: python scripts/check_coverage.py coverage.json

Fails unless overall Python LINE coverage is at least 85% and BRANCH coverage
is at least 90% for each critical module. Reads `coverage json` output.
Standard library only.
"""

from __future__ import annotations

import json
import sys

OVERALL_LINES = 85.0
CRITICAL_BRANCHES = 90.0
CRITICAL = ["curve", "commitments", "signing", "merkle", "baseline", "bad_setup"]


def pct(covered: int, total: int) -> float:
    return 100.0 if total == 0 else 100.0 * covered / total


def main(argv: list[str]) -> int:
    with open(argv[1], encoding="utf-8") as handle:
        report = json.load(handle)
    problems = []
    totals = report["totals"]
    lines = pct(totals["covered_lines"], totals["num_statements"])
    print(f"overall lines {lines:.2f}% (need {OVERALL_LINES}%)")
    if lines < OVERALL_LINES:
        problems.append(f"overall line coverage {lines:.2f}% < {OVERALL_LINES}%")
    files = {path.replace("\\", "/"): data["summary"] for path, data in report["files"].items()}
    for module in CRITICAL:
        match = [s for p, s in files.items() if p.endswith(f"pbill/{module}.py")]
        if not match:
            problems.append(f"critical module {module} missing from report")
            continue
        branches = pct(match[0]["covered_branches"], match[0]["num_branches"])
        print(f"{module}: branches {branches:.2f}% (need {CRITICAL_BRANCHES}%)")
        if branches < CRITICAL_BRANCHES:
            problems.append(f"{module} branch coverage {branches:.2f}% < {CRITICAL_BRANCHES}%")
    for problem in problems:
        print(f"FAIL {problem}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
