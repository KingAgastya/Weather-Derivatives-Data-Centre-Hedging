"""
Stage C (ESIF): validate the ESIF hourly data (third-party aggregation).

Usage:  python scripts/06_validate_esif.py
Outputs: results/data_quality/esif_*.{json,csv}. Findings only; no cleaning decisions.
"""

import json

import numpy as np
import pandas as pd

from wxhedge.data.esif import (
    OVERHEAD_COLS,
    POWER_COLS,
    anomalies_by_year,
    consistency_checks,
    diurnal_peak_hour_utc,
    gap_table,
    lagged_correlation,
    load_esif_hourly_thirdparty,
)
from wxhedge.data.sources import SETTLEMENT_STATION
from wxhedge.paths import DATA_PROCESSED, DATA_RAW, RESULTS

OUT = RESULTS / "data_quality"


def main():
    df = load_esif_hourly_thirdparty(DATA_RAW / "thirdparty" / "esif_hourly_merged.csv")
    rep = {
        "source": "third-party hourly aggregation (see data/raw/thirdparty/manifest.json)",
        "hours": int(len(df)),
        "span_utc": [str(df.index.min()), str(df.index.max())],
    }
    span_h = int((df.index.max() - df.index.min()) / pd.Timedelta(hours=1)) + 1
    rep["coverage_of_span"] = round(len(df) / span_h, 4)
    rep["consistency"] = consistency_checks(df)

    gaps = gap_table(df.index, min_gap_hours=24)
    gaps.to_csv(OUT / "esif_gaps_ge24h.csv", index=False)
    rep["gaps_ge_24h"] = {"count": int(len(gaps)), "missing_hours": int(gaps["missing_hours"].sum())}
    rep["hours_by_year"] = {int(k): int(v) for k, v in df.groupby(df.index.year).size().items()}

    # Timezone: diurnal peak and lag correlation with Denver Intl (UTC by construction).
    den = pd.read_parquet(DATA_PROCESSED / f"ghcnh_{SETTLEMENT_STATION}_hourly.parquet")
    rep["diurnal_temp_peak_hour_utc"] = {
        "esif": diurnal_peak_hour_utc(df["esif_temp_c"]),
        "denver_intl": diurnal_peak_hour_utc(den["temp_c"].dropna()),
    }
    lc = lagged_correlation(df["esif_temp_c"], den["temp_c"])
    rep["lag_corr_esif_vs_denver_temp"] = {int(k): round(float(v), 4) for k, v in lc.items()}
    rep["best_lag_hours"] = int(lc.idxmax())

    # Geographical basis: ESIF on-site sensor vs settlement station.
    j = pd.concat([df[["esif_temp_c", "esif_rh_pct"]], den[["temp_c", "rh_pct"]]], axis=1, join="inner").dropna()
    d = j["esif_temp_c"] - j["temp_c"]
    rep["esif_minus_denver"] = {
        "hourly_temp_c": {"mean": round(float(d.mean()), 2), "sd": round(float(d.std()), 2)},
        "hourly_temp_corr": round(float(j["esif_temp_c"].corr(j["temp_c"])), 4),
        "hourly_rh_pct_mean_diff": round(float((j["esif_rh_pct"] - j["rh_pct"]).mean()), 2),
        "hourly_rh_corr": round(float(j["esif_rh_pct"].corr(j["rh_pct"])), 4),
    }
    m = j.groupby(j.index.to_period("M")).agg(["mean", "count"])
    m = m[m[("esif_temp_c", "count")] >= 0.8 * 24 * 28]
    rep["esif_minus_denver"]["monthly_mean_temp_corr"] = round(
        float(np.corrcoef(m[("esif_temp_c", "mean")], m[("temp_c", "mean")])[0, 1]), 4
    )
    rep["esif_minus_denver"]["n_months_ge80pct"] = int(len(m))

    # Facility levels and possible regimes.
    by_year = anomalies_by_year(df)
    by_year.to_csv(OUT / "esif_by_year.csv")
    q = df[POWER_COLS].quantile([0.0, 0.01, 0.5, 0.99, 1.0]).round(2)
    q.to_csv(OUT / "esif_power_quantiles.csv")
    rep["cooling_kw_min_and_p01"] = [float(q.loc[0.0, "cooling_kw"]), float(q.loc[0.01, "cooling_kw"])]
    overhead = df[OVERHEAD_COLS].sum(axis=1)
    rep["overhead_kw"] = {k: round(float(v), 2) for k, v in overhead.describe().items()}
    rep["overhead_share_of_total_median"] = round(float((overhead / (overhead + df["it_power_kw"])).median()), 4)

    (OUT / "esif_validation.json").write_text(json.dumps(rep, indent=2) + "\n")
    print(json.dumps(rep, indent=2))
    print("\nby year:\n", by_year.to_string())
    print("\nquantiles:\n", q.to_string())
    print("\ngaps >= 24h:\n", gaps.to_string())


if __name__ == "__main__":
    main()
