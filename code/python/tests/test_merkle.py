"""Merkle rule for D3 (R5.4; P8 Python side)."""

import pytest
from Crypto.Hash import keccak as _keccak

from pbill import merkle
from pbill.commitments import commit
from pbill.curve import G, H


def k256(data: bytes) -> bytes:
    h = _keccak.new(digest_bits=256)
    h.update(data)
    return h.digest()


def manual_leaf(i: int, x: int, y: int) -> bytes:
    return k256(i.to_bytes(32, "big") + x.to_bytes(32, "big") + y.to_bytes(32, "big"))


POINTS = [G, H, commit(3, 4)]


def test_literal_roots_for_one_two_three_leaves() -> None:
    l0, l1, l2 = (manual_leaf(i, p.x, p.y) for i, p in enumerate(POINTS))
    assert merkle.root(POINTS[:1]) == l0
    assert merkle.root(POINTS[:2]) == k256(l0 + l1)
    assert merkle.root(POINTS) == k256(k256(l0 + l1) + l2), "odd node carried up unchanged"


def test_root_for_five_leaves_carries_odd_node_twice() -> None:
    pts = [commit(i, i + 1) for i in range(5)]
    ls = [manual_leaf(i, p.x, p.y) for i, p in enumerate(pts)]
    level1 = [k256(ls[0] + ls[1]), k256(ls[2] + ls[3]), ls[4]]
    level2 = [k256(level1[0] + level1[1]), level1[2]]
    assert merkle.root(pts) == k256(level2[0] + level2[1])


def test_p8_any_edit_swap_or_truncation_changes_root() -> None:
    pts = [commit(i, i + 7) for i in range(6)]
    base = merkle.root(pts)
    assert merkle.root([*pts[:2], commit(99, 1), *pts[3:]]) != base
    assert merkle.root([pts[1], pts[0], *pts[2:]]) != base
    assert merkle.root(pts[:-1]) != base


def test_empty_rejected() -> None:
    with pytest.raises(ValueError):
        merkle.root([])
