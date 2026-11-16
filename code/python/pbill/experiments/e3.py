"""E3 cost of public verification (design §8, R6.5, R6.6).

    python -m pbill.experiments.e3 --data ampds2                    # owned Anvil (Osaka)
    python -m pbill.experiments.e3 --network sepolia --n 96         # manual; reads .env

For each N and design D1 (all commitments), D2 (signed aggregate), D3 (signed
Merkle root): gas from mined receipts for submission and verification (flat and
time-of-use), calldata bytes, storage slots written (prestateTracer diff), and
one-time costs. D0 baseline: Python verification time and bytes the utility
keeps. Exit 0 only if every honest transaction succeeded.
"""

from __future__ import annotations

import argparse
import os
import shlex
import statistics
import sys
import time
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

from eth_account import Account

from pbill import baseline, signing
from pbill.anvil import owned_anvil
from pbill.chain import Chain, TxResult
from pbill.experiments.common import (
    METER_LABEL,
    PERIOD_ID,
    TARIFF_ID,
    Period,
    d1_batches,
    d2_signature,
    d3_signature,
    data_manifest,
    deploy_design,
    make_period,
    pt,
    readings_for,
)
from pbill.results import ROOT, Run, median, p95_nearest_rank


class Recorder:
    def __init__(self, run: Run, chain: Chain, n: int) -> None:
        self.run, self.chain, self.n, self.ok = run, chain, n, True

    def tx(self, design: str, tariff: str, stage: str, results: list[TxResult], address: str) -> None:
        if any(r.outcome != "success" for r in results):
            self.ok = False
            print(f"E3 N={self.n} {design} {stage} {tariff}: FAILED {[r.outcome for r in results]}")
            return
        gas = sum(r.gas_used or 0 for r in results)
        calldata = sum(r.calldata_bytes for r in results)
        slots = [self.chain.storage_slots_written(r.tx_hash, address) for r in results if r.tx_hash]
        self.run.record(self.n, tariff, design, f"{stage}_gas", gas, "gas")
        self.run.record(self.n, tariff, design, f"{stage}_txs", len(results), "transactions")
        self.run.record(self.n, tariff, design, f"{stage}_calldata", calldata, "bytes")
        if slots and all(s is not None for s in slots):
            self.run.record(self.n, tariff, design, f"{stage}_storage_slots", sum(slots), "slots")  # type: ignore[arg-type]
        self.run.raw_row(n=self.n, design=design, tariff=tariff, stage=stage,
                         txs=[r.__dict__ for r in results], slots=slots)  # fmt: skip
        print(f"E3 N={self.n} {design} {stage} {tariff}: {gas} gas, {calldata} B calldata, slots {slots}")


def run_size(rec: Recorder, period: Period, utility: Account, meter: Account) -> None:
    chain, n = rec.chain, period.n
    mid = signing.meter_id(METER_LABEL)
    for design in ("D1", "D2", "D3"):
        deployed, once = deploy_design(chain, design, utility, meter.address, n)
        c, addr = deployed.contract, deployed.deployment.address
        for metric, value in once.items():
            rec.run.record(n, "-", design, metric, value, "gas")
        if design == "D1":
            subs = [
                chain.transact(c.functions.submitCommitments(mid, PERIOD_ID, n, s, pts, sigs), utility)
                for s, pts, sigs in d1_batches(chain, c, meter, period)
            ]
            rec.tx(design, "-", "submit", subs, addr)
            for tariff, op, kind, tid in (("flat", period.flat, 0, 0), ("tou", period.tou, 1, TARIFF_ID)):
                fn = c.functions.verifyStored(mid, PERIOD_ID, kind, tid, op.value, op.blinding)
                rec.tx(design, tariff, "verify", [chain.transact(fn, utility)], addr)
        elif design == "D2":
            for tariff, op, kind, tid, agg in (
                ("flat", period.flat, 0, 0, period.flat_agg),
                ("tou", period.tou, 1, TARIFF_ID, period.tou_agg),
            ):
                sig = d2_signature(chain, c, meter, period, tariff)
                fn = c.functions.submitAggregate(mid, PERIOD_ID, n, kind, tid, pt(agg), sig)
                rec.tx(design, tariff, "submit", [chain.transact(fn, utility)], addr)
                fn = c.functions.verifyAggregate(mid, PERIOD_ID, kind, op.value, op.blinding)
                rec.tx(design, tariff, "verify", [chain.transact(fn, utility)], addr)
        else:
            root, sig = d3_signature(chain, c, meter, period)
            fn = c.functions.submitRoot(mid, PERIOD_ID, n, root, sig)
            rec.tx(design, "-", "submit", [chain.transact(fn, utility)], addr)
            points = [pt(p) for p in period.points]
            for tariff, op, kind, tid in (("flat", period.flat, 0, 0), ("tou", period.tou, 1, TARIFF_ID)):
                fn = c.functions.verifyMerkle(mid, PERIOD_ID, kind, tid, points, op.value, op.blinding)
                rec.tx(design, tariff, "verify", [chain.transact(fn, utility)], addr)


