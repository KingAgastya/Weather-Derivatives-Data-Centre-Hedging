"""Pricing stage: detrended burn analysis and hedge results after cost (spec: docs/pricing_design.md, frozen 2026-12-15).

Fair strikes come from public NOAA records; the risk loading is ASSUMED (0 to 0.30 index SDs).
Outputs in results/pricing/: ex_ante.csv, realised_texas.csv, predictions.csv, contracts.csv

Usage: python scripts/19_pricing.py
"""

import importlib.util

import numpy as np
import pandas as pd

from wxhedge.features.indices import compute_monthly_indices
from wxhedge.paths import DATA_PROCESSED, RESULTS, ROOT
from wxhedge.wholesale import SEASONS, season_hedge, trailing_anomaly, worst_months_mean

OUT = RESULTS / "pricing"
LOADINGS = (0.0, 0.05, 0.10, 0.20, 0.30)
WINDOW, MIN_YEARS = 30, 20
CME_DOLLARS = 20.0


def monthly_index(sid: str) -> pd.DataFrame:
    """CDD and HDD by month; months with any missing day are NaN."""
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
    return compute_monthly_indices(daily, None)[["A01_cdd_avg", "C19_hdd"]]


def burn(x: pd.Series, p: pd.Period) -> tuple[float, float]:
    """(fair strike, SD) for month p from the previous WINDOW years of the same calendar month, detrended."""
    yrs = np.arange(p.year - WINDOW, p.year)
    v = x.reindex([pd.Period(year=y, month=p.month, freq="M") for y in yrs]).to_numpy(float)
    ok = ~np.isnan(v)
    if ok.sum() < MIN_YEARS:
        return np.nan, np.nan
    b = np.polyfit(yrs[ok], v[ok], 1)
    resid = v[ok] - np.polyval(b, yrs[ok])
    return float(np.polyval(b, p.year)), float(np.std(resid, ddof=2))


def burn_table(x: pd.Series, months: pd.PeriodIndex) -> pd.DataFrame:
    r = [burn(x, p) for p in months]
    return pd.DataFrame(r, index=months, columns=["k_fair", "sigma"])


