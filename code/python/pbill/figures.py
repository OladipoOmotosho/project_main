"""Report figures (Task 9.2): Fig. 1 protocol flow, Fig. 2 gas against N, Fig. 3 disclosure per observer.

    python -m pbill.figures --out ../../figures

Fig. 2 reads numbers only from results_log.csv (frozen E3 run). Fig. 1 and
Fig. 3 encode the design (design §2, §7) and the X2 leakage audit; they carry
no measured numbers. One visual language: same fonts, colours and line weights.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib
import matplotlib.ticker

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from pbill.results import ROOT

FROZEN_RUN = "E3-anvil-ampds2-20261116T062259Z"
COLORS = {"D1": "#1f4e79", "D2": "#c55a11", "D3": "#548235", "D0": "#7f7f7f"}
plt.rcParams.update({"font.family": "serif", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})


def load_e3(log: Path, run_id: str = FROZEN_RUN) -> dict[tuple[str, str, str, int], int]:
    out: dict[tuple[str, str, str, int], int] = {}
    with log.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["Run ID"] == run_id and row["Unit"] == "gas":
                out[(row["Design"], row["Tariff"], row["Metric"], int(row["N"]))] = int(row["Value"])
    if not out:
        raise SystemExit(f"no gas rows for {run_id} in {log}")
    return out


def fig2_gas(log: Path, path: Path) -> None:
    g = load_e3(log)
    sizes = [24, 96, 288]
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.6), sharey=True)
    for ax, tariff, title in ((axes[0], "flat", "Flat tariff"), (axes[1], "tou", "Time-of-use tariff")):
        for design in ("D1", "D2", "D3"):
            sub_key = "-" if design in ("D1", "D3") else tariff
            submit = [g[(design, sub_key, "submit_gas", n)] for n in sizes]
            verify = [g[(design, tariff, "verify_gas", n)] for n in sizes]
            ax.plot(sizes, submit, marker="o", color=COLORS[design], label=f"{design} submit")
            ax.plot(sizes, verify, marker="s", linestyle="--", color=COLORS[design], label=f"{design} verify")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks(sizes, [str(n) for n in sizes])
        ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax.set_xlabel("Readings per period N")
        ax.set_title(title)
        ax.grid(True, which="major", linewidth=0.3)
    axes[0].set_ylabel("Gas (receipt gasUsed)")
    handles, labels = axes[1].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=6, frameon=False, fontsize=7, bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.1, 1, 1))
    fig.savefig(path, dpi=300)
    plt.close(fig)


def _box(ax, xy, w, h, text, color):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyBboxPatch(xy, w, h, boxstyle="round,pad=0.02", fc="white", ec=color, lw=1.2))
    ax.text(xy[0] + w / 2, xy[1] + h / 2, text, ha="center", va="center", fontsize=8)


def _arrow(ax, a, b, text, offset=(0, 0.04)):  # type: ignore[no-untyped-def]
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, lw=0.9, color="#333333"))
    ax.text((a[0] + b[0]) / 2 + offset[0], (a[1] + b[1]) / 2 + offset[1], text, ha="center", va="center", fontsize=7)


def fig1_flow(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.6, 2.7))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    _box(ax, (0.02, 0.62), 0.20, 0.28, "Meter\ncommits $m_i$, signs\n$C_i$ / aggregate / root", COLORS["D1"])
    _box(ax, (0.40, 0.62), 0.20, 0.28, "Household\nholds $(m_i, r_i)$\nopens $(M,R)$ or $(B,R)$", COLORS["D3"])
    _box(ax, (0.78, 0.62), 0.20, 0.28, "Utility (D0)\nchecks signatures\nand the opening", COLORS["D0"])
    _box(ax, (0.40, 0.08), 0.20, 0.28, "Chain (D1, D2, D3)\nstores and verifies;\nemits BillVerified", COLORS["D2"])
    _box(ax, (0.78, 0.08), 0.20, 0.28, "Public observer\nreads calldata,\nevents, storage", COLORS["D0"])
    _arrow(ax, (0.22, 0.80), (0.40, 0.80), "openings (local)")
    _arrow(ax, (0.22, 0.68), (0.40, 0.30), "signed commitments", offset=(-0.10, -0.04))
    _arrow(ax, (0.60, 0.80), (0.78, 0.80), "bill opening")
    _arrow(ax, (0.50, 0.62), (0.50, 0.36), "bill opening", offset=(0.07, 0.0))
    _arrow(ax, (0.86, 0.62), (0.62, 0.30), "tariff, meter key", offset=(0.12, 0.04))
    _arrow(ax, (0.60, 0.18), (0.78, 0.18), "read by anyone", offset=(0, 0.05))
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


OBSERVERS = ["Utility (D0)", "Chain observer: D1", "Chain observer: D2", "Chain observer: D3"]
ITEMS = [
    "Individual readings $m_i$",
    "Commitments $C_i$",
    "Reading count N",
    "Opened value (M or B)",
    "Aggregate blinding R",
    "Submission time",
    "Meter ID and sender",
]
# 2 = visible in the clear, 1 = visible but hiding (commitment), 0 = not visible. From design §7 and the contracts.
VISIBILITY = [
    [0, 1, 2, 2, 2, 2, 2],  # D0: utility receives the signed commitments (hiding) and the opening
    [0, 1, 2, 2, 2, 2, 2],  # D1: all commitments stored
    [0, 0, 2, 2, 2, 2, 2],  # D2: only the signed aggregate (n is a signed field in calldata)
    [0, 1, 2, 2, 2, 2, 2],  # D3: root stored; all commitments sent as calldata at verification
]


def fig3_disclosure(path: Path) -> None:
    from matplotlib.colors import ListedColormap

    fig, ax = plt.subplots(figsize=(6.6, 2.4))
    cmap = ListedColormap(["#ffffff", "#bdd7ee", "#1f4e79"])
    ax.imshow(VISIBILITY, cmap=cmap, vmin=0, vmax=2, aspect="auto")
    labels = {0: "hidden", 1: "seen, hiding", 2: "seen"}
    for r, row in enumerate(VISIBILITY):
        for c, v in enumerate(row):
            ax.text(c, r, labels[v], ha="center", va="center", fontsize=6.5, color="white" if v == 2 else "black")
    ax.set_xticks(range(len(ITEMS)), ITEMS, rotation=20, ha="right", fontsize=7)
    ax.set_yticks(range(len(OBSERVERS)), OBSERVERS, fontsize=7)
    ax.set_xticks([x - 0.5 for x in range(1, len(ITEMS))], minor=True)
    ax.set_yticks([y - 0.5 for y in range(1, len(OBSERVERS))], minor=True)
    ax.grid(which="minor", color="#999999", linewidth=0.4)
    ax.tick_params(which="minor", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=300)
    plt.close(fig)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build report figures")
    parser.add_argument("--out", type=Path, default=ROOT / "figures")
    parser.add_argument("--results-log", type=Path, default=ROOT / "results_log.csv")
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    fig1_flow(args.out / "fig1_protocol_flow.png")
    fig2_gas(args.results_log, args.out / "fig2_gas_vs_n.png")
    fig3_disclosure(args.out / "fig3_disclosure.png")
    print(f"wrote 3 figures to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
