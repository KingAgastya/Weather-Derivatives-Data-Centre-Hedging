"""Figures for the mid-project review, drawn only from saved result tables.

fig_esif_contest: test variance reduction with 90 % intervals for every ESIF candidate.
fig_chiller_layers: how variance reduction falls as realism is added (simulated plants).
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from wxhedge.paths import FIGURES as FIG, RESULTS as RES

BLUE, ORANGE = "#257de0", "#f47230"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.size": 9,
        "text.color": INK,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK,
        "axes.edgecolor": AXIS,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlesize": 10,
        "savefig.dpi": 200,
        "savefig.bbox": "tight",
    }
)


def save(fig, name: str) -> None:
    for ext in ("pdf", "png"):
        fig.savefig(FIG / f"{name}.{ext}")
    plt.close(fig)


def esif_contest() -> None:
    d = pd.read_csv(RES / "contest" / "contest_results.csv")
    d["label"] = d["name"].where(d["index"] != "BASKET", "LASSO basket")
    d = d.sort_values("vr_test").reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(7.2, 6.4))
    for y, r in d.iterrows():
        c = ORANGE if r["index"] in ("A01_cdd_avg", "BASKET") else BLUE
        ax.plot([100 * r.vr_test_lo90, 100 * r.vr_test_hi90], [y, y], color=c, lw=2, alpha=0.45)
        ax.plot(100 * r.vr_test, y, "o", color=c, ms=6, mec="white", mew=1)
    ax.axvline(0, color=INK2, lw=1)
    ax.set_yticks(range(len(d)), d["label"])
    for t, i in zip(ax.get_yticklabels(), d["index"]):
        if i in ("A01_cdd_avg", "BASKET"):
            t.set_fontweight("bold")
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Variance reduction, test period (%), with 90 % interval\n(left of zero: the hedge adds risk)")
    ax.set_title("Every interval includes zero")
    save(fig, "fig_esif_contest")


def chiller_layers() -> None:
    layers = pd.read_csv(RES / "chiller" / "diagnostics_layers.csv")
    con = pd.read_csv(RES / "chiller" / "contest.csv")
    # index family chosen by plant physics, not by test results
    cases = [("Miami", "water", "wet"), ("Miami", "air", "dry"), ("Denver", "water", "wet"), ("Denver", "air", "dry")]
    names = {"water": "water-cooled", "air": "air-cooled"}
    fam = {"wet": "best wet-bulb index", "dry": "best dry-bulb index"}
    steps = [
        "Idealised: steady computing load,\nsame airport, energy cost only",
        "+ realistic computing load\nand a separate airport",
        "+ peak-demand charge",
        "+ ESIF-sized operating noise",
    ]
    fig, axes = plt.subplots(2, 2, figsize=(8.4, 5.8), sharex=True, sharey=True)
    for ax, (site, plant, f) in zip(axes.flat, cases):
        lay = layers.query("site==@site and plant==@plant and IT=='constant' and weather=='airport'")
        idx = f"BEST_{f.upper()}"
        sel = con.query("site==@site and plant==@plant and index==@idx").set_index(["cost", "noise"])["vr_test"]
        v = [lay[f"{f}_test"].iloc[0], sel["energy", "0x"], sel["total", "0x"], sel["total", "1x"]]
        v = [100 * x for x in v]
        ax.barh(range(4), v, color=BLUE, height=0.55)
        for y, x in enumerate(v):
            ax.annotate(f"{x:.0f} %".replace("-", "−"), (max(x, 0), y), xytext=(4, 0), textcoords="offset points", va="center")
        ax.axvline(0, color=INK2, lw=1)
        ax.set_yticks(range(4), steps)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="x", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
        ax.set_xlim(-8, 100)
        ax.set_title(f"{site}, {names[plant]}\n({fam[f]})", fontsize=9)
    axes[0, 0].invert_yaxis()
    for ax in axes[1]:
        ax.set_xlabel("Variance reduction, test (%)")
    fig.text(0.01, -0.02, "Simulated plants. The first bar uses one run with constant load; the others are the 20-draw frozen study.",
             fontsize=7.5, color=INK2)
    fig.tight_layout()
    save(fig, "fig_chiller_layers")


if __name__ == "__main__":
    esif_contest()
    chiller_layers()
