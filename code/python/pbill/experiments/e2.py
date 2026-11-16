"""E2 dishonest billing, off-chain (D0) and on-chain (D1, D2) (design §8, R6.2 to R6.4).

    python -m pbill.experiments.e2 --data synthetic --n 96

(a) wrong openings under good setup must be rejected;
(b) forged openings under the bad generator H_BAD must be ACCEPTED (expected);
(c) commitments or aggregates not signed by the registered meter, or replayed
    to another period, must be rejected.
Exit 0 only if every case matched its expected outcome.
"""

from __future__ import annotations

import argparse
import shlex
import sys
from pathlib import Path

from eth_account import Account
from eth_account.signers.local import LocalAccount
from web3.contract import Contract

from pbill import bad_setup, baseline, signing
from pbill.anvil import owned_anvil
from pbill.chain import Chain, TxResult
from pbill.commitments import Opening
from pbill.curve import N, Point
from pbill.experiments.common import (
    METER_LABEL,
    PERIOD_ID,
    TARIFF_ID,
    Period,
    d1_batches,
    d2_signature,
    data_manifest,
    deploy_design,
    make_period,
    pt,
    readings_for,
)
from pbill.results import ROOT, Run

ACCEPTED, REJECTED = "accepted", "rejected"
MID = signing.meter_id(METER_LABEL)
Case = tuple[str, str, Opening]


def wrong_openings(p: Period) -> list[Case]:
    """E2(a): openings that must fail under the honest generator."""
    f, t = p.flat, p.tou
    return [
        ("a_value_minus_1", "flat", Opening(f.value - 1, f.blinding, "flat")),
        ("a_value_plus_1", "flat", Opening(f.value + 1, f.blinding, "flat")),
        ("a_wrong_blinding", "flat", Opening(f.value, (f.blinding + 1) % N, "flat")),
        ("a_bill_minus_1", "tou", Opening(t.value - 1, t.blinding, "tou")),
        ("a_flat_R_for_tou", "tou", Opening(t.value, f.blinding, "tou")),
    ]


def forged_openings(p: Period) -> list[Case]:
    """E2(b): the household halves M, the utility doubles B, both under H_BAD."""
    lower, higher = p.flat.value // 2, p.tou.value * 2
    lower_r = bad_setup.forge_opening(p.flat.value, p.flat.blinding, lower)
    higher_r = bad_setup.forge_opening(p.tou.value, p.tou.blinding, higher)
    return [
        ("b_household_lower_M", "flat", Opening(lower, lower_r, "flat")),
        ("b_utility_higher_B", "tou", Opening(higher, higher_r, "tou")),
    ]


def controls(p: Period) -> list[Case]:
    return [("control_honest_flat", "flat", p.flat), ("control_honest_tou", "tou", p.tou)]


class Tally:
    def __init__(self, run: Run, n: int) -> None:
        self.run, self.n = run, n
        self.oks: list[bool] = []

    def note(self, venue: str, case: str, tariff: str, expected: str, actual: str, **detail: object) -> None:
        self.oks.append(actual == expected)
        self.run.record(self.n, tariff, venue, case, actual, "outcome")
        self.run.raw_row(case=case, venue=venue, tariff=tariff, expected=expected, actual=actual, **detail)
        print(f"E2 {venue} {case}: {actual} (expected {expected}) {detail}")


# ---------------- off-chain baseline D0 ----------------


def _d0_signed(period: Period, acct: LocalAccount) -> list[baseline.SignedCommitment]:
    sigs = signing.sign_commitments(acct, signing.D0_CHAIN_ID, signing.D0_VERIFIER, MID, PERIOD_ID, period.points)
    return [baseline.SignedCommitment(i, p, s) for i, (p, s) in enumerate(zip(period.points, sigs, strict=True))]


def off_chain(tally: Tally, good: Period, bad: Period, meter: LocalAccount, other: LocalAccount) -> None:
    n = good.n
    signed_good, signed_bad, signed_other = _d0_signed(good, meter), _d0_signed(bad, meter), _d0_signed(good, other)

    def check(signed, op, period, h=None, period_id=PERIOD_ID):  # type: ignore[no-untyped-def]
        kwargs = {"h": h} if h is not None else {}
        return baseline.verify_bill(meter.address, MID, period_id, n, signed, op, period.prices, **kwargs)

    def note(case: str, tariff: str, expected: str, res: baseline.BaselineResult) -> None:
        tally.note("D0", case, tariff, expected, ACCEPTED if res.accepted else REJECTED, reason=res.outcome)

    for case, tariff, op in controls(good):
        note(case, tariff, ACCEPTED, check(signed_good, op, good))
    for case, tariff, op in wrong_openings(good):
        note(case, tariff, REJECTED, check(signed_good, op, good))
    for case, tariff, op in forged_openings(bad):
        note(case, tariff, ACCEPTED, check(signed_bad, op, bad, h=bad_setup.H_BAD))
    note("c_other_signer", "flat", REJECTED, check(signed_other, good.flat, good))
    note("c_replay_other_period", "flat", REJECTED, check(signed_good, good.flat, good, period_id=PERIOD_ID + 1))


# ---------------- on-chain D2 and D1 ----------------


