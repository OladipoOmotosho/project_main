// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

import {ECDSA} from "@openzeppelin/contracts/utils/cryptography/ECDSA.sol";
import {MessageHashUtils} from "@openzeppelin/contracts/utils/cryptography/MessageHashUtils.sol";
import {BN254} from "./BN254.sol";

/// @title Shared base for the three on-chain billing designs (design §7)
/// @notice Holds the utility role, the meter registry, published tariffs, the
///         generator H, meter-signature recovery and the opening check.
/// @dev Trust model: the meter measures honestly and keeps its key; the utility
///      address is known out of band. Pedersen binding holds only if nobody knows
///      log_G(H): deploying with a generator of known discrete log (E2(b)) makes
///      every commitment forgeable. Nothing here can be upgraded, deleted or
///      overwritten.
abstract contract BillingBase {
    using BN254 for BN254.Point;

    uint8 internal constant FLAT = 0;
    uint8 internal constant TOU = 1;

    bytes32 internal constant TAG_COMMITMENT = keccak256("INSE6615/commitment/v1");
    bytes32 internal constant TAG_AGGREGATE = keccak256("INSE6615/aggregate/v1");
    bytes32 internal constant TAG_MERKLE_ROOT = keccak256("INSE6615/merkle-root/v1");

    /// @notice Address allowed to register meters and publish tariffs.
    address public immutable utility;
    /// @notice Second Pedersen generator H, fixed at deployment.
    uint256 public immutable hx;
    uint256 public immutable hy;

    /// @notice Registered signer address per meter ID (zero if unregistered).
    mapping(bytes32 meterId => address signer) public meterSigner;
    mapping(uint64 tariffId => uint32[] prices) internal _prices;
    /// @notice True once a bill for (meter, period, tariff kind) has verified.
    mapping(bytes32 meterId => mapping(uint64 periodId => mapping(uint8 tariffKind => bool))) public verified;

    event MeterRegistered(bytes32 indexed meterId, address signer);
    event TariffPublished(uint64 indexed tariffId, uint32 n);
    event BillVerified(
        bytes32 indexed meterId, uint64 indexed periodId, uint8 design, uint8 tariffKind, uint64 tariffId, uint256 value
    );

    error NotUtility();
    error ZeroAddress();
    error InvalidGenerator();
    error MeterExists();
    error UnknownMeter();
    error InvalidSigner();
    error TariffExists();
    error UnknownTariff();
    error TariffLengthMismatch();
    error InvalidTariffKind();
    error EmptyPeriod();
    error InvalidOpening();
    error AlreadyStored();
    error NotSubmitted();
    error IncompletePeriod();

    constructor(address utility_, uint256 hx_, uint256 hy_) {
        if (utility_ == address(0)) revert ZeroAddress();
        BN254.Point memory h = BN254.Point(hx_, hy_);
        if (!h.isOnCurve() || h.isInfinity() || h.eq(BN254.g())) revert InvalidGenerator();
        utility = utility_;
        hx = hx_;
        hy = hy_;
    }

    modifier onlyUtility() {
        if (msg.sender != utility) revert NotUtility();
        _;
    }

    /// @notice Which design this contract implements: 1 (D1), 2 (D2) or 3 (D3).
    function design() public pure virtual returns (uint8);

    /// @notice Register the signer key of a meter. Append-once.
    function registerMeter(bytes32 meterId, address signer) external onlyUtility {
        if (signer == address(0)) revert ZeroAddress();
        if (meterSigner[meterId] != address(0)) revert MeterExists();
        meterSigner[meterId] = signer;
        emit MeterRegistered(meterId, signer);
    }

    /// @notice Publish a time-of-use price vector (hundredths of a cent per kWh). Append-once.
    function publishTariff(uint64 tariffId, uint32[] calldata prices) external onlyUtility {
        if (prices.length == 0) revert EmptyPeriod();
        if (prices.length > type(uint32).max) revert TariffLengthMismatch();
        if (_prices[tariffId].length != 0) revert TariffExists();
        _prices[tariffId] = prices;
        // forge-lint: disable-next-line(unsafe-typecast)
        emit TariffPublished(tariffId, uint32(prices.length)); // bounded by the check above
    }

    function tariffPrices(uint64 tariffId) external view returns (uint32[] memory) {
        return _prices[tariffId];
    }

    function digestCommitment(bytes32 meterId, uint64 periodId, uint32 n, uint32 index, uint256 x, uint256 y)
        public
        view
        returns (bytes32)
    {
        return keccak256(abi.encode(TAG_COMMITMENT, block.chainid, address(this), meterId, periodId, n, index, x, y));
    }

    function digestAggregate(
        bytes32 meterId,
        uint64 periodId,
        uint32 n,
        uint8 tariffKind,
        uint64 tariffId,
        uint256 x,
        uint256 y
    ) public view returns (bytes32) {
        return keccak256(
            abi.encode(TAG_AGGREGATE, block.chainid, address(this), meterId, periodId, n, tariffKind, tariffId, x, y)
        );
    }

    function digestRoot(bytes32 meterId, uint64 periodId, uint32 n, bytes32 root) public view returns (bytes32) {
        return keccak256(abi.encode(TAG_MERKLE_ROOT, block.chainid, address(this), meterId, periodId, n, root));
    }

    /// @dev Reverts UnknownMeter or InvalidSigner. tryRecover rejects malleable s
    ///      and malformed signatures, which become InvalidSigner.
    function _requireMeterSig(bytes32 meterId, bytes32 digest, bytes calldata sig) internal view {
        address expected = meterSigner[meterId];
        if (expected == address(0)) revert UnknownMeter();
        (address signer, ECDSA.RecoverError err,) =
            ECDSA.tryRecover(MessageHashUtils.toEthSignedMessageHash(digest), sig);
        if (err != ECDSA.RecoverError.NoError || signer != expected) revert InvalidSigner();
    }

    function _requireTariffKind(uint8 tariffKind) internal pure {
        if (tariffKind > TOU) revert InvalidTariffKind();
    }

    function _tariff(uint64 tariffId, uint32 n) internal view returns (uint32[] storage prices) {
        prices = _prices[tariffId];
        if (prices.length == 0) revert UnknownTariff();
        if (prices.length != n) revert TariffLengthMismatch();
    }

    /// @dev Reverts NonCanonicalScalar or InvalidOpening unless agg == value*G + r*H.
    function _verifyOpening(BN254.Point memory agg, uint256 value, uint256 r) internal view {
        BN254.requireScalar(value);
        BN254.requireScalar(r);
        BN254.Point memory expected = BN254.g().mul(value).add(BN254.Point(hx, hy).mul(r));
        if (!agg.eq(expected)) revert InvalidOpening();
    }

    function _recordVerified(bytes32 meterId, uint64 periodId, uint8 tariffKind, uint64 tariffId, uint256 value)
        internal
    {
        verified[meterId][periodId][tariffKind] = true;
        emit BillVerified(meterId, periodId, design(), tariffKind, tariffId, value);
    }
}
