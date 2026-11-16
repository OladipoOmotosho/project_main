# Frozen results (2026-11-16)

These are the runs the report uses. Each folder holds the run's `manifest.json` (command, environment, data checksum or seed, network) and `raw.json` (per-repetition times, per-transaction receipts). `results_log_frozen_2026-11-16.csv` is a byte copy of the root `results_log.csv` at freeze time (SHA-256 `87c23f208d32aaa5337f2a6027a89572489109dbdea6014216d8b094b14bf3b6`, 305 data rows).

| Run ID | Command (from `code/python`) | Rows |
| --- | --- | --- |
| `E1-synthetic-20261116T062118Z` | `python -m pbill.experiments.e1 --data both --reps 5` | 54 |
| `E1-ampds2-20261116T062159Z` | same command (second data source) | 54 |
| `E2-synthetic-20261116T062244Z` | `python -m pbill.experiments.e2` (N = 96, synthetic seed 6615) | 32 |
| `E3-anvil-ampds2-20261116T062259Z` | `python -m pbill.experiments.e3` (N = 24, 96, 288; AMPds2) | 165 |

Environment: macOS 27.2 arm64, Python 3.15.0, py_ecc 8.0.0, web3 8.0.0, Foundry/Anvil 1.9.0, Anvil hardfork Osaka, solc 0.8.28 (EVM cancun, optimizer 200).

Known limitations at freeze:

- Code revision recorded as `no-commit-dirty`: the repository had no commits when the runs were made. Commit the code as it stands to pin it; the runs are reproducible from the commands above.
- Sepolia run (Task 7.4) not done yet: needs a funded throwaway key in `.env`.
- D1 slot counts are summed per transaction: at N = 288 the period slot is rewritten by each of three batches (579 summed, 577 distinct).
- Timings are single-machine wall-clock (perf_counter), 5 repetitions per case.
