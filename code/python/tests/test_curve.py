"""Curve, encoding and H derivation (R2.1 to R2.3, R2.5, R1.6; P1, P2)."""

import json
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from pbill import curve
from pbill.curve import INFINITY, G, H, N, P, Point

FIXTURES = Path(__file__).parent / "fixtures"

# Literal 2G, computed independently with py_ecc.bn128.multiply(G1, 2) on 2026-11-07
# and used unchanged in code/contracts/test/Toolchain.t.sol.
TWO_G = Point(
    0x030644E72E131A029B85045B68181585D97816A916871CA8D3C208C16D87CFD3,
    0x15ED738C0E0A7C92E7845F96B2AE9C0A68A6A449E3538FC7FF3EBF7A5A18A2C4,
)


def test_r2_1_constants_match_eip196() -> None:
    assert P == 21888242871839275222246405745257275088696311157297823662689037894645226208583
    assert N == 21888242871839275222246405745257275088548364400416034343698204186575808495617
    assert G == Point(1, 2)


def test_p1_h_matches_independent_derivation() -> None:
    vector = json.loads((FIXTURES / "h_vector.json").read_text())
    assert vector["seed"] == curve.H_SEED.decode()
    assert vector["version"] == curve.H_VERSION
    assert curve.H_COUNTER == vector["counter"] == 1
    assert H == Point(int(vector["x"]), int(vector["y"]))


def test_p1_h_is_valid_generator() -> None:
    assert curve.is_on_curve(H.x, H.y)
    assert not H.is_infinity
    assert H != G
    assert H.y % 2 == 0, "canonical even y"


def test_hash_to_curve_is_deterministic_and_seed_sensitive() -> None:
    assert curve.hash_to_curve(curve.H_SEED) == (H, curve.H_COUNTER)
    other, _ = curve.hash_to_curve(b"INSE6615-Pedersen-H-v2")
    assert other != H


def test_group_law_matches_literal_2g() -> None:
    assert curve.add(G, G) == TWO_G
    assert curve.mul(G, 2) == TWO_G
    assert curve.mul(G, 0) == INFINITY
    assert curve.add(INFINITY, G) == G
    assert curve.add(G, curve.neg(G)) == INFINITY
    assert curve.mul(G, N - 1) == curve.neg(G)


@pytest.mark.parametrize(
    "x,y",
    [(1, 3), (P, 2), (1, P + 2), (-1, 2)],
    ids=["off-curve", "x-equals-p", "y-above-p", "negative"],
)
def test_p2_invalid_points_rejected(x: int, y: int) -> None:
    assert not curve.is_on_curve(x, y)
    with pytest.raises(ValueError):
        curve.validate_point(Point(x, y))


@pytest.mark.parametrize("bad", [True, 1.0, "1"])
def test_r1_6_non_int_scalars_rejected(bad: object) -> None:
    with pytest.raises(TypeError):
        curve.mul(G, bad)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [-1, N])
def test_r3_5_non_canonical_scalars_rejected(bad: int) -> None:
    with pytest.raises(ValueError):
        curve.mul(G, bad)


def test_p2_infinity_encodes_as_zeros() -> None:
    assert curve.encode_point(INFINITY) == bytes(64)
    assert curve.decode_point(bytes(64)) == INFINITY


def test_p2_encoding_layout_is_x_then_y_big_endian() -> None:
    data = curve.encode_point(G)
    assert data == (1).to_bytes(32, "big") + (2).to_bytes(32, "big")


def test_p2_decode_rejects_bad_length_and_off_curve() -> None:
    with pytest.raises(ValueError):
        curve.decode_point(bytes(63))
    with pytest.raises(ValueError):
        curve.decode_point((1).to_bytes(32, "big") + (3).to_bytes(32, "big"))


@given(st.integers(min_value=0, max_value=N - 1))
def test_p2_encode_decode_round_trip(k: int) -> None:
    point = curve.mul(G, k)
    assert curve.decode_point(curve.encode_point(point)) == point


def test_hash_to_curve_flips_odd_root_to_even_y() -> None:
    # Independent: for this seed the raw square root at counter 1 is odd, so y = p - root.
    point, counter = curve.hash_to_curve(b"odd-y-test-0")
    assert counter == 1
    assert point == Point(
        7078365705741256418516236048639497069780901890028747030772025459729143733646,
        16551254087082823012315066964417456256066498444571616923740719918249937411622,
    )
    assert point.y % 2 == 0


def test_type_errors_for_non_point_and_non_bytes_seed() -> None:
    with pytest.raises(TypeError):
        curve.validate_point((1, 2))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        curve.hash_to_curve("seed")  # type: ignore[arg-type]


def test_neg_of_infinity_is_infinity() -> None:
    assert curve.neg(INFINITY) == INFINITY
