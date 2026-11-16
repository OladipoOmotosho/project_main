// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {MessageHashUtils} from "@openzeppelin/contracts/utils/cryptography/MessageHashUtils.sol";
import {BN254} from "../src/BN254.sol";
import {BillingBase} from "../src/BillingBase.sol";
import {D2SignedAggregate} from "../src/D2SignedAggregate.sol";
import {D3MerkleRoot} from "../src/D3MerkleRoot.sol";

/// @notice Exposes internal library functions so reverts can be caught.
contract BN254Harness {
    using BN254 for BN254.Point;

    function commit(BN254.Point memory h, uint256 m, uint256 r) external view returns (BN254.Point memory) {
        return BN254.g().mul(m).add(h.mul(r));
    }

    function add(BN254.Point memory a, BN254.Point memory b) external view returns (BN254.Point memory) {
        return a.add(b);
    }

    function onCurve(BN254.Point memory a) external pure returns (bool) {
        return a.isOnCurve();
    }
}

/// @notice Fuzz tests (256 runs each, foundry.toml): P3, P5, P7, P8, A3, A9.
contract FuzzTest is Test {
    uint256 internal constant SECP_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141;
    // Published H (pbill.curve.H, h_vector.json)
    uint256 internal constant HX = 6994414344827348252248977456032345854833467323898727243809942679067332602834;
    uint256 internal constant HY = 4624968226862368765566044130707268742477408477535794211772792113759934033438;
    uint256 internal constant METER_PK = 0xA11CE;
    address internal constant UTILITY = address(0xAA);
    bytes32 internal constant MID = keccak256("meter-fuzz");

    BN254Harness internal lib;
    D2SignedAggregate internal d2;
    D3MerkleRoot internal d3;
    BN254.Point internal h = BN254.Point(HX, HY);

    function setUp() public {
        lib = new BN254Harness();
        d2 = new D2SignedAggregate(UTILITY, HX, HY);
        d3 = new D3MerkleRoot(UTILITY, HX, HY);
        vm.prank(UTILITY);
        d2.registerMeter(MID, vm.addr(METER_PK));
    }

    function _sign(uint256 pk, bytes32 digest) internal pure returns (bytes memory) {
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(pk, MessageHashUtils.toEthSignedMessageHash(digest));
        return abi.encodePacked(r, s, v);
    }

    function _submit(uint64 period, BN254.Point memory agg, uint256 pk) internal {
        bytes32 digest = d2.digestAggregate(MID, period, 1, 0, 0, agg.x, agg.y);
        d2.submitAggregate(MID, period, 1, 0, 0, agg, _sign(pk, digest));
    }

    function testFuzz_P3_homomorphism(uint64 a, uint64 b, uint256 r, uint256 s) public view {
        r = bound(r, 0, BN254.N - 1);
        s = bound(s, 0, BN254.N - 1);
        BN254.Point memory lhs = lib.add(lib.commit(h, a, r), lib.commit(h, b, s));
        BN254.Point memory rhs = lib.commit(h, uint256(a) + uint256(b), addmod(r, s, BN254.N));
        assertEq(lhs.x, rhs.x);
        assertEq(lhs.y, rhs.y);
    }

    function testFuzz_P5_honest_opening_verifies_and_shifted_is_rejected(
        uint64 period,
        uint64 m,
        uint256 r,
        uint256 delta
    ) public {
        r = bound(r, 1, BN254.N - 1);
        delta = bound(delta, 1, BN254.N - 1);
        BN254.Point memory c = lib.commit(h, m, r);
        _submit(period, c, METER_PK);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(MID, period, 0, addmod(m, delta, BN254.N), r);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(MID, period, 0, m, addmod(r, delta, BN254.N));
        d2.verifyAggregate(MID, period, 0, m, r);
        assertTrue(d2.verified(MID, period, 0));
    }

    function testFuzz_A3_only_registered_signer_accepted(uint256 pk, uint64 m) public {
        pk = bound(pk, 1, SECP_N - 1);
        vm.assume(pk != METER_PK);
        BN254.Point memory c = lib.commit(h, m, 7);
        bytes32 digest = d2.digestAggregate(MID, 1, 1, 0, 0, c.x, c.y);
        bytes memory sig = _sign(pk, digest);
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d2.submitAggregate(MID, 1, 1, 0, 0, c, sig);
    }

    function testFuzz_A9_off_curve_points_rejected(uint256 x, uint256 y) public {
        BN254.Point memory p = BN254.Point(x, y);
        vm.assume(!lib.onCurve(p));
        vm.expectRevert(BN254.InvalidPoint.selector);
        d2.submitAggregate(MID, 1, 1, 0, 0, p, new bytes(65));
    }

    function testFuzz_A9_non_canonical_scalars_rejected(uint256 big) public {
        big = bound(big, BN254.N, type(uint256).max);
        BN254.Point memory c = lib.commit(h, 5, 9);
        _submit(1, c, METER_PK);
        vm.expectRevert(BN254.NonCanonicalScalar.selector);
        d2.verifyAggregate(MID, 1, 0, big, 9);
        vm.expectRevert(BN254.NonCanonicalScalar.selector);
        d2.verifyAggregate(MID, 1, 0, 5, big);
    }

    function testFuzz_P8_merkle_root_changes_on_any_edit(uint8 len, uint8 which, uint64 seed) public view {
        len = uint8(bound(len, 2, 12));
        which = uint8(bound(which, 0, len - 1));
        BN254.Point[] memory cs = new BN254.Point[](len);
        for (uint256 i = 0; i < len; i++) {
            cs[i] = lib.commit(h, uint256(seed) + i, i + 1);
        }
        bytes32 base = d3.merkleRoot(cs);
        BN254.Point memory saved = cs[which];
        cs[which] = lib.commit(h, uint256(seed) + 1000, 1);
        assertTrue(d3.merkleRoot(cs) != base);
        cs[which] = saved;
        uint256 other = (uint256(which) + 1) % len;
        (cs[which], cs[other]) = (cs[other], cs[which]);
        assertTrue(d3.merkleRoot(cs) != base);
    }
}
