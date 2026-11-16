"""Spike: Pedersen commitments on BN254 for smart meter billing.

Checks the core mechanism before any Solidity work:
  1. H is derived by hash-to-curve (try-and-increment, public seed).
  2. 96 readings (15-min, one day) are committed as C_i = m_i G + r_i H.
  3. Flat tariff: sum C_i opens to (M, R).
  4. Time-of-use: sum p_i C_i opens to (B, R') with B = sum p_i m_i.
  5. Wrong openings are rejected.

All values are integers. Blinding sums are reduced mod the group order n.
Run: .venv/bin/python spike.py
"""

import hashlib
import random
import secrets
import time

from py_ecc.bn128 import G1, add, b, curve_order, field_modulus, is_on_curve, multiply, FQ

N_ORDER = curve_order    # BN254 group order n
P = field_modulus        # BN254 base field prime p
H_SEED = b"INSE6615-Pedersen-H-v1"


def hash_to_curve(seed: bytes):
    """Try-and-increment: x = SHA-256(seed || ctr) mod p until x^3 + 3 is a square.

    p = 3 mod 4, so sqrt(a) = a^((p+1)/4). BN254 G1 has cofactor 1, so every
    curve point is in the prime-order group. Nobody knows log_G(H).
    Returns (H, ctr).
    """
    ctr = 0
    while True:
        digest = hashlib.sha256(seed + ctr.to_bytes(4, "big")).digest()
        x = int.from_bytes(digest, "big") % P
        rhs = (pow(x, 3, P) + 3) % P
        y = pow(rhs, (P + 1) // 4, P)
        if (y * y) % P == rhs:
            if y % 2 == 1:      # canonical choice: even y
                y = P - y
            return (FQ(x), FQ(y)), ctr
        ctr += 1


H, H_CTR = hash_to_curve(H_SEED)
assert is_on_curve(H, b) and H != G1


def commit(m: int, r: int):
    return add(multiply(G1, m % N_ORDER), multiply(H, r % N_ORDER))


def point_sum(points):
    acc = None  # point at infinity
    for pt in points:
        acc = add(acc, pt)
    return acc


def verify(c, value: int, blinding: int) -> bool:
    return c == commit(value, blinding)


def tou_price(i: int) -> int:
    """Synthetic time-of-use price for 15-min slot i, in hundredths of a cent per kWh."""
    hour = i // 4
    if 7 <= hour < 11 or 17 <= hour < 21:
        return 1500   # peak
    if 11 <= hour < 17:
        return 900    # mid
    return 500        # off-peak


def main():
    n_readings = 96
    rng = random.Random(6615)                       # reproducible synthetic readings
    readings = [rng.randint(50, 900) for _ in range(n_readings)]   # Wh per 15 min
    blindings = [secrets.randbelow(N_ORDER) for _ in range(n_readings)]
    prices = [tou_price(i) for i in range(n_readings)]

    print(f"H = hash_to_curve({H_SEED!r}), counter {H_CTR}")
    print(f"  x = {int(H[0].n)}\n  y = {int(H[1].n)}")
    print(f"N = {n_readings} readings, Wh range {min(readings)}..{max(readings)}\n")

    # Meter: commit
    t0 = time.perf_counter()
    commitments = [commit(m, r) for m, r in zip(readings, blindings)]
    t_commit = time.perf_counter() - t0

    # Flat tariff
    M = sum(readings)
    R = sum(blindings) % N_ORDER
    t0 = time.perf_counter()
    c_flat = point_sum(commitments)
    t_agg_flat = time.perf_counter() - t0
    t0 = time.perf_counter()
    ok_flat = verify(c_flat, M, R)
    t_ver_flat = time.perf_counter() - t0

    # Time-of-use tariff
    B = sum(p * m for p, m in zip(prices, readings))
    R_tou = sum(p * r for p, r in zip(prices, blindings)) % N_ORDER
    t0 = time.perf_counter()
    c_tou = point_sum(multiply(c, p) for c, p in zip(commitments, prices))
    t_agg_tou = time.perf_counter() - t0
    t0 = time.perf_counter()
    ok_tou = verify(c_tou, B, R_tou)
    t_ver_tou = time.perf_counter() - t0

    print(f"Flat:  M = {M} Wh                          verify: {'PASS' if ok_flat else 'FAIL'}")
    print(f"ToU:   B = {B} (Wh x 1/100 cent/kWh) = {B // 100_000}.{B % 100_000:05d} cents"
          f"   verify: {'PASS' if ok_tou else 'FAIL'}")

    # Wrong openings must be rejected
    negatives = {
        "flat, M - 1":          verify(c_flat, M - 1, R),
        "flat, wrong R":        verify(c_flat, M, (R + 1) % N_ORDER),
        "ToU, B - 1":           verify(c_tou, B - 1, R_tou),
        "ToU, flat R used":     verify(c_tou, B, R),
        "ToU, one reading - 1": verify(c_tou, B - prices[0], R_tou),
    }
    print("\nWrong openings (expect REJECTED):")
    for name, accepted in negatives.items():
        print(f"  {name:22s} {'ACCEPTED (BAD)' if accepted else 'REJECTED'}")

    print("\nTimings (s, py_ecc bn128, single run):")
    print(f"  commit {n_readings}:        {t_commit:.3f}")
    print(f"  aggregate flat:     {t_agg_flat:.3f}")
    print(f"  verify flat:        {t_ver_flat:.3f}")
    print(f"  aggregate ToU:      {t_agg_tou:.3f}")
    print(f"  verify ToU:         {t_ver_tou:.3f}")

    go = ok_flat and ok_tou and not any(negatives.values())
    print(f"\nSpike result: {'GO' if go else 'NO-GO'}")
    return 0 if go else 1


if __name__ == "__main__":
    raise SystemExit(main())
