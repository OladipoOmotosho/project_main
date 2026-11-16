"""BN254 G1 arithmetic, encoding and the published generator H (design §4).

Points are affine `Point(x, y)` with the point at infinity encoded as (0, 0),
matching the EIP-196 precompile format. Scalars are Python ints in [0, n).
All functions are pure.

BN254 G1 has cofactor 1: every point satisfying the curve equation lies in the
prime-order group, so validating the curve equation is the whole group check.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from py_ecc import bn128

P: int = bn128.field_modulus
"""Base field prime p; point coordinates are integers mod p."""

N: int = bn128.curve_order
"""Group order n; scalars (readings, blindings, prices) act mod n."""

CURVE_B: int = 3
"""Curve y^2 = x^3 + 3."""

H_SEED: bytes = b"INSE6615-Pedersen-H-v1"
H_VERSION: int = 1


@dataclass(frozen=True)
class Point:
    """Affine BN254 G1 point. (0, 0) is the point at infinity."""

    x: int
    y: int

    @property
    def is_infinity(self) -> bool:
        return self.x == 0 and self.y == 0


INFINITY = Point(0, 0)
G = Point(1, 2)


def require_int(value: object, name: str) -> int:
    """Return `value` if it is a real int (bool rejected), else raise TypeError."""
    if type(value) is not int:
        raise TypeError(f"{name} must be int, got {type(value).__name__}")
    return value


def require_scalar(value: object, name: str = "scalar") -> int:
    """Return a canonical scalar in [0, n); raise otherwise (no silent reduction)."""
    s = require_int(value, name)
    if not 0 <= s < N:
        raise ValueError(f"{name} must be in [0, n), got {s}")
    return s


def is_on_curve(x: int, y: int) -> bool:
    """True for (0, 0) or for coordinates below p that satisfy y^2 = x^3 + 3 mod p."""
    if x == 0 and y == 0:
        return True
    if not (0 <= x < P and 0 <= y < P):
        return False
    return (y * y - x * x * x - CURVE_B) % P == 0


def validate_point(point: object) -> Point:
    """Return `point` if it is a valid Point, else raise TypeError/ValueError."""
    if not isinstance(point, Point):
        raise TypeError(f"expected Point, got {type(point).__name__}")
    require_int(point.x, "x")
    require_int(point.y, "y")
    if not is_on_curve(point.x, point.y):
        raise ValueError(f"point is not on BN254 G1: ({point.x}, {point.y})")
    return point


def _to_py_ecc(point: Point) -> tuple[bn128.FQ, bn128.FQ] | None:
    if point.is_infinity:
        return None
    return (bn128.FQ(point.x), bn128.FQ(point.y))


def _from_py_ecc(point: tuple[bn128.FQ, bn128.FQ] | None) -> Point:
    if point is None:
        return INFINITY
    return Point(int(point[0].n), int(point[1].n))


def add(a: Point, b: Point) -> Point:
    """Group addition a + b."""
    return _from_py_ecc(bn128.add(_to_py_ecc(validate_point(a)), _to_py_ecc(validate_point(b))))


def mul(point: Point, scalar: int) -> Point:
    """Scalar multiplication scalar * point, scalar canonical in [0, n)."""
    s = require_scalar(scalar)
    if s == 0:
        return INFINITY
    return _from_py_ecc(bn128.multiply(_to_py_ecc(validate_point(point)), s))


def neg(point: Point) -> Point:
    """Additive inverse."""
    validate_point(point)
    if point.is_infinity:
        return INFINITY
    return Point(point.x, (P - point.y) % P)


def encode_point(point: Point) -> bytes:
    """64 bytes: x then y, each 32-byte big-endian (EIP-196). Infinity is 64 zero bytes."""
    validate_point(point)
    return point.x.to_bytes(32, "big") + point.y.to_bytes(32, "big")


def decode_point(data: bytes) -> Point:
    """Inverse of encode_point; rejects wrong length and off-curve points."""
    if not isinstance(data, bytes) or len(data) != 64:
        raise ValueError("encoded point must be exactly 64 bytes")
    return validate_point(Point(int.from_bytes(data[:32], "big"), int.from_bytes(data[32:], "big")))


def hash_to_curve(seed: bytes) -> tuple[Point, int]:
    """Try-and-increment (design §4, v1). Returns (point, counter).

    x = SHA-256(seed || counter as 4-byte big-endian) mod p; accept the first x
    for which x^3 + 3 is a square. p = 3 mod 4, so a^((p+1)/4) is a square root.
    The even y is chosen so the result is unique.
    """
    if not isinstance(seed, bytes):
        raise TypeError("seed must be bytes")
    counter = 0
    while True:
        digest = hashlib.sha256(seed + counter.to_bytes(4, "big")).digest()
        x = int.from_bytes(digest, "big") % P
        a = (x * x * x + CURVE_B) % P
        y = pow(a, (P + 1) // 4, P)
        if y * y % P == a:
            if y % 2 == 1:
                y = P - y
            return Point(x, y), counter
        counter += 1


def _derive_h() -> tuple[Point, int]:
    point, counter = hash_to_curve(H_SEED)
    if point.is_infinity or point == G or not is_on_curve(point.x, point.y):  # pragma: no cover
        # Defensive: unreachable for the published seed (checked by tests against h_vector.json).
        raise RuntimeError("H derivation produced an invalid generator")
    return point, counter


H, H_COUNTER = _derive_h()
"""The published second generator. Nobody knows log_G(H)."""