def baseline_d0(run: Run, period: Period, reps: int) -> None:
    """D0: utility checks n signatures then the opening, in Python; no gas."""
    n = period.n
    meter = Account.create()
    mid = signing.meter_id(METER_LABEL)
    sigs = signing.sign_commitments(meter, signing.D0_CHAIN_ID, signing.D0_VERIFIER, mid, PERIOD_ID, period.points)
    signed = [baseline.SignedCommitment(i, p, s) for i, (p, s) in enumerate(zip(period.points, sigs, strict=True))]
    for tariff, op in (("flat", period.flat), ("tou", period.tou)):
        times = []
        for _ in range(reps):
            t0 = time.perf_counter()
            res = baseline.verify_bill(meter.address, mid, PERIOD_ID, n, signed, op, period.prices)
            times.append(time.perf_counter() - t0)
            if not res.accepted:
                raise RuntimeError(f"D0 rejected an honest bill: {res}")
        run.record(n, tariff, "D0", "verify_time_median", f"{median(times):.6f}", "s")
        run.record(n, tariff, "D0", "verify_time_p95", f"{p95_nearest_rank(times):.6f}", "s")
        run.raw_row(n=n, design="D0", tariff=tariff, times=times, mean=statistics.fmean(times))
    run.record(n, "-", "D0", "stored_commitment_bytes", 64 * n, "bytes")
    run.record(n, "-", "D0", "stored_signature_bytes", 65 * n, "bytes")


def _sepolia() -> tuple[str, Account]:
    env: dict[str, str] = {}
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    url = os.environ.get("SEPOLIA_RPC_URL") or env.get("SEPOLIA_RPC_URL")
    key = os.environ.get("SEPOLIA_PRIVATE_KEY") or env.get("SEPOLIA_PRIVATE_KEY")
    if not url or not key:
        raise SystemExit("e3 --network sepolia needs SEPOLIA_RPC_URL and SEPOLIA_PRIVATE_KEY (see .env.example)")
    return url, Account.from_key(key)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", choices=["synthetic", "ampds2"], default="ampds2")
    parser.add_argument("--sizes", type=int, nargs="+", default=[24, 96, 288])
    parser.add_argument("--n", type=int, help="single size (overrides --sizes)")
    parser.add_argument("--network", choices=["anvil", "sepolia"], default="anvil")
    parser.add_argument("--reps", type=int, default=5, help="D0 timing repetitions")
    parser.add_argument("--results-log", type=Path, default=ROOT / "results_log.csv")
    parser.add_argument("--results-root", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    sizes = [args.n] if args.n else args.sizes
    command = shlex.join(["python", "-m", "pbill.experiments.e3", *(argv if argv is not None else sys.argv[1:])])
    run = Run(
        f"E3-{args.network}", args.data, log_path=args.results_log, results_root=args.results_root, command=command
    )
    ctx: AbstractContextManager = owned_anvil() if args.network == "anvil" else nullcontext()
    ok = True
    with ctx as node:
        if node is not None:
            chain, utility, meter = Chain(node.url), node.accounts[0], node.accounts[1]
            network_info = {"network": "anvil", "hardfork": node.hardfork}
        else:
            url, utility = _sepolia()
            chain, meter = Chain(url, receipt_timeout=600), Account.create()
            network_info = {"network": "sepolia", "utility": utility.address}
        network_info.update({"chain_id": chain.chain_id, "meter": meter.address})
        for n in sizes:
            period = make_period(readings_for(args.data, n))
            rec = Recorder(run, chain, n)
            run_size(rec, period, utility, meter)
            if args.network == "anvil":
                baseline_d0(run, period, args.reps)
            ok &= rec.ok
    out = run.finish({**data_manifest(args.data), **network_info, "sizes": sizes})
    print(f"E3: {'all honest transactions succeeded' if ok else 'FAILURES'}; wrote {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
