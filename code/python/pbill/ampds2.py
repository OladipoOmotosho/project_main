"""AMPds2 one-day adapter: one-minute real power to integer Wh slots (design §3, R1.2 to R1.4).

Source contract (rechecked from the INSE 6640 data dictionary, docs/DATA_DICTIONARY.md):
`Electricity_WHE.csv`, columns `unix_ts` (Unix seconds, UTC; a leading `+`
marks an imputed row) and `P` (whole-house real power, W), one row per minute.

Slot energy in Wh = sum(P over the slot's minutes) / 60, computed exactly with
Fraction from the decimal text and rounded once, half up. The same 1440
samples give N = 24, 96 or 288 slots, so all sizes describe the same day.
Imputed rows are kept and counted; anything else irregular is rejected with a
source-row error. The file is streamed and never modified.
"""

from __future__ import annotations

import csv
import hashlib
import math
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from pbill.curve import require_int

EXPECTED_HEADER = ["unix_ts", "V", "I", "f", "DPF", "APF", "P", "Pt", "Q", "Qt", "S", "St"]
SAMPLE_SECONDS = 60
MINUTES_PER_DAY = 1440
DEFAULT_START = 1333263600  # 2012-04-01T07:00:00Z = 2012-04-01 00:00 America/Vancouver (PDT)
SOURCE_SHA256 = "b33fb7f1e3acf21d8dfe8876102965ec8872a5ce9142a8a400ed29f012a19964"


class SourceError(ValueError):
    """The source does not satisfy the documented contract."""


@dataclass(frozen=True)
class DayReadings:
    readings: list[int]
    n: int
    start: int
    rows: int
    imputed: int
    unrounded_total_wh: Fraction


def round_half_up(value: Fraction) -> int:
    """Round a non-negative Fraction to the nearest integer, ties up."""
    return math.floor(value + Fraction(1, 2))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_day(path: Path, n: int, start: int = DEFAULT_START) -> DayReadings:
    """Read the 1440 minutes from `start` and return n integer-Wh slots."""
    require_int(n, "n")
    if n <= 0 or MINUTES_PER_DAY % n != 0:
        raise ValueError(f"n must divide {MINUTES_PER_DAY}, got {n}")
    minutes_per_slot = MINUTES_PER_DAY // n
    end = start + MINUTES_PER_DAY * SAMPLE_SECONDS
    sums = [Fraction(0)] * n
    expected_ts = start
    rows = imputed = 0
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
        if header != EXPECTED_HEADER:
            raise SourceError(f"{path}: unexpected header {header}")
        p_col = EXPECTED_HEADER.index("P")
        for line_no, row in enumerate(reader, start=2):
            if len(row) != len(EXPECTED_HEADER):
                raise SourceError(f"{path}:{line_no}: expected {len(EXPECTED_HEADER)} fields")
            ts_text = row[0]
            is_imputed = ts_text.startswith("+")
            try:
                ts = int(ts_text[1:] if is_imputed else ts_text)
            except ValueError as exc:
                raise SourceError(f"{path}:{line_no}: invalid timestamp {ts_text!r}") from exc
            if ts < start:
                continue
            if ts >= end:
                break
            if ts != expected_ts:
                raise SourceError(f"{path}:{line_no}: expected unix_ts {expected_ts}, found {ts} (gap/dup/order)")
            try:
                power = Fraction(row[p_col])
            except (ValueError, ZeroDivisionError) as exc:
                raise SourceError(f"{path}:{line_no}: invalid power {row[p_col]!r}") from exc
            if power < 0:
                raise SourceError(f"{path}:{line_no}: negative power {row[p_col]}")
            sums[(ts - start) // SAMPLE_SECONDS // minutes_per_slot] += power
            imputed += is_imputed
            rows += 1
            expected_ts += SAMPLE_SECONDS
    if rows != MINUTES_PER_DAY:
        raise SourceError(f"{path}: found {rows} of {MINUTES_PER_DAY} minutes from {start}")
    energies = [s / 60 for s in sums]
    return DayReadings(
        readings=[round_half_up(e) for e in energies],
        n=n,
        start=start,
        rows=rows,
        imputed=imputed,
        unrounded_total_wh=sum(energies, Fraction(0)),
    )
