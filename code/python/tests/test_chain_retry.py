"""Lag-tolerant reads in pbill.chain (regression, Sepolia 2026-11-29). No node needed."""

import pytest
from web3.exceptions import Web3RPCError

from pbill import chain


def _bare_chain() -> chain.Chain:
    c = object.__new__(chain.Chain)
    c._last_block = 0
    c._nonces = {}
    return c


def test_retries_while_node_lags_then_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chain, "READ_RETRY_DELAY", 0)
    calls = {"n": 0}

    def read() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise Web3RPCError("header not found")
        return "ok"

    assert _bare_chain()._retry(read) == "ok"
    assert calls["n"] == 3


def test_non_lag_errors_are_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chain, "READ_RETRY_DELAY", 0)
    calls = {"n": 0}

    def read() -> None:
        calls["n"] += 1
        raise Web3RPCError("execution reverted")

    with pytest.raises(Web3RPCError):
        _bare_chain()._retry(read)
    assert calls["n"] == 1


def test_gives_up_after_the_retry_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chain, "READ_RETRY_DELAY", 0)

    def read() -> None:
        raise Web3RPCError("unknown block")

    with pytest.raises(Web3RPCError):
        _bare_chain()._retry(read)


def test_read_block_pins_to_last_receipt() -> None:
    c = _bare_chain()
    assert c._read_block() == "latest"
    c._last_block = 42
    assert c._read_block() == 42
