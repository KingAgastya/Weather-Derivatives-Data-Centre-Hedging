"""Build observed monthly overhead-cost exposure (definitions: research log 2026-12-09).

Outputs
  data/processed/exposure_monthly.parquet     (local only; derived from third-party data)
  results/exposure/exposure_summary.csv       size of the cost and of its unexplained part, by sample
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from wxhedge.exposure import MIN_DAYS_PER_MONTH, MIN_DAYS_PER_MONTH_ROBUST, load_tariff, monthly_exposure
from wxhedge.paths import DATA_PROCESSED, RESULTS, ROOT

TARIFF_PATH = ROOT / "config" / "tariff_psco_2026-10-19.json"


def residual_sd(m: pd.DataFrame, col: str) -> float:
    """SD of cost after removing calendar-month means and a linear IT effect (OLS, within sample).

    This is the 'non-weather-explained' monthly variation: the most any weather hedge could remove.
    """
    if len(m) < 15:
        return np.nan
    X = pd.get_dummies(m["calendar_month"].astype(str), dtype=float)
    X["it_mw"] = m["it_mw"].to_numpy()
    y = m[col].to_numpy()
    beta, *_ = np.linalg.lstsq(X.to_numpy(), y, rcond=None)
    e = y - X.to_numpy() @ beta
    dof = len(y) - np.linalg.matrix_rank(X.to_numpy())
    return float(np.sqrt(e @ e / dof)) if dof > 0 else np.nan


def main() -> None:
    hourly = pd.read_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")
    out = {}
    for case in ("low", "central", "high"):
        tariff = load_tariff(TARIFF_PATH, case)
        m = monthly_exposure(hourly, tariff, min_days=MIN_DAYS_PER_MONTH)
        out[case] = m
    m = out["central"]
    for case in ("low", "high"):
        m[f"energy_cost_{case}"] = out[case]["energy_cost"]
    m["n_days_ge_robust"] = m["n_days"] >= MIN_DAYS_PER_MONTH_ROBUST
    m.index = m.index.astype(str)
    m.to_parquet(DATA_PROCESSED / "exposure_monthly.parquet")

    rows = []
    for (sample, regime), g in m.groupby(["sample", "regime"]):
        row = {
            "sample": sample,
            "regime": regime,
            "months": len(g),
            "summer_months": int(g["calendar_month"].isin([6, 7, 8, 9]).sum()),
            "it_mw_mean": g["it_mw"].mean(),
            "overhead_kw_mean": (g["overhead_kwh"] / (g["days_in_month"] * 24)).mean(),
            "energy_cost_mean": g["energy_cost"].mean(),
            "demand_cost_mean": g["demand_cost"].mean(),
            "total_cost_mean": g["total_cost"].mean(),
            "total_cost_sd_raw": g["total_cost"].std(),
            "energy_cost_sd_resid": residual_sd(g, "energy_cost"),
            "demand_cost_sd_resid": residual_sd(g, "demand_cost"),
            "total_cost_sd_resid": residual_sd(g, "total_cost"),
        }
        row["total_cost_sd_resid_per_mw"] = row["total_cost_sd_resid"] / row["it_mw_mean"]
        rows.append(row)
    summary = pd.DataFrame(rows).sort_values(["regime", "sample"])
    (RESULTS / "exposure").mkdir(parents=True, exist_ok=True)
    summary.to_csv(RESULTS / "exposure" / "exposure_summary.csv", index=False, float_format="%.2f")
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(summary.round(1).to_string(index=False))
    print("\nmonths per sample:", m["sample"].value_counts().to_dict())


if __name__ == "__main__":
    main()
