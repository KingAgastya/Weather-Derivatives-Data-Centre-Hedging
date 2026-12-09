"""
ESIF hourly data: loading and validation.

Source currently used: a THIRD-PARTY hourly aggregation of the NLR ESIF minute
data (data/raw/thirdparty/esif_hourly_merged.csv; provenance in its manifest).
Its producer's rules (asas_01_prepare_data.py):
  * minute readings with any missing/negative power component, IT <= 0, or PUE
    outside [1.0, 1.5] dropped; weather outside -50..130 °F or RH 0..100 dropped;
  * weather restricted to >= 2015-01-01;
  * hourly means kept if >= 50 % of expected minute readings survived;
  * inner join of power and weather; hourly PUE recomputed and filtered to [1.0, 1.5].
Consequences to keep in mind:
  * hours failing either side are absent (no NaN rows), so gaps are implicit;
  * hourly means understate sub-hourly peaks (relevant for demand charges);
  * ``energy_reuse``/``ere`` and the facility's own ``pue`` column are not included.
If the raw NLR files become available this module's loader should be replaced, and
the analysis re-run, with the third-party file kept as a cross-check.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

POWER_COLS = ["it_power_kw", "cooling_kw", "hvac_kw", "pump_kw", "plug_and_light_kw"]
OVERHEAD_COLS = ["cooling_kw", "hvac_kw", "pump_kw", "plug_and_light_kw"]


def load_esif_hourly_thirdparty(path: Path) -> pd.DataFrame:
    """Load the third-party hourly file; UTC index, our column names, °C."""
    df = pd.read_csv(path, parse_dates=["timestamp_utc"])
    df = df.set_index("timestamp_utc").sort_index()
    df.index = df.index.tz_localize("UTC")
    df.index.name = "time_utc"
    if df.index.duplicated().any():
        raise ValueError("duplicate hours in ESIF file")
    out = df[POWER_COLS].copy()
    out["esif_temp_c"] = (df["outdoor_air_temp"] - 32.0) * 5.0 / 9.0
    out["esif_rh_pct"] = df["outdoor_air_humidity"]
    # keep the producer's derived columns only for a consistency check
    out["_tp_overhead_kw"] = df["overhead_kw"]
    out["_tp_pue"] = df["pue"]
    return out


def consistency_checks(df: pd.DataFrame) -> dict:
    """Recompute derived quantities and basic plausibility."""
    overhead = df[OVERHEAD_COLS].sum(axis=1)
    pue = (df["it_power_kw"] + overhead) / df["it_power_kw"]
    return {
        "max_abs_overhead_diff_kw": float((overhead - df["_tp_overhead_kw"]).abs().max()),
        "max_abs_pue_diff": float((pue - df["_tp_pue"]).abs().max()),
        "negative_values": int((df[POWER_COLS] < 0).sum().sum()),
        "rh_out_of_range": int((~df["esif_rh_pct"].between(0, 100)).sum()),
        "temp_c_range": [round(float(df["esif_temp_c"].min()), 1), round(float(df["esif_temp_c"].max()), 1)],
    }


def gap_table(index: pd.DatetimeIndex, min_gap_hours: int = 24) -> pd.DataFrame:
    """Contiguous gaps of at least ``min_gap_hours`` missing hours."""
    step = index.to_series().diff().dt.total_seconds().div(3600)
    big = step[step > min_gap_hours]
    return pd.DataFrame(
        {
            "gap_start": [index[index.get_loc(t) - 1] + pd.Timedelta(hours=1) for t in big.index],
            "gap_end": [t - pd.Timedelta(hours=1) for t in big.index],
            "missing_hours": (big - 1).astype(int).to_numpy(),
        }
    )


def lagged_correlation(a: pd.Series, b: pd.Series, lags=range(-6, 7)) -> pd.Series:
    """corr(a_t, b_{t+lag}) on the common hourly index. Peak at lag 0 => same clock."""
    out = {}
    for k in lags:
        bb = b.copy()
        bb.index = bb.index - pd.Timedelta(hours=k)
        j = pd.concat([a, bb], axis=1, join="inner").dropna()
        out[k] = j.iloc[:, 0].corr(j.iloc[:, 1])
    return pd.Series(out, name="corr")


def diurnal_peak_hour_utc(temp: pd.Series) -> int:
    """UTC hour at which mean temperature peaks."""
    return int(temp.groupby(temp.index.hour).mean().idxmax())


def anomalies_by_year(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(df.index.year)
    tab = g[POWER_COLS].median().round(2)
    tab["hours"] = g.size()
    tab["overhead_median_kw"] = g.apply(lambda x: x[OVERHEAD_COLS].sum(axis=1).median()).round(2)
    tab["pue_median"] = g.apply(
        lambda x: ((x["it_power_kw"] + x[OVERHEAD_COLS].sum(axis=1)) / x["it_power_kw"]).median()
    ).round(4)
    return tab


# ---------------------------------------------------------------------------
# Operating regimes (identified from step changes in daily medians; see
# research_log 2026-12-09). Dates are UTC days; each regime starts on its date.
# ---------------------------------------------------------------------------
REGIME_STARTS = {
    "R1": "2016-01-01",  # IT ~0.9-1.4 MW
    "R1b": "2022-05-09",  # pump_kw step (~20 -> ~37 kW at all temperatures); IT unchanged
    "R2": "2023-05-06",  # IT step to ~1.9 MW
    "R3": "2023-09-14",  # IT step to ~3.4 MW
    "R4": "2024-03-28",  # hvac_kw step ~12 -> ~180 kW, independent of IT load
    "R5": "2024-12-20",  # hvac_kw step ~180 -> ~110 kW
}
REGIME_LABELS = {
    "R1": "R1 2016-06 to 2022-05 (IT ~1.1 MW)",
    "R1b": "R1b 2022-05 to 2023-05 (IT ~1.2 MW, pumps ~37 kW)",
    "R2": "R2 2023-05 to 2023-09 (IT ~1.9 MW)",
    "R3": "R3 2023-09 to 2024-03 (IT ~3.4 MW)",
    "R4": "R4 2024-03 to 2024-12 (IT ~2.9 MW, HVAC ~180 kW)",
    "R5": "R5 2024-12 to 2025-08 (IT ~2.6 MW, HVAC ~110 kW)",
}


def regime_labels(index: pd.DatetimeIndex) -> pd.Series:
    starts = pd.Series({k: pd.Timestamp(v, tz="UTC") for k, v in REGIME_STARTS.items()}).sort_values()
    lab = pd.Series(pd.NA, index=index, dtype="string")
    for name, t0 in starts.items():
        lab[index >= t0] = name
    return lab


def interval_mean_of_point_series(point: pd.Series) -> pd.Series:
    """For an hour-beginning interval [t, t+1h), average point observations at t and t+1h.

    ESIF values are hourly means labelled at hour start; NOAA hourly values are
    near-instantaneous readings at the clock hour. Averaging both ends centres the
    NOAA value on the ESIF interval. Missing either end -> uses the other.
    """
    nxt = point.shift(-1, freq="h").reindex(point.index)
    return pd.concat([point, nxt], axis=1).mean(axis=1)
