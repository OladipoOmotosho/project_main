"""Run directories, manifests, timing statistics and results-log rows (design §8, R8.1 to R8.4).

Every reported number becomes one row of results_log.csv with the exact
command. Unmeasured values get no row. Raw per-repetition data and the
manifest live in results/<run_id>/ (untracked).
"""

from __future__ import annotations

import csv
import json
import math
import platform
import shlex
import statistics
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LOG_COLUMNS = ["Run ID", "Date", "Experiment", "N", "Tariff", "Design", "Metric", "Value", "Unit", "Command",
               "Commit or file"]  # fmt: skip


def median(values: Sequence[float]) -> float | None:
    return statistics.median(values) if values else None


def p95_nearest_rank(values: Sequence[float]) -> float | None:
    """Nearest-rank p95: the ceil(0.95 k)-th smallest value; None for an empty set."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True)  # noqa: S603, S607
    except subprocess.CalledProcessError, FileNotFoundError:
        return None
    return out.stdout.strip()


def code_revision() -> str:
    """Commit hash plus '-dirty', or 'no-commit-dirty' before the first commit."""
    head = _git("rev-parse", "--short", "HEAD")
    dirty = bool(_git("status", "--porcelain"))
    return f"{head or 'no-commit'}{'-dirty' if dirty else ''}"


def _tool_version(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=10)  # noqa: S603
    except subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired:
        return None
    return out.stdout.splitlines()[0].strip() if out.stdout else None


def environment() -> dict[str, object]:
    versions = {}
    for pkg in ("py_ecc", "eth-account", "eth-abi", "web3"):
        try:
            versions[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            versions[pkg] = None
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "packages": versions,
        "forge": _tool_version(["forge", "--version"]),
        "anvil": _tool_version(["anvil", "--version"]),
    }


@dataclass
class Run:
    experiment: str
    data: str
    log_path: Path = ROOT / "results_log.csv"
    results_root: Path = ROOT / "results"
    command: str = field(default_factory=lambda: shlex.join(["python", "-m", *sys.argv]))
    started: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.run_id = f"{self.experiment}-{self.data}-{self.started.strftime('%Y%m%dT%H%M%SZ')}"
        self.dir = self.results_root / self.run_id
        self.dir.mkdir(parents=True, exist_ok=False)
        self.revision = code_revision()
        self.rows: list[dict[str, str]] = []
        self.raw: list[dict[str, object]] = []

    def record(self, n: int | str, tariff: str, design: str, metric: str, value: object, unit: str) -> None:
        """One results-log row. None means unmeasured: no row is written."""
        if value is None:
            return
        self.rows.append(
            {
                "Run ID": self.run_id,
                "Date": self.started.strftime("%Y-%m-%d"),
                "Experiment": self.experiment,
                "N": str(n),
                "Tariff": tariff,
                "Design": design,
                "Metric": metric,
                "Value": str(value),
                "Unit": unit,
                "Command": self.command,
                "Commit or file": f"{self.revision}; results/{self.run_id}/raw.json",
            }
        )

    def raw_row(self, **fields: object) -> None:
        self.raw.append(fields)

    def finish(self, manifest: dict[str, object]) -> Path:
        """Write manifest and raw data, then append rows to the results log."""
        full = {
            "run_id": self.run_id,
            "experiment": self.experiment,
            "data": self.data,
            "started_utc": self.started.isoformat(),
            "finished_utc": datetime.now(UTC).isoformat(),
            "command": self.command,
            "code_revision": self.revision,
            "environment": environment(),
            **manifest,
        }
        (self.dir / "manifest.json").write_text(json.dumps(full, indent=2, default=str) + "\n")
        (self.dir / "raw.json").write_text(json.dumps(self.raw, indent=2, default=str) + "\n")
        new_file = not self.log_path.exists() or self.log_path.stat().st_size == 0
        with self.log_path.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=LOG_COLUMNS)
            if new_file:
                writer.writeheader()
            writer.writerows(self.rows)
        return self.dir
