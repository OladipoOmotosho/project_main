// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {BillingBase} from "./BillingBase.sol";
import {BN254} from "./BN254.sol";

/// @title D2: one meter-signed aggregate per (meter, period, tariff kind)
/// @notice The meter computes the flat or time-of-use aggregate itself (it knows
///         the published prices) and signs it. Verification is one opening check.
/// @dev Moves aggregation trust onto the already-trusted meter; individual
///      commitments never reach the chain.
contract D2SignedAggregate is BillingBase {
    using BN254 for BN254.Point;

    struct Aggregate {
        uint256 x;
        uint256 y;
        uint32 n;
        uint64 tariffId;
    }

    mapping(bytes32 meterId => mapping(uint64 periodId => mapping(uint8 tariffKind => Aggregate))) internal _aggregates;

    constructor(address utility_, uint256 hx_, uint256 hy_) BillingBase(utility_, hx_, hy_) {}

    function design() public pure override returns (uint8) {
        return 2;
    }

    function aggregateOf(bytes32 meterId, uint64 periodId, uint8 tariffKind) external view returns (Aggregate memory) {
        return _aggregates[meterId][periodId][tariffKind];
    }

    /// @notice Store a meter-signed aggregate. Append-once. For time-of-use the
    ///         tariff must exist with exactly n prices. tariffId is ignored for flat.
    function submitAggregate(
        bytes32 meterId,
        uint64 periodId,
        uint32 n,
        uint8 tariffKind,
        uint64 tariffId,
        BN254.Point calldata agg,
        bytes calldata sig
    ) external {
        _requireTariffKind(tariffKind);
        if (n == 0) revert EmptyPeriod();
        BN254.Point memory point = agg;
        point.requireOnCurve();
        if (point.isInfinity()) revert BN254.InvalidPoint();
        if (_aggregates[meterId][periodId][tariffKind].n != 0) revert AlreadyStored();
        if (tariffKind == TOU) _tariff(tariffId, n);
        else tariffId = 0;
        _requireMeterSig(meterId, digestAggregate(meterId, periodId, n, tariffKind, tariffId, point.x, point.y), sig);
        _aggregates[meterId][periodId][tariffKind] = Aggregate(point.x, point.y, n, tariffId);
    }

    /// @notice Verify an opening (value, r) of the stored aggregate; emits BillVerified.
    function verifyAggregate(bytes32 meterId, uint64 periodId, uint8 tariffKind, uint256 value, uint256 r) external {
        _requireTariffKind(tariffKind);
        Aggregate memory a = _aggregates[meterId][periodId][tariffKind];
        if (a.n == 0) revert NotSubmitted();
        _verifyOpening(BN254.Point(a.x, a.y), value, r);
        _recordVerified(meterId, periodId, tariffKind, a.tariffId, value);
    }
}
