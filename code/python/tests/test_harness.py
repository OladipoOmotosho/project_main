"""Task 1.5/1.6: the report checker rejects hollow runs (R10.4)."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "check_reports.py"
spec = importlib.util.spec_from_file_location("check_reports", SCRIPT)
assert spec and spec.loader
check_reports = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_reports)


def _junit(tmp_path: Path, body: str) -> str:
    path = tmp_path / "r.xml"
    path.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>")
    return str(path)


def test_empty_suite_fails(tmp_path: Path) -> None:
    assert check_reports.main(["junit", _junit(tmp_path, "")]) == 1


def test_skip_only_suite_fails(tmp_path: Path) -> None:
    body = '<testcase classname="t" name="a"><skipped message="later"/></testcase>'
    assert check_reports.main(["junit", _junit(tmp_path, body)]) == 1


def test_xfail_fails(tmp_path: Path) -> None:
    body = '<testcase classname="t" name="a"><skipped type="pytest.xfail" message="xfail"/></testcase>'
    assert check_reports.main(["junit", _junit(tmp_path, body)]) == 1


def test_missing_required_id_fails(tmp_path: Path) -> None:
    body = '<testcase classname="t" name="test_S0_flat"/>'
    assert check_reports.main(["junit", _junit(tmp_path, body), "--require", "S0", "A1"]) == 1


def test_clean_suite_with_required_ids_passes(tmp_path: Path) -> None:
    body = '<testcase classname="t" name="test_S0_flat"/><testcase classname="t" name="test_A1_wrong"/>'
    assert check_reports.main(["junit", _junit(tmp_path, body), "--require", "S0", "A1"]) == 0


@pytest.mark.parametrize("status,expected", [("Success", 0), ("Skipped", 1), ("Failure", 1)])
def test_forge_report_status(tmp_path: Path, status: str, expected: int) -> None:
    path = tmp_path / "f.json"
    path.write_text(json.dumps({"test/X.t.sol:X": {"test_results": {"test_a()": {"status": status}}}}))
    assert check_reports.main(["forge", str(path)]) == expected


def test_forge_empty_fails(tmp_path: Path) -> None:
    path = tmp_path / "f.json"
    path.write_text("{}")
    assert check_reports.main(["forge", str(path)]) == 1
