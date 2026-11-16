"""Deliberately broken setup for experiment E2(b) ONLY (design §4, R2.4).

H_BAD = s_bad G with a published s_bad. Anyone who knows s_bad can open any
commitment to any value:

    new_blinding = blinding + (value - new_value) * s_bad^-1 mod n
    new_value G + new_blinding H_BAD = value G + blinding H_BAD

This module exists to demonstrate that binding depends on nobody knowing
log_G(H). Honest-path modules must never import it; tests/test_bad_setup.py
enforces that.
"""

from __future__ import annotations

import hashlib

from pbill.curve import G, N, Point, mul, require_scalar

BAD_SEED = b"INSE6615-bad-setup-v1"
S_BAD: int = int.from_bytes(hashlib.sha256(BAD_SEED).digest(), "big") % N
H_BAD: Point = mul(G, S_BAD)


def forge_opening(value: int, blinding: int, new_value: int) -> int:
    """Blinding that opens the same commitment (under H_BAD) to new_value."""
    v = require_scalar(value, "value")
    r = require_scalar(blinding, "blinding")
    nv = require_scalar(new_value, "new_value")
    return (r + (v - nv) * pow(S_BAD, -1, N)) % N
