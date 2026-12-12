"""
GHCNh (Global Historical Climatology Network - hourly) loading and hourly regularisation.

The PSV file holds every report: routine hourly reports (METAR, at about :53 past
the hour at US ASOS stations) plus special reports (SPECI) issued when weather
changes. To get one value per clock hour:

1. Each report is assigned to the *nearest* clock hour (a :53 report belongs to the
   following hour).
2. Within an hour, reports carrying both temperature and dew point are preferred
   (so the pair used for humidity/wet-bulb comes from one report), then routine
   over special reports, then the report closest to the top of the hour. A
   variable missing from the preferred report falls back to the next report in
   the same hour.

QC: values whose quality code is non-blank and not an ISD "passed" code are set to
missing (rule and counts are reported). Units: °C, %, hPa, m/s. Timestamps: UTC.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

VARIABLES = {
    "temperature": "temp_c",
    "dew_point_temperature": "dewpoint_c",
    "station_level_pressure": "station_pressure_hpa",
    "relative_humidity": "rh_noaa_pct",
    "wet_bulb_temperature": "twb_noaa_c",
    "wind_speed": "wind_ms",
}
# ISD legacy quality codes meaning "passed" (0/1 gross-limit/all checks, 4/5 same for
# NCEI-sourced data, 9 passed gross-limit check). Blank = no flag. Anything else
# (ISD suspect/erroneous codes 2,3,6,7 or GHCNh letter flags) is rejected.
PASS_CODES = {"", "0", "1", "4", "5", "9"}
SPECIAL_REPORT_TYPES = {"FM16", "SAOSP", "SYSA"}  # special (non-routine) report types, as coded in the file


def load_ghcnh(path: Path, start: str | None = None) -> tuple[pd.DataFrame, dict]:
    """Load the selected variables with QC applied; one row per report."""
    cols = ["DATE"]
    for v in VARIABLES:
        cols += [v, f"{v}_Quality_Code", f"{v}_Report_Type"]
    raw = pd.read_csv(path, sep="|", usecols=cols, dtype=str, low_memory=False)
    raw["DATE"] = pd.to_datetime(raw["DATE"], format="%Y-%m-%dT%H:%M:%S", utc=True)
    if start is not None:
        raw = raw[raw["DATE"] >= pd.Timestamp(start, tz="UTC")]

    rep: dict = {"reports": int(len(raw)), "rejected_by_qc": {}, "pass_codes": sorted(PASS_CODES)}
    out = pd.DataFrame({"time_utc": raw["DATE"].to_numpy()})
    # report type: take the temperature field's type (all variables share the report)
    rtype = raw["temperature_Report_Type"].fillna(raw["wind_speed_Report_Type"]).fillna("")
    out["report_type"] = rtype.to_numpy()
    for v, name in VARIABLES.items():
        val = pd.to_numeric(raw[v], errors="coerce")
        q = raw[f"{v}_Quality_Code"].fillna("").str.strip()
        bad = val.notna() & ~q.isin(PASS_CODES)
        rep["rejected_by_qc"][name] = int(bad.sum())
        out[name] = val.where(~bad).to_numpy()
    rep["report_types"] = out["report_type"].value_counts().to_dict()
    return out, rep


def to_hourly(reports: pd.DataFrame) -> pd.DataFrame:
    """Regularise reports to one row per clock hour (UTC); missing hours are NaN rows."""
    r = reports.copy()
    r["hour"] = r["time_utc"].dt.round("h")
    r["offset_min"] = (r["time_utc"] - r["hour"]).abs().dt.total_seconds() / 60
    r["special"] = r["report_type"].isin(SPECIAL_REPORT_TYPES)
    r["no_pair"] = ~(r["temp_c"].notna() & r["dewpoint_c"].notna())
    r = r.sort_values(["hour", "no_pair", "special", "offset_min"])
    value_cols = list(VARIABLES.values())
    hourly = r.groupby("hour")[value_cols].first()  # first non-null per variable
    full = pd.date_range(hourly.index.min(), hourly.index.max(), freq="h", tz="UTC", name="time_utc")
    hourly = hourly.reindex(full)
    return hourly


def physical_checks(hourly: pd.DataFrame, pressure_hpa=(750, 900)) -> tuple[pd.DataFrame, dict]:
    """Bounds and consistency checks; offending values set to NaN and counted.

    ``pressure_hpa`` defaults to Denver (~1,650 m, ~830-850 hPa); pass site bounds elsewhere.
    """
    h = hourly.copy()
    rep = {}
    bounds = {
        "temp_c": (-45, 45),
        "dewpoint_c": (-60, 35),
        "station_pressure_hpa": pressure_hpa,
        "wind_ms": (0, 60),
    }
    for c, (lo, hi) in bounds.items():
        bad = h[c].notna() & ((h[c] < lo) | (h[c] > hi))
        rep[f"{c}_out_of_bounds"] = int(bad.sum())
        h.loc[bad, c] = np.nan
    supersat = h["dewpoint_c"] > h["temp_c"] + 0.5
    rep["dewpoint_above_temp"] = int(supersat.sum())
    h.loc[supersat, "dewpoint_c"] = np.nan
    return h, rep
