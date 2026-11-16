"""Merkle root over commitments, identical to D3MerkleRoot.sol (design §7).

    leaf_i = keccak256(abi.encode(uint256 i, uint256 x_i, uint256 y_i))   96 encoded bytes
    parent = keccak256(abi.encode(bytes32 left, bytes32 right))           64 encoded bytes

Index order (not sorted). An odd node at any level is carried up unchanged.
Leaves and nodes hash different lengths, so a node cannot pass as a leaf.
"""

from __future__ import annotations

from collections.abc import Sequence

from eth_abi import encode
from eth_utils import keccak

from pbill.curve import Point, validate_point


def leaf(index: int, point: Point) -> bytes:
    validate_point(point)
    return keccak(encode(["uint256", "uint256", "uint256"], [index, point.x, point.y]))


def parent(left: bytes, right: bytes) -> bytes:
    return keccak(left + right)


def root(points: Sequence[Point]) -> bytes:
    """Merkle root of the commitments in index order; at least one point."""
    if not points:
        raise ValueError("Merkle root needs at least one commitment")
    level = [leaf(i, p) for i, p in enumerate(points)]
    while len(level) > 1:
        nxt = [parent(level[i], level[i + 1]) for i in range(0, len(level) - 1, 2)]
        if len(level) % 2 == 1:
            nxt.append(level[-1])
        level = nxt
    return level[0]
