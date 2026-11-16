// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {BillingBase} from "./BillingBase.sol";
import {BN254} from "./BN254.sol";

/// @title D3: one meter-signed Merkle root per period
/// @notice Storage is constant in n; verification takes all n commitments as
///         calldata, recomputes the root, then aggregates and checks the opening.
/// @dev Merkle rule (identical to pbill.merkle): leaf_i = keccak256(abi.encode(i, x_i, y_i));
///      parent = keccak256(abi.encode(left, right)) in index order; an odd node is
///      carried up unchanged. Leaves hash 96 bytes and nodes 64, so they cannot be confused.
contract D3MerkleRoot is BillingBase {
    using BN254 for BN254.Point;

    struct Root {
        bytes32 root;
        uint32 n;
    }

    mapping(bytes32 meterId => mapping(uint64 periodId => Root)) public roots;

    error RootMismatch();

    constructor(address utility_, uint256 hx_, uint256 hy_) BillingBase(utility_, hx_, hy_) {}

    function design() public pure override returns (uint8) {
        return 3;
    }

    /// @notice Store a meter-signed Merkle root over the period's n commitments. Append-once.
    function submitRoot(bytes32 meterId, uint64 periodId, uint32 n, bytes32 root, bytes calldata sig) external {
        if (n == 0) revert EmptyPeriod();
        if (roots[meterId][periodId].n != 0) revert AlreadyStored();
        _requireMeterSig(meterId, digestRoot(meterId, periodId, n, root), sig);
        roots[meterId][periodId] = Root(root, n);
    }

    /// @notice Merkle root of points in index order (pure; same rule as Python).
    function merkleRoot(BN254.Point[] memory cs) public pure returns (bytes32) {
        uint256 len = cs.length;
        bytes32[] memory level = new bytes32[](len);
        for (uint256 i = 0; i < len; i++) {
            level[i] = keccak256(abi.encode(i, cs[i].x, cs[i].y));
        }
        while (len > 1) {
            uint256 next = 0;
            for (uint256 i = 0; i + 1 < len; i += 2) {
                level[next++] = keccak256(abi.encode(level[i], level[i + 1]));
            }
            if (len % 2 == 1) level[next++] = level[len - 1];
            len = next;
        }
        return level[0];
    }

    /// @notice Check the supplied commitments against the stored root, aggregate, verify (value, r).
    function verifyMerkle(
        bytes32 meterId,
        uint64 periodId,
        uint8 tariffKind,
        uint64 tariffId,
        BN254.Point[] calldata cs,
        uint256 value,
        uint256 r
    ) external {
        _requireTariffKind(tariffKind);
        Root memory stored = roots[meterId][periodId];
        if (stored.n == 0) revert NotSubmitted();
        if (cs.length != stored.n) revert IncompletePeriod();
        BN254.Point[] memory points = cs;
        for (uint256 i = 0; i < points.length; i++) {
            points[i].requireOnCurve();
        }
        if (merkleRoot(points) != stored.root) revert RootMismatch();
        BN254.Point memory agg = BN254.Point(0, 0);
        if (tariffKind == FLAT) {
            tariffId = 0;
            for (uint256 i = 0; i < points.length; i++) {
                agg = agg.add(points[i]);
            }
        } else {
            uint32[] storage prices = _tariff(tariffId, stored.n);
            for (uint256 i = 0; i < points.length; i++) {
                agg = agg.add(points[i].mul(prices[i]));
            }
        }
        _verifyOpening(agg, value, r);
        _recordVerified(meterId, periodId, tariffKind, tariffId, value);
    }
}
