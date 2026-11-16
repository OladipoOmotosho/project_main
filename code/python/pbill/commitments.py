"""Pedersen commitments, aggregation and openings (design §5).

    commit(m, r)   = m G + r H
    flat           sum C_i        opens to (M = sum m_i,     R = sum r_i mod n)
    time-of-use    sum p_i C_i    opens to (B = sum p_i m_i, R = sum p_i r_i mod n)

`verify` returns False for a wrong or non-canonical opening (an expected
outcome) and raises only for malformed input (wrong type, invalid point).
The generator `h` is a parameter so E2(b) can pass its bad generator without
this module importing `bad_setup`.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pbill.curve import INFINITY, G, H, N, Point, add, mul, require_int, require_scalar, validate_point

Tariff = Literal["flat", "tou"]


@dataclass(frozen=True)
class Opening:
    """An opened aggregate: the disclosed value (M or B), the blinding R, and the tariff model."""

    value: int
    blinding: int
    tariff: Tariff


def random_blinding() -> int:
    """Uniform blinding in [0, n) from the OS CSPRNG (R3.6)."""
    return secrets.randbelow(N)


def commit(value: int, blinding: int, h: Point = H) -> Point:
    """value G + blinding H. Both must be canonical scalars; negative values are rejected."""
    v = require_scalar(value, "value")
    r = require_scalar(blinding, "blinding")
    return add(mul(G, v), mul(validate_point(h), r))


def _check_lengths(*seqs: Sequence[object]) -> int:
    lengths = {len(s) for s in seqs}
    if len(lengths) != 1:
        raise ValueError(f"length mismatch: {[len(s) for s in seqs]}")
    (n,) = lengths
    if n == 0:
        raise ValueError("a billing period needs at least one reading")
    return n


def aggregate_flat(commitments: Sequence[Point]) -> Point:
    """sum C_i."""
    _check_lengths(commitments)
    acc = INFINITY
    for c in commitments:
        acc = add(acc, c)
    return acc


def aggregate_tou(commitments: Sequence[Point], prices: Sequence[int]) -> Point:
    """sum p_i C_i with public integer prices."""
    _check_lengths(commitments, prices)
    acc = INFINITY
    for c, p in zip(commitments, prices, strict=True):
        acc = add(acc, mul(c, require_scalar(p, "price")))
    return acc


def open_flat(readings: Sequence[int], blindings: Sequence[int]) -> Opening:
    """(M, R) for the flat aggregate."""
    _check_lengths(readings, blindings)
    total = sum(require_scalar(m, "reading") for m in readings)
    r = sum(require_scalar(b, "blinding") for b in blindings) % N
    return Opening(require_scalar(total, "M"), r, "flat")


def open_tou(readings: Sequence[int], blindings: Sequence[int], prices: Sequence[int]) -> Opening:
    """(B, R) for the time-of-use aggregate."""
    _check_lengths(readings, blindings, prices)
    bill = 0
    r = 0
    for m, b, p in zip(readings, blindings, prices, strict=True):
        p = require_scalar(p, "price")
        bill += require_scalar(m, "reading") * p
        r += require_scalar(b, "blinding") * p
    return Opening(require_scalar(bill, "B"), r % N, "tou")


def verify(aggregate: Point, value: int, blinding: int, h: Point = H) -> bool:
    """True iff aggregate == value G + blinding H with canonical value and blinding (R3.2 to R3.5).

    A non-canonical scalar (negative or >= n) returns False rather than being
    reduced, so each bill has exactly one accepted encoding.
    """
    validate_point(aggregate)
    v = require_int(value, "value")
    r = require_int(blinding, "blinding")
    if not (0 <= v < N and 0 <= r < N):
        return False
    return aggregate == commit(v, r, h)


def verify_opening(aggregate: Point, opening: Opening, h: Point = H) -> bool:
    """verify() for an Opening."""
    return verify(aggregate, opening.value, opening.blinding, h)
