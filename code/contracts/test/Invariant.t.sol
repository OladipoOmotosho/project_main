// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {MessageHashUtils} from "@openzeppelin/contracts/utils/cryptography/MessageHashUtils.sol";
import {BN254} from "../src/BN254.sol";
import {D2SignedAggregate} from "../src/D2SignedAggregate.sol";

/// @notice Drives D2 with honest submissions, foreign signatures, overwrite attempts
///         and verifications, keeping an independent ghost model (P10, P11).
contract D2Handler is Test {
    using BN254 for BN254.Point;

    uint256 internal constant METER_PK = 0xA11CE;
    uint256 internal constant ATTACKER_PK = 0xBAD;
    bytes32 internal constant MID = keccak256("meter-inv");
    uint64 internal constant PERIODS = 4;

    D2SignedAggregate public d2;
    BN254.Point internal h;

    mapping(uint64 => BN254.Point) public ghostFirst;
    mapping(uint64 => bool) public ghostStored;
    mapping(uint64 => uint256) internal ghostValue;
    mapping(uint64 => uint256) internal ghostBlinding;

    uint256 public honestStores;
    uint256 public overwriteAttempts;
    uint256 public foreignAttempts;
    uint256 public verifications;
    uint256 public unexpectedAccepts;

    constructor(D2SignedAggregate d2_, BN254.Point memory h_) {
        d2 = d2_;
        h = h_;
    }

    function _sign(uint256 pk, bytes32 digest) internal pure returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, MessageHashUtils.toEthSignedMessageHash(digest));
        return abi.encodePacked(r, s, v);
    }

    function _commit(uint256 m, uint256 r) internal view returns (BN254.Point memory) {
        return BN254.g().mul(m).add(h.mul(r));
    }

    function storeHonest(uint64 period, uint32 m, uint256 r) external {
        period = uint64(bound(period, 0, PERIODS - 1));
        r = bound(r, 1, BN254.N - 1);
        BN254.Point memory c = _commit(m, r);
        bytes memory sig = _sign(METER_PK, d2.digestAggregate(MID, period, 1, 0, 0, c.x, c.y));
        bool first = !ghostStored[period];
        if (!first) overwriteAttempts++;
        try d2.submitAggregate(MID, period, 1, 0, 0, c, sig) {
            if (!first) unexpectedAccepts++;
            ghostStored[period] = true;
            ghostFirst[period] = c;
            ghostValue[period] = m;
            ghostBlinding[period] = r;
            honestStores++;
        } catch {}
    }

    function storeForeign(uint64 period, uint32 m) external {
        period = uint64(bound(period, 0, PERIODS - 1));
        BN254.Point memory c = _commit(m, 3);
        bytes memory sig = _sign(ATTACKER_PK, d2.digestAggregate(MID, period, 1, 0, 0, c.x, c.y));
        foreignAttempts++;
        try d2.submitAggregate(MID, period, 1, 0, 0, c, sig) {
            unexpectedAccepts++;
        } catch {}
    }

    function verify(uint64 period, bool honest, uint32 wrong) external {
        period = uint64(bound(period, 0, PERIODS - 1));
        if (!ghostStored[period]) return;
        uint256 value = honest ? ghostValue[period] : ghostValue[period] + 1 + uint256(wrong);
        verifications++;
        try d2.verifyAggregate(MID, period, 0, value, ghostBlinding[period]) {
            if (!honest) unexpectedAccepts++;
        } catch {
            if (honest) unexpectedAccepts++;
        }
    }
}

abstract contract InvariantD2Base is Test {
    uint256 internal constant HX = 6994414344827348252248977456032345854833467323898727243809942679067332602834;
    uint256 internal constant HY = 4624968226862368765566044130707268742477408477535794211772792113759934033438;
    address internal constant UTILITY = address(0xAA);

    D2SignedAggregate internal d2;
    D2Handler internal handler;

    function setUp() public virtual {
        d2 = new D2SignedAggregate(UTILITY, HX, HY);
        vm.prank(UTILITY);
        d2.registerMeter(keccak256("meter-inv"), vm.addr(0xA11CE));
        handler = new D2Handler(d2, BN254.Point(HX, HY));
        targetContract(address(handler));
    }

    /// @notice The run is not vacuous.
    function afterInvariant() external view {
        assertGt(handler.honestStores() + handler.foreignAttempts() + handler.verifications(), 0);
    }
}

contract InvariantP10Test is InvariantD2Base {
    /// @notice P10: a stored aggregate never changes after its first successful write.
    function invariant_P10_append_once() public view {
        for (uint64 p = 0; p < 4; p++) {
            if (!handler.ghostStored(p)) continue;
            D2SignedAggregate.Aggregate memory a = d2.aggregateOf(keccak256("meter-inv"), p, 0);
            (uint256 gx, uint256 gy) = handler.ghostFirst(p);
            assertEq(a.x, gx);
            assertEq(a.y, gy);
        }
    }
}

contract InvariantP11Test is InvariantD2Base {
    /// @notice P11 and A1: no foreign signature, overwrite or wrong opening was ever accepted;
    ///         no honest verification was rejected.
    function invariant_P11_no_unexpected_accepts() public view {
        assertEq(handler.unexpectedAccepts(), 0);
    }
}
