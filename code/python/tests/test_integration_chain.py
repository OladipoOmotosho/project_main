"""Owned-Anvil integration and end-to-end runs (design §11 layers 5 to 7; R5.7, R6.7, R10.6).

Marked `chain`: run with `make test-integration` (needs `forge build` and anvil).
Each test starts and stops its own Anvil and writes only to tmp_path.
"""

import csv
from pathlib import Path

import pytest
from web3.exceptions import TimeExhausted

from pbill.anvil import owned_anvil
from pbill.chain import Chain, SimulatedRevertError
from pbill.curve import H
from pbill.experiments import e1, e2, e3

pytestmark = pytest.mark.chain


def _rows(log: Path) -> list[dict[str, str]]:
    return list(csv.DictReader(log.open()))


def test_owned_anvil_lifecycle_and_hardfork() -> None:
    with owned_anvil() as node:
        url = node.url
        assert node.hardfork == "Osaka"
        assert Chain(url).chain_id == 31337
    with pytest.raises(ConnectionError):
        Chain(url)  # process is gone after the context


def test_deploy_validate_and_decode_revert() -> None:
    with owned_anvil() as node:
        chain = Chain(node.url)
        utility, other = node.accounts[0], node.accounts[2]
        contract, dep = chain.deploy("D2SignedAggregate", (utility.address, H.x, H.y), utility)
        chain.validate(dep)
        ok = chain.transact(contract.functions.registerMeter(b"\x01" * 32, other.address), utility)
        assert ok.outcome == "success" and ok.gas_used and ok.gas_used > 21_000
        assert chain.storage_slots_written(ok.tx_hash, dep.address) == 1
        # a mined status-0 receipt, not just an estimation failure
        mined = chain.transact(contract.functions.registerMeter(b"\x02" * 32, other.address), other, expect_revert=True)
        assert mined.outcome == "reverted" and mined.revert == "NotUtility" and mined.gas_used
        with pytest.raises(SimulatedRevertError):
            chain.transact(contract.functions.registerMeter(b"\x01" * 32, other.address), utility)


def test_wrong_deployment_record_rejected() -> None:
    with owned_anvil() as node:
        chain = Chain(node.url)
        _, dep = chain.deploy("D2SignedAggregate", (node.accounts[0].address, H.x, H.y), node.accounts[0])
        _, other = chain.deploy("D3MerkleRoot", (node.accounts[0].address, H.x, H.y), node.accounts[0])
        forged = type(dep)(**{**dep.__dict__, "address": other.address})
        with pytest.raises(RuntimeError, match="code hash"):
            chain.validate(forged)


def test_receipt_timeout_is_uncertain(monkeypatch: pytest.MonkeyPatch) -> None:
    with owned_anvil() as node:
        chain = Chain(node.url)
        utility = node.accounts[0]
        contract, _ = chain.deploy("D2SignedAggregate", (utility.address, H.x, H.y), utility)

        def never(*_args: object, **_kwargs: object) -> None:
            raise TimeExhausted("simulated lost response")

        monkeypatch.setattr(chain.w3.eth, "wait_for_transaction_receipt", never)
        result = chain.transact(contract.functions.registerMeter(b"\x03" * 32, node.accounts[1].address), utility)
        assert result.outcome == "uncertain" and result.gas_used is None


