"""Owned Anvil process: free port, readiness timeout, teardown (design §11, R10.6).

The process is started by us and always terminated by us, including on
exceptions. It never touches a developer's running node. Accounts come from
Anvil's public default mnemonic: throwaway keys with no value anywhere.
"""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass

import requests
from eth_account import Account
from eth_account.signers.local import LocalAccount

HARDFORK = "osaka"
CHAIN_ID = 31337
DEFAULT_MNEMONIC = "test test test test test test test test test test test junk"  # Anvil's public default


@dataclass(frozen=True)
class AnvilNode:
    url: str
    port: int
    hardfork: str
    accounts: tuple[LocalAccount, ...]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def default_accounts(count: int = 5) -> tuple[LocalAccount, ...]:
    Account.enable_unaudited_hdwallet_features()
    return tuple(Account.from_mnemonic(DEFAULT_MNEMONIC, account_path=f"m/44'/60'/0'/0/{i}") for i in range(count))


def _rpc(url: str, method: str, params: list | None = None, timeout: float = 2.0) -> object:
    response = requests.post(
        url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or []}, timeout=timeout
    )
    response.raise_for_status()
    body = response.json()
    if "error" in body:
        raise RuntimeError(f"{method}: {body['error']}")
    return body["result"]


@contextmanager
def owned_anvil(ready_timeout: float = 20.0, hardfork: str = HARDFORK) -> Iterator[AnvilNode]:
    """Start Anvil on a free loopback port, wait until it answers, always stop it."""
    binary = shutil.which("anvil")
    if binary is None:
        raise RuntimeError("anvil not found on PATH; install Foundry 1.9.0 (docs/TOOLCHAIN.md)")
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    cmd = [binary, "--port", str(port), "--host", "127.0.0.1", "--hardfork", hardfork]
    cmd += ["--chain-id", str(CHAIN_ID), "--mnemonic", DEFAULT_MNEMONIC, "--silent"]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)  # noqa: S603
    try:
        deadline = time.monotonic() + ready_timeout
        while True:
            if proc.poll() is not None:
                err = proc.stderr.read().decode() if proc.stderr else ""
                raise RuntimeError(f"anvil exited early ({proc.returncode}): {err.strip()}")
            try:
                if int(str(_rpc(url, "eth_chainId")), 16) == CHAIN_ID:
                    break
            except requests.RequestException, RuntimeError, ValueError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"anvil not ready on {url} after {ready_timeout} s")
            time.sleep(0.1)
        info = _rpc(url, "anvil_nodeInfo")
        actual = str(info.get("hardFork", "")) if isinstance(info, dict) else ""
        if actual.lower() != hardfork.lower():
            raise RuntimeError(f"anvil reports hardfork {actual!r}, expected {hardfork!r}")
        yield AnvilNode(url=url, port=port, hardfork=actual, accounts=default_accounts())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
