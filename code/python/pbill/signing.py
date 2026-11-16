"""Meter signatures: D1/D2/D3 digests, EIP-191 signing and strict recovery (design §6, R4.1 to R4.4).

Each digest is keccak256(abi.encode(TAG, fields...)) with the field types in
the design table; the signature covers the EIP-191 wrapped digest
keccak256("\\x19Ethereum Signed Message:\\n32" || digest), exactly what
OpenZeppelin MessageHashUtils.toEthSignedMessageHash produces.

`recover` rejects high-s and bad-v signatures like OpenZeppelin ECDSA.recover.
eth_account alone accepts the high-s twin of a valid signature (observed
2026-11-16), so the check is explicit here.

The off-chain baseline D0 uses the D1 digest with chain_id = 0 and
verifier = the zero address, a domain no deployment can share.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from eth_abi import encode
from eth_account import Account
from eth_account.messages import encode_defunct
from eth_account.signers.local import LocalAccount
from eth_keys.exceptions import BadSignature
from eth_utils import keccak, to_checksum_address

from pbill.curve import Point, require_int, validate_point

TAG_COMMITMENT = keccak(b"INSE6615/commitment/v1")
TAG_AGGREGATE = keccak(b"INSE6615/aggregate/v1")
TAG_MERKLE_ROOT = keccak(b"INSE6615/merkle-root/v1")

ZERO_ADDRESS = "0x" + "00" * 20
D0_CHAIN_ID = 0
D0_VERIFIER = ZERO_ADDRESS

SECP256K1_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
SECP256K1_HALF_N = SECP256K1_N // 2

TARIFF_KIND = {"flat": 0, "tou": 1}
TariffName = Literal["flat", "tou"]


def meter_id(label: str) -> bytes:
    """bytes32 meter identifier: keccak256 of a human label."""
    return keccak(label.encode())


def _bytes32(value: bytes, name: str) -> bytes:
    if not isinstance(value, bytes) or len(value) != 32:
        raise ValueError(f"{name} must be 32 bytes")
    return value


def _uint(value: int, bits: int, name: str) -> int:
    v = require_int(value, name)
    if not 0 <= v < 2**bits:
        raise ValueError(f"{name} out of range for uint{bits}")
    return v


def digest_commitment(
    chain_id: int, verifier: str, meter: bytes, period_id: int, n: int, index: int, point: Point
) -> bytes:
    """D1 digest for slot `index` of an n-slot period."""
    validate_point(point)
    if not 0 <= index < n:
        raise ValueError("index must be in [0, n)")
    return keccak(
        encode(
            ["bytes32", "uint256", "address", "bytes32", "uint64", "uint32", "uint32", "uint256", "uint256"],
            [
                TAG_COMMITMENT,
                _uint(chain_id, 256, "chain_id"),
                to_checksum_address(verifier),
                _bytes32(meter, "meter"),
                _uint(period_id, 64, "period_id"),
                _uint(n, 32, "n"),
                _uint(index, 32, "index"),
                point.x,
                point.y,
            ],
        )
    )


def digest_aggregate(
    chain_id: int,
    verifier: str,
    meter: bytes,
    period_id: int,
    n: int,
    tariff: TariffName,
    tariff_id: int,
    point: Point,
) -> bytes:
    """D2 digest for a meter-signed aggregate."""
    validate_point(point)
    return keccak(
        encode(
            ["bytes32", "uint256", "address", "bytes32", "uint64", "uint32", "uint8", "uint64", "uint256", "uint256"],
            [
                TAG_AGGREGATE,
                _uint(chain_id, 256, "chain_id"),
                to_checksum_address(verifier),
                _bytes32(meter, "meter"),
                _uint(period_id, 64, "period_id"),
                _uint(n, 32, "n"),
                TARIFF_KIND[tariff],
                _uint(tariff_id, 64, "tariff_id"),
                point.x,
                point.y,
            ],
        )
    )


def digest_root(chain_id: int, verifier: str, meter: bytes, period_id: int, n: int, root: bytes) -> bytes:
    """D3 digest for a meter-signed Merkle root."""
    return keccak(
        encode(
            ["bytes32", "uint256", "address", "bytes32", "uint64", "uint32", "bytes32"],
            [
                TAG_MERKLE_ROOT,
                _uint(chain_id, 256, "chain_id"),
                to_checksum_address(verifier),
                _bytes32(meter, "meter"),
                _uint(period_id, 64, "period_id"),
                _uint(n, 32, "n"),
                _bytes32(root, "root"),
            ],
        )
    )


def eth_signed_hash(digest: bytes) -> bytes:
    """EIP-191 wrapping identical to MessageHashUtils.toEthSignedMessageHash(bytes32)."""
    return keccak(b"\x19Ethereum Signed Message:\n32" + _bytes32(digest, "digest"))


def sign(digest: bytes, account: LocalAccount) -> bytes:
    """65-byte r || s || v signature (v in {27, 28}, low s) over the EIP-191 wrapped digest."""
    return bytes(account.sign_message(encode_defunct(primitive=_bytes32(digest, "digest"))).signature)


def recover(digest: bytes, signature: bytes) -> str | None:
    """Signer address, or None for a malformed, high-s or bad-v signature (OpenZeppelin rules)."""
    if not isinstance(signature, bytes) or len(signature) != 65:
        return None
    s = int.from_bytes(signature[32:64], "big")
    v = signature[64]
    if s > SECP256K1_HALF_N or v not in (27, 28):
        return None
    try:
        return Account.recover_message(encode_defunct(primitive=_bytes32(digest, "digest")), signature=signature)
    except BadSignature, ValueError:
        # eth_keys raises BadSignature for an unrecoverable (r, s); fail closed.
        return None


def sign_commitments(
    account: LocalAccount, chain_id: int, verifier: str, meter: bytes, period_id: int, points: Sequence[Point]
) -> list[bytes]:
    """D1 signatures for every slot of a period (meter side)."""
    n = len(points)
    return [
        sign(digest_commitment(chain_id, verifier, meter, period_id, n, i, p), account) for i, p in enumerate(points)
    ]