def test_e2e_e2_all_cases_match(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    code = e2.main(["--data", "synthetic", "--n", "24", "--results-log", str(log), "--results-root", str(tmp_path)])
    assert code == 0
    rows = {(r["Design"], r["Metric"]): r["Value"] for r in _rows(log)}
    assert rows[("D2", "a_value_minus_1")] == "rejected"
    assert rows[("D2-badH", "b_household_lower_M")] == "accepted"
    assert rows[("D1", "c_other_signer")] == "rejected"
    assert rows[("D0", "b_utility_higher_B")] == "accepted"


def test_e2e_e3_all_designs_n24(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    args = [
        "--data",
        "synthetic",
        "--sizes",
        "24",
        "--reps",
        "2",
        "--results-log",
        str(log),
        "--results-root",
        str(tmp_path),
    ]
    assert e3.main(args) == 0
    rows = _rows(log)
    metrics = {(r["Design"], r["Tariff"], r["Metric"]) for r in rows}
    for design in ("D1", "D2", "D3"):
        assert (design, "flat", "verify_gas") in metrics
        assert (design, "tou", "verify_gas") in metrics
    slots = {(r["Design"], r["Tariff"], r["Metric"]): int(r["Value"]) for r in rows if r["Metric"].endswith("slots")}
    assert slots[("D1", "-", "submit_storage_slots")] == 2 * 24 + 1
    assert slots[("D3", "-", "submit_storage_slots")] == 2
    assert all(r["Command"] for r in rows)


def test_e2e_e1_small(tmp_path: Path) -> None:
    log = tmp_path / "log.csv"
    args = ["--data", "synthetic", "--sizes", "24", "--reps", "2"]
    assert e1.main([*args, "--results-log", str(log), "--results-root", str(tmp_path)]) == 0
    outcomes = [r["Value"] for r in _rows(log) if r["Metric"] == "verify_outcome"]
    assert outcomes == ["pass", "pass"]


def test_owned_anvil_is_stopped_when_the_body_raises() -> None:
    url = None
    with pytest.raises(ZeroDivisionError), owned_anvil() as node:
        url = node.url
        _ = 1 / 0
    assert url is not None
    with pytest.raises(ConnectionError):
        Chain(url)


def test_reads_after_a_receipt_see_its_state_on_a_lagging_node(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (Sepolia, 2026-11-29): a load-balanced RPC answered the read after a mined
    registerMeter from a node one block behind, so the next simulation reverted UnknownMeter.
    Emulate that node: 'latest' reads are served from the previous block."""
    with owned_anvil() as node:
        chain = Chain(node.url)
        utility, meter = node.accounts[0], node.accounts[1]
        contract, _ = chain.deploy("D2SignedAggregate", (utility.address, H.x, H.y), utility)
        real_call, real_estimate = chain.w3.eth.call, chain.w3.eth.estimate_gas

        def lagging(block_identifier: object) -> object:
            if block_identifier in (None, "latest", "pending"):
                return chain.w3.eth.block_number - 1
            return block_identifier

        def call(tx, block_identifier=None, *args, **kwargs):  # type: ignore[no-untyped-def]
            return real_call(tx, lagging(block_identifier), *args, **kwargs)

        def estimate(tx, block_identifier=None, *args, **kwargs):  # type: ignore[no-untyped-def]
            return real_estimate(tx, lagging(block_identifier), *args, **kwargs)

        monkeypatch.setattr(chain.w3.eth, "call", call)
        monkeypatch.setattr(chain.w3.eth, "estimate_gas", estimate)
        mid = b"\x07" * 32
        assert chain.transact(contract.functions.registerMeter(mid, meter.address), utility).outcome == "success"
        # registerMeter again must now be simulated against the post-registration state: MeterExists.
        result = chain.transact(contract.functions.registerMeter(mid, meter.address), utility, expect_revert=True)
        assert result.revert == "MeterExists"


def test_nonce_does_not_go_backwards_on_a_stale_node(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (Sepolia, 2026-11-29): a stale node can report an old pending nonce."""
    with owned_anvil() as node:
        chain = Chain(node.url)
        utility = node.accounts[0]
        contract, _ = chain.deploy("D2SignedAggregate", (utility.address, H.x, H.y), utility)
        monkeypatch.setattr(chain.w3.eth, "get_transaction_count", lambda *_a, **_k: 0)
        first = chain.transact(contract.functions.registerMeter(b"\x08" * 32, node.accounts[1].address), utility)
        second = chain.transact(contract.functions.registerMeter(b"\x09" * 32, node.accounts[2].address), utility)
        assert first.outcome == second.outcome == "success"
