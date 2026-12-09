"""
Stage E: exploratory figures for the ESIF data (descriptive; full sample).

Usage:  python scripts/08_eda_figures.py
Outputs: figures/fig_esif_timeline.{png,pdf}, figures/fig_esif_response.{png,pdf},
         results/eda/response_bins.csv, results/eda/within_month_response.csv

No index, threshold or parameter is chosen from these figures (selection rules are
frozen in docs/index_candidates.md and use the training window only).
Palette: validated categorical slots 1-3 (dataviz reference palette, light mode).
"""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from wxhedge.data.esif import REGIME_LABELS, REGIME_STARTS
from wxhedge.paths import DATA_PROCESSED, FIGURES, RESULTS

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SLOTS = ["#257de0", "#f47230", "#00b894"]  # validated order; contrast WARN -> direct labels
COMP = [
    ("cooling_kw", "Cooling (outdoor fans, trace heaters)"),
    ("pump_kw", "Pumps"),
    ("hvac_kw", "HVAC (fan walls, make-up air)"),
    ("overhead_kw", "Total overhead"),
]

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.size": 9,
        "axes.edgecolor": AXIS,
        "axes.labelcolor": INK2,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlesize": 9.5,
        "axes.titlecolor": INK,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
    }
)


def save(fig, name):
    FIGURES.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(FIGURES / f"{name}.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def timeline(e):
    m = e[["it_power_kw"] + [c for c, _ in COMP]].copy()
    m.index = m.index.tz_localize(None)
    mm = m.resample("MS").median()
    cnt = m["it_power_kw"].resample("MS").count()
    mm[cnt < 24 * 7] = np.nan  # months with < 1 week of data are not shown
    panels = [("it_power_kw", "IT load")] + COMP
    fig, axes = plt.subplots(len(panels), 1, figsize=(7.2, 8.6), sharex=True)
    for ax, (c, title) in zip(axes, panels):
        ax.plot(mm.index, mm[c], color=SLOTS[0], lw=1.6)
        ax.set_title(f"{title}, monthly median (kW)")
        ax.set_ylim(bottom=0)
        for r, t in REGIME_STARTS.items():
            if r == "R1":
                continue
            ax.axvline(pd.Timestamp(t), color=AXIS, lw=0.9, ls="--")
    for r, t in REGIME_STARTS.items():
        x = pd.Timestamp(max(t, "2016-06-12"))
        axes[0].annotate(r, (x, 1.0), xycoords=("data", "axes fraction"), xytext=(2, -2),
                         textcoords="offset points", va="top", fontsize=8, color=INK2)
    fig.text(0.01, -0.01, "Source: NLR ESIF (CC BY), hourly aggregation by a third party; months with < 1 week of data omitted. "
             "Dashed lines: operating-regime changes.", fontsize=7, color=INK2)
    fig.tight_layout()
    save(fig, "fig_esif_timeline")


def response(e):
    x = e[~e["esif_wx_suspect"]].copy()
    bins = np.arange(-25, 41, 5)
    x["tbin"] = pd.cut(x["esif_temp_c"], bins)
    show = ["R1", "R4", "R5"]
    rows = []
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 5.6))
    for ax, (c, title) in zip(axes.ravel(), COMP):
        for i, r in enumerate(show):
            g = x[x["regime"] == r].groupby("tbin", observed=True)[c].agg(["median", "size"])
            g = g[g["size"] >= 50]
            mid = [iv.mid for iv in g.index]
            ax.plot(mid, g["median"], color=SLOTS[i], lw=2, marker="o", ms=3.5)
            ax.annotate(r, (mid[-1], g["median"].iloc[-1]), xytext=(4, 0), textcoords="offset points",
                        va="center", fontsize=8, color=INK)
            rows += [dict(component=c, regime=r, bin_mid=m_, median_kw=v, hours=n)
                     for m_, v, n in zip(mid, g["median"], g["size"])]
        ax.set_title(title)
        ax.set_xlabel("On-site outdoor temperature (°C)")
        ax.set_ylabel("Median power (kW)")
        ax.set_xlim(-25, 44)
    handles = [plt.Line2D([], [], color=SLOTS[i], lw=2) for i in range(len(show))]
    fig.legend(handles, [REGIME_LABELS[r] for r in show], loc="lower center", ncol=1, frameon=False,
               fontsize=8, bbox_to_anchor=(0.5, -0.1))
    fig.text(0.01, -0.13, "Cross-season medians by 5 °C bin (≥ 50 hours per point); includes seasonal control schedules, "
             "not only weather responses. Sensor-fault hours excluded.", fontsize=7, color=INK2)
    fig.tight_layout()
    save(fig, "fig_esif_response")
    out = RESULTS / "eda"
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out / "response_bins.csv", index=False)


def within_month(e):
    """Within-month (month fixed effects) daily response; see research_log 2026-12-09."""
    x = e[~e["esif_wx_suspect"]].copy()
    x.index = x.index.tz_localize(None)
    cols = ["cooling_kw", "pump_kw", "hvac_kw", "overhead_kw", "it_power_kw", "esif_temp_c"]
    d = x.groupby([pd.Grouper(freq="D"), "regime"])[cols].mean().dropna().reset_index("regime")
    d["month"] = d.index.to_period("M").astype(str)
    rows = []
    for r in ["R1", "R4", "R5"]:
        g = d[d["regime"] == r]
        M = pd.get_dummies(g["month"]).to_numpy(float)
        T = g["esif_temp_c"].to_numpy()
        H = np.column_stack([np.minimum(T - 5, 0), np.maximum(T - 15, 0), np.maximum(T - 22, 0)])
        X = np.column_stack([M, H, g["it_power_kw"].to_numpy() / 1000])
        for c in ["cooling_kw", "pump_kw", "hvac_kw", "overhead_kw"]:
            b, *_ = np.linalg.lstsq(X, g[c].to_numpy(), rcond=None)
            h = b[M.shape[1] : M.shape[1] + 3]
            rows.append(dict(regime=r, component=c, days=len(g),
                             day30_vs_day15_kw=round(h[1] * 15 + h[2] * 8, 2),
                             day0_vs_day5_kw=round(h[0] * -5, 2)))
    t = pd.DataFrame(rows)
    t.to_csv(RESULTS / "eda" / "within_month_response.csv", index=False)
    print(t.to_string(index=False))


def main():
    e = pd.read_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")
    timeline(e)
    response(e)
    within_month(e)
    print("figures written to", FIGURES)


if __name__ == "__main__":
    main()
