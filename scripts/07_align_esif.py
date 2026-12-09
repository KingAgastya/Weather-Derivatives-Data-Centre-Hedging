"""
Stage D: align ESIF hourly power with on-site and settlement-station weather.

Usage:  python scripts/07_align_esif.py
Output: data/processed/esif_hourly_aligned.parquet

Rules (logged in docs/research_log.md, 2026-12-09):
  * ESIF hours are hour-beginning means in UTC (timezone verified against Denver Intl).
  * No interpolation: ESIF hours absent from the source stay absent.
  * Denver Intl values are interval means of the readings at t and t+1h.
  * On-site sensor hours with |ESIF - Denver| > 10 °C or RH <= 0 are flagged (esif_wx_suspect).
  * On-site wet-bulb uses Denver's observed station pressure scaled to the ESIF elevation
    with the standard-atmosphere ratio P(1,830 m)/P(1,647 m); fallback: standard atmosphere.
"""

import pandas as pd

from wxhedge.data.esif import OVERHEAD_COLS, interval_mean_of_point_series, load_esif_hourly_thirdparty, regime_labels
from wxhedge.data.sources import SETTLEMENT_STATION
from wxhedge.features.psychrometrics import standard_pressure_pa, wet_bulb_c
from wxhedge.paths import DATA_PROCESSED, DATA_RAW

ESIF_ELEV_M = 1830.0  # upper end of the ASSUMED range (assumptions #4; effect <= 0.1 °C)
DEN_ELEV_M = 1647.1
SUSPECT_DIFF_C = 10.0


def main():
    e = load_esif_hourly_thirdparty(DATA_RAW / "thirdparty" / "esif_hourly_merged.csv")
    e = e.drop(columns=["_tp_overhead_kw", "_tp_pue"])
    e["overhead_kw"] = e[OVERHEAD_COLS].sum(axis=1)
    e["total_kw"] = e["it_power_kw"] + e["overhead_kw"]
    e["regime"] = regime_labels(e.index)

    den = pd.read_parquet(DATA_PROCESSED / f"ghcnh_{SETTLEMENT_STATION}_hourly.parquet")
    for c in ["temp_c", "rh_pct", "twb_c", "wind_ms", "station_pressure_hpa"]:
        e[f"den_{c}"] = interval_mean_of_point_series(den[c]).reindex(e.index)

    ratio = standard_pressure_pa(ESIF_ELEV_M) / standard_pressure_pa(DEN_ELEV_M)
    p = (e["den_station_pressure_hpa"] * 100 * ratio).fillna(standard_pressure_pa(ESIF_ELEV_M))
    e["esif_twb_c"] = wet_bulb_c(e["esif_temp_c"], e["esif_rh_pct"].where(e["esif_rh_pct"] > 0), p)

    # On-site sensor fault screen: |ESIF - Denver| > 10 °C (~3.4 SD of the hourly difference)
    # or RH <= 0. Flagged, not deleted; models use on-site weather only where unflagged.
    diff = (e["esif_temp_c"] - e["den_temp_c"]).abs()
    e["esif_wx_suspect"] = (diff > SUSPECT_DIFF_C) | (e["esif_rh_pct"] <= 0)
    print("suspect on-site weather hours:", int(e["esif_wx_suspect"].sum()))

    e.to_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")
    print(f"rows {len(e):,}; columns: {list(e.columns)}")
    print("hours per regime:", e["regime"].value_counts().sort_index().to_dict())
    print("missing den_temp_c:", int(e["den_temp_c"].isna().sum()), "| missing esif_twb_c:", int(e["esif_twb_c"].isna().sum()))
    print(e.describe().T[["mean", "min", "max"]].round(2).to_string())


if __name__ == "__main__":
    main()
