"""E1 private aggregation (design §8, R6.1).

    python -m pbill.experiments.e1 --data both --reps 5

For N in {24, 96, 288} and tariff in {flat, tou}: commit N readings with
fresh blindings, aggregate, verify the honest opening. Times each step with
perf_counter over `reps` repetitions (median and nearest-rank p95) and records
what the opening discloses. Exit 0 only if every case verified in every rep.
"""

from __future__ import annotations

import argparse
import shlex
import sys
import time
from pathlib import Path

from pbill.commitments import aggregate_flat, aggregate_tou, commit, open_flat, open_tou, random_blinding, verify
from pbill.experiments.common import data_manifest, readings_for
from pbill.results import ROOT, Run, median, p95_nearest_rank
from pbill.tariff import BILL_UNIT, synthetic_tou_prices


def run_case(readings: list[int], tariff: str, reps: int) -> dict[str, object]:
    n = len(readings)
    prices = synthetic_tou_prices(n)
    times: dict[str, list[float]] = {"commit": [], "aggregate": [], "verify": []}
    passes = 0
    disclosed = None
    for _ in range(reps):
        blindings = [random_blinding() for _ in range(n)]
        t0 = time.perf_counter()
        points = [commit(m, r) for m, r in zip(readings, blindings, strict=True)]
        t1 = time.perf_counter()
        if tariff == "flat":
            agg = aggregate_flat(points)
            opening = open_flat(readings, blindings)
        else:
            agg = aggregate_tou(points, prices)
            opening = open_tou(readings, blindings, prices)
        t2 = time.perf_counter()
        ok = verify(agg, opening.value, opening.blinding)
        t3 = time.perf_counter()
        times["commit"].append(t1 - t0)
        times["aggregate"].append(t2 - t1)
        times["verify"].append(t3 - t2)
        passes += ok
        disclosed = opening.value
    return {"times": times, "passes": passes, "reps": reps, "disclosed": disclosed}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", choices=["synthetic", "ampds2", "both"], default="both")
    parser.add_argument("--reps", type=int, default=5)
    parser.add_argument("--sizes", type=int, nargs="+", default=[24, 96, 288])
    parser.add_argument("--results-log", type=Path, default=ROOT / "results_log.csv")
    parser.add_argument("--results-root", type=Path, default=ROOT / "results")
    args = parser.parse_args(argv)
    command = shlex.join(["python", "-m", "pbill.experiments.e1", *(argv if argv is not None else sys.argv[1:])])
    sources = ["synthetic", "ampds2"] if args.data == "both" else [args.data]
    all_ok = True
    for data in sources:
        run = Run("E1", data, log_path=args.results_log, results_root=args.results_root, command=command)
        for n in args.sizes:
            readings = readings_for(data, n)
            for tariff in ("flat", "tou"):
                res = run_case(readings, tariff, args.reps)
                ok = res["passes"] == res["reps"]
                all_ok &= ok
                run.record(n, tariff, "D0", "verify_outcome", "pass" if ok else "fail", "outcome")
                run.record(n, tariff, "D0", "verify_passes", f"{res['passes']}/{res['reps']}", "reps")
                for step, values in res["times"].items():
                    run.record(n, tariff, "D0", f"{step}_time_median", f"{median(values):.6f}", "s")
                    run.record(n, tariff, "D0", f"{step}_time_p95", f"{p95_nearest_rank(values):.6f}", "s")
                metric, unit = ("disclosed_M", "Wh") if tariff == "flat" else ("disclosed_B", BILL_UNIT)
                run.record(n, tariff, "D0", metric, res["disclosed"], unit)
                run.raw_row(n=n, tariff=tariff, **res)
                print(f"E1 {data} N={n} {tariff}: {res['passes']}/{res['reps']} pass")
        out = run.finish({**data_manifest(data), "reps": args.reps, "sizes": args.sizes})
        print(f"E1 {data}: wrote {out}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
