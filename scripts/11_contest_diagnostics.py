"""Diagnostics for the index contest: is a null result informative?

1. Signal-to-noise: implied SD of the monthly weather-driven overhead energy cost, from a daily
   regression on Denver temperature (training window, R1), versus the residual SD of monthly cost.
   (Upper bound on achievable VR is roughly (signal SD / residual SD)^2.)
2. Placebo: training-window VR of each index (default parameters) using real weather vs. weather
   from the same calendar months of 20 wrong years (shifts of 1..20 years back).

Outputs: results/contest/diagnostics_signal.csv, results/contest/diagnostics_placebo.csv
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from wxhedge.data.noaa import load_ghcnd_other
from wxhedge.data.sources import SETTLEMENT_STATION as STATION
from wxhedge.exposure import daily_exposure, local_standard_naive, load_tariff
from wxhedge.features.indices import compute_monthly_indices, default_params, to_local_standard
from wxhedge.hedging import climatology_anomaly, fit_hedge, ols, seasonal_design
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS, ROOT

OUT = RESULTS / "contest"
KNOTS = (5, 15, 22)  # same hinge knots as the EDA within-month analysis
N_PLACEBO = 20


def weather_terms(t: pd.Series) -> pd.DataFrame:
    cols = {"t": t}
    for k in KNOTS:
        cols[f"h{k}"] = np.maximum(t - k, 0)
    return pd.DataFrame(cols, index=t.index)


def signal_to_noise(esif: pd.DataFrame, expo: pd.DataFrame, price: float) -> pd.DataFrame:
    d = daily_exposure(esif)
    t = esif["den_temp_c"].groupby(local_standard_naive(esif.index).normalize()).mean()
    d["t"] = t.reindex(d.index)
    d = d[d["sample"] == "train"].dropna(subset=["t"])
    W = weather_terms(d["t"])
    rows = []
    for label, fe in (("within-month (month-year FE)", True), ("cross-season (no FE)", False)):
        if fe:
            C = pd.get_dummies(d.index.to_period("M").astype(str), dtype=float).set_axis(d.index)
        else:
            C = pd.DataFrame({"const": 1.0}, index=d.index)
        C["it"] = d["it_kw_mean"]
        X = pd.concat([C, W], axis=1).to_numpy()
        beta = ols(X, d["overhead_kwh"].to_numpy())
        bw = beta[-W.shape[1]:]
        e1 = d["overhead_kwh"] - X @ beta
        e0 = d["overhead_kwh"] - C.to_numpy() @ ols(C.to_numpy(), d["overhead_kwh"].to_numpy())
        w = pd.Series(W.to_numpy() @ bw, index=d.index)
        wm = w.groupby(d.index.to_period("M")).mean() * (365.25 / 12) * price
        wm = wm - wm.groupby(wm.index.month).transform("mean")
        rows.append({"response": label, "daily_days": len(d), "daily_r2_gain": 1 - e1.var() / e0.var(),
                     "monthly_weather_energy_cost_sd": wm.std()})
    out = pd.DataFrame(rows)
    tr = expo[expo["sample"] == "train"]
    for col in ("energy_cost", "total_cost"):
        b = seasonal_design(tr.index)
        b["it"] = tr["it_mw"].to_numpy()
        e = tr[col].to_numpy() - b.to_numpy() @ ols(b.to_numpy(), tr[col].to_numpy())
        out[f"resid_sd_{col}"] = np.std(e, ddof=b.shape[1])
        out[f"max_vr_{col}"] = (out["monthly_weather_energy_cost_sd"] / out[f"resid_sd_{col}"]) ** 2
    return out


def placebo(expo: pd.DataFrame) -> pd.DataFrame:
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{STATION}_daily.parquet")
    daily = daily.join(load_ghcnd_other(RAW_NOAA / f"ghcnd_ncei_{STATION}.csv"), how="left")
    hourly = to_local_standard(pd.read_parquet(DATA_PROCESSED / f"ghcnh_{STATION}_hourly.parquet"))
    idx = compute_monthly_indices(daily, hourly, default_params())
    an = climatology_anomaly(idx[idx.index >= pd.Period("1995-01", "M")], "1995-01", "2019-12")
    tr = expo[expo["sample"] == "train"]

    def vr(shift):
        A = an.reindex(tr.index - 12 * shift).set_axis(tr.index)
        res = {}
        for c in A:
            ok = A[c].notna()
            if c == "C21_snowfall" or ok.sum() < 25 or A.loc[ok, c].std() == 0:
                continue
            b = seasonal_design(tr.index[ok])
            b["it"] = tr.loc[ok, "it_mw"].to_numpy()
            res[c] = fit_hedge(b, A.loc[ok, [c]], tr.loc[ok, "total_cost"]).vr_train
        return pd.Series(res)

    real = vr(0)
    pl = pd.DataFrame({k: vr(k) for k in range(1, N_PLACEBO + 1)})
    out = pd.DataFrame({"vr_train_real": real, "vr_train_placebo_median": pl.median(axis=1),
                        "share_placebo_ge_real": (pl.ge(real, axis=0)).mean(axis=1)})
    summary = pd.Series({
        "mean_real": real.mean(), "mean_placebo_mean": pl.mean().mean(),
        "placebo_means_ge_real": int((pl.mean() >= real.mean()).sum()), "n_placebo": N_PLACEBO,
        "max_real": real.max(), "mean_placebo_max": pl.max().mean(),
    })
    return out, summary


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    esif = pd.read_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")
    expo = pd.read_parquet(DATA_PROCESSED / "exposure_monthly.parquet")
    expo.index = pd.PeriodIndex(expo.index, freq="M")
    price = load_tariff(ROOT / "config" / "tariff_psco_2026-10-19.json").energy_per_kwh

    sn = signal_to_noise(esif, expo, price)
    sn.to_csv(OUT / "diagnostics_signal.csv", index=False, float_format="%.4f")
    pl, summ = placebo(expo)
    pl.to_csv(OUT / "diagnostics_placebo.csv", float_format="%.4f")
    summ.to_csv(OUT / "diagnostics_placebo_summary.csv", header=["value"], float_format="%.4f")
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        print(sn.round(3).to_string(index=False))
        print("\n", pl.round(3).to_string())
        print("\n", summ.round(3).to_string())


if __name__ == "__main__":
    main()