def ex_ante_row(study, case, h, sd0, sd1, sig, months_per_year, extra=None) -> list[dict]:
    rows = []
    for lam in LOADINGS:
        cost_m = abs(h) * lam * sig  # expected monthly cost, $ per MW
        red = sd0 - sd1
        rows.append((extra or {}) | {
            "study": study, "case": case, "loading": lam, "hedge_ratio": h, "contracts_per_mw": h / CME_DOLLARS,
            "mean_sigma": sig, "exp_cost_month": cost_m, "exp_cost_year": cost_m * months_per_year,
            "sd_reduction_month": red, "cost_ratio": cost_m / red if red > 0 else np.nan})
    return rows


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    idx = {s: monthly_index(s) for s in ("USW00003017", "USW00012839", "USW00012960")}
    rows = []

    # Study 1: ESIF, Denver CDD, test 2020-01 to 2022-05
    e = pd.read_csv(RESULTS / "contest" / "contest_results.csv").set_index("index").loc["A01_cdd_avg"]
    m = pd.period_range("2020-01", "2022-05", freq="M")
    sig = burn_table(idx["USW00003017"]["A01_cdd_avg"], m)["sigma"].mean()
    per_mw = e["hedge_ratio_per_unit_per_mw"] / e["hedge_ratio_per_unit"]
    rows += ex_ante_row("1 ESIF", "CDD, Denver", e["hedge_ratio_per_unit_per_mw"], e["sd_unhedged_test"] * per_mw,
                        e["sd_hedged_test"] * per_mw, sig, 12)

    # Study 2: chiller plants, CDD at the settlement station, test 2018-2025
    c = pd.read_csv(RESULTS / "chiller" / "contest.csv")
    c = c[(c["index"] == "A01_cdd_avg") & (c["cost"] == "total") & c["noise"].isin(["0x", "1x"])]
    m = pd.period_range("2018-01", "2025-12", freq="M")
    sig = {"Denver": burn_table(idx["USW00003017"]["A01_cdd_avg"], m)["sigma"].mean(),
           "Miami": burn_table(idx["USW00012839"]["A01_cdd_avg"], m)["sigma"].mean()}
    for _, r in c.iterrows():
        rows += ex_ante_row("2 chiller", f"{r.site} {r.plant}, CDD", r.hedge_ratio, r.sd_unhedged, r.sd_hedged,
                            sig[r.site], 12, {"noise": r.noise})

    # Study 3: Houston, refit exactly as scripts/18
    spec = importlib.util.spec_from_file_location("c18", ROOT / "scripts" / "18_wholesale_contest.py")
    s18 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s18)
    da = pd.read_csv(DATA_PROCESSED / "wholesale_houston_da_monthly.csv", index_col=0)
    da.index = pd.PeriodIndex(da.index, freq="M")
    y = da["cost"].reindex(s18.FULL)
    gas = s18.gas_prev()
    hx = idx["USW00012960"].reindex(s18.FULL)
    real, contracts = [], []
    for season, col in (("summer", "A01_cdd_avg"), ("winter", "C19_hdd")):
        a = trailing_anomaly(hx[col])
        fit, e0, e1 = season_hedge(y, a.to_frame(col), gas, season, s18.TRAIN_END, s18.TEST_START)
        h = float(fit.hedge_ratios.iloc[0])
        bt = burn_table(hx[col], e0.index)
        trail = (hx[col] - a).reindex(e0.index)
        for feb in ("with", "without"):
            k = e0.index != s18.FEB21 if feb == "without" else np.ones(len(e0), bool)
            sd0, sd1 = e0[k].std(), e1[k].std()
            if feb == "with":
                rows += ex_ante_row("3 Texas", f"Houston {season}, {col}", h, sd0, sd1, bt["sigma"].mean(), 5)
            for lam in LOADINGS:
                strike = bt["k_fair"] + np.sign(h) * lam * bt["sigma"]
                net = e1 + h * (strike - trail)
                n0, n1 = e0[k].to_numpy(), net[k].to_numpy()
                real.append({"season": season, "feb2021": feb, "loading": lam, "n_test": int(k.sum()),
                             "vr_after_cost": 1 - np.var(n1, ddof=1) / np.var(n0, ddof=1),
                             "mean_cost_change": float(np.mean(n1 - n0)),
                             "worst10_unhedged": worst_months_mean(n0), "worst10_after_cost": worst_months_mean(n1),
                             "mean_strike_minus_trailing": float(np.mean((strike - trail)[k]))})
        contracts.append({"season": season, "hedge_ratio_per_mw": h, "cme_contracts_per_mw": h / CME_DOLLARS,
                          "mw_for_one_contract": CME_DOLLARS / abs(h), "mean_sigma": bt["sigma"].mean(),
                          "mean_fair_strike": bt["k_fair"].mean(), "mean_trailing_strike": trail.mean()})

    ex, rl, ct = pd.DataFrame(rows), pd.DataFrame(real), pd.DataFrame(contracts)
    ex.to_csv(OUT / "ex_ante.csv", index=False, float_format="%.4f")
    rl.to_csv(OUT / "realised_texas.csv", index=False, float_format="%.4f")
    ct.to_csv(OUT / "contracts.csv", index=False, float_format="%.4f")

    s = ex[ex["case"].str.startswith("Houston summer")]
    r10 = rl[(rl.season == "summer") & (rl.feb2021 == "with") & (rl.loading == 0.10)].iloc[0]
    q = ex[ex["study"].isin(["1 ESIF", "2 chiller"]) & (ex["loading"] == 0.10) & (ex.get("noise", "1x").fillna("1x") == "1x")]
    hit = q[(q["sd_reduction_month"] > 0) & (q["cost_ratio"] < 1)]
    pred = pd.DataFrame([
        {"prediction": "P1 Texas summer cost ratio < 1 at every loading <= 0.30",
         "verdict": "supported" if (s.loc[s.loading > 0, "cost_ratio"] < 1).all() else "not supported",
         "evidence": "; ".join(f"{l:.2f}: {v:.3f}" for l, v in zip(s.loading, s.cost_ratio))},
        {"prediction": "P2 Texas summer realised worst-10% after cost below unhedged at loading 0.10",
         "verdict": "supported" if r10.worst10_after_cost < r10.worst10_unhedged else "not supported",
         "evidence": f"${r10.worst10_unhedged:,.0f} -> ${r10.worst10_after_cost:,.0f}"},
        {"prediction": "P3 Studies 1-2 at 1x: no case with SD reduction > 0 and cost ratio < 1 at loading 0.10",
         "verdict": "supported" if hit.empty else "not supported",
         "evidence": f"{len(hit)} of {len(q)} cases" + ("" if hit.empty else ": " + ", ".join(hit["case"]))},
    ])
    pred.to_csv(OUT / "predictions.csv", index=False)
    with pd.option_context("display.width", 250, "display.max_columns", 20, "display.max_rows", 200):
        print(ex[ex.loading.isin([0.1, 0.3])].round(3).to_string(index=False))
        print(rl.round(3).to_string(index=False))
        print(ct.round(3).to_string(index=False))
        print(pred.to_string(index=False))


if __name__ == "__main__":
    main()
