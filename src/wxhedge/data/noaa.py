"""
GHCN-Daily (NCEI access format) loading and quality control for settlement-station temperatures.

NCEI ``access`` CSVs are wide: one row per day, one column per element (values in
tenths of °C for temperatures) plus an ``<ELEMENT>_ATTRIBUTES`` column holding
``MFLAG,QFLAG,SFLAG[,OBSTIME]``. A non-blank QFLAG means the value failed a NOAA
quality check.

Daily average temperature follows the degree-day market convention
T_avg = (T_max + T_min) / 2  (assumptions register #7), *not* the GHCN ``TAVG``
element (which is a 24-hour mean and is only sporadically available here).

QC rules (applied in this order, each counted in the report):
  1. Value with a non-blank NOAA quality flag -> missing.
  2. Value outside physical bounds [-45, 45] °C -> missing.
  3. Day with T_max < T_min -> both missing (internally inconsistent).
No infilling or interpolation is performed; missing days stay missing and are
made explicit by reindexing to a complete daily calendar.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

BOUNDS_C = (-45.0, 45.0)


def _split_attributes(attr: pd.Series) -> pd.DataFrame:
    parts = attr.fillna("").astype(str).str.split(",", expand=True)
    parts = parts.reindex(columns=range(3)).fillna("")
    return pd.DataFrame(
        {"mflag": parts[0].str.strip(), "qflag": parts[1].str.strip(), "sflag": parts[2].str.strip()},
        index=attr.index,
    ).replace("", np.nan)


def load_ghcnd_ncei(path: Path, elements: tuple[str, ...] = ("TMAX", "TMIN")) -> pd.DataFrame:
    """Load selected elements (raw units converted to °C) with their M/Q/S flags."""
    usecols = ["STATION", "DATE"] + [c for e in elements for c in (e, f"{e}_ATTRIBUTES")]
    raw = pd.read_csv(path, usecols=lambda c: c in usecols, low_memory=False)
    raw["DATE"] = pd.to_datetime(raw["DATE"], format="%Y-%m-%d")
    if raw["DATE"].duplicated().any():
        raise ValueError(f"{path.name}: duplicate dates in GHCN-Daily file")
    out = pd.DataFrame(index=pd.DatetimeIndex(raw["DATE"], name="date"))
    out["station"] = raw["STATION"].to_numpy()
    for e in elements:
        if e not in raw:
            raise ValueError(f"{path.name}: element {e} not present")
        v = pd.to_numeric(raw[e], errors="coerce").to_numpy() / 10.0
        flags = _split_attributes(raw[f"{e}_ATTRIBUTES"])
        out[f"{e.lower()}_c"] = v
        for f in ("mflag", "qflag", "sflag"):
            out[f"{e.lower()}_{f}"] = flags[f].to_numpy()
    return out.sort_index()


# Non-temperature GHCN-Daily elements: (output column, scale to output units).
# Units per the GHCN-Daily readme: PRCP tenths of mm; SNOW, SNWD mm; AWND tenths of m/s;
# WTxx weather-type flags are "1" when the phenomenon was reported, blank otherwise.
OTHER_ELEMENTS = {
    "PRCP": ("prcp_mm", 0.1),
    "SNOW": ("snow_mm", 1.0),
    "SNWD": ("snwd_mm", 1.0),
    "AWND": ("awnd_ms", 0.1),
    "WT03": ("wt_thunder", None),
    "WT05": ("wt_hail", None),
    "WT08": ("wt_smoke_haze", None),
    "WT10": ("wt_tornado_funnel", None),
}


def load_ghcnd_other(path: Path, elements: tuple[str, ...] = tuple(OTHER_ELEMENTS)) -> pd.DataFrame:
    """Load non-temperature elements on a complete daily calendar.

    Values with a NOAA quality flag become missing. Weather-type flags are returned
    as 1.0 where reported and 0.0 elsewhere *within the element's reporting period*
    (first to last reported date); outside it they are NaN. A 0 means "not reported",
    which is weaker than "did not occur".
    """
    usecols = ["DATE"] + [c for e in elements for c in (e, f"{e}_ATTRIBUTES")]
    raw = pd.read_csv(path, usecols=lambda c: c in usecols, low_memory=False)
    raw["DATE"] = pd.to_datetime(raw["DATE"], format="%Y-%m-%d")
    raw = raw.set_index("DATE").sort_index()
    cal = pd.date_range(raw.index.min(), raw.index.max(), freq="D", name="date")
    out = pd.DataFrame(index=cal)
    for e in elements:
        col, scale = OTHER_ELEMENTS[e]
        if e not in raw:
            out[col] = np.nan
            continue
        v = pd.to_numeric(raw[e], errors="coerce")
        q = _split_attributes(raw[f"{e}_ATTRIBUTES"])["qflag"]
        v = v.where(q.isna())
        if scale is None:
            rep = v.dropna().index
            flag = pd.Series(np.nan, index=cal)
            if len(rep):
                span = (cal >= rep.min()) & (cal <= rep.max())
                flag[span] = 0.0
                flag[rep] = 1.0
            out[col] = flag
        else:
            out[col] = v.reindex(cal) * scale
    return out


def clean_daily_temperature(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Apply QC rules; return a complete daily calendar and a QC report."""
    df = raw.copy()
    report: dict = {
        "station": str(df["station"].iloc[0]),
        "first_date": str(df.index.min().date()),
        "last_date": str(df.index.max().date()),
    }
    for e in ("tmax", "tmin"):
        q = df[f"{e}_qflag"].notna() & df[f"{e}_c"].notna()
        report[f"{e}_qflagged_removed"] = int(q.sum())
        df.loc[q, f"{e}_c"] = np.nan
        oob = (df[f"{e}_c"] < BOUNDS_C[0]) | (df[f"{e}_c"] > BOUNDS_C[1])
        report[f"{e}_out_of_bounds_removed"] = int(oob.sum())
        df.loc[oob, f"{e}_c"] = np.nan

    inverted = df["tmax_c"] < df["tmin_c"]
    report["tmax_lt_tmin_days_removed"] = int(inverted.sum())
    df.loc[inverted, ["tmax_c", "tmin_c"]] = np.nan

    cal = pd.date_range(df.index.min(), df.index.max(), freq="D", name="date")
    df = df.reindex(cal)
    df["station"] = report["station"]
    df["tavg_c"] = (df["tmax_c"] + df["tmin_c"]) / 2.0
    df["tavg_f"] = df["tavg_c"] * 9.0 / 5.0 + 32.0
    df["valid"] = df["tavg_c"].notna()

    report["calendar_days"] = int(len(df))
    report["valid_days"] = int(df["valid"].sum())
    report["missing_days"] = int((~df["valid"]).sum())
    missing_by_year = df.loc[~df["valid"]].index.year.value_counts().sort_index()
    report["missing_days_by_year"] = {int(k): int(v) for k, v in missing_by_year.items()}
    keep = ["station", "tmax_c", "tmin_c", "tavg_c", "tavg_f", "valid", "tmax_sflag", "tmin_sflag"]
    return df[keep], report


def monthly_coverage(daily: pd.DataFrame) -> pd.DataFrame:
    """Valid-day counts per calendar month. ``complete`` = no missing day in the month."""
    g = daily["valid"].groupby(daily.index.to_period("M"))
    cov = pd.DataFrame({"days": g.size(), "valid_days": g.sum().astype(int)})
    cov["complete"] = cov["days"] == cov["valid_days"]
    cov.index.name = "month"
    return cov
