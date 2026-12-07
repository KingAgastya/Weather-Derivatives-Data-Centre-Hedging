"""
Stage C (NOAA part): QC and process GHCN-Daily settlement-station temperatures.

Usage:  python scripts/02_process_noaa_daily.py

Outputs
  data/processed/ghcnd_<station>_daily.parquet     cleaned complete daily calendar
  results/data_quality/ghcnd_<station>_qc.json     QC counts and coverage
  results/data_quality/ghcnd_<station>_monthly_coverage.csv
  results/data_quality/station_comparison.json     Denver vs Boulder overlap (basis preview)
  results/data_quality/denver_descriptives.json    annual trend, monthly CDD variability

Descriptive statistics only. Nothing here is a pricing or hedging result.
"""

import json

import numpy as np
import pandas as pd

from wxhedge.data.noaa import clean_daily_temperature, load_ghcnd_ncei, monthly_coverage
from wxhedge.data.sources import ROBUSTNESS_STATION, SETTLEMENT_STATION
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

OUT = RESULTS / "data_quality"
CDD_BASE_F = 65.0  # conventional US exchange base, used here only for a descriptive preview


def process(station: str) -> pd.DataFrame:
    raw = load_ghcnd_ncei(RAW_NOAA / f"ghcnd_ncei_{station}.csv")
    daily, rep = clean_daily_temperature(raw)
    cov = monthly_coverage(daily)
    rep["complete_months"] = int(cov["complete"].sum())
    rep["incomplete_months"] = int((~cov["complete"]).sum())
    years = daily.groupby(daily.index.year)["valid"].agg(["size", "sum"])
    rep["complete_calendar_years"] = [int(y) for y, r in years.iterrows() if r["size"] == r["sum"] and r["size"] >= 365]
    rep["last_date_note"] = "most recent weeks may be provisional (see source flags)"

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    daily.to_parquet(DATA_PROCESSED / f"ghcnd_{station}_daily.parquet")
    cov.to_csv(OUT / f"ghcnd_{station}_monthly_coverage.csv")
    (OUT / f"ghcnd_{station}_qc.json").write_text(json.dumps(rep, indent=2) + "\n")
    print(f"\n== {station}")
    for k, v in rep.items():
        if k != "complete_calendar_years":
            print(f"  {k}: {v}")
    cy = rep["complete_calendar_years"]
    print(f"  complete calendar years: {len(cy)} ({cy[0] if cy else '-'}..{cy[-1] if cy else '-'})")
    return daily


def compare(den: pd.DataFrame, bou: pd.DataFrame) -> dict:
    j = pd.concat({"den": den["tavg_c"], "bou": bou["tavg_c"]}, axis=1).dropna()
    diff = j["bou"] - j["den"]
    m = j.groupby(j.index.to_period("M")).agg(["mean", "size"])
    m = m[(m[("den", "size")] >= 28)]
    res = {
        "overlap_days": int(len(j)),
        "overlap_span": [str(j.index.min().date()), str(j.index.max().date())],
        "daily_tavg_corr": round(float(j.corr().iloc[0, 1]), 4),
        "daily_diff_boulder_minus_denver_c": {
            "mean": round(float(diff.mean()), 3),
            "sd": round(float(diff.std()), 3),
            "p05": round(float(diff.quantile(0.05)), 3),
            "p95": round(float(diff.quantile(0.95)), 3),
        },
        "monthly_mean_tavg_corr": round(float(np.corrcoef(m[("den", "mean")], m[("bou", "mean")])[0, 1]), 4),
        "note": "Boulder is a proxy for the Golden foothills location; the on-site ESIF comparison comes after ESIF data arrive.",
    }
    (OUT / "station_comparison.json").write_text(json.dumps(res, indent=2) + "\n")
    print("\n== Denver vs Boulder (geographical basis preview)")
    for k, v in res.items():
        print(f"  {k}: {v}")
    return res


def describe_denver(den: pd.DataFrame) -> dict:
    yr = den.groupby(den.index.year)["valid"].agg(["size", "sum"])
    full_years = yr.index[(yr["size"] >= 365) & (yr["size"] == yr["sum"])]  # excludes partial first/last years
    ann = den.groupby(den.index.year)["tavg_c"].mean().loc[full_years]
    slope = np.polyfit(ann.index.values, ann.values, 1)[0] * 10

    d = den.copy()
    d["cdd_f"] = (d["tavg_f"] - CDD_BASE_F).clip(lower=0)
    g = d.groupby(d.index.to_period("M"))
    monthly = pd.DataFrame({"cdd": g["cdd_f"].sum(min_count=1), "complete": g["valid"].all()})
    monthly = monthly[monthly["complete"]]
    monthly["m"] = monthly.index.month
    by_month = monthly.groupby("m")["cdd"].agg(["count", "mean", "std", "min", "max"]).round(1)

    res = {
        "annual_mean_tavg_trend_c_per_decade_complete_years": round(float(slope), 3),
        "n_complete_years_in_trend": int(len(ann)),
        "monthly_cdd_base65F_complete_months": by_month.reset_index().to_dict(orient="records"),
        "caveat": "Undetrended descriptive statistics; NOT burn-analysis prices. Base 65 °F is a market convention, not an ESIF-justified threshold.",
    }
    (OUT / "denver_descriptives.json").write_text(json.dumps(res, indent=2) + "\n")
    print("\n== Denver descriptives")
    print(f"  annual mean T trend: {slope:+.2f} °C/decade over {len(ann)} complete years")
    print("  monthly CDD (base 65 °F), complete months:")
    print(by_month.to_string())
    return res


def main():
    den = process(SETTLEMENT_STATION)
    bou = process(ROBUSTNESS_STATION)
    compare(den, bou)
    describe_denver(den)


if __name__ == "__main__":
    main()
