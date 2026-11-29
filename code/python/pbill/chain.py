"""web3 client: deployment, transactions, receipts and failure classification (design §7, §8).

Gas always comes from mined receipts (`gasUsed`). A transaction expected to
revert is first simulated with eth_call to read its custom-error selector,
then (optionally) sent with a fixed gas limit so a real status-0 receipt is
mined. A receipt timeout is reported as uncertain, never as failure or success.

Public RPC endpoints load-balance across nodes that can lag by a block. After a
receipt, every read (eth_call, gas estimate, get_code) is pinned to at least
that receipt's block and retried while a lagging node catches up, and nonces
are tracked locally so they never go backwards (regression: Sepolia run of
2026-11-29 failed with UnknownMeter right after a mined registerMeter).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from eth_account.signers.local import LocalAccount
from eth_utils import keccak
from web3 import Web3
from web3.contract import Contract
from web3.exceptions import ContractCustomError, ContractLogicError, TimeExhausted, Web3RPCError

ARTIFACTS = Path(__file__).resolve().parents[2] / "contracts" / "out"
REVERT_GAS = 3_000_000
DEPLOY_GAS_PLACEHOLDER = 10_000_000
READ_RETRIES = 20
READ_RETRY_DELAY = 1.5
LAG_ERRORS = ("header not found", "unknown block", "block not found", "missing trie node")


@dataclass(frozen=True)
class Deployment:
    name: str
    address: str
    tx_hash: str
    block: int
    gas_used: int
    code_hash: str
    chain_id: int
    constructor_args: tuple


@dataclass(frozen=True)
class TxResult:
    """Outcome of one transaction: 'success', 'reverted' (mined, status 0) or 'uncertain'."""

    outcome: str
    tx_hash: str | None
    gas_used: int | None
    calldata_bytes: int
    block: int | None
    revert: str | None = None


class SimulatedRevertError(Exception):
    """eth_call reverted; `selector` and `name` identify the custom error."""

    def __init__(self, selector: str, name: str) -> None:
        super().__init__(f"{name} ({selector})")
        self.selector = selector
        self.name = name


def load_artifact(name: str, artifacts: Path = ARTIFACTS) -> tuple[list, str]:
    path = artifacts / f"{name}.sol" / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing; run `make build`")
    data = json.loads(path.read_text())
    return data["abi"], data["bytecode"]["object"]


def error_names(abi: list) -> dict[str, str]:
    """Map 4-byte selector hex to custom error name for every error in the ABI."""
    out = {}
    for item in abi:
        if item.get("type") == "error":
            sig = f"{item['name']}({','.join(i['type'] for i in item['inputs'])})"
            out["0x" + keccak(text=sig)[:4].hex()] = item["name"]
    return out


class Chain:
    def __init__(self, url: str, receipt_timeout: float = 120.0) -> None:
        self.w3 = Web3(Web3.HTTPProvider(url, request_kwargs={"timeout": 60}))
        if not self.w3.is_connected():
            raise ConnectionError(f"no RPC at {url}")
        self.chain_id = int(self.w3.eth.chain_id)
        self.receipt_timeout = receipt_timeout
        self._last_block = 0
        self._nonces: dict[str, int] = {}

    # ---------------- consistent reads ----------------

    def _read_block(self) -> int | str:
        """Block to read state at: our last mined receipt's block, or latest before any."""
        return self._last_block if self._last_block else "latest"

    def _retry(self, read: Any) -> Any:
        """Run a read; retry while the serving node has not reached the requested block."""
        for attempt in range(READ_RETRIES):
            try:
                return read()
            except (Web3RPCError, ValueError) as exc:
                lagging = any(k in str(exc).lower() for k in LAG_ERRORS)
                if not lagging or attempt == READ_RETRIES - 1:
                    raise
                time.sleep(READ_RETRY_DELAY)
        raise RuntimeError("unreachable")  # pragma: no cover

    # ---------------- deployment ----------------

    def deploy(self, name: str, args: tuple, sender: LocalAccount) -> tuple[Contract, Deployment]:
        abi, bytecode = load_artifact(name)
        factory = self.w3.eth.contract(abi=abi, bytecode=bytecode)
        tx = factory.constructor(*args).build_transaction({**self._base(sender), "gas": DEPLOY_GAS_PLACEHOLDER})
        tx["gas"] = int(self._estimate(tx) * 1.2)
        receipt = self._send(tx, sender)
        if receipt is None or receipt["status"] != 1:
            raise RuntimeError(f"deployment of {name} failed: {receipt}")
        address = receipt["contractAddress"]
        dep = Deployment(
            name=name,
            address=address,
            tx_hash=receipt["transactionHash"].to_0x_hex(),
            block=int(receipt["blockNumber"]),
            gas_used=int(receipt["gasUsed"]),
            code_hash="0x" + keccak(self._retry(lambda: self.w3.eth.get_code(address, self._read_block()))).hex(),
            chain_id=self.chain_id,
            constructor_args=args,
        )
        return self.w3.eth.contract(address=address, abi=abi), dep

    def validate(self, dep: Deployment) -> None:
        """Refuse to use a deployment whose chain or runtime code differs from the record."""
        if self.chain_id != dep.chain_id:
            raise RuntimeError(f"chain id {self.chain_id} != recorded {dep.chain_id}")
        code = self._retry(lambda: self.w3.eth.get_code(dep.address, self._read_block()))
        code_hash = "0x" + keccak(code).hex()
        if code_hash != dep.code_hash:
            raise RuntimeError(f"code hash at {dep.address} does not match the deployment record")

    # ---------------- transactions ----------------

    def _base(self, sender: LocalAccount) -> dict[str, Any]:
        reported = self.w3.eth.get_transaction_count(sender.address, "pending")
        return {
            "from": sender.address,
            "nonce": max(reported, self._nonces.get(sender.address, 0)),
            "chainId": self.chain_id,
            "gasPrice": self.w3.eth.gas_price,
        }

    def _send(self, tx: dict[str, Any], sender: LocalAccount) -> dict | None:
        signed = sender.sign_transaction(tx)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        self._nonces[sender.address] = int(tx["nonce"]) + 1
        try:
            receipt = dict(self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=self.receipt_timeout))
        except TimeExhausted:
            return None
        self._last_block = max(self._last_block, int(receipt["blockNumber"]))
        return receipt

    def _estimate(self, tx: dict[str, Any]) -> int:
        fields = {k: v for k, v in tx.items() if k != "gas"}
        return int(self._retry(lambda: self.w3.eth.estimate_gas(fields, self._read_block())))

    def simulate(self, fn: Any, sender: LocalAccount) -> None:
        """eth_call the function; raise SimulatedRevertError with the decoded custom error on revert."""
        names = error_names(fn.contract_abi)
        try:
            self._retry(lambda: fn.call({"from": sender.address}, block_identifier=self._read_block()))
        except ContractCustomError as exc:
            data = exc.data if isinstance(exc.data, str) else str(exc.args[0])
            selector = data[:10]
            raise SimulatedRevertError(selector, names.get(selector, "unknown")) from exc
        except ContractLogicError as exc:
            raise SimulatedRevertError("0x", str(exc)) from exc

    def transact(self, fn: Any, sender: LocalAccount, expect_revert: bool = False) -> TxResult:
        """Send fn. If it reverts in simulation, mine it anyway with REVERT_GAS only when expect_revert."""
        tx = fn.build_transaction({**self._base(sender), "gas": REVERT_GAS})
        calldata = len(bytes.fromhex(tx["data"][2:]))
        revert = None
        try:
            self.simulate(fn, sender)
            tx["gas"] = int(self._estimate(tx) * 1.2)
        except SimulatedRevertError as exc:
            revert = exc.name
            if not expect_revert:
                raise
        receipt = self._send(tx, sender)
        if receipt is None:
            return TxResult("uncertain", None, None, calldata, None, revert)
        outcome = "success" if receipt["status"] == 1 else "reverted"
        return TxResult(
            outcome,
            receipt["transactionHash"].to_0x_hex(),
            int(receipt["gasUsed"]),
            calldata,
            int(receipt["blockNumber"]),
            revert,
        )

    # ---------------- storage accounting ----------------

    def storage_slots_written(self, tx_hash: str, address: str) -> int | None:
        """Slots of `address` whose value the transaction changed (prestateTracer diff), or None if unsupported."""
        try:
            trace = self.w3.provider.make_request(
                "debug_traceTransaction",
                [tx_hash, {"tracer": "prestateTracer", "tracerConfig": {"diffMode": True}}],
            )
        except Exception:
            return None
        result = trace.get("result") if isinstance(trace, dict) else None
        if not result:
            return None
        post = {k.lower(): v for k, v in result.get("post", {}).items()}
        return len(post.get(address.lower(), {}).get("storage", {}))
