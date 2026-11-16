"""Cross-language test vectors: Python produces, Foundry verifies (design §11 layer 4, BC1, R2.6).

    python -m pbill.vectors --out ../contracts/test/vectors

Deterministic: fixed throwaway keys, fixture-only seeded blindings, RFC 6979
signatures. Integers are decimal strings; bytes are 0x-hex. Foundry deploys
each design at the fixed address recorded here (deployCodeTo) on chain 31337,
so the Python digests and signatures match on-chain exactly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from eth_account import Account

from pbill import bad_setup, merkle, signing
from pbill.commitments import aggregate_flat, aggregate_tou, commit, open_flat, open_tou
from pbill.curve import H_SEED, H, Point
from pbill.readings import fixture_only_seeded_blindings, synthetic_readings
from pbill.tariff import synthetic_tou_prices

SCHEMA = "pbill-vectors/v1"
CHAIN_ID = 31337
UTILITY = "0x00000000000000000000000000000000000000AA"
D1_ADDRESS = "0x10000000000000000000000000000000000000d1"
D2_ADDRESS = "0x10000000000000000000000000000000000000d2"
D3_ADDRESS = "0x10000000000000000000000000000000000000d3"
D2_BAD_ADDRESS = "0x10000000000000000000000000000000000000bd"
METER_KEY = bytes.fromhex("11" * 32)  # throwaway, public test key
OTHER_KEY = bytes.fromhex("22" * 32)  # throwaway, public test key
METER_LABEL = "meter-001"
PERIOD_ID = 20121001
TARIFF_ID = 1


def _s(v: int) -> str:
    return str(v)


def _hex(b: bytes) -> str:
    return "0x" + b.hex()


def _pt(p: Point) -> dict[str, str]:
    return {"x": _s(p.x), "y": _s(p.y)}


def build(n: int = 4, seed: int = 6615) -> dict:
    meter = Account.from_key(METER_KEY)
    other = Account.from_key(OTHER_KEY)
    mid = signing.meter_id(METER_LABEL)
    readings = synthetic_readings(n, seed)
    blindings = fixture_only_seeded_blindings(n, seed)
    prices = synthetic_tou_prices(n)
    points = [commit(m, r) for m, r in zip(readings, blindings, strict=True)]
    flat, tou = open_flat(readings, blindings), open_tou(readings, blindings, prices)
    flat_agg, tou_agg = aggregate_flat(points), aggregate_tou(points, prices)

    d1_digests = [
        signing.digest_commitment(CHAIN_ID, D1_ADDRESS, mid, PERIOD_ID, n, i, p) for i, p in enumerate(points)
    ]
    d2_flat = signing.digest_aggregate(CHAIN_ID, D2_ADDRESS, mid, PERIOD_ID, n, "flat", 0, flat_agg)
    d2_tou = signing.digest_aggregate(CHAIN_ID, D2_ADDRESS, mid, PERIOD_ID, n, "tou", TARIFF_ID, tou_agg)
    root = merkle.root(points)
    d3 = signing.digest_root(CHAIN_ID, D3_ADDRESS, mid, PERIOD_ID, n, root)

    bad_points = [commit(m, r, bad_setup.H_BAD) for m, r in zip(readings, blindings, strict=True)]
    bad_agg = aggregate_flat(bad_points)
    forged_value = flat.value // 2
    forged_blinding = bad_setup.forge_opening(flat.value, flat.blinding, forged_value)
    bad_digest = signing.digest_aggregate(CHAIN_ID, D2_BAD_ADDRESS, mid, PERIOD_ID, n, "flat", 0, bad_agg)

    return {
        "schema": SCHEMA,
        "h_seed": H_SEED.decode(),
        "h": _pt(H),
        "h_bad": _pt(bad_setup.H_BAD),
        "chain_id": _s(CHAIN_ID),
        "utility": UTILITY,
        "meter_address": meter.address,
        "other_address": other.address,
        "meter_id": _hex(mid),
        "period_id": _s(PERIOD_ID),
        "tariff_id": _s(TARIFF_ID),
        "n": _s(n),
        "readings": [_s(v) for v in readings],
        "blindings": [_s(v) for v in blindings],
        "prices": [_s(v) for v in prices],
        "commitments_x": [_s(p.x) for p in points],
        "commitments_y": [_s(p.y) for p in points],
        "flat": {"value": _s(flat.value), "blinding": _s(flat.blinding), "agg": _pt(flat_agg)},
        "tou": {"value": _s(tou.value), "blinding": _s(tou.blinding), "agg": _pt(tou_agg)},
        "d1": {
            "verifier": D1_ADDRESS,
            "digests": [_hex(d) for d in d1_digests],
            "sigs": [_hex(signing.sign(d, meter)) for d in d1_digests],
        },
        "d2": {
            "verifier": D2_ADDRESS,
            "flat_digest": _hex(d2_flat),
            "flat_sig": _hex(signing.sign(d2_flat, meter)),
            "flat_sig_other": _hex(signing.sign(d2_flat, other)),
            "tou_digest": _hex(d2_tou),
            "tou_sig": _hex(signing.sign(d2_tou, meter)),
        },
        "d3": {
            "verifier": D3_ADDRESS,
            "root": _hex(root),
            "digest": _hex(d3),
            "sig": _hex(signing.sign(d3, meter)),
        },
        "bad": {
            "verifier": D2_BAD_ADDRESS,
            "agg": _pt(bad_agg),
            "digest": _hex(bad_digest),
            "sig": _hex(signing.sign(bad_digest, meter)),
            "honest_value": _s(flat.value),
            "honest_blinding": _s(flat.blinding),
            "forged_value": _s(forged_value),
            "forged_blinding": _s(forged_blinding),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write cross-language test vectors")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--n", type=int, default=4)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"period_n{args.n}.json"
    path.write_text(json.dumps(build(args.n), indent=2) + "\n")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
