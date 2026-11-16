"""Tariffs, bills and synthetic readings (R1.1, R1.5, R1.6)."""

import subprocess
import sys

import pytest

from pbill import readings, tariff


def test_bill_units_hand_example() -> None:
    # 1000 Wh at 1000 hundredths of a cent per kWh (10 cents/kWh) = 10 cents = 1,000,000 units
    assert tariff.bill([1000], [1000]) == 1_000_000
    assert tariff.format_cents(1_000_000) == "10.00000 cents"
    assert tariff.format_cents(40_110_100) == "401.10100 cents"


@pytest.mark.parametrize("n", [24, 96, 288])
def test_synthetic_tou_schedule_shape(n: int) -> None:
    prices = tariff.synthetic_tou_prices(n)
    per_hour = n // 24
    assert len(prices) == n
    assert prices[0] == tariff.OFF_PEAK  # hour 0
    assert prices[7 * per_hour] == tariff.PEAK  # hour 7
    assert prices[12 * per_hour] == tariff.MID  # hour 12
    assert prices[21 * per_hour] == tariff.OFF_PEAK  # hour 21
    assert prices.count(tariff.PEAK) == 8 * per_hour
    assert prices.count(tariff.MID) == 6 * per_hour


def test_slot_hour_bounds() -> None:
    assert tariff.slot_hour(0, 96) == 0
    assert tariff.slot_hour(95, 96) == 23
    with pytest.raises(ValueError):
        tariff.slot_hour(96, 96)


def test_validate_prices_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        tariff.validate_prices([1, 2], 3)
    with pytest.raises(ValueError):
        tariff.validate_prices([-1], 1)
    with pytest.raises(TypeError):
        tariff.validate_prices([1.5], 1)  # type: ignore[list-item]


@pytest.mark.parametrize("n", [24, 96, 288])
def test_r1_1_synthetic_readings_range_and_types(n: int) -> None:
    values = readings.synthetic_readings(n)
    assert len(values) == n
    assert all(type(v) is int and 0 <= v <= readings.max_wh_per_slot(n) for v in values)


def test_r1_1_synthetic_readings_reproducible_across_processes() -> None:
    code = "from pbill.readings import synthetic_readings as s; print(s(96, 6615))"
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == str(readings.synthetic_readings(96, 6615))


def test_r1_6_validate_readings_rejects_bool_float_negative() -> None:
    with pytest.raises(TypeError):
        readings.validate_readings([True])  # type: ignore[list-item]
    with pytest.raises(TypeError):
        readings.validate_readings([1.0])  # type: ignore[list-item]
    with pytest.raises(ValueError):
        readings.validate_readings([-1])


def test_flat_prices_and_bad_n() -> None:
    assert tariff.flat_prices(3, 700) == [700, 700, 700]
    with pytest.raises(ValueError):
        tariff.flat_prices(3, -1)
    with pytest.raises(ValueError):
        readings.max_wh_per_slot(0)
    assert readings.validate_readings([0, 5]) == [0, 5]
