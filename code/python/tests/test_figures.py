"""Report figures build from the frozen results log (Task 9.2)."""

from pathlib import Path

import pytest

from pbill import figures

LOG = Path(__file__).resolve().parents[3] / "results_log.csv"


def test_all_three_figures_are_written(tmp_path: Path) -> None:
    assert figures.main(["--out", str(tmp_path), "--results-log", str(LOG)]) == 0
    for name in ("fig1_protocol_flow.png", "fig2_gas_vs_n.png", "fig3_disclosure.png"):
        data = (tmp_path / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 10_000


def test_fig2_reads_only_frozen_e3_gas() -> None:
    gas = figures.load_e3(LOG)
    assert gas[("D2", "flat", "verify_gas", 24)] == 68611
    assert gas[("D1", "-", "submit_gas", 288)] == 15366691


def test_missing_run_is_an_error(tmp_path: Path) -> None:
    empty = tmp_path / "log.csv"
    empty.write_text("Run ID,Date,Experiment,N,Tariff,Design,Metric,Value,Unit,Command,Commit or file\n")
    with pytest.raises(SystemExit):
        figures.load_e3(empty)
