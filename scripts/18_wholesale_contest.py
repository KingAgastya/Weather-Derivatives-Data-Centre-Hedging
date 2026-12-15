"""Part B: weather hedge of a constant 1 MW load at Houston Hub prices.

Spec: docs/wholesale_design.md, Amendment 1 (frozen 2026-12-15). Prices OBSERVED (third party, day-ahead);
facility hypothetical. Outputs in results/wholesale/: main.csv, predictions.csv, loyo.csv, candidates.csv.
Monthly costs are written to data/processed/ (not committed: derived from third-party data).

Usage: python scripts/18_wholesale_contest.py
"""

import glob
import importlib.util

import numpy as np
import pandas as pd

from wxhedge.features.indices import compute_monthly_indices
from wxhedge.hedging import bootstrap_indices, bootstrap_vr, fit_hedge, lasso_select, variance_reduction
from wxhedge.paths import DATA_PROCESSED, DATA_RAW, RESULTS, ROOT
from wxhedge.wholesale import (
    SEASONS, TZ, hourly_from_local_hour_ending, monthly_cost, season_design, season_hedge, to_hourly_mean,
    trailing_anomaly, worst_months_mean)

OUT = RESULTS / "wholesale"
TRAIN_END, TEST_START, TEST_END = "2018-12", "2019-01", "2026-04"
FEB21 = pd.Period("2021-02", "M")
N_BOOT, BLOCK = 2000, 5
STATIONS = {"Houston": "USW00012960", "Dallas": "USW00003927"}
B2_DOLLARS = 23.0  # Part A: CDD, Miami water-cooled, no noise
FULL = pd.period_range("1995-01", TEST_END, freq="M")


def da_cost() -> pd.DataFrame:
    h = pd.read_csv(DATA_RAW / "ercot" / "hf" / "adenny2_ERCOT_AUS_HOU_merged.csv", low_memory=False)
    # The file crosses two price rows with two ancillary-service rows on autumn clock-change days:
    # duplicates are judged on the columns used here.
    h = h.loc[h["Region"] == "HB_HOUSTON", ["Date", "Hour", "Settlement Point Price"]].drop_duplicates()
    s = hourly_from_local_hour_ending(h["Date"], h["Hour"], h["Settlement Point Price"])
    return monthly_cost(s)


def rt_cost() -> pd.DataFrame:
    d = pd.concat([pd.read_csv(f, skiprows=3) for f in sorted(glob.glob(str(DATA_RAW / "ercot" / "eia" / "*rt_15min*")))])
    beg = pd.to_datetime(d["UTC Timestamp (Interval Ending)"]).dt.tz_localize("UTC") - pd.Timedelta(minutes=15)
    s = pd.Series(d["Houston LMP"].to_numpy(float), index=pd.DatetimeIndex(beg))
    return monthly_cost(to_hourly_mean(s))


def gas_prev() -> pd.Series:
    g = pd.read_csv(DATA_RAW / "eia" / "fred_MHHNGSP.csv", parse_dates=["observation_date"])
    g = pd.Series(g["MHHNGSP"].to_numpy(float), index=g["observation_date"].dt.to_period("M"))
    return g.shift(1, freq="M").reindex(FULL)


def degree_days(sid: str) -> pd.DataFrame:
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
    m = compute_monthly_indices(daily, None)[["A01_cdd_avg", "C19_hdd"]].reindex(FULL)
    return m


def summary(e0, e1, label: dict, seed: int) -> dict:
    n = len(e0)
    b = bootstrap_vr(e0, e1, bootstrap_indices(n, N_BOOT, seed=seed))
    bb = bootstrap_vr(e0, e1, bootstrap_indices(n, N_BOOT, block=BLOCK, seed=seed))
    sd0, sd1 = np.std(e0, ddof=1), np.std(e1, ddof=1)
    return label | {"n_test": n, "vr_test": variance_reduction(e0, e1), "lo90": np.percentile(b, 5),
                    "hi90": np.percentile(b, 95), "lo90_block": np.percentile(bb, 5), "hi90_block": np.percentile(bb, 95),
                    "sd_unhedged": sd0, "sd_hedged": sd1, "sd_reduction": sd0 - sd1,
                    "worst10_unhedged": worst_months_mean(e0), "worst10_hedged": worst_months_mean(e1)}


