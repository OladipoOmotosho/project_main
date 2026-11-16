// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {BN254} from "../src/BN254.sol";
import {VectorBase} from "./VectorBase.sol";

/// @notice BC1 / R2.6 / P9: every value Python produced is reproduced on-chain.
contract VectorsTest is VectorBase {
    using BN254 for BN254.Point;

    function test_BC1_H_is_python_H_and_valid() public view {
        assertEq(d2.hx(), h.x);
        assertEq(d2.hy(), h.y);
        assertTrue(h.isOnCurve());
        assertTrue(h.x != 1 || h.y != 2);
    }

    function test_BC1_commitments_match_python() public view {
        uint256[] memory m = vm.parseJsonUintArray(json, ".readings");
        uint256[] memory r = vm.parseJsonUintArray(json, ".blindings");
        BN254.Point[] memory cs = points();
        for (uint256 i = 0; i < n; i++) {
            BN254.Point memory c = BN254.g().mul(m[i]).add(h.mul(r[i]));
            assertEq(c.x, cs[i].x);
            assertEq(c.y, cs[i].y);
        }
    }

    function test_BC1_aggregates_match_python() public view {
        BN254.Point[] memory cs = points();
        uint32[] memory p = prices();
        BN254.Point memory flat = BN254.Point(0, 0);
        BN254.Point memory tou = BN254.Point(0, 0);
        for (uint256 i = 0; i < n; i++) {
            flat = flat.add(cs[i]);
            tou = tou.add(cs[i].mul(p[i]));
        }
        assertEq(flat.x, u(".flat.agg.x"));
        assertEq(flat.y, u(".flat.agg.y"));
        assertEq(tou.x, u(".tou.agg.x"));
        assertEq(tou.y, u(".tou.agg.y"));
    }

    function test_BC1_digests_match_python() public view {
        BN254.Point[] memory cs = points();
        for (uint32 i = 0; i < n; i++) {
            bytes32 expected = b32(string.concat(".d1.digests[", vm.toString(i), "]"));
            assertEq(d1.digestCommitment(meterId, periodId, n, i, cs[i].x, cs[i].y), expected);
        }
        assertEq(
            d2.digestAggregate(meterId, periodId, n, 0, 0, u(".flat.agg.x"), u(".flat.agg.y")), b32(".d2.flat_digest")
        );
        assertEq(
            d2.digestAggregate(meterId, periodId, n, 1, tariffId, u(".tou.agg.x"), u(".tou.agg.y")),
            b32(".d2.tou_digest")
        );
        assertEq(d3.digestRoot(meterId, periodId, n, b32(".d3.root")), b32(".d3.digest"));
    }

    function test_BC1_merkle_root_matches_python() public view {
        assertEq(d3.merkleRoot(points()), b32(".d3.root"));
    }

    function test_BC1_python_signatures_recover_on_chain() public {
        submitAllD1();
        submitD2(0);
        submitD2(1);
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));
        (uint32 storedN, uint32 count) = d1.periods(meterId, periodId);
        assertEq(storedN, n);
        assertEq(count, n);
    }
}
