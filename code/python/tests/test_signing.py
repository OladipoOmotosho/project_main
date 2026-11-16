"""Meter signatures (R4.1 to R4.4; P7, A3, A4)."""

import pytest
from Crypto.Hash import keccak as _keccak
from eth_account import Account
from hypothesis import given
from hypothesis import strategies as st

from pbill import signing
from pbill.commitments import commit
from pbill.curve import G, H

METER = Account.from_key(bytes.fromhex("11" * 32))  # throwaway test key
OTHER = Account.from_key(bytes.fromhex("22" * 32))
VERIFIER = "0x5FbDB2315678afecb367f032d93F642f64180aa3"
MID = signing.meter_id("meter-001")


def k256(data: bytes) -> bytes:
    """Independent keccak (pycryptodome), not eth_utils."""
    h = _keccak.new(digest_bits=256)
    h.update(data)
    return h.digest()


def word(v: int) -> bytes:
    return v.to_bytes(32, "big")


def addr_word(a: str) -> bytes:
    return bytes(12) + bytes.fromhex(a[2:])


def test_p7_d1_digest_matches_manual_abi_encoding() -> None:
    # abi.encode of static types is a concatenation of 32-byte words.
    expected = k256(
        k256(b"INSE6615/commitment/v1")
        + word(31337)
        + addr_word(VERIFIER)
        + MID
        + word(7)
        + word(96)
        + word(5)
        + word(H.x)
        + word(H.y)
    )
    assert signing.digest_commitment(31337, VERIFIER, MID, 7, 96, 5, H) == expected


def test_p7_d2_and_d3_digests_match_manual_encoding() -> None:
    d2 = k256(
        k256(b"INSE6615/aggregate/v1")
        + word(1)
        + addr_word(VERIFIER)
        + MID
        + word(7)
        + word(24)
        + word(1)
        + word(3)
        + word(G.x)
        + word(G.y)
    )
    assert signing.digest_aggregate(1, VERIFIER, MID, 7, 24, "tou", 3, G) == d2
    root = bytes(range(32))
    d3 = k256(k256(b"INSE6615/merkle-root/v1") + word(1) + addr_word(VERIFIER) + MID + word(7) + word(24) + root)
    assert signing.digest_root(1, VERIFIER, MID, 7, 24, root) == d3


def test_eip191_wrapping_matches_manual_prefix() -> None:
    d = bytes(range(32))
    assert signing.eth_signed_hash(d) == k256(b"\x19Ethereum Signed Message:\n32" + d)


def test_sign_recover_round_trip_low_s() -> None:
    d = signing.digest_commitment(1, VERIFIER, MID, 1, 2, 0, G)
    sig = signing.sign(d, METER)
    assert len(sig) == 65 and sig[64] in (27, 28)
    assert int.from_bytes(sig[32:64], "big") <= signing.SECP256K1_HALF_N
    assert signing.recover(d, sig) == METER.address


def test_a3_other_key_recovers_other_address() -> None:
    d = signing.digest_commitment(1, VERIFIER, MID, 1, 2, 0, G)
    assert signing.recover(d, signing.sign(d, OTHER)) != METER.address


def test_p7_high_s_twin_rejected() -> None:
    d = signing.digest_commitment(1, VERIFIER, MID, 1, 2, 0, G)
    sig = signing.sign(d, METER)
    s = int.from_bytes(sig[32:64], "big")
    twin = sig[:32] + (signing.SECP256K1_N - s).to_bytes(32, "big") + bytes([55 - sig[64]])
    assert signing.recover(d, twin) is None


@pytest.mark.parametrize("bad", [b"", bytes(64), bytes(65)])
def test_malformed_signatures_rejected(bad: bytes) -> None:
    assert signing.recover(bytes(32), bad) is None


BASE = {"chain_id": 1, "verifier": VERIFIER, "meter": MID, "period_id": 7, "n": 96, "index": 5, "point": H}
CHANGES = {
    "chain_id": 2,
    "verifier": "0x0000000000000000000000000000000000000001",
    "meter": signing.meter_id("meter-002"),
    "period_id": 8,
    "n": 95,
    "index": 6,
    "point": G,
}


@pytest.mark.parametrize("field", list(CHANGES))
def test_a4_replay_with_any_changed_field_fails(field: str) -> None:
    sig = signing.sign(signing.digest_commitment(**BASE), METER)
    changed = dict(BASE, **{field: CHANGES[field]})
    assert signing.recover(signing.digest_commitment(**changed), sig) != METER.address


def test_a4_domain_tags_separate_designs() -> None:
    assert len({signing.TAG_COMMITMENT, signing.TAG_AGGREGATE, signing.TAG_MERKLE_ROOT}) == 3


@given(st.integers(0, 10_000), st.integers(0, 2**64 - 1))
def test_p7_digest_binds_point_and_period(m: int, period: int) -> None:
    point = commit(m, 1)
    d = signing.digest_commitment(1, VERIFIER, MID, period, 4, 0, point)
    assert d != signing.digest_commitment(1, VERIFIER, MID, period, 4, 0, commit(m + 1, 1))


def test_out_of_range_fields_rejected() -> None:
    with pytest.raises(ValueError):
        signing.digest_commitment(1, VERIFIER, MID, 1, 4, 4, G)
    with pytest.raises(ValueError):
        signing.digest_commitment(1, VERIFIER, MID, 2**64, 4, 0, G)
    with pytest.raises(ValueError):
        signing.digest_root(1, VERIFIER, b"short", 1, 4, bytes(32))


def test_unrecoverable_signature_returns_none() -> None:
    # r = 0 is not a valid curve x-coordinate; recovery must fail closed.
    assert signing.recover(bytes(32), bytes(32) + (1).to_bytes(32, "big") + bytes([27])) is None
