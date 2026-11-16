// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

/// @title BN254 (alt_bn128) G1 helpers over the EIP-196 precompiles
/// @notice Points are affine (x, y) with the point at infinity encoded as (0, 0).
///         Every externally supplied point must pass `requireOnCurve` before it
///         reaches a precompile: a failing precompile consumes all forwarded gas
///         (measured in Task 1.2), so invalid input is rejected here cheaply.
/// @dev BN254 G1 has cofactor 1, so the curve equation is the whole group check.
library BN254 {
    /// @notice Base field prime p.
    uint256 internal constant P = 21888242871839275222246405745257275088696311157297823662689037894645226208583;
    /// @notice Group order n.
    uint256 internal constant N = 21888242871839275222246405745257275088548364400416034343698204186575808495617;

    struct Point {
        uint256 x;
        uint256 y;
    }

    error InvalidPoint();
    error PrecompileFailed();
    error NonCanonicalScalar();

    function g() internal pure returns (Point memory) {
        return Point(1, 2);
    }

    function isInfinity(Point memory a) internal pure returns (bool) {
        return a.x == 0 && a.y == 0;
    }

    /// @notice True for (0, 0) or for coordinates below p with y^2 = x^3 + 3 mod p.
    function isOnCurve(Point memory a) internal pure returns (bool) {
        if (a.x == 0 && a.y == 0) return true;
        if (a.x >= P || a.y >= P) return false;
        uint256 lhs = mulmod(a.y, a.y, P);
        uint256 rhs = addmod(mulmod(mulmod(a.x, a.x, P), a.x, P), 3, P);
        return lhs == rhs;
    }

    function requireOnCurve(Point memory a) internal pure {
        if (!isOnCurve(a)) revert InvalidPoint();
    }

    function requireScalar(uint256 s) internal pure {
        if (s >= N) revert NonCanonicalScalar();
    }

    function eq(Point memory a, Point memory b) internal pure returns (bool) {
        return a.x == b.x && a.y == b.y;
    }

    /// @notice a + b via precompile 0x06. Inputs must already be on the curve.
    function add(Point memory a, Point memory b) internal view returns (Point memory r) {
        uint256[4] memory input = [a.x, a.y, b.x, b.y];
        bool ok;
        assembly ("memory-safe") {
            ok := staticcall(gas(), 0x06, input, 0x80, r, 0x40)
        }
        if (!ok) revert PrecompileFailed();
    }

    /// @notice s * a via precompile 0x07. Input must already be on the curve; s < n.
    function mul(Point memory a, uint256 s) internal view returns (Point memory r) {
        uint256[3] memory input = [a.x, a.y, s];
        bool ok;
        assembly ("memory-safe") {
            ok := staticcall(gas(), 0x07, input, 0x60, r, 0x40)
        }
        if (!ok) revert PrecompileFailed();
    }
}
