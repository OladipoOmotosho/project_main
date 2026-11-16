"""D0 off-chain baseline and E2 off-chain (R6.2 to R6.4; S0, S1, A1 to A3, A5)."""

import pytest
from eth_account import Account

from pbill import bad_setup, baseline, signing
from pbill.commitments import Opening, commit, open_flat, open_tou
from pbill.readings import fixture_only_seeded_blindings, synthetic_readings
from pbill.tariff import synthetic_tou_prices

METER = Account.from_key(bytes.fromhex("11" * 32))
OTHER = Account.from_key(bytes.fromhex("22" * 32))
MID = signing.meter_id("meter-001")
N96 = 96
PERIOD = 20121001


def _signed(points, account=METER):  # type: ignore[no-untyped-def]
    sigs = signing.sign_commitments(account, signing.D0_CHAIN_ID, signing.D0_VERIFIER, MID, PERIOD, points)
    return [baseline.SignedCommitment(i, p, s) for i, (p, s) in enumerate(zip(points, sigs, strict=True))]


@pytest.fixture(scope="module")
def period() -> dict:
    readings = synthetic_readings(N96, 6615)
    blindings = fixture_only_seeded_blindings(N96, 6615)
    prices = synthetic_tou_prices(N96)
    points = [commit(m, r) for m, r in zip(readings, blindings, strict=True)]
    return {
        "readings": readings,
        "blindings": blindings,
        "prices": prices,
        "signed": _signed(points),
        "flat": open_flat(readings, blindings),
        "tou": open_tou(readings, blindings, prices),
    }


def _check(period: dict, opening: Opening, signed=None, h=None):  # type: ignore[no-untyped-def]
    kwargs = {"h": h} if h is not None else {}
    return baseline.verify_bill(
        METER.address, MID, PERIOD, N96, signed or period["signed"], opening, period["prices"], **kwargs
    )


def test_s0_s1_honest_bills_accepted(period: dict) -> None:
    assert _check(period, period["flat"]).accepted
    assert _check(period, period["tou"]).accepted


def test_e2a_wrong_openings_rejected(period: dict) -> None:
    flat, tou = period["flat"], period["tou"]
    for wrong in (
        Opening(flat.value - 1, flat.blinding, "flat"),
        Opening(flat.value + 1, flat.blinding, "flat"),
        Opening(tou.value - 1, tou.blinding, "tou"),
        Opening(tou.value, flat.blinding, "tou"),
    ):
        assert _check(period, wrong).outcome == baseline.INVALID_OPENING


def test_e2c_unregistered_signer_rejected(period: dict) -> None:
    points = [s.point for s in period["signed"]]
    result = _check(period, period["flat"], signed=_signed(points, OTHER))
    assert result.outcome == baseline.INVALID_SIGNER


def test_e2c_one_substituted_commitment_rejected(period: dict) -> None:
    signed = list(period["signed"])
    forged = commit(0, 1)
    signed[10] = baseline.SignedCommitment(10, forged, signed[10].signature)
    assert _check(period, period["flat"], signed=signed).outcome == baseline.INVALID_SIGNER


def test_a5_missing_slot_rejected(period: dict) -> None:
    assert _check(period, period["flat"], signed=period["signed"][:-1]).outcome == baseline.INCOMPLETE_PERIOD


def test_e2b_forgery_accepted_off_chain_under_bad_setup(period: dict) -> None:
    readings, blindings = period["readings"], period["blindings"]
    points = [commit(m, r, bad_setup.H_BAD) for m, r in zip(readings, blindings, strict=True)]
    signed = _signed(points)
    honest = open_flat(readings, blindings)
    lower = honest.value // 2
    forged = Opening(lower, bad_setup.forge_opening(honest.value, honest.blinding, lower), "flat")
    result = _check(period, forged, signed=signed, h=bad_setup.H_BAD)
    assert result.accepted, "E2(b): forged lower bill accepted under bad setup"
    honest_tou = open_tou(readings, blindings, period["prices"])
    higher = honest_tou.value * 2
    forged_tou = Opening(higher, bad_setup.forge_opening(honest_tou.value, honest_tou.blinding, higher), "tou")
    assert _check(period, forged_tou, signed=signed, h=bad_setup.H_BAD).accepted, "utility overbills"


def test_tou_without_prices_is_an_error(period: dict) -> None:
    with pytest.raises(ValueError):
        baseline.verify_bill(METER.address, MID, PERIOD, N96, period["signed"], period["tou"], None)
