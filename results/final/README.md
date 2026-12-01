# Frozen results (2026-11-16)

These are the runs the report uses. Each folder holds the run's `manifest.json` (command, environment, data checksum or seed, network) and `raw.json` (per-repetition times, per-transaction receipts). `results_log_frozen_2026-11-16.csv` is a byte copy of the root `results_log.csv` at freeze time (SHA-256 `87c23f208d32aaa5337f2a6027a89572489109dbdea6014216d8b094b14bf3b6`, 305 data rows).

| Run ID | Command (from `code/python`) | Rows |
| --- | --- | --- |
| `E1-synthetic-20261116T062118Z` | `python -m pbill.experiments.e1 --data both --reps 5` | 54 |
| `E1-ampds2-20261116T062159Z` | same command (second data source) | 54 |
| `E2-synthetic-20261116T062244Z` | `python -m pbill.experiments.e2` (N = 96, synthetic seed 6615) | 32 |
| `E3-anvil-ampds2-20261116T062259Z` | `python -m pbill.experiments.e3` (N = 24, 96, 288; AMPds2) | 165 |
| `E3-sepolia-ampds2-20261129T201345Z` | `python -m pbill.experiments.e3 --network sepolia --n 96` (AMPds2; added 2026-11-29, Task 7.4) | 39 |

Environment: macOS 27.2 arm64, Python 3.15.0, py_ecc 8.0.0, web3 8.0.0, Foundry/Anvil 1.9.0, Anvil hardfork Osaka, solc 0.8.28 (EVM cancun, optimizer 200).

Known limitations at freeze:

- Code revision recorded as `no-commit-dirty`: the repository had no commits when the runs were made. Commit the code as it stands to pin it; the runs are reproducible from the commands above.
- Sepolia run (Task 7.4) done 2026-11-29 after the freeze, as a planned addition (no frozen row changed). Throwaway key funded with 0.05 Sepolia ETH from the Google Cloud faucet (tx 0xb424c4ee6616df199fd56761daeef152f25bba28f07f8483d09b76c2f394fbfa); the run used about 1.5e-9 ETH at about 20 wei gas price. Storage-slot rows are absent for Sepolia because the public RPC does not support `debug_traceTransaction`. Sepolia gas is higher than Anvil (Osaka): every transaction that writes one new storage slot costs exactly 82,020 more, while curve arithmetic costs the same (D1 time-of-use minus flat verification is 677,129 gas on both). This is consistent with Sepolia running a later hardfork than the pinned Osaka that reprices state creation; the fork was not identified. The first Sepolia attempt (2026-11-29T20:10:58Z) aborted before logging anything: a lagging load-balanced RPC node served stale state; fixed in `pbill/chain.py` with regression tests.
- D1 slot counts are summed per transaction: at N = 288 the period slot is rewritten by each of three batches (579 summed, 577 distinct).
- Timings are single-machine wall-clock (perf_counter), 5 repetitions per case.