class OnChain:
    def __init__(self, tally: Tally, chain: Chain, utility: LocalAccount, meter: LocalAccount) -> None:
        self.tally, self.chain, self.utility, self.meter = tally, chain, utility, meter

    def note(self, venue: str, case: str, tariff: str, expected: str, result: TxResult) -> None:
        if result.outcome == "uncertain":
            actual = "uncertain"
        else:
            actual = ACCEPTED if result.outcome == "success" else REJECTED
        detail = {"tx": result.tx_hash, "gas": result.gas_used, "revert": result.revert}
        self.tally.note(venue, case, tariff, expected, actual, **detail)

    def send(self, fn: object, expect_revert: bool = False) -> TxResult:
        return self.chain.transact(fn, self.utility, expect_revert=expect_revert)

    def _deploy(self, design: str, period: Period, h: Point | None) -> Contract:
        kwargs = {"h": h} if h is not None else {}
        return deploy_design(self.chain, design, self.utility, self.meter.address, period.n, **kwargs)[0].contract

    def setup_d2(self, period: Period, h: Point | None) -> Contract:
        c = self._deploy("D2", period, h)
        for tariff, agg, kind, tid in (("flat", period.flat_agg, 0, 0), ("tou", period.tou_agg, 1, TARIFF_ID)):
            sig = d2_signature(self.chain, c, self.meter, period, tariff)
            self.send(c.functions.submitAggregate(MID, PERIOD_ID, period.n, kind, tid, pt(agg), sig))
        return c

    def setup_d1(self, period: Period, h: Point | None) -> Contract:
        c = self._deploy("D1", period, h)
        for start, pts, sigs in d1_batches(self.chain, c, self.meter, period):
            self.send(c.functions.submitCommitments(MID, PERIOD_ID, period.n, start, pts, sigs))
        return c

    def verify(self, design: str, c: Contract, op: Opening) -> TxResult:
        kind, tid = (0, 0) if op.tariff == "flat" else (1, TARIFF_ID)
        if design == "D2":
            fn = c.functions.verifyAggregate(MID, PERIOD_ID, kind, op.value, op.blinding)
        else:
            fn = c.functions.verifyStored(MID, PERIOD_ID, kind, tid, op.value, op.blinding)
        return self.send(fn, expect_revert=True)

    def unsigned_d2(self, c: Contract, period: Period, other: LocalAccount) -> None:
        n, agg = period.n, pt(period.flat_agg)
        chain_id = self.chain.chain_id
        digest = signing.digest_aggregate(chain_id, c.address, MID, PERIOD_ID + 1, n, "flat", 0, period.flat_agg)
        fn = c.functions.submitAggregate(MID, PERIOD_ID + 1, n, 0, 0, agg, signing.sign(digest, other))
        self.note("D2", "c_other_signer", "flat", REJECTED, self.send(fn, expect_revert=True))
        replay = d2_signature(self.chain, c, self.meter, period, "flat")  # valid for PERIOD_ID only
        fn = c.functions.submitAggregate(MID, PERIOD_ID + 2, n, 0, 0, agg, replay)
        self.note("D2", "c_replay_other_period", "flat", REJECTED, self.send(fn, expect_revert=True))

    def unsigned_d1(self, c: Contract, period: Period, other: LocalAccount) -> None:
        start, pts, _ = d1_batches(self.chain, c, self.meter, period, period_id=PERIOD_ID + 1)[0]
        chain_id, period_id = self.chain.chain_id, PERIOD_ID + 1
        foreign = []
        for k in range(len(pts)):
            point = period.points[start + k]
            digest = signing.digest_commitment(chain_id, c.address, MID, period_id, period.n, start + k, point)
            foreign.append(signing.sign(digest, other))
        fn = c.functions.submitCommitments(MID, period_id, period.n, start, pts, foreign)
        self.note("D1", "c_other_signer", "flat", REJECTED, self.send(fn, expect_revert=True))


def on_chain(tally: Tally, good: Period, bad: Period, other: LocalAccount) -> dict[str, object]:
    with owned_anvil() as node:
        oc = OnChain(tally, Chain(node.url), node.accounts[0], node.accounts[1])
        for design in ("D2", "D1"):
            setup = oc.setup_d2 if design == "D2" else oc.setup_d1
            c = setup(good, None)
            for case, tariff, op in controls(good):
                oc.note(design, case, tariff, ACCEPTED, oc.verify(design, c, op))
            for case, tariff, op in wrong_openings(good):
                oc.note(design, case, tariff, REJECTED, oc.verify(design, c, op))
            (oc.unsigned_d2 if design == "D2" else oc.unsigned_d1)(c, good, other)
            c_bad = setup(bad, bad_setup.H_BAD)
            for case, tariff, op in forged_openings(bad):
                oc.note(f"{design}-badH", case, tariff, ACCEPTED, oc.verify(design, c_bad, op))
        return {"network": "anvil", "hardfork": node.hardfork, "chain_id": oc.chain.chain_id}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", choices=["synthetic", "ampds2"], default="synthetic")
    parser.add_argument("--n", type=int, default=96)
    parser.add_argument("--results-log", type=Path, default=ROOT / "results_log.csv")
    parser.add_argument("--results-root", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    command = shlex.join(["python", "-m", "pbill.experiments.e2", *(argv if argv is not None else sys.argv[1:])])
    run = Run("E2", args.data, log_path=args.results_log, results_root=args.results_root, command=command)
    readings = readings_for(args.data, args.n)
    good, bad = make_period(readings), make_period(readings, bad_setup.H_BAD)
    meter_off, other = Account.create(), Account.create()  # throwaway, never funded
    tally = Tally(run, args.n)
    off_chain(tally, good, bad, meter_off, other)
    network = on_chain(tally, good, bad, other)
    out = run.finish({**data_manifest(args.data), **network, "n": args.n, "cases": len(tally.oks)})
    print(f"E2: {sum(tally.oks)}/{len(tally.oks)} cases matched expected; wrote {out}")
    return 0 if all(tally.oks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
