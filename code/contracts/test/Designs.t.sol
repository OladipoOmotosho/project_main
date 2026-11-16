// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Vm} from "forge-std/Vm.sol";
import {BN254} from "../src/BN254.sol";
import {BillingBase} from "../src/BillingBase.sol";
import {D1AllCommitments} from "../src/D1AllCommitments.sol";
import {D2SignedAggregate} from "../src/D2SignedAggregate.sol";
import {D3MerkleRoot} from "../src/D3MerkleRoot.sol";
import {VectorBase} from "./VectorBase.sol";

/// @notice Security oracles S0, S1, A1 to A9 and E2 on-chain (design §11).
contract DesignsTest is VectorBase {
    uint256 internal constant N_ORDER = BN254.N;

    function _flat() internal view returns (uint256, uint256) {
        return (u(".flat.value"), u(".flat.blinding"));
    }

    function _tou() internal view returns (uint256, uint256) {
        return (u(".tou.value"), u(".tou.blinding"));
    }

    function _countBillVerified() internal returns (uint256 count) {
        Vm.Log[] memory logs = vm.getRecordedLogs();
        for (uint256 i = 0; i < logs.length; i++) {
            if (logs[i].topics[0] == BillingBase.BillVerified.selector) count++;
        }
    }

    // ---------------- S0 / S1: honest bills, every design ----------------

    function test_S0_S1_D1_honest_flat_and_tou_verify() public {
        submitAllD1();
        (uint256 m, uint256 r) = _flat();
        vm.expectEmit(true, true, false, true, address(d1));
        emit BillingBase.BillVerified(meterId, periodId, 1, 0, 0, m);
        d1.verifyStored(meterId, periodId, 0, 0, m, r);
        (uint256 b_, uint256 rt) = _tou();
        d1.verifyStored(meterId, periodId, 1, tariffId, b_, rt);
        assertTrue(d1.verified(meterId, periodId, 0));
        assertTrue(d1.verified(meterId, periodId, 1));
    }

    function test_S0_S1_D2_honest_flat_and_tou_verify() public {
        submitD2(0);
        submitD2(1);
        (uint256 m, uint256 r) = _flat();
        vm.expectEmit(true, true, false, true, address(d2));
        emit BillingBase.BillVerified(meterId, periodId, 2, 0, 0, m);
        d2.verifyAggregate(meterId, periodId, 0, m, r);
        (uint256 b_, uint256 rt) = _tou();
        d2.verifyAggregate(meterId, periodId, 1, b_, rt);
        assertTrue(d2.verified(meterId, periodId, 1));
    }

    function test_S0_S1_D3_honest_flat_and_tou_verify() public {
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));
        (uint256 m, uint256 r) = _flat();
        vm.expectEmit(true, true, false, true, address(d3));
        emit BillingBase.BillVerified(meterId, periodId, 3, 0, 0, m);
        d3.verifyMerkle(meterId, periodId, 0, 0, points(), m, r);
        (uint256 b_, uint256 rt) = _tou();
        d3.verifyMerkle(meterId, periodId, 1, tariffId, points(), b_, rt);
        assertTrue(d3.verified(meterId, periodId, 1));
    }

    // ---------------- A1 = E2(a): wrong openings rejected, no state change ----------------

    function test_A1_E2a_wrong_openings_rejected_all_designs() public {
        submitAllD1();
        submitD2(0);
        submitD2(1);
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));
        (uint256 m, uint256 r) = _flat();
        (uint256 b_, uint256 rt) = _tou();
        vm.recordLogs();

        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(meterId, periodId, 0, m - 1, r);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(meterId, periodId, 0, m + 1, r);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(meterId, periodId, 0, m, (r + 1) % N_ORDER);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(meterId, periodId, 1, b_, r); // flat R for time-of-use
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d1.verifyStored(meterId, periodId, 0, 0, m - 1, r);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d1.verifyStored(meterId, periodId, 1, tariffId, b_ - 1, rt);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, points(), m - 1, r);

        assertEq(_countBillVerified(), 0);
        assertFalse(d1.verified(meterId, periodId, 0));
        assertFalse(d2.verified(meterId, periodId, 0));
        assertFalse(d3.verified(meterId, periodId, 0));
    }

    // ---------------- A2 = E2(b): forgery accepted under bad setup ----------------

    function test_A2_E2b_forged_lower_bill_accepted_under_bad_setup() public {
        d2Bad.submitAggregate(meterId, periodId, n, 0, 0, BN254.Point(u(".bad.agg.x"), u(".bad.agg.y")), b(".bad.sig"));
        uint256 honest = u(".bad.honest_value");
        uint256 forged = u(".bad.forged_value");
        assertLt(forged, honest);
        d2Bad.verifyAggregate(meterId, periodId, 0, honest, u(".bad.honest_blinding"));
        d2Bad.verifyAggregate(meterId, periodId, 0, forged, u(".bad.forged_blinding"));
        assertTrue(d2Bad.verified(meterId, periodId, 0), "E2(b): forged opening accepted");
    }

    function test_A2_forged_opening_rejected_under_honest_setup() public {
        submitD2(0);
        vm.expectRevert(BillingBase.InvalidOpening.selector);
        d2.verifyAggregate(meterId, periodId, 0, u(".bad.forged_value"), u(".bad.forged_blinding"));
    }

    // ---------------- A3 = E2(c): unregistered signer rejected ----------------

    function test_A3_E2c_other_signer_rejected_D2() public {
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d2.submitAggregate(
            meterId, periodId, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig_other")
        );
        assertEq(d2.aggregateOf(meterId, periodId, 0).n, 0);
    }

    function test_A3_E2c_substituted_commitment_rejected_D1() public {
        BN254.Point[] memory cs = points();
        cs[2] = BN254.Point(1, 2); // G, not the signed commitment
        bytes[] memory sigs = d1Sigs();
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d1.submitCommitments(meterId, periodId, n, 0, cs, sigs);
        (, uint32 count) = d1.periods(meterId, periodId);
        assertEq(count, 0);
    }

    function test_A3_unknown_meter_rejected() public {
        vm.expectRevert(BillingBase.UnknownMeter.selector);
        d2.submitAggregate(
            keccak256("nobody"), periodId, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
        );
    }

    // ---------------- A4: replay across period, design, kind, deployment ----------------

    function test_A4_replay_to_other_period_rejected() public {
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d2.submitAggregate(
            meterId, periodId + 1, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
        );
    }

    function test_A4_replay_flat_signature_as_tou_rejected() public {
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d2.submitAggregate(
            meterId, periodId, n, 1, tariffId, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
        );
    }

    function test_A4_replay_to_other_deployment_rejected() public {
        D2SignedAggregate other = new D2SignedAggregate(utility, h.x, h.y);
        vm.prank(utility);
        other.registerMeter(meterId, meterAddr);
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        other.submitAggregate(
            meterId, periodId, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
        );
    }

    function test_A4_replay_to_other_chain_rejected() public {
        vm.chainId(1);
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        submitD2(0);
    }

    function test_A4_replay_D1_signature_to_other_slot_rejected() public {
        BN254.Point[] memory one = new BN254.Point[](1);
        one[0] = points()[0];
        bytes[] memory sig = new bytes[](1);
        sig[0] = d1Sigs()[0];
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d1.submitCommitments(meterId, periodId, n, 1, one, sig);
    }

    function test_A4_high_s_twin_rejected() public {
        bytes memory sig = b(".d2.flat_sig");
        bytes32 r;
        bytes32 s;
        uint8 v = uint8(sig[64]);
        assembly {
            r := mload(add(sig, 32))
            s := mload(add(sig, 64))
        }
        uint256 secpN = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141;
        bytes memory twin = abi.encodePacked(r, bytes32(secpN - uint256(s)), v == 27 ? uint8(28) : uint8(27));
        vm.expectRevert(BillingBase.InvalidSigner.selector);
        d2.submitAggregate(meterId, periodId, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), twin);
    }

    // ---------------- A5 / A6: incomplete period, Merkle mismatch ----------------

    function test_A5_D1_incomplete_period_rejected() public {
        BN254.Point[] memory cs = points();
        bytes[] memory sigs = d1Sigs();
        BN254.Point[] memory first = new BN254.Point[](n - 1);
        bytes[] memory firstSigs = new bytes[](n - 1);
        for (uint256 i = 0; i + 1 < n; i++) {
            first[i] = cs[i];
            firstSigs[i] = sigs[i];
        }
        d1.submitCommitments(meterId, periodId, n, 0, first, firstSigs);
        (uint256 m, uint256 r) = _flat();
        vm.expectRevert(BillingBase.IncompletePeriod.selector);
        d1.verifyStored(meterId, periodId, 0, 0, m, r);
    }

    function test_A5_D1_wrong_period_length_rejected() public {
        submitAllD1();
        BN254.Point[] memory one = new BN254.Point[](1);
        one[0] = points()[0];
        bytes[] memory sig = new bytes[](1);
        sig[0] = d1Sigs()[0];
        vm.expectRevert(D1AllCommitments.PeriodLengthMismatch.selector);
        d1.submitCommitments(meterId, periodId, n + 1, 0, one, sig);
    }

    function test_A6_D3_altered_reordered_truncated_rejected() public {
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));
        (uint256 m, uint256 r) = _flat();
        BN254.Point[] memory cs = points();
        (cs[0], cs[1]) = (cs[1], cs[0]);
        vm.expectRevert(D3MerkleRoot.RootMismatch.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, cs, m, r);

        cs = points();
        cs[3] = BN254.Point(1, 2);
        vm.expectRevert(D3MerkleRoot.RootMismatch.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, cs, m, r);

        BN254.Point[] memory shortList = new BN254.Point[](n - 1);
        vm.expectRevert(BillingBase.IncompletePeriod.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, shortList, m, r);
    }

    // ---------------- A7: append-once ----------------

    function test_A7_overwrites_rejected_and_originals_kept() public {
        submitAllD1();
        submitD2(0);
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));

        BN254.Point[] memory one = new BN254.Point[](1);
        one[0] = points()[0];
        bytes[] memory sig = new bytes[](1);
        sig[0] = d1Sigs()[0];
        vm.expectRevert(BillingBase.AlreadyStored.selector);
        d1.submitCommitments(meterId, periodId, n, 0, one, sig);

        vm.expectRevert(BillingBase.AlreadyStored.selector);
        submitD2(0);
        vm.expectRevert(BillingBase.AlreadyStored.selector);
        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));

        vm.startPrank(utility);
        vm.expectRevert(BillingBase.MeterExists.selector);
        d2.registerMeter(meterId, address(0xBEEF));
        vm.expectRevert(BillingBase.TariffExists.selector);
        d2.publishTariff(tariffId, prices());
        vm.stopPrank();

        assertEq(d1.commitmentOf(meterId, periodId, 0).x, points()[0].x);
        assertEq(d2.aggregateOf(meterId, periodId, 0).x, u(".flat.agg.x"));
        assertEq(d2.meterSigner(meterId), meterAddr);
    }

    // ---------------- A8: only the utility manages meters and tariffs ----------------

    function test_A8_non_utility_cannot_register_or_publish() public {
        vm.expectRevert(BillingBase.NotUtility.selector);
        d2.registerMeter(keccak256("m2"), address(0xBEEF));
        vm.expectRevert(BillingBase.NotUtility.selector);
        d2.publishTariff(99, prices());
        assertEq(d2.meterSigner(keccak256("m2")), address(0));
        assertEq(d2.tariffPrices(99).length, 0);
    }

    // ---------------- A9: scalars and points, with bounded gas ----------------

    function test_A9_non_canonical_scalars_rejected() public {
        submitD2(0);
        (uint256 m, uint256 r) = _flat();
        vm.expectRevert(BN254.NonCanonicalScalar.selector);
        d2.verifyAggregate(meterId, periodId, 0, m + N_ORDER, r);
        vm.expectRevert(BN254.NonCanonicalScalar.selector);
        d2.verifyAggregate(meterId, periodId, 0, m, r + N_ORDER);
    }

    function test_A9_off_curve_point_rejected_with_bounded_gas() public {
        bytes memory sig = b(".d2.flat_sig"); // parse outside the measured window
        BN254.Point memory bad = BN254.Point(1, 3);
        uint256 before = gasleft();
        vm.expectRevert(BN254.InvalidPoint.selector);
        d2.submitAggregate(meterId, periodId, n, 0, 0, bad, sig);
        assertLt(before - gasleft(), 100_000, "rejected before any precompile call");

        vm.expectRevert(BN254.InvalidPoint.selector);
        d2.submitAggregate(meterId, periodId, n, 0, 0, BN254.Point(BN254.P, 2), b(".d2.flat_sig"));

        d3.submitRoot(meterId, periodId, n, b32(".d3.root"), b(".d3.sig"));
        BN254.Point[] memory cs = points();
        cs[0] = BN254.Point(1, 3);
        (uint256 m, uint256 r) = _flat();
        vm.expectRevert(BN254.InvalidPoint.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, cs, m, r);
    }

    function test_A9_infinity_commitment_rejected() public {
        vm.expectRevert(BN254.InvalidPoint.selector);
        d2.submitAggregate(meterId, periodId, n, 0, 0, BN254.Point(0, 0), b(".d2.flat_sig"));
    }

    // ---------------- misc guards ----------------

    function test_constructor_guards() public {
        vm.expectRevert(BillingBase.ZeroAddress.selector);
        new D2SignedAggregate(address(0), h.x, h.y);
        vm.expectRevert(BillingBase.InvalidGenerator.selector);
        new D2SignedAggregate(utility, 1, 2); // H = G
        vm.expectRevert(BillingBase.InvalidGenerator.selector);
        new D2SignedAggregate(utility, 0, 0); // infinity
        vm.expectRevert(BillingBase.InvalidGenerator.selector);
        new D2SignedAggregate(utility, 1, 3); // off curve
    }

    function test_tariff_and_kind_guards() public {
        vm.expectRevert(BillingBase.InvalidTariffKind.selector);
        d2.verifyAggregate(meterId, periodId, 2, 1, 1);
        vm.expectRevert(BillingBase.NotSubmitted.selector);
        d2.verifyAggregate(meterId, periodId, 0, 1, 1);
        vm.expectRevert(BillingBase.UnknownTariff.selector);
        d2.submitAggregate(
            meterId, periodId, n, 1, 777, BN254.Point(u(".tou.agg.x"), u(".tou.agg.y")), b(".d2.tou_sig")
        );
        uint32[] memory short = new uint32[](1);
        short[0] = 5;
        vm.prank(utility);
        d2.publishTariff(5, short);
        vm.expectRevert(BillingBase.TariffLengthMismatch.selector);
        d2.submitAggregate(meterId, periodId, n, 1, 5, BN254.Point(u(".tou.agg.x"), u(".tou.agg.y")), b(".d2.tou_sig"));
        vm.prank(utility);
        vm.expectRevert(BillingBase.EmptyPeriod.selector);
        d2.publishTariff(6, new uint32[](0));
    }

    function test_repeat_verification_allowed_and_emits_again() public {
        submitD2(0);
        (uint256 m, uint256 r) = _flat();
        vm.recordLogs();
        d2.verifyAggregate(meterId, periodId, 0, m, r);
        d2.verifyAggregate(meterId, periodId, 0, m, r);
        assertEq(_countBillVerified(), 2);
    }

    function test_design_ids_and_D1_D3_guards() public {
        assertEq(d1.design(), 1);
        assertEq(d2.design(), 2);
        assertEq(d3.design(), 3);
        BN254.Point[] memory none = new BN254.Point[](0);
        bytes[] memory noSigs = new bytes[](0);
        vm.expectRevert(BillingBase.EmptyPeriod.selector);
        d1.submitCommitments(meterId, periodId, n, 0, none, noSigs);
        BN254.Point[] memory one = new BN254.Point[](1);
        one[0] = points()[0];
        vm.expectRevert(D1AllCommitments.LengthMismatch.selector);
        d1.submitCommitments(meterId, periodId, n, 0, one, noSigs);
        bytes[] memory sig = new bytes[](1);
        sig[0] = d1Sigs()[0];
        vm.expectRevert(D1AllCommitments.IndexOutOfRange.selector);
        d1.submitCommitments(meterId, periodId, n, n, one, sig);
        vm.expectRevert(BillingBase.NotSubmitted.selector);
        d1.verifyStored(meterId, periodId, 0, 0, 1, 1);
        vm.expectRevert(BillingBase.NotSubmitted.selector);
        d3.verifyMerkle(meterId, periodId, 0, 0, points(), 1, 1);
        vm.expectRevert(BillingBase.EmptyPeriod.selector);
        d3.submitRoot(meterId, periodId, 0, b32(".d3.root"), b(".d3.sig"));
        vm.expectRevert(BillingBase.EmptyPeriod.selector);
        d2.submitAggregate(
            meterId, periodId, 0, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
        );
    }
}
