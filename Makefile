# INSE 6615 billing experiment: one command per job (design §11).
# Run from the repository root. Python commands run from code/python.

PYDIR   := code/python
SOLDIR  := code/contracts
VENV    := $(PYDIR)/.venv
PY      := $(abspath $(VENV))/bin/python
REPORTS := .test-results
HYP     ?= ci
PYTHON  ?= python3

.PHONY: help install lock lint fmt build vectors test-unit test-data test-contracts test-integration \
        coverage check e1 e2 e3 e3-sepolia figures

help:
	@echo "install          pinned venv + pinned contract libraries"
	@echo "lock             regenerate requirements.lock from requirements.in"
	@echo "lint             ruff check + ruff format --check + forge fmt --check"
	@echo "fmt              apply ruff format and forge fmt"
	@echo "build            forge build"
	@echo "vectors          regenerate cross-language vectors; fail if tracked copies differ"
	@echo "test-unit        Python non-chain tests (Hypothesis profile HYP=$(HYP))"
	@echo "test-data        AMPds2 real-data checks (needs data/raw/Electricity_WHE.csv)"
	@echo "test-contracts   Foundry tests"
	@echo "test-integration chain-marked Python tests on an owned Anvil"
	@echo "coverage         Python coverage (needs anvil) + thresholds: 85% lines, 90% branches on crypto modules"
	@echo "check            lint + build + vectors + all tests + report checks"
	@echo "e1 e2 e3         run an experiment and append to results_log.csv"
	@echo "e3-sepolia       manual: E3 on Sepolia (needs .env)"
	@echo "figures          build figures from results_log.csv"

install:
	test -x $(PY) || $(PYTHON) -m venv $(VENV)
	$(PY) -m pip install -q --require-hashes -r $(PYDIR)/requirements.lock
	$(PY) -m pip check
	sh scripts/install_contract_libs.sh

lock:
	cd $(PYDIR) && .venv/bin/pip-compile -q --generate-hashes --allow-unsafe --strip-extras \
	    --output-file requirements.lock requirements.in

lint:
	cd $(PYDIR) && $(PY) -m ruff check . && $(PY) -m ruff format --check .
	$(PY) -m ruff check --config $(PYDIR)/ruff.toml scripts && $(PY) -m ruff format --check --config $(PYDIR)/ruff.toml scripts
	cd $(SOLDIR) && forge fmt --check

fmt:
	cd $(PYDIR) && $(PY) -m ruff format . && $(PY) -m ruff check --fix .
	$(PY) -m ruff format --config $(PYDIR)/ruff.toml scripts
	cd $(SOLDIR) && forge fmt

build:
	cd $(SOLDIR) && forge build

vectors:
	cd $(PYDIR) && $(PY) -m pbill.vectors --out ../contracts/test/vectors
	git diff --exit-code -- $(SOLDIR)/test/vectors || (echo "vectors changed: review and commit them" && exit 1)

$(REPORTS):
	mkdir -p $(REPORTS)

test-unit: $(REPORTS)
	cd $(PYDIR) && HYPOTHESIS_PROFILE=$(HYP) $(PY) -m pytest -m "not chain and not data" --junitxml=../../$(REPORTS)/unit.xml
	$(PY) scripts/check_reports.py junit $(REPORTS)/unit.xml

test-contracts: $(REPORTS)
	cd $(SOLDIR) && forge test --json > ../../$(REPORTS)/forge.json || (forge test -vv; exit 1)
	$(PY) scripts/check_reports.py forge $(REPORTS)/forge.json

test-data: $(REPORTS)
	cd $(PYDIR) && $(PY) -m pytest -m data --junitxml=../../$(REPORTS)/data.xml
	$(PY) scripts/check_reports.py junit $(REPORTS)/data.xml

test-integration: $(REPORTS)
	cd $(SOLDIR) && forge build
	cd $(PYDIR) && $(PY) -m pytest -m chain --junitxml=../../$(REPORTS)/integration.xml
	$(PY) scripts/check_reports.py junit $(REPORTS)/integration.xml

coverage: $(REPORTS)
	cd $(PYDIR) && HYPOTHESIS_PROFILE=dev $(PY) -m coverage run -m pytest -q -m "not data"
	cd $(PYDIR) && $(PY) -m coverage report && $(PY) -m coverage json -q -o ../../$(REPORTS)/coverage.json
	$(PY) scripts/check_coverage.py $(REPORTS)/coverage.json

check: lint build vectors test-unit test-data test-contracts test-integration coverage

e1:
	cd $(PYDIR) && $(PY) -m pbill.experiments.e1 --data both --reps 5

e2:
	cd $(SOLDIR) && forge build
	cd $(PYDIR) && $(PY) -m pbill.experiments.e2

e3:
	cd $(SOLDIR) && forge build
	cd $(PYDIR) && $(PY) -m pbill.experiments.e3

e3-sepolia:
	cd $(SOLDIR) && forge build
	cd $(PYDIR) && $(PY) -m pbill.experiments.e3 --network sepolia --n 96

figures:
	cd $(PYDIR) && $(PY) -m pbill.figures --out ../../figures
