# Privacy-Preserving Smart Meter Billing

INSE 6615 (Concordia, Fall 2026) project by Ishaq (Dipo) Omotosho. Pedersen commitments on BN254 let anyone verify an electricity bill without seeing the readings; the experiment measures what blockchain-based verification adds or costs compared with off-chain verification.

## Setup

Requires Python 3.15.0 (Homebrew) and Foundry 1.9.0. Pins are in `docs/TOOLCHAIN.md`.

```bash
make install        # pinned venv in code/python/.venv + pinned Solidity libraries
make help           # list every target
```

## Checks

```bash
make lint             # ruff + forge fmt
make build            # forge build (solc 0.8.28, cancun, optimizer 200)
make test-unit        # Python tests; report rejected if empty, skipped or xfailed
make test-contracts   # Foundry tests; same report rule
make check            # everything
```

Experiment targets (`make e1`, `make e2`, `make e3`) are listed in `make help`; each records its implementation status in its own module until it exists.

## Layout

- `code/python/pbill/`: commitments, signatures, Merkle, baseline verifier, chain driver, experiments
- `code/contracts/`: Solidity verifiers and Foundry tests
- `results_log.csv`: every reported number with the command that produced it
- `evidence_ledger.csv`: every sourced claim with page or section
