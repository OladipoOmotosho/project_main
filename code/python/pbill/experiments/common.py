"""Shared experiment helpers: data sources, period setup and deployment of the three designs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from eth_account.signers.local import LocalAccount
from web3.contract import Contract

from pbill import ampds2, merkle, signing
from pbill.chain import Chain, Deployment
from pbill.commitments import Opening, aggregate_flat, aggregate_tou, commit, open_flat, open_tou, random_blinding
from pbill.curve import H, Point
from pbill.readings import DEFAULT_SEED, synthetic_readings
from pbill.tariff import synthetic_tou_prices

ROOT = Path(__file__).resolve().parents[4]
AMPDS2_PATH = ROOT / "data" / "raw" / "Electricity_WHE.csv"
METER_LABEL = "meter-001"
PERIOD_ID = 20120401
TARIFF_ID = 1
# 96 commitments per D1 transaction (about 5.1 M gas measured 2026-11-16). A single 288-commitment
# transaction would total about 15.4 M gas: under Osaka's 2**24 per-transaction cap, with little headroom.
D1_BATCH = 96
DESIGN_CONTRACTS = {"D1": "D1AllCommitments", "D2": "D2SignedAggregate", "D3": "D3MerkleRoot"}


def readings_for(data: str, n: int) -> list[int]:
    if data == "synthetic":
        return synthetic_readings(n, DEFAULT_SEED)
    if data == "ampds2":
        return ampds2.load_day(AMPDS2_PATH, n).readings
    raise ValueError(f"unknown data source {data!r}")


def data_manifest(data: str) -> dict[str, object]:
    if data == "synthetic":
        return {"data_source": "synthetic", "seed": DEFAULT_SEED}
    return {
        "data_source": "ampds2",
        "file": str(AMPDS2_PATH.relative_to(ROOT)),
        "sha256": ampds2.file_sha256(AMPDS2_PATH),
        "window_start_unix": ampds2.DEFAULT_START,
    }


@dataclass
class Period:
    n: int
    readings: list[int]
    blindings: list[int]
    prices: list[int]
    points: list[Point]
    flat: Opening
    tou: Opening
    flat_agg: Point
    tou_agg: Point


def make_period(readings: list[int], h: Point = H) -> Period:
    """Commit readings with fresh CSPRNG blindings under generator h."""
    n = len(readings)
    blindings = [random_blinding() for _ in range(n)]
    prices = synthetic_tou_prices(n)
    points = [commit(m, r, h) for m, r in zip(readings, blindings, strict=True)]
    return Period(
        n=n,
        readings=readings,
        blindings=blindings,
        prices=prices,
        points=points,
        flat=open_flat(readings, blindings),
        tou=open_tou(readings, blindings, prices),
        flat_agg=aggregate_flat(points),
        tou_agg=aggregate_tou(points, prices),
    )


def pt(p: Point) -> tuple[int, int]:
    return (p.x, p.y)


@dataclass
class Deployed:
    contract: Contract
    deployment: Deployment


def deploy_design(
    chain: Chain, design: str, utility: LocalAccount, meter_addr: str, n: int, h: Point = H
) -> tuple[Deployed, dict[str, int]]:
    """Deploy one design, register the meter and publish the n-slot time-of-use tariff."""
    contract, dep = chain.deploy(DESIGN_CONTRACTS[design], (utility.address, h.x, h.y), utility)
    reg = chain.transact(contract.functions.registerMeter(signing.meter_id(METER_LABEL), meter_addr), utility)
    tariff = chain.transact(contract.functions.publishTariff(TARIFF_ID, synthetic_tou_prices(n)), utility)
    gas = {
        "deploy_gas": dep.gas_used,
        "register_meter_gas": reg.gas_used or 0,
        "publish_tariff_gas": tariff.gas_used or 0,
    }
    return Deployed(contract, dep), gas


def d1_batches(
    chain: Chain, contract: Contract, meter: LocalAccount, period: Period, period_id: int = PERIOD_ID
) -> list[tuple[int, list[tuple[int, int]], list[bytes]]]:
    """Signed D1 batches (start index, points, signatures) of at most D1_BATCH commitments."""
    mid = signing.meter_id(METER_LABEL)
    sigs = [
        signing.sign(signing.digest_commitment(chain.chain_id, contract.address, mid, period_id, period.n, i, p), meter)
        for i, p in enumerate(period.points)
    ]
    batches = []
    for start in range(0, period.n, D1_BATCH):
        end = min(start + D1_BATCH, period.n)
        batches.append((start, [pt(p) for p in period.points[start:end]], sigs[start:end]))
    return batches


def d2_signature(
    chain: Chain, contract: Contract, meter: LocalAccount, period: Period, tariff: str, period_id: int = PERIOD_ID
) -> bytes:
    agg = period.flat_agg if tariff == "flat" else period.tou_agg
    tid = 0 if tariff == "flat" else TARIFF_ID
    digest = signing.digest_aggregate(
        chain.chain_id, contract.address, signing.meter_id(METER_LABEL), period_id, period.n, tariff, tid, agg
    )
    return signing.sign(digest, meter)


def d3_signature(chain: Chain, contract: Contract, meter: LocalAccount, period: Period) -> tuple[bytes, bytes]:
    root = merkle.root(period.points)
    digest = signing.digest_root(
        chain.chain_id, contract.address, signing.meter_id(METER_LABEL), PERIOD_ID, period.n, root
    )
    return root, signing.sign(digest, meter)
