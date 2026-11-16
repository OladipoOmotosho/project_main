// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {Test} from "forge-std/Test.sol";

/// @title Toolchain smoke test (Task 1.2)
/// @notice Confirms the pinned compiler and EVM expose the BN254 precompiles
///         with the EIP-196 encoding the design relies on. This is not the
///         verifier (Task 4); it only de-risks the precompile interface early.
/// @dev Expected points 2G and 3G were computed independently with
///      py_ecc.bn128 (multiply(G1, 2) and multiply(G1, 3)) on 2026-11-07.
contract ToolchainTest is Test {
    uint256 internal constant GX = 1;
    uint256 internal constant GY = 2;
    uint256 internal constant TWO_GX = 0x030644e72e131a029b85045b68181585d97816a916871ca8d3c208c16d87cfd3;
    uint256 internal constant TWO_GY = 0x15ed738c0e0a7c92e7845f96b2ae9c0a68a6a449e3538fc7ff3ebf7a5a18a2c4;
    uint256 internal constant THREE_GX = 0x0769bf9ac56bea3ff40232bcb1b6bd159315d84715b8e679f2d355961915abf0;
    uint256 internal constant THREE_GY = 0x2ab799bee0489429554fdb7c8d086475319e63b40b9c5b57cdf1ff3dd9fe2261;

    function _ecAdd(uint256 ax, uint256 ay, uint256 bx, uint256 by)
        internal
        view
        returns (bool ok, uint256 x, uint256 y)
    {
        (bool success, bytes memory out) = address(0x06).staticcall(abi.encode(ax, ay, bx, by));
        if (!success || out.length != 64) return (false, 0, 0);
        (x, y) = abi.decode(out, (uint256, uint256));
        return (true, x, y);
    }

    function _ecMul(uint256 px, uint256 py, uint256 s) internal view returns (bool ok, uint256 x, uint256 y) {
        (bool success, bytes memory out) = address(0x07).staticcall(abi.encode(px, py, s));
        if (!success || out.length != 64) return (false, 0, 0);
        (x, y) = abi.decode(out, (uint256, uint256));
        return (true, x, y);
    }

    function test_ecAdd_G_plus_G_equals_2G() public view {
        (bool ok, uint256 x, uint256 y) = _ecAdd(GX, GY, GX, GY);
        assertTrue(ok);
        assertEq(x, TWO_GX);
        assertEq(y, TWO_GY);
    }

    function test_ecMul_3_times_G_equals_3G() public view {
        (bool ok, uint256 x, uint256 y) = _ecMul(GX, GY, 3);
        assertTrue(ok);
        assertEq(x, THREE_GX);
        assertEq(y, THREE_GY);
    }

    function test_infinity_is_zero_zero() public view {
        (bool ok, uint256 x, uint256 y) = _ecMul(GX, GY, 0);
        assertTrue(ok);
        assertEq(x, 0);
        assertEq(y, 0);
        (ok, x, y) = _ecAdd(0, 0, GX, GY);
        assertTrue(ok);
        assertEq(x, GX);
        assertEq(y, GY);
    }

    function test_offCurvePoint_makesPrecompileFail() public view {
        (bool ok,,) = _ecAdd(1, 3, GX, GY);
        assertFalse(ok);
    }
}
