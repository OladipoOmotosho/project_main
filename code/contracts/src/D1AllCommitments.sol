// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {BillingBase} from "./BillingBase.sol";
import {BN254} from "./BN254.sol";

/// @title D1: every meter-signed commitment of a period is stored on-chain
/// @notice Anyone can recompute the flat or time-of-use aggregate from storage
///         and check an opening. Period length n is fixed by the first batch and
///         signed into every commitment, so a missing slot is detectable.
/// @dev A commitment equal to the point at infinity is rejected (it would need
///      m G + r H = 0, which an honest meter never produces); this lets a nonzero
///      stored point mark an occupied slot.
contract D1AllCommitments is BillingBase {
    using BN254 for BN254.Point;

    struct Period {
        uint32 n;
        uint32 count;
    }

    mapping(bytes32 meterId => mapping(uint64 periodId => Period)) public periods;
    mapping(bytes32 meterId => mapping(uint64 periodId => mapping(uint32 index => BN254.Point))) internal _commitments;

    error PeriodLengthMismatch();
    error IndexOutOfRange();
    error LengthMismatch();

    constructor(address utility_, uint256 hx_, uint256 hy_) BillingBase(utility_, hx_, hy_) {}

    function design() public pure override returns (uint8) {
        return 1;
    }

    function commitmentOf(bytes32 meterId, uint64 periodId, uint32 index) external view returns (BN254.Point memory) {
        return _commitments[meterId][periodId][index];
    }

    /// @notice Store a batch of signed commitments for slots startIndex .. startIndex + len - 1.
    function submitCommitments(
        bytes32 meterId,
        uint64 periodId,
        uint32 n,
        uint32 startIndex,
        BN254.Point[] calldata cs,
        bytes[] calldata sigs
    ) external {
        if (n == 0 || cs.length == 0) revert EmptyPeriod();
        if (cs.length != sigs.length) revert LengthMismatch();
        if (uint256(startIndex) + cs.length > n) revert IndexOutOfRange();
        Period storage p = periods[meterId][periodId];
        if (p.n == 0) p.n = n;
        else if (p.n != n) revert PeriodLengthMismatch();
        for (uint256 k = 0; k < cs.length; k++) {
            // startIndex + cs.length <= n (a uint32) was checked above, so k fits.
            // forge-lint: disable-next-line(unsafe-typecast)
            uint32 index = startIndex + uint32(k);
            BN254.Point memory c = cs[k];
            c.requireOnCurve();
            if (c.isInfinity()) revert BN254.InvalidPoint();
            BN254.Point storage slot = _commitments[meterId][periodId][index];
            if (slot.x != 0 || slot.y != 0) revert AlreadyStored();
            _requireMeterSig(meterId, digestCommitment(meterId, periodId, n, index, c.x, c.y), sigs[k]);
            slot.x = c.x;
            slot.y = c.y;
        }
        // cs.length <= n (checked above); slots are append-once, so count <= n.
        // forge-lint: disable-next-line(unsafe-typecast)
        p.count += uint32(cs.length);
    }

    /// @notice Aggregate the stored commitments and verify (value, r); emits BillVerified.
    /// @param tariffId ignored for flat; for time-of-use the tariff must have exactly n prices.
    function verifyStored(bytes32 meterId, uint64 periodId, uint8 tariffKind, uint64 tariffId, uint256 value, uint256 r)
        external
    {
        _requireTariffKind(tariffKind);
        Period memory p = periods[meterId][periodId];
        if (p.n == 0) revert NotSubmitted();
        if (p.count != p.n) revert IncompletePeriod();
        mapping(uint32 => BN254.Point) storage stored = _commitments[meterId][periodId];
        BN254.Point memory agg = BN254.Point(0, 0);
        if (tariffKind == FLAT) {
            tariffId = 0;
            for (uint32 i = 0; i < p.n; i++) {
                agg = agg.add(stored[i]);
            }
        } else {
            uint32[] storage prices = _tariff(tariffId, p.n);
            for (uint32 i = 0; i < p.n; i++) {
                agg = agg.add(BN254.Point(stored[i].x, stored[i].y).mul(prices[i]));
            }
        }
        _verifyOpening(agg, value, r);
        _recordVerified(meterId, periodId, tariffKind, tariffId, value);
    }
}
