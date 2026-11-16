"""Integer tariffs and bills (design §3).

Units:
    reading  Wh
    price    hundredths of a cent per kWh
    bill     Wh x (1/100 cent per kWh) = 10^-5 cent

The synthetic time-of-use schedule is a labelled placeholder, not a real rate.
"""

from __future__ import annotations

from collections.abc import Sequence

from pbill.curve import require_int

PRICE_UNIT = "1/100 cent per kWh"
BILL_UNIT = "1e-5 cent"
BILL_UNITS_PER_CENT = 100_000

PEAK = 1500
MID = 900
OFF_PEAK = 500
PEAK_HOURS = frozenset({7, 8, 9, 10, 17, 18, 19, 20})
MID_HOURS = frozenset(range(11, 17))


def slot_hour(index: int, n: int) -> int:
    """Hour of day (0 to 23) for slot `index` of `n` equal slots starting at local midnight."""
    require_int(index, "index")
    require_int(n, "n")
    if n <= 0 or not 0 <= index < n:
        raise ValueError(f"slot {index} out of range for n = {n}")
    return index * 24 // n


def synthetic_tou_prices(n: int) -> list[int]:
    """Synthetic time-of-use prices for n slots: peak 1500, mid 900, off-peak 500."""
    prices = []
    for i in range(n):
        hour = slot_hour(i, n)
        prices.append(PEAK if hour in PEAK_HOURS else MID if hour in MID_HOURS else OFF_PEAK)
    return prices


def flat_prices(n: int, price: int) -> list[int]:
    """A flat tariff expressed as n equal prices."""
    require_int(price, "price")
    if price < 0:
        raise ValueError("price must be non-negative")
    return [price] * n


def validate_prices(prices: Sequence[int], n: int) -> list[int]:
    """Return prices as a list after checking length n and non-negative ints."""
    out = [require_int(p, "price") for p in prices]
    if len(out) != n:
        raise ValueError(f"expected {n} prices, got {len(out)}")
    if any(p < 0 for p in out):
        raise ValueError("prices must be non-negative")
    return out


def bill(readings: Sequence[int], prices: Sequence[int]) -> int:
    """B = sum p_i m_i in 10^-5 cent."""
    ps = validate_prices(prices, len(readings))
    return sum(require_int(m, "reading") * p for m, p in zip(readings, ps, strict=True))


def format_cents(bill_units: int) -> str:
    """Display a bill in cents using integer arithmetic only."""
    require_int(bill_units, "bill")
    whole, frac = divmod(bill_units, BILL_UNITS_PER_CENT)
    return f"{whole}.{frac:05d} cents"
