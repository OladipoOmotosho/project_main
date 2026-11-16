"""Synthetic integer readings (design §3, R1.1).

Synthetic readings are pilot and test inputs; they make no claim about real
households. The per-slot maximum scales with slot length (a 3.6 kW peak load),
so N = 24, 96 and 288 describe days of comparable size.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from pbill.curve import N, require_int

DEFAULT_SEED = 6615
PEAK_WATTS = 3600


def max_wh_per_slot(n: int) -> int:
    """Largest reading in Wh for one of n equal slots at PEAK_WATTS."""
    require_int(n, "n")
    if n <= 0:
        raise ValueError("n must be positive")
    return PEAK_WATTS * 24 // n


def synthetic_readings(n: int, seed: int = DEFAULT_SEED) -> list[int]:
    """n readings in Wh, uniform in [0, max_wh_per_slot(n)], deterministic for (n, seed)."""
    require_int(seed, "seed")
    top = max_wh_per_slot(n)
    rng = random.Random(seed)
    return [rng.randint(0, top) for _ in range(n)]


def validate_readings(readings: Sequence[int]) -> list[int]:
    """Return readings as a list of non-negative ints; reject bools, floats, negatives."""
    out = [require_int(m, "reading") for m in readings]
    if any(m < 0 for m in out):
        raise ValueError("readings must be non-negative")
    return out


def fixture_only_seeded_blindings(n: int, seed: int) -> list[int]:
    """Deterministic blindings for fixtures ONLY (R3.6). Never used by experiments."""
    rng = random.Random(seed)
    return [rng.randrange(N) for _ in range(n)]
