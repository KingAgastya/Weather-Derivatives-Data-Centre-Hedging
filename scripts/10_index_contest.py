"""Step 4: index contest (protocol: docs/index_candidates.md + research log 2026-12-09).

1. Fix rule-based parameters on the training window (A08 climatology, A09 physics).
2. For grid parameters, choose the value with the best *training* in-sample VR.
3. Evaluate every candidate on the test window with frozen coefficients; bootstrap CIs.
4. LASSO basket selected on training (leave-one-year-out CV), evaluated on test.
5. Robustness: month dummies, energy-only cost, >=25-day months, block bootstrap,
   leave-one-year-out across all of R1.

Outputs: results/contest/*.csv
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from wxhedge.data.noaa import load_ghcnd_other
from wxhedge.data.sources import SETTLEMENT_STATION
from wxhedge.exposure import TRAIN_END, TRAIN_START, local_standard_naive
from wxhedge.features.indices import CANDIDATES, compute_monthly_indices, default_params, to_local_standard
from wxhedge.hedging import (
    bootstrap_indices,
    bootstrap_vr,
    climatology_anomaly,
    fit_hedge,
    lasso_select,
    seasonal_design,
    variance_reduction,
)
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

OUT = RESULTS / "contest"
CLIM_START, CLIM_END = "1995-01", "2019-12"
N_BOOT = 2000
SPEC = {c.id: c for c in CANDIDATES}

GRIDS = {  # parameter(s) -> (values, indices affected); research log 2026-12-09
    "tmax_base_c": ([26, 28, 30, 32, 34], ["A02_cdd_max"]),
    "tmin_base_c": ([8, 10, 12, 14, 16], ["A03_warm_nights"]),
    "cdh_base_c": ([14, 18, 22, 26, 30], ["A04_cdh"]),
    "hot_day_tmax_c": ([29.0, 30.5, 32.2, 34.0, 35.5], ["A06_hot_days", "A07_longest_hot_run"]),
    "wbdd_base_c": ([6, 8, 10, 12, 14], ["B12_wbdd"]),
    "wbdh_base_c": ([8, 10, 12, 15, 18], ["B13_wbdh"]),
    "dpdd_base_c": ([0, 4, 7, 10, 13], ["B15_dpdd"]),
    "calm_wind_ms": ([0.5, 1.0, 1.5, 2.0, 3.0], ["C18_calm_hours"]),
    "freeze_c": ([-20, -15, -10, -5, 0], ["C20_freeze_hours"]),
}
GRID_2D = {("dryhot_t_c", "dryhot_rh_pct"): (list(itertools.product([24, 27, 30], [15, 20, 30])), ["B17_dry_hot_hours"])}
EXCLUDE_FROM_BASKET = {"C21_snowfall"}  # summer SNOW unreported (log)


# ---------------------------------------------------------------------------
# Rule-based parameters (training window only)
# ---------------------------------------------------------------------------


def a08_threshold(daily: pd.DataFrame) -> float:
    d = daily[(daily.index >= TRAIN_START) & (daily.index <= TRAIN_END) & daily.index.month.isin([6, 7, 8, 9])]
    return float(np.nanpercentile(d["tmax_c"], 95))


def a09_switch(esif: pd.DataFrame) -> tuple[float, float, pd.DataFrame]:
    """Breakpoint of daily cooling_kw vs on-site temperature (R1 training days >= 5 C)."""
    h = esif[(esif["regime"] == "R1") & ~esif["esif_wx_suspect"]].copy()
    h["day"] = local_standard_naive(h.index).normalize()
    h = h[(h["day"] >= TRAIN_START) & (h["day"] <= TRAIN_END)]
    g = h.groupby("day").agg(n=("cooling_kw", "count"), cool=("cooling_kw", "mean"),
                             t=("esif_temp_c", "mean"), dt=("den_temp_c", "mean"))
    g = g[(g["n"] >= 20) & (g["t"] >= 5)].dropna()
    rows = []
    for k in range(8, 25):
        X = np.column_stack([np.ones(len(g)), g["t"], np.maximum(g["t"] - k, 0)])
        beta, *_ = np.linalg.lstsq(X, g["cool"].to_numpy(), rcond=None)
        rows.append({"k_c": k, "sse": float(np.sum((g["cool"] - X @ beta) ** 2)), "slope_below": beta[1],
                     "slope_above": beta[1] + beta[2]})
    tab = pd.DataFrame(rows)
    k = float(tab.loc[tab["sse"].idxmin(), "k_c"])
    hh = h.dropna(subset=["esif_temp_c", "den_temp_c"])
    offset = float((hh["esif_temp_c"] - hh["den_temp_c"]).mean())
    return k, offset, tab


# ---------------------------------------------------------------------------
# Index variants
# ---------------------------------------------------------------------------


def build_variants(daily, hourly, base_params) -> tuple[pd.DataFrame, dict]:
    """All index columns; grid variants named 'ID@value'. Returns (frame, {variant: (id, params)})."""
    base = compute_monthly_indices(daily, hourly, base_params)
    cols, meta = {}, {}
    gridded = {i for _, ids in GRIDS.values() for i in ids} | {i for _, ids in GRID_2D.values() for i in ids}
    for c in base:
        if c not in gridded:
            cols[c] = base[c]
            meta[c] = (c, "fixed/rule")
    for p, (vals, ids) in GRIDS.items():
        for v in vals:
            r = compute_monthly_indices(daily, hourly, base_params | {p: v})
            for i in ids:
                cols[f"{i}@{v}"] = r[i]
                meta[f"{i}@{v}"] = (i, f"{p}={v}")
    for ps, (vals, ids) in GRID_2D.items():
        for v in vals:
            r = compute_monthly_indices(daily, hourly, base_params | dict(zip(ps, v)))
            for i in ids:
                name = f"{i}@{v[0]}/{v[1]}"
                cols[name] = r[i]
                meta[name] = (i, ", ".join(f"{a}={b}" for a, b in zip(ps, v)))
    out = pd.DataFrame(cols)
    return out[out.index >= pd.Period("1995-01", "M")], meta


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------


def design(m: pd.DataFrame, kind: str) -> pd.DataFrame:
    b = seasonal_design(m.index, kind)
    b["it_mw"] = m["it_mw"].to_numpy()
    return b


def evaluate(train, test, anom, cols, ycol, kind, resamples):
    """Fit on train, evaluate on test. Returns dict and (e0, e1) on test."""
    tr = train.dropna(subset=[ycol]).index.intersection(anom[cols].dropna().index)
    te = test.dropna(subset=[ycol]).index.intersection(anom[cols].dropna().index)
    fit = fit_hedge(design(train.loc[tr], kind), anom.loc[tr, cols], train.loc[tr, ycol])
    e0, e1 = fit.residuals(design(test.loc[te], kind), anom.loc[te, cols], test.loc[te, ycol])
    res = {
        "n_train": len(tr), "n_test": len(te), "vr_train": fit.vr_train,
        "vr_test": variance_reduction(e0, e1), "vr_test_mse": variance_reduction(e0, e1, centred=False),
        "sd_unhedged_test": float(np.std(e0, ddof=1)), "sd_hedged_test": float(np.std(e1, ddof=1)),
    }
    if resamples is not None and len(te) == resamples.shape[1]:
        bv = bootstrap_vr(e0, e1, resamples)
        res["vr_test_lo90"], res["vr_test_hi90"] = np.percentile(bv, [5, 95])
    return res, fit, te, e0, e1


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # --- data
    expo = pd.read_parquet(DATA_PROCESSED / "exposure_monthly.parquet")
    expo.index = pd.PeriodIndex(expo.index, freq="M")
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{SETTLEMENT_STATION}_daily.parquet")
    daily = daily.join(load_ghcnd_other(RAW_NOAA / f"ghcnd_ncei_{SETTLEMENT_STATION}.csv"), how="left")
    hourly = to_local_standard(pd.read_parquet(DATA_PROCESSED / f"ghcnh_{SETTLEMENT_STATION}_hourly.parquet"))
    esif = pd.read_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")

    # --- rule-based parameters
    params = default_params()
    params["heatwave_tmax_c"] = round(a08_threshold(daily), 1)
    k, offset, a09tab = a09_switch(esif)
    params["switch_temp_c"] = round(k - offset, 1)
    a09tab.to_csv(OUT / "a09_breakpoint_search.csv", index=False, float_format="%.3f")
    print(f"A08 heatwave threshold (train Jun-Sep Tmax p95): {params['heatwave_tmax_c']} C")
    print(f"A09 switch-over: on-site {k:.0f} C, ESIF-Denver offset {offset:+.2f} C -> Denver {params['switch_temp_c']} C")

    # --- indices and anomalies
    variants, meta = build_variants(daily, hourly, params)
    variants = variants.drop(columns=[c for c in variants if variants[c].dropna().empty])
    anom = climatology_anomaly(variants, CLIM_START, CLIM_END)

    train = expo[(expo["sample"] == "train")]
    test = expo[(expo["sample"] == "test")]
    print(f"\ntrain months {len(train)}, test months {len(test)}")
    miss = anom.reindex(train.index.union(test.index)).isna().sum()
    if miss.any():
        print("index months missing in train/test:", miss[miss > 0].to_dict())

    resamples = bootstrap_indices(len(test), N_BOOT, block=1, seed=20261209)

    # --- 1. grid selection on training VR
    rows = []
    for v in variants:
        res, fit, *_ = evaluate(train, test, anom, [v], "total_cost", "harmonic", None)
        rows.append({"variant": v, "index": meta[v][0], "param": meta[v][1],
                     "vr_train": res["vr_train"], "n_train": res["n_train"]})
    grid = pd.DataFrame(rows)
    grid.to_csv(OUT / "grid_training_vr.csv", index=False, float_format="%.4f")
    chosen = grid.loc[grid.groupby("index")["vr_train"].idxmax()].set_index("index")
    chosen = chosen.reindex([c.id for c in CANDIDATES if c.id in chosen.index])

    # --- 2. test evaluation of every candidate (chosen parameter)
    full = test.dropna(subset=["total_cost"]).index
    paired_ok = anom.loc[full].notna()
    base_A01 = evaluate(train, test, anom, ["A01_cdd_avg"], "total_cost", "harmonic", None)
    _, _, te_a, e0_a, e1_a = base_A01
    rows = []
    for idx_id, r in chosen.iterrows():
        v = r["variant"]
        res, fit, te, e0, e1 = evaluate(train, test, anom, [v], "total_cost", "harmonic", resamples)
        row = {"index": idx_id, "name": SPEC[idx_id].name, "unit": SPEC[idx_id].unit, "param": r["param"], **res,
               "hedge_ratio_per_unit": fit.hedge_ratios[v],
               "hedge_ratio_per_unit_per_mw": fit.hedge_ratios[v] / train["it_mw"].mean()}
        if idx_id != "A01_cdd_avg" and len(te) == len(te_a) and (te == te_a).all():
            b_i = bootstrap_vr(e0, e1, resamples)
            b_a = bootstrap_vr(e0_a, e1_a, resamples)
            row["p_beats_A01"] = float(np.mean(b_i > b_a))
        rows.append(row)
    single = pd.DataFrame(rows)

    # --- 3. LASSO basket on training
    elig = [r["variant"] for i, r in chosen.iterrows()
            if i not in EXCLUDE_FROM_BASKET and anom.loc[train.index, r["variant"]].notna().all()
            and anom.loc[test.index, r["variant"]].notna().all()]
    # drop columns with no training variation (e.g. never-triggered counts)
    elig = [v for v in elig if anom.loc[train.index, v].std() > 0]
    tr = train.dropna(subset=["total_cost"])
    sel, lam, cvtab = lasso_select(design(tr, "harmonic"), anom.loc[tr.index, elig], tr["total_cost"],
                                   groups=np.asarray(tr.index.year))
    cvtab.to_csv(OUT / "lasso_cv.csv", index=False)
    print(f"\nLASSO eligible: {len(elig)}; selected: {sel}")
    basket_rows = []
    if sel:
        res, fit, te, e0, e1 = evaluate(train, test, anom, sel, "total_cost", "harmonic", resamples)
        row = {"index": "BASKET", "name": " + ".join(sel), "unit": "", "param": f"lambda={lam:.3g}", **res}
        if (te == te_a).all():
            row["p_beats_A01"] = float(np.mean(bootstrap_vr(e0, e1, resamples) > bootstrap_vr(e0_a, e1_a, resamples)))
        basket_rows.append(row)
        pd.DataFrame({"hedge_ratio_per_unit": fit.hedge_ratios,
                      "per_mw": fit.hedge_ratios / train["it_mw"].mean()}).to_csv(OUT / "basket_hedge_ratios.csv")
    results = pd.concat([single, pd.DataFrame(basket_rows)], ignore_index=True)
    results.to_csv(OUT / "contest_results.csv", index=False, float_format="%.4f")

    # --- 4. robustness for every candidate + basket
    test25 = test[test["n_days_ge_robust"]]
    train25 = train[train["n_days_ge_robust"]]
    rob = []
    variants_eval = [(i, [r["variant"]]) for i, r in chosen.iterrows()] + ([("BASKET", sel)] if sel else [])
    for label, cols in variants_eval:
        r = {"index": label}
        r["vr_test_dummies"] = evaluate(train, test, anom, cols, "total_cost", "dummies", None)[0]["vr_test"]
        r["vr_test_energy_only"] = evaluate(train, test, anom, cols, "energy_cost", "harmonic", None)[0]["vr_test"]
        r["vr_test_ge25days"] = evaluate(train25, test25, anom, cols, "total_cost", "harmonic", None)[0]["vr_test"]
        res, _, te, e0, e1 = evaluate(train, test, anom, cols, "total_cost", "harmonic", None)
        rb = bootstrap_indices(len(te), N_BOOT, block=3, seed=7)
        r["vr_test_lo90_block3"], r["vr_test_hi90_block3"] = np.percentile(bootstrap_vr(e0, e1, rb), [5, 95])
        # leave-one-year-out over all R1 (train + test)
        allr1 = pd.concat([train, test])
        e0s, e1s = [], []
        for yr in np.unique(allr1.index.year):
            a, b = allr1[allr1.index.year != yr], allr1[allr1.index.year == yr]
            _, _, _, x0, x1 = evaluate(a, b, anom, cols, "total_cost", "harmonic", None)
            e0s.append(x0), e1s.append(x1)
        r["vr_loyo"] = variance_reduction(np.concatenate(e0s), np.concatenate(e1s))
        rob.append(r)
    rob = pd.DataFrame(rob)
    rob.to_csv(OUT / "contest_robustness.csv", index=False, float_format="%.4f")

    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.max_colwidth", 40):
        show = ["index", "param", "n_train", "n_test", "vr_train", "vr_test", "vr_test_lo90", "vr_test_hi90",
                "p_beats_A01", "hedge_ratio_per_unit"]
        print("\n", results[show].round(3).to_string(index=False))
        print("\n", rob.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
