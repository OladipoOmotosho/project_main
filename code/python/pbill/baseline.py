"""D0 off-chain baseline: the utility checks meter signatures, then the opening (design §2).

Rial and Danezis style: the same commitments and openings as on-chain, checked
by one party (the utility) with no blockchain. Signatures use the D1 digest in
the D0 domain (chain_id 0, zero verifier address).

Outcomes are values, not exceptions: `accepted`, `incomplete_period`,
`invalid_signer`, `invalid_opening`. Malformed input (wrong types, invalid
points) raises.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from eth_utils import to_checksum_address

from pbill.commitments import Opening, aggregate_flat, aggregate_tou, verify_opening
from pbill.curve import H, Point
from pbill.signing import D0_CHAIN_ID, D0_VERIFIER, digest_commitment, recover

ACCEPTED = "accepted"
INCOMPLETE_PERIOD = "incomplete_period"
INVALID_SIGNER = "invalid_signer"
INVALID_OPENING = "invalid_opening"


@dataclass(frozen=True)
class SignedCommitment:
    index: int
    point: Point
    signature: bytes


@dataclass(frozen=True)
class BaselineResult:
    outcome: str
    detail: str = ""

    @property
    def accepted(self) -> bool:
        return self.outcome == ACCEPTED


def verify_bill(
    meter_address: str,
    meter: bytes,
    period_id: int,
    n: int,
    signed: Sequence[SignedCommitment],
    opening: Opening,
    prices: Sequence[int] | None = None,
    h: Point = H,
) -> BaselineResult:
    """Utility-side check of one bill. `prices` is required for a time-of-use opening."""
    expected = to_checksum_address(meter_address)
    if sorted(s.index for s in signed) != list(range(n)):
        return BaselineResult(INCOMPLETE_PERIOD, f"expected slots 0..{n - 1}")
    ordered = sorted(signed, key=lambda s: s.index)
    for item in ordered:
        digest = digest_commitment(D0_CHAIN_ID, D0_VERIFIER, meter, period_id, n, item.index, item.point)
        if recover(digest, item.signature) != expected:
            return BaselineResult(INVALID_SIGNER, f"slot {item.index}")
    points = [s.point for s in ordered]
    if opening.tariff == "flat":
        aggregate = aggregate_flat(points)
    else:
        if prices is None:
            raise ValueError("time-of-use verification needs the published prices")
        aggregate = aggregate_tou(points, prices)
    if not verify_opening(aggregate, opening, h):
        return BaselineResult(INVALID_OPENING, opening.tariff)
    return BaselineResult(ACCEPTED, opening.tariff)
