// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";
import {BN254} from "../src/BN254.sol";
import {D1AllCommitments} from "../src/D1AllCommitments.sol";
import {D2SignedAggregate} from "../src/D2SignedAggregate.sol";
import {D3MerkleRoot} from "../src/D3MerkleRoot.sol";

/// @notice Loads test/vectors/period_n4.json (written by `python -m pbill.vectors`)
///         and deploys each design at the address the Python signatures expect.
abstract contract VectorBase is Test {
    string internal json;
    address internal utility;
    address internal meterAddr;
    bytes32 internal meterId;
    uint64 internal periodId;
    uint64 internal tariffId;
    uint32 internal n;
    BN254.Point internal h;
    BN254.Point internal hBad;

    D1AllCommitments internal d1;
    D2SignedAggregate internal d2;
    D3MerkleRoot internal d3;
    D2SignedAggregate internal d2Bad;

    function setUp() public virtual {
        json = vm.readFile("test/vectors/period_n4.json");
        assertEq(vm.parseJsonString(json, ".schema"), "pbill-vectors/v1");
        assertEq(block.chainid, u(".chain_id"));
        utility = vm.parseJsonAddress(json, ".utility");
        meterAddr = vm.parseJsonAddress(json, ".meter_address");
        meterId = vm.parseJsonBytes32(json, ".meter_id");
        periodId = uint64(u(".period_id"));
        tariffId = uint64(u(".tariff_id"));
        n = uint32(u(".n"));
        h = BN254.Point(u(".h.x"), u(".h.y"));
        hBad = BN254.Point(u(".h_bad.x"), u(".h_bad.y"));

        bytes memory args = abi.encode(utility, h.x, h.y);
        deployCodeTo("D1AllCommitments.sol:D1AllCommitments", args, addr(".d1.verifier"));
        deployCodeTo("D2SignedAggregate.sol:D2SignedAggregate", args, addr(".d2.verifier"));
        deployCodeTo("D3MerkleRoot.sol:D3MerkleRoot", args, addr(".d3.verifier"));
        deployCodeTo(
            "D2SignedAggregate.sol:D2SignedAggregate", abi.encode(utility, hBad.x, hBad.y), addr(".bad.verifier")
        );
        d1 = D1AllCommitments(addr(".d1.verifier"));
        d2 = D2SignedAggregate(addr(".d2.verifier"));
        d3 = D3MerkleRoot(addr(".d3.verifier"));
        d2Bad = D2SignedAggregate(addr(".bad.verifier"));

        uint32[] memory p = prices();
        vm.startPrank(utility);
        d1.registerMeter(meterId, meterAddr);
        d2.registerMeter(meterId, meterAddr);
        d3.registerMeter(meterId, meterAddr);
        d2Bad.registerMeter(meterId, meterAddr);
        d1.publishTariff(tariffId, p);
        d2.publishTariff(tariffId, p);
        d3.publishTariff(tariffId, p);
        vm.stopPrank();
    }

    function u(string memory key) internal view returns (uint256) {
        return vm.parseJsonUint(json, key);
    }

    function addr(string memory key) internal view returns (address) {
        return vm.parseJsonAddress(json, key);
    }

    function b(string memory key) internal view returns (bytes memory) {
        return vm.parseJsonBytes(json, key);
    }

    function b32(string memory key) internal view returns (bytes32) {
        return vm.parseJsonBytes32(json, key);
    }

    function prices() internal view returns (uint32[] memory out) {
        uint256[] memory raw = vm.parseJsonUintArray(json, ".prices");
        out = new uint32[](raw.length);
        for (uint256 i = 0; i < raw.length; i++) {
            out[i] = uint32(raw[i]);
        }
    }

    function points() internal view returns (BN254.Point[] memory out) {
        uint256[] memory xs = vm.parseJsonUintArray(json, ".commitments_x");
        uint256[] memory ys = vm.parseJsonUintArray(json, ".commitments_y");
        out = new BN254.Point[](xs.length);
        for (uint256 i = 0; i < xs.length; i++) {
            out[i] = BN254.Point(xs[i], ys[i]);
        }
    }

    function d1Sigs() internal view returns (bytes[] memory out) {
        out = new bytes[](n);
        for (uint256 i = 0; i < n; i++) {
            out[i] = b(string.concat(".d1.sigs[", vm.toString(i), "]"));
        }
    }

    function submitAllD1() internal {
        d1.submitCommitments(meterId, periodId, n, 0, points(), d1Sigs());
    }

    function submitD2(uint8 kind) internal {
        if (kind == 0) {
            d2.submitAggregate(
                meterId, periodId, n, 0, 0, BN254.Point(u(".flat.agg.x"), u(".flat.agg.y")), b(".d2.flat_sig")
            );
        } else {
            d2.submitAggregate(
                meterId, periodId, n, 1, tariffId, BN254.Point(u(".tou.agg.x"), u(".tou.agg.y")), b(".d2.tou_sig")
            );
        }
    }
}