def useful(r: dict) -> bool:
    return r["vr_test"] >= 0.5 and r["lo90"] > 0.25


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    da = da_cost().reindex(FULL)
    da.to_csv(DATA_PROCESSED / "wholesale_houston_da_monthly.csv")
    y = da["cost"]
    gas = gas_prev()
    dd = {c: degree_days(s) for c, s in STATIONS.items()}
    idx = {"summer": "A01_cdd_avg", "winter": "C19_hdd"}
    anom = {s: trailing_anomaly(dd["Houston"][c]) for s, c in idx.items()}
    print("months with cost:", int(y[:TEST_END].notna().sum()), "first", y.first_valid_index(),
          "| missing in 2012-2026:", [str(p) for p in y["2012-01":TEST_END].index[y["2012-01":TEST_END].isna()]])

    rows, resid, fits = [], {}, {}
    for season, col in idx.items():
        fit, e0, e1 = season_hedge(y, anom[season].to_frame(col), gas, season, TRAIN_END, TEST_START)
        fits[season] = fit
        resid[season] = (e0, e1)
        print(f"{season}: train {fit.n_train} months, test {len(e0)}, hedge ratio {fit.hedge_ratios.iloc[0]:.1f} $/index point")
        for feb in ("with", "without"):
            k = e0.index != FEB21 if feb == "without" else np.ones(len(e0), bool)
            rows.append(summary(e0[k].to_numpy(), e1[k].to_numpy(),
                                {"variant": "headline", "season": season, "index": col, "feb2021": feb,
                                 "hedge_ratio": fit.hedge_ratios.iloc[0], "vr_train": fit.vr_train, "n_train": fit.n_train}, 1))
    for feb in ("with", "without"):
        e0 = pd.concat([resid[s][0] for s in idx])
        e1 = pd.concat([resid[s][1] for s in idx])
        k = e0.index != FEB21 if feb == "without" else np.ones(len(e0), bool)
        rows.append(summary(e0[k].to_numpy(), e1[k].to_numpy(),
                            {"variant": "headline", "season": "year-round", "index": "CDD+HDD", "feb2021": feb}, 1))

    # S1: real-time cost, coefficients trained on day-ahead
    rt = rt_cost().reindex(FULL)["cost"]
    for season, col in idx.items():
        t = pd.concat([rt.rename("y"), gas.rename("gas"), anom[season].rename(col)], axis=1)["2020-01":"2025-02"].dropna()
        t = t[t.index.month.isin(SEASONS[season])]
        e0, e1 = fits[season].residuals(season_design(t.index, t["gas"]), t[[col]], t["y"])
        k = t.index != FEB21
        for feb, m in (("with", np.ones(len(t), bool)), ("without", k)):
            rows.append(summary(e0[m], e1[m], {"variant": "S1 real-time (EIA)", "season": season, "index": col, "feb2021": feb}, 2))

    # S2: two-city average index
    for season, col in idx.items():
        a = trailing_anomaly((dd["Houston"][col] + dd["Dallas"][col]) / 2).to_frame(col)
        fit, e0, e1 = season_hedge(y, a, gas, season, TRAIN_END, TEST_START)
        for feb in ("with", "without"):
            k = e0.index != FEB21 if feb == "without" else np.ones(len(e0), bool)
            rows.append(summary(e0[k].to_numpy(), e1[k].to_numpy(), {"variant": "S2 Dallas+Houston index", "season": season,
                                "index": col, "feb2021": feb, "hedge_ratio": fit.hedge_ratios.iloc[0]}, 3))

    # S3: CDD call above normal + 0.5 training SD (summer)
    a = anom["summer"]
    tr = a[:TRAIN_END]
    sd = tr[tr.index.month.isin(SEASONS["summer"])].std()
    call = (a - 0.5 * sd).clip(lower=0).to_frame("cdd_call")
    fit, e0, e1 = season_hedge(y, call, gas, "summer", TRAIN_END, TEST_START)
    rows.append(summary(e0.to_numpy(), e1.to_numpy(), {"variant": "S3 CDD call", "season": "summer", "index": "cdd_call",
                        "feb2021": "with", "hedge_ratio": fit.hedge_ratios.iloc[0], "strike_anomaly": 0.5 * sd}, 4))

    # S4: yearly re-estimation
    for season, col in idx.items():
        parts = []
        for yr in range(int(TEST_START[:4]), int(TEST_END[:4]) + 1):
            _, e0, e1 = season_hedge(y[:f"{yr}-12"], anom[season].to_frame(col), gas, season, f"{yr - 1}-12", f"{yr}-01")
            parts.append(pd.DataFrame({"e0": e0, "e1": e1}))
        p = pd.concat(parts)
        for feb in ("with", "without"):
            q = p[p.index != FEB21] if feb == "without" else p
            rows.append(summary(q["e0"].to_numpy(), q["e1"].to_numpy(),
                                {"variant": "S4 yearly re-estimation", "season": season, "index": col, "feb2021": feb}, 5))

    res = pd.DataFrame(rows)
    res.to_csv(OUT / "main.csv", index=False, float_format="%.4f")

    # leave one test year out (summer headline)
    e0, e1 = resid["summer"]
    loyo = [{"left_out": yr, "vr_test": variance_reduction(e0[e0.index.year != yr].to_numpy(), e1[e1.index.year != yr].to_numpy())}
            for yr in sorted(set(e0.index.year))]
    pd.DataFrame(loyo).to_csv(OUT / "loyo.csv", index=False, float_format="%.4f")

    # predictions
    H = res[res.variant == "headline"].set_index(["season", "feb2021"])
    s, ww, wo = H.loc[("summer", "with")], H.loc[("winter", "with")], H.loc[("winter", "without")]
    b5 = ("no winter benefit to test" if ww.lo90 <= 0 else
          "supported" if wo.lo90 <= 0 else "not supported")
    pred = pd.DataFrame([
        {"prediction": "B1 summer CDD lowers risk (lower 90% limit > 0)", "verdict": "supported" if s.lo90 > 0 else "not supported",
         "evidence": f"VR {s.vr_test:.3f} [{s.lo90:.3f}, {s.hi90:.3f}]"},
        {"prediction": f"B2 summer SD reduction > ${B2_DOLLARS:.0f} per MW", "verdict": "supported" if s.sd_reduction > B2_DOLLARS else "not supported",
         "evidence": f"SD ${s.sd_unhedged:,.0f} -> ${s.sd_hedged:,.0f}"},
        {"prediction": "B5 winter HDD benefit depends on Feb 2021", "verdict": b5,
         "evidence": f"with {ww.vr_test:.3f} [{ww.lo90:.3f}, {ww.hi90:.3f}]; without {wo.vr_test:.3f} [{wo.lo90:.3f}, {wo.hi90:.3f}]"},
        {"prediction": "Useful (VR >= 0.5, lower limit > 0.25), any headline row", "verdict": str(int(sum(useful(r) for _, r in res[res.variant == "headline"].iterrows()))) + " rows",
         "evidence": ""},
    ])
    pred.to_csv(OUT / "predictions.csv", index=False)

    # S5: full candidate list and basket (summer), Part A threshold rules on Part B training years
    spec = importlib.util.spec_from_file_location("c14", ROOT / "scripts" / "14_chiller_contest.py")
    c = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(c)
    c.TRAIN = ("2012-01", TRAIN_END)
    V, meta = c.variants(STATIONS["Houston"], -6)
    A = V.reindex(FULL).apply(trailing_anomaly)
    t = pd.concat([y.rename("y"), gas.rename("gas"), A], axis=1)
    t = t[t.index.month.isin(SEASONS["summer"]) & t["y"].notna() & t["gas"].notna()]
    trm, tem = t.index <= pd.Period(TRAIN_END, "M"), (t.index >= pd.Period(TEST_START, "M")) & (t.index <= pd.Period(TEST_END, "M"))
    X = season_design(t.index, t["gas"])
    keep = [v for v in A if t.loc[trm | tem, v].notna().all() and t.loc[trm, v].std() > 0]
    pick = {}
    for v in keep:
        f = fit_hedge(X[trm], t.loc[trm, [v]], t.loc[trm, "y"])
        if meta[v] not in pick or f.vr_train > pick[meta[v]][1].vr_train:
            pick[meta[v]] = ([v], f)
    sel, _, _ = lasso_select(X[trm], t.loc[trm, [p[0][0] for p in pick.values()]], t.loc[trm, "y"], np.asarray(t.index[trm].year), 20)
    if sel:
        pick["BASKET"] = (sel, fit_hedge(X[trm], t.loc[trm, sel], t.loc[trm, "y"]))
    cand = []
    for name, (cols, f) in pick.items():
        e0, e1 = f.residuals(X[tem], t.loc[tem, cols], t.loc[tem, "y"])
        cand.append(summary(e0, e1, {"index": name, "chosen": " + ".join(cols), "vr_train": f.vr_train}, 6))
    cand = pd.DataFrame(cand).sort_values("vr_train", ascending=False)
    cand.to_csv(OUT / "candidates.csv", index=False, float_format="%.4f")

    with pd.option_context("display.width", 250, "display.max_columns", 30, "display.max_colwidth", 40):
        cols = ["variant", "season", "index", "feb2021", "n_test", "vr_test", "lo90", "hi90", "lo90_block", "hi90_block",
                "sd_unhedged", "sd_hedged", "worst10_unhedged", "worst10_hedged", "hedge_ratio"]
        print(res[cols].round(3).to_string(index=False))
        print(pd.DataFrame(loyo).round(3).to_string(index=False))
        print(pred.to_string(index=False))
        print(cand[["index", "chosen", "vr_train", "vr_test", "lo90", "hi90", "n_test"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
