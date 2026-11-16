"""Commitments, aggregation and openings (R3.1 to R3.7; P3, P4, P5)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pbill import commitments as cm
from pbill.curve import INFINITY, G, H, N, add, mul
from pbill.readings import fixture_only_seeded_blindings, synthetic_readings
from pbill.tariff import synthetic_tou_prices

scalars = st.integers(min_value=0, max_value=N - 1)
small_wh = st.integers(min_value=0, max_value=5_000)
small_price = st.integers(min_value=0, max_value=3_000)


def _period(n: int, seed: int = 1) -> tuple[list[int], list[int], list[int]]:
    return synthetic_readings(n, seed), fixture_only_seeded_blindings(n, seed), synthetic_tou_prices(n)


# ---- literal examples (independent: follow from the definition C = mG + rH) ----


def test_r3_1_literal_commitments() -> None:
    assert cm.commit(1, 0) == G
    assert cm.commit(0, 1) == H
    assert cm.commit(0, 0) == INFINITY
    assert cm.commit(2, 3) == add(add(G, G), add(add(H, H), H))


def test_r3_1_negative_reading_rejected() -> None:
    with pytest.raises(ValueError):
        cm.commit(-1, 5)


def test_r3_1_bool_reading_rejected() -> None:
    with pytest.raises(TypeError):
        cm.commit(True, 5)  # type: ignore[arg-type]


def test_hand_computed_flat_and_tou_openings() -> None:
    readings, blindings, prices = [3, 4], [7, 2], [500, 1500]
    flat = cm.open_flat(readings, blindings)
    assert (flat.value, flat.blinding, flat.tariff) == (7, 9, "flat")
    tou = cm.open_tou(readings, blindings, prices)
    assert (tou.value, tou.blinding, tou.tariff) == (3 * 500 + 4 * 1500, 7 * 500 + 2 * 1500, "tou")


# ---- spike scenario at N = 96: honest bills verify, wrong ones are rejected ----


@pytest.fixture(scope="module")
def period96() -> dict:
    readings, blindings, prices = _period(96, seed=6615)
    cs = [cm.commit(m, r) for m, r in zip(readings, blindings, strict=True)]
    return {
        "readings": readings,
        "blindings": blindings,
        "prices": prices,
        "cs": cs,
        "flat_agg": cm.aggregate_flat(cs),
        "tou_agg": cm.aggregate_tou(cs, prices),
        "flat": cm.open_flat(readings, blindings),
        "tou": cm.open_tou(readings, blindings, prices),
    }


def test_s0_flat_bill_verifies(period96: dict) -> None:
    assert cm.verify_opening(period96["flat_agg"], period96["flat"])


def test_s1_tou_bill_verifies(period96: dict) -> None:
    assert cm.verify_opening(period96["tou_agg"], period96["tou"])


def test_a1_wrong_openings_rejected(period96: dict) -> None:
    flat, tou = period96["flat"], period96["tou"]
    fa, ta = period96["flat_agg"], period96["tou_agg"]
    assert not cm.verify(fa, flat.value - 1, flat.blinding)
    assert not cm.verify(fa, flat.value + 1, flat.blinding)
    assert not cm.verify(fa, flat.value, (flat.blinding + 1) % N)
    assert not cm.verify(ta, tou.value - 1, tou.blinding)
    assert not cm.verify(ta, tou.value, flat.blinding), "flat R used for time-of-use"
    assert not cm.verify(ta, tou.value - period96["prices"][0], tou.blinding), "one reading off by 1 Wh"


def test_a1_dropped_duplicated_reordered_rejected(period96: dict) -> None:
    cs, prices, flat, tou = period96["cs"], period96["prices"], period96["flat"], period96["tou"]
    assert not cm.verify_opening(cm.aggregate_flat(cs[:-1]), flat), "dropped commitment"
    assert not cm.verify_opening(cm.aggregate_flat([*cs, cs[0]]), flat), "duplicated commitment"
    # Move a peak slot (index 40, hour 10) to an off-peak position: prices differ, so B changes.
    reordered = list(prices)
    reordered[40], reordered[0] = reordered[0], reordered[40]
    assert prices[40] != prices[0]
    assert not cm.verify_opening(cm.aggregate_tou(cs, reordered), tou), "reordered price vector"


def test_r3_5_non_canonical_opening_rejected(period96: dict) -> None:
    flat = period96["flat"]
    assert not cm.verify(period96["flat_agg"], flat.value + N, flat.blinding)
    assert not cm.verify(period96["flat_agg"], flat.value, flat.blinding + N)
    assert not cm.verify(period96["flat_agg"], -1, flat.blinding)


def test_r3_7_opening_reports_tariff(period96: dict) -> None:
    assert period96["flat"].tariff == "flat"
    assert period96["tou"].tariff == "tou"


def test_length_mismatch_and_empty_period_rejected() -> None:
    with pytest.raises(ValueError):
        cm.aggregate_tou([G], [1, 2])
    with pytest.raises(ValueError):
        cm.aggregate_flat([])
    with pytest.raises(ValueError):
        cm.open_flat([1], [1, 2])


def test_r3_6_random_blinding_in_range() -> None:
    values = {cm.random_blinding() for _ in range(32)}
    assert all(0 <= v < N for v in values)
    assert len(values) > 30


# ---- properties ----


@given(small_wh, scalars, small_wh, scalars)
def test_p3_homomorphism(a: int, r: int, b: int, s: int) -> None:
    assert add(cm.commit(a, r), cm.commit(b, s)) == cm.commit(a + b, (r + s) % N)


@given(st.lists(st.tuples(small_wh, scalars, small_price), min_size=1, max_size=4))
def test_p4_completeness_flat_and_tou(rows: list[tuple[int, int, int]]) -> None:
    readings = [m for m, _, _ in rows]
    blindings = [r for _, r, _ in rows]
    prices = [p for _, _, p in rows]
    cs = [cm.commit(m, r) for m, r in zip(readings, blindings, strict=True)]
    assert cm.verify_opening(cm.aggregate_flat(cs), cm.open_flat(readings, blindings))
    assert cm.verify_opening(cm.aggregate_tou(cs, prices), cm.open_tou(readings, blindings, prices))


@given(small_wh, scalars, st.integers(min_value=1, max_value=N - 1), st.booleans())
def test_p5_rejection_under_good_setup(m: int, r: int, delta: int, shift_value: bool) -> None:
    c = cm.commit(m, r)
    if shift_value:
        assert not cm.verify(c, (m + delta) % N, r)
    else:
        assert not cm.verify(c, m, (r + delta) % N)


def test_tou_weighting_uses_price_times_point() -> None:
    c = cm.commit(5, 11)
    assert cm.aggregate_tou([c], [3]) == mul(c, 3) == cm.commit(15, 33)
