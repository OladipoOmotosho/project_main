"""AMPds2 adapter (R1.2 to R1.4, R1.6; P12).

Synthetic CSVs are built in tmp_path with hand-computed expectations. The
real-data test is marked `data` (needs the untracked source file) and runs in
`make test-data`.
"""

from fractions import Fraction
from pathlib import Path

import pytest

from pbill import ampds2

HEADER = ",".join(ampds2.EXPECTED_HEADER)
START = ampds2.DEFAULT_START
REAL = Path(__file__).resolve().parents[3] / "data" / "raw" / "Electricity_WHE.csv"


def _row(ts: str, p: str) -> str:
    return f"{ts},236.1,8.3,60.0,1.0,0.93,{p},0,0,0,0,0"


def _write(tmp_path: Path, powers: list[str], *, start: int = START, lead: int = 2, ts_override=None) -> Path:
    lines = [HEADER]
    for k in range(lead):  # rows before the window are skipped
        lines.append(_row(str(start - (lead - k) * 60), "999"))
    for i, p in enumerate(powers):
        ts = str(start + 60 * i)
        if ts_override and i in ts_override:
            ts = ts_override[i]
        lines.append(_row(ts, p))
    lines.append(_row(str(start + 60 * len(powers)), "999"))  # first row after the window
    path = tmp_path / "whe.csv"
    path.write_text("\n".join(lines) + "\n")
    return path


def test_constant_60w_gives_60wh_per_hour(tmp_path: Path) -> None:
    day = ampds2.load_day(_write(tmp_path, ["60"] * 1440), 24)
    assert day.readings == [60] * 24
    assert day.rows == 1440 and day.imputed == 0
    assert day.unrounded_total_wh == 1440


@pytest.mark.parametrize("n,expected", [(24, 60), (96, 15), (288, 5)])
def test_slot_sizes_from_same_samples(tmp_path: Path, n: int, expected: int) -> None:
    assert ampds2.load_day(_write(tmp_path, ["60"] * 1440), n).readings == [expected] * n


@pytest.mark.parametrize("watts,expected", [("5.8", 0), ("6", 1), ("6.2", 1)])
def test_half_up_rounding_at_5_minute_slots(tmp_path: Path, watts: str, expected: int) -> None:
    # 5 minutes x 6 W = 30 W-min = 0.5 Wh -> 1 (tie rounds up); 5.8 W -> 29/60 -> 0; 6.2 W -> 31/60 -> 1
    day = ampds2.load_day(_write(tmp_path, [watts] * 5 + ["0"] * 1435), 288)
    assert day.readings[0] == expected
    assert day.readings[1:] == [0] * 287


def test_decimal_power_is_exact_not_float(tmp_path: Path) -> None:
    # 0.1 W for 60 minutes = 6 W-min = 0.1 Wh exactly; float summation would drift.
    day = ampds2.load_day(_write(tmp_path, ["0.1"] * 1440), 24)
    assert day.unrounded_total_wh == Fraction(24, 10)
    assert day.readings == [0] * 24


def test_imputed_rows_are_kept_and_counted(tmp_path: Path) -> None:
    path = _write(tmp_path, ["60"] * 1440, ts_override={3: f"+{START + 180}", 4: f"+{START + 240}"})
    day = ampds2.load_day(path, 24)
    assert day.imputed == 2
    assert day.readings[0] == 60


@pytest.mark.parametrize(
    "override,message",
    [
        ({5: str(START + 6 * 60)}, "expected unix_ts"),  # gap
        ({5: str(START + 4 * 60)}, "expected unix_ts"),  # duplicate
        ({5: "abc"}, "invalid timestamp"),
    ],
    ids=["gap", "duplicate", "bad-timestamp"],
)
def test_irregular_timestamps_rejected(tmp_path: Path, override: dict, message: str) -> None:
    with pytest.raises(ampds2.SourceError, match=message):
        ampds2.load_day(_write(tmp_path, ["60"] * 1440, ts_override=override), 24)


@pytest.mark.parametrize("bad", ["-1", "nan", "inf", "x"])
def test_bad_power_rejected(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ampds2.SourceError):
        ampds2.load_day(_write(tmp_path, [bad] + ["60"] * 1439), 24)


def test_short_day_and_wrong_header_rejected(tmp_path: Path) -> None:
    path = tmp_path / "short.csv"
    path.write_text(HEADER + "\n" + _row(str(START), "60") + "\n")
    with pytest.raises(ampds2.SourceError, match="of 1440"):
        ampds2.load_day(path, 24)
    bad = tmp_path / "hdr.csv"
    bad.write_text("UNIX_TS,WHE\n")
    with pytest.raises(ampds2.SourceError, match="header"):
        ampds2.load_day(bad, 24)
    ragged = tmp_path / "ragged.csv"
    ragged.write_text(HEADER + "\n1,2\n")
    with pytest.raises(ampds2.SourceError, match="fields"):
        ampds2.load_day(ragged, 24)


@pytest.mark.parametrize("n", [0, 7, -24])
def test_n_must_divide_a_day(tmp_path: Path, n: int) -> None:
    with pytest.raises(ValueError):
        ampds2.load_day(tmp_path / "unused.csv", n)


def test_round_half_up_examples() -> None:
    assert [ampds2.round_half_up(Fraction(k, 60)) for k in (29, 30, 31, 89, 90)] == [0, 1, 1, 1, 2]


# ---- real data (untracked source; run by `make test-data`) ----


@pytest.mark.data
def test_real_day_matches_6640_record_and_checksum() -> None:
    assert ampds2.file_sha256(REAL) == ampds2.SOURCE_SHA256
    day24 = ampds2.load_day(REAL, 24)
    # INSE 6640 Task 1.2 evidence: first hour 96,515 / 60 W-min -> 1,609 Wh; day total 38,352.7 Wh unrounded.
    assert day24.readings[0] == 1609
    assert day24.unrounded_total_wh == Fraction(383527, 10)
    assert day24.imputed == 0
    for n in (24, 96, 288):
        day = ampds2.load_day(REAL, n)
        assert len(day.readings) == n
        assert day.unrounded_total_wh == Fraction(383527, 10)
        assert abs(sum(day.readings) - day.unrounded_total_wh) <= Fraction(n, 2)
    assert ampds2.file_sha256(REAL) == ampds2.SOURCE_SHA256, "source unchanged after reading"
