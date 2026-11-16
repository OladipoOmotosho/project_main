"""Results harness (R8.1, R8.3, R8.4; P13)."""

import csv
import json
from pathlib import Path

import pytest

from pbill import results


def test_p95_nearest_rank_examples() -> None:
    # ceil(0.95 * k)-th smallest: k=5 -> 5th, k=20 -> 19th, k=1 -> 1st
    assert results.p95_nearest_rank([3, 1, 2, 5, 4]) == 5
    assert results.p95_nearest_rank(list(range(1, 21))) == 19
    assert results.p95_nearest_rank([7]) == 7
    assert results.p95_nearest_rank([]) is None


def test_median_examples() -> None:
    assert results.median([3, 1, 2]) == 2
    assert results.median([1, 2, 3, 4]) == 2.5
    assert results.median([]) is None


def test_run_writes_rows_manifest_and_raw(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    run = results.Run("E9", "synthetic", log_path=log, results_root=tmp_path / "r", command="python -m x --y")
    run.record(24, "flat", "D2", "verify_gas", 68611, "gas")
    run.record(24, "flat", "D2", "unmeasured", None, "gas")
    run.raw_row(a=1)
    out = run.finish({"seed": 6615})
    rows = list(csv.DictReader(log.open()))
    assert len(rows) == 1, "None values produce no row"
    row = rows[0]
    assert list(row) == results.LOG_COLUMNS
    assert row["Value"] == "68611" and row["Unit"] == "gas" and row["Command"] == "python -m x --y"
    assert row["Commit or file"].endswith(f"results/{run.run_id}/raw.json")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["seed"] == 6615 and manifest["command"] == "python -m x --y"
    assert manifest["environment"]["python"]
    assert json.loads((out / "raw.json").read_text()) == [{"a": 1}]


def test_second_run_appends_without_second_header(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    for exp in ("E8", "E9"):
        run = results.Run(exp, "synthetic", log_path=log, results_root=tmp_path / "r")
        run.record(1, "-", "D0", "m", 1, "u")
        run.finish({})
    lines = log.read_text().splitlines()
    assert lines[0].startswith("Run ID") and len(lines) == 3


def test_run_directory_is_never_reused(tmp_path: Path) -> None:
    run = results.Run("E9", "synthetic", log_path=tmp_path / "l.csv", results_root=tmp_path / "r")
    with pytest.raises(FileExistsError):
        results.Run("E9", "synthetic", log_path=tmp_path / "l.csv", results_root=tmp_path / "r", started=run.started)


def test_code_revision_has_expected_shape() -> None:
    rev = results.code_revision()
    assert rev.split("-")[0]
