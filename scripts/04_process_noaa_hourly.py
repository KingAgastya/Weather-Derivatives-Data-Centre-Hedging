"""
Stage C (NOAA hourly): regularise Denver Intl GHCNh to clock hours and derive
humidity and wet-bulb temperature at observed station pressure.

Usage:  python scripts/04_process_noaa_hourly.py

Outputs
  data/processed/ghcnh_USW00003017_hourly.parquet   UTC-indexed hourly series
  results/data_quality/ghcnh_USW00003017_qc.json    QC counts, coverage, cross-checks

Wet-bulb cross-checks (independent of our code):
  (1) hourly: our wet-bulb vs NOAA's own wet_bulb_temperature field in GHCNh;
  (2) daily:  mean of our hourly wet-bulb per LST day vs GHCN-Daily AWBT.
"""

import json

import numpy as np
import pandas as pd

from wxhedge.data.ghcnh import load_ghcnh, physical_checks, to_hourly
from wxhedge.data.sources import SETTLEMENT_STATION
from wxhedge.features.indices import to_local_standard
from wxhedge.features.psychrometrics import rel_hum_from_dewpoint_pct, standard_pressure_pa, wet_bulb_c
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

STATION_ELEV_M = 1647.1  # GHCN metadata for USW00003017


def stats(x: pd.Series) -> dict:
    x = x.dropna()
    return {
        "n": int(len(x)),
        "mean": round(float(x.mean()), 3),
        "sd": round(float(x.std()), 3),
        "mae": round(float(x.abs().mean()), 3),
        "p01": round(float(x.quantile(0.01)), 3),
        "p99": round(float(x.quantile(0.99)), 3),
    }


def main():
    reports, rep = load_ghcnh(RAW_NOAA / f"GHCNh_{SETTLEMENT_STATION}_por.psv")
    hourly = to_hourly(reports)
    hourly, phys = physical_checks(hourly)
    rep["physical_checks"] = phys

    # Humidity from the T/Td pair; pressure observed where available.
    hourly["rh_pct"] = rel_hum_from_dewpoint_pct(hourly["temp_c"], hourly["dewpoint_c"])
    p_obs = hourly["station_pressure_hpa"] * 100.0
    p_std = standard_pressure_pa(STATION_ELEV_M)
    hourly["pressure_source"] = np.where(p_obs.notna(), "observed", "standard_atmosphere")
    p_used = p_obs.fillna(p_std)
    hourly["twb_c"] = wet_bulb_c(hourly["temp_c"], hourly["rh_pct"], p_used)

    pair = hourly["temp_c"].notna() & hourly["dewpoint_c"].notna()
    rep["hours_total"] = int(len(hourly))
    rep["span_utc"] = [str(hourly.index.min()), str(hourly.index.max())]
    rep["hours_with_temp"] = int(hourly["temp_c"].notna().sum())
    rep["hours_with_twb"] = int(hourly["twb_c"].notna().sum())
    rep["share_twb_using_observed_pressure"] = round(
        float((hourly.loc[pair, "pressure_source"] == "observed").mean()), 4
    )
    rep["standard_pressure_pa_fallback"] = round(p_std)
    rep["observed_pressure_hpa"] = {
        "median": round(float(hourly["station_pressure_hpa"].median()), 1),
        "p01": round(float(hourly["station_pressure_hpa"].quantile(0.01)), 1),
        "p99": round(float(hourly["station_pressure_hpa"].quantile(0.99)), 1),
    }

    # Coverage by year (share of clock hours with temperature).
    cov = hourly["temp_c"].notna().groupby(hourly.index.year).mean().round(3)
    rep["temp_coverage_by_year"] = {int(k): float(v) for k, v in cov.items()}

    # Cross-check 1: hourly, vs NOAA's wet-bulb field.
    rep["xcheck_hourly_ours_minus_noaa_twb_c"] = stats(hourly["twb_c"] - hourly["twb_noaa_c"])
    rep["xcheck_hourly_ours_minus_noaa_rh_pct"] = stats(hourly["rh_pct"] - hourly["rh_noaa_pct"])

    # Cross-check 2: daily mean (LST) vs GHCN-Daily AWBT.
    lst = to_local_standard(hourly[["twb_c"]])
    g = lst["twb_c"].groupby(lst.index.floor("D"))
    daily_twb = g.mean().where(g.count() >= 20)
    gd = pd.read_csv(
        RAW_NOAA / f"ghcnd_ncei_{SETTLEMENT_STATION}.csv", usecols=["DATE", "AWBT"], parse_dates=["DATE"]
    ).set_index("DATE")
    awbt = pd.to_numeric(gd["AWBT"], errors="coerce") / 10.0
    rep["xcheck_daily_ours_minus_ghcnd_awbt_c"] = stats(daily_twb.reindex(awbt.index) - awbt)

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    out_cols = ["temp_c", "dewpoint_c", "rh_pct", "twb_c", "wind_ms", "station_pressure_hpa", "pressure_source", "twb_noaa_c"]
    hourly[out_cols].to_parquet(DATA_PROCESSED / f"ghcnh_{SETTLEMENT_STATION}_hourly.parquet")
    out = RESULTS / "data_quality" / f"ghcnh_{SETTLEMENT_STATION}_qc.json"
    out.write_text(json.dumps(rep, indent=2, default=str) + "\n")
    print(json.dumps(rep, indent=2, default=str))


if __name__ == "__main__":
    main()
