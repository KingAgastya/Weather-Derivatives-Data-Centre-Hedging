"""
Candidate monthly weather indices (pre-registered list: docs/index_candidates.md).

Every index settles over one calendar month at the settlement station, with
days defined in Local Standard Time (MST = UTC-7, no daylight saving), which
matches how GHCN-Daily defines a day for US first-order stations.

Thresholds are explicit parameters. ``DEFAULT_PARAMS`` holds *provisional*
conventions (market or literature defaults), never values fitted to ESIF.
Final values are set either from facility physics or from the training window
only (selection protocol in docs/index_candidates.md).

Missing data policy
-------------------
* Daily-based indices: a month with any missing day returns NaN (no infilling).
* Hourly-based indices: a month needs >= ``min_hourly_coverage`` of its hours.
  Sums and counts are then scaled by expected/available hours (a missing hour is
  assumed to look like the month's observed hours). Maxima and run lengths are not
  scaled and may be slightly understated when hours are missing.
* A daily statistic derived from hourly data needs >= ``min_hours_per_day`` hours.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MST = pd.Timedelta(hours=-7)

# ---------------------------------------------------------------------------
# Elementwise building blocks
# ---------------------------------------------------------------------------


def excess(x, base):
    """max(x - base, 0), NaN preserved."""
    return (x - base).clip(lower=0)


def deficit(x, base):
    """max(base - x, 0), NaN preserved."""
    return (base - x).clip(lower=0)


def c_to_f(x):
    return x * 9.0 / 5.0 + 32.0


def thi(t_c, rh_pct):
    """Temperature-humidity index, NRC (1971) livestock form (dimensionless, °F-like scale)."""
    return (1.8 * t_c + 32.0) - (0.55 - 0.0055 * rh_pct) * (1.8 * t_c - 26.0)


def longest_run(flags: pd.Series) -> int:
    """Longest run of consecutive True values (NaN breaks a run)."""
    best = cur = 0
    for v in flags.to_numpy():
        cur = cur + 1 if v is True or v == 1 else 0
        best = max(best, cur)
    return int(best)


def days_in_runs(flags: pd.Series, min_len: int) -> int:
    """Number of True days belonging to runs of at least ``min_len`` consecutive days."""
    total = cur = 0
    for v in list(flags.to_numpy()) + [False]:
        if v is True or v == 1:
            cur += 1
        else:
            if cur >= min_len:
                total += cur
            cur = 0
    return int(total)


# ---------------------------------------------------------------------------
# Monthly aggregation with completeness rules
# ---------------------------------------------------------------------------


def _month(idx: pd.DatetimeIndex) -> pd.PeriodIndex:
    return idx.to_period("M")


def monthly_daily(series: pd.Series, how) -> pd.Series:
    """Aggregate a daily series (complete calendar) to months; NaN if any day is missing."""
    g = series.groupby(_month(series.index))
    complete = g.apply(lambda s: s.notna().all())
    if callable(how):
        out = g.apply(lambda s: how(s) if s.notna().all() else np.nan)
    else:
        out = g.agg(how)
    return out.where(complete).astype(float)


def to_local_standard(hourly: pd.DataFrame) -> pd.DataFrame:
    """Shift a UTC-indexed hourly frame to naive Local Standard Time (MST)."""
    idx = hourly.index
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    out = hourly.copy()
    out.index = idx + MST
    return out


def monthly_hourly(series: pd.Series, how: str, min_coverage: float) -> pd.Series:
    """Aggregate an hourly LST series (one value per hour, NaN or absent = missing) to months.

    how: "sum" | "mean" | "max". Sums are scaled to the full month's hour count.
    """
    m = _month(series.index)
    g = series.groupby(m)
    n_obs = g.count()
    periods = n_obs.index
    expected = pd.Series(periods.days_in_month * 24, index=periods)
    cov = n_obs / expected
    if how == "sum":
        out = g.sum(min_count=1) * expected / n_obs
    elif how == "mean":
        out = g.mean()
    elif how == "max":
        out = g.max()
    else:
        raise ValueError(how)
    return out.where(cov >= min_coverage).astype(float)


def daily_from_hourly(series: pd.Series, how: str, min_hours: int) -> pd.Series:
    """Daily (LST) statistic from hourly LST data; NaN for days with too few hours."""
    g = series.groupby(series.index.floor("D"))
    out = g.agg(how).where(g.count() >= min_hours)
    full = pd.date_range(out.index.min(), out.index.max(), freq="D")
    return out.reindex(full)


# ---------------------------------------------------------------------------
# Candidate registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class IndexSpec:
    id: str
    group: str
    name: str
    unit: str
    source: str  # "daily" | "hourly" | "pending" | "discussion"
    definition: str


DEFAULT_PARAMS = {
    # name: (value, provenance of the provisional default)
    "cdd_base_f": (65.0, "US exchange convention"),
    "tmax_base_c": (30.0, "provisional round value"),
    "tmin_base_c": (15.0, "provisional round value"),
    "cdh_base_c": (18.0, "≈65 °F, consistent with CDD convention"),
    "hot_day_tmax_c": (32.2, "90 °F, common US heat threshold"),
    "heatwave_tmax_c": (34.0, "PLACEHOLDER; rule: 95th pct of Jun–Sep Tmax in training window"),
    "heatwave_min_days": (3, "common heatwave definition"),
    "switch_temp_c": (15.0, "PLACEHOLDER; rule: dry-cooler/tower switch-over estimated from ESIF training data"),
    "wbdd_base_c": (12.0, "provisional round value"),
    "wbdh_base_c": (15.0, "provisional round value"),
    "dpdd_base_c": (10.0, "provisional round value"),
    "thi_base": (72.0, "livestock heat-stress convention (borrowed)"),
    "dryhot_t_c": (27.0, "provisional"),
    "dryhot_rh_pct": (20.0, "provisional"),
    "calm_wind_ms": (1.5, "provisional; ≈ calm/light-air boundary"),
    "hdd_base_f": (65.0, "US exchange convention"),
    "freeze_c": (-10.0, "provisional hard-freeze threshold"),
    "min_hourly_coverage": (0.90, "design choice"),
    "min_hours_per_day": (20, "design choice"),
}


def default_params() -> dict:
    return {k: v[0] for k, v in DEFAULT_PARAMS.items()}


CANDIDATES: tuple[IndexSpec, ...] = (
    IndexSpec("A01_cdd_avg", "A", "Cooling degree days, daily average", "°F-day", "daily", "Σ max(Tavg_F − cdd_base_f, 0), Tavg=(Tmax+Tmin)/2"),
    IndexSpec("A02_cdd_max", "A", "Degree days on daily maximum", "°C-day", "daily", "Σ max(Tmax − tmax_base_c, 0)"),
    IndexSpec("A03_warm_nights", "A", "Degree days on daily minimum", "°C-day", "daily", "Σ max(Tmin − tmin_base_c, 0)"),
    IndexSpec("A04_cdh", "A", "Cooling degree hours", "°C-h", "hourly", "Σ_hours max(T − cdh_base_c, 0)"),
    IndexSpec("A05_mean_temp", "A", "Monthly mean temperature", "°C", "daily", "mean(Tavg)"),
    IndexSpec("A06_hot_days", "A", "Hot-day count", "days", "daily", "#{days: Tmax ≥ hot_day_tmax_c}"),
    IndexSpec("A07_longest_hot_run", "A", "Longest heat streak", "days", "daily", "longest run of days with Tmax ≥ hot_day_tmax_c (within month)"),
    IndexSpec("A08_heatwave_days", "A", "Heatwave days", "days", "daily", "days in runs ≥ heatwave_min_days with Tmax ≥ heatwave_tmax_c"),
    IndexSpec("A09_hours_above_switch", "A", "Hours above dry-cooler switch-over", "h", "hourly", "#{hours: T ≥ switch_temp_c}"),
    IndexSpec("A10_mean_dtr", "A", "Mean diurnal temperature range", "°C", "daily", "mean(Tmax − Tmin)"),
    IndexSpec("A11_temp_sd", "A", "Within-month temperature variability", "°C", "daily", "SD(Tavg) within month"),
    IndexSpec("B12_wbdd", "B", "Wet-bulb degree days", "°C-day", "hourly", "Σ_days max(mean_day(Twb) − wbdd_base_c, 0)"),
    IndexSpec("B13_wbdh", "B", "Wet-bulb degree hours", "°C-h", "hourly", "Σ_hours max(Twb − wbdh_base_c, 0)"),
    IndexSpec("B14_mean_daily_max_twb", "B", "Mean daily maximum wet-bulb", "°C", "hourly", "mean over days of max_day(Twb)"),
    IndexSpec("B15_dpdd", "B", "Dew-point degree days", "°C-day", "hourly", "Σ_days max(mean_day(Td) − dpdd_base_c, 0)"),
    IndexSpec("B16_thi_hours", "B", "Temperature-humidity index degree hours", "THI-h", "hourly", "Σ_hours max(THI − thi_base, 0)"),
    IndexSpec("B17_dry_hot_hours", "B", "Dry-hot hours", "h", "hourly", "#{hours: T ≥ dryhot_t_c and RH ≤ dryhot_rh_pct}"),
    IndexSpec("C18_calm_hours", "C", "Calm hours", "h", "hourly", "#{hours: wind ≤ calm_wind_ms}"),
    IndexSpec("C19_hdd", "C", "Heating degree days", "°F-day", "daily", "Σ max(hdd_base_f − Tavg_F, 0)"),
    IndexSpec("C20_freeze_hours", "C", "Hard-freeze hours", "h", "hourly", "#{hours: T ≤ freeze_c}"),
    IndexSpec("C21_snowfall", "C", "Snowfall total", "mm", "daily", "Σ SNOW"),
    IndexSpec("C22_precip", "C", "Precipitation total", "mm", "daily", "Σ PRCP"),
    IndexSpec("C23_solar", "C", "Solar radiation", "kWh/m²", "pending", "NOT COMPUTED: needs NREL SRRL irradiance data"),
    IndexSpec("C24_smoke_haze_days", "C", "Smoke/haze days", "days", "daily", "#{days with GHCN WT08 reported}"),
    IndexSpec("C25_drought", "C", "Drought", "-", "discussion", "NOT COMPUTED: affects tower water cost, which is not observed"),
)


def compute_monthly_indices(
    daily: pd.DataFrame,
    hourly: pd.DataFrame | None,
    params: dict | None = None,
) -> pd.DataFrame:
    """Compute all computable candidates.

    daily:  complete daily calendar with tmax_c, tmin_c, tavg_c (+ optional snow_mm,
            prcp_mm, wt_smoke_haze).
    hourly: LST-indexed hourly frame with temp_c, rh_pct, twb_c, dewpoint_c, wind_ms
            (one row per hour; use ``to_local_standard`` first). May be None.
    Returns a DataFrame indexed by monthly Period, one column per candidate id.
    """
    p = default_params() | (params or {})
    d = daily
    tavg_f = c_to_f(d["tavg_c"])
    out = {
        "A01_cdd_avg": monthly_daily(excess(tavg_f, p["cdd_base_f"]), "sum"),
        "A02_cdd_max": monthly_daily(excess(d["tmax_c"], p["tmax_base_c"]), "sum"),
        "A03_warm_nights": monthly_daily(excess(d["tmin_c"], p["tmin_base_c"]), "sum"),
        "A05_mean_temp": monthly_daily(d["tavg_c"], "mean"),
        "A06_hot_days": monthly_daily((d["tmax_c"] >= p["hot_day_tmax_c"]).astype(float).where(d["tmax_c"].notna()), "sum"),
        "A07_longest_hot_run": monthly_daily(
            (d["tmax_c"] >= p["hot_day_tmax_c"]).where(d["tmax_c"].notna()), lambda s: longest_run(s)
        ),
        "A08_heatwave_days": monthly_daily(
            (d["tmax_c"] >= p["heatwave_tmax_c"]).where(d["tmax_c"].notna()),
            lambda s: days_in_runs(s, int(p["heatwave_min_days"])),
        ),
        "A10_mean_dtr": monthly_daily(d["tmax_c"] - d["tmin_c"], "mean"),
        "A11_temp_sd": monthly_daily(d["tavg_c"], "std"),
        "C19_hdd": monthly_daily(deficit(tavg_f, p["hdd_base_f"]), "sum"),
    }
    if "snow_mm" in d:
        out["C21_snowfall"] = monthly_daily(d["snow_mm"], "sum")
    if "prcp_mm" in d:
        out["C22_precip"] = monthly_daily(d["prcp_mm"], "sum")
    if "wt_smoke_haze" in d:
        out["C24_smoke_haze_days"] = monthly_daily(d["wt_smoke_haze"], "sum")

    if hourly is not None:
        h = hourly
        cov, mh = p["min_hourly_coverage"], int(p["min_hours_per_day"])

        def hcount(mask, valid):
            return monthly_hourly(mask.astype(float).where(valid), "sum", cov)

        t, twb, td, rh, w = h["temp_c"], h["twb_c"], h["dewpoint_c"], h["rh_pct"], h["wind_ms"]
        out["A04_cdh"] = monthly_hourly(excess(t, p["cdh_base_c"]), "sum", cov)
        out["A09_hours_above_switch"] = hcount(t >= p["switch_temp_c"], t.notna())
        twb_day = daily_from_hourly(twb, "mean", mh)
        out["B12_wbdd"] = monthly_daily(excess(twb_day, p["wbdd_base_c"]), "sum")
        out["B13_wbdh"] = monthly_hourly(excess(twb, p["wbdh_base_c"]), "sum", cov)
        out["B14_mean_daily_max_twb"] = monthly_daily(daily_from_hourly(twb, "max", mh), "mean")
        out["B15_dpdd"] = monthly_daily(excess(daily_from_hourly(td, "mean", mh), p["dpdd_base_c"]), "sum")
        out["B16_thi_hours"] = monthly_hourly(excess(thi(t, rh), p["thi_base"]), "sum", cov)
        out["B17_dry_hot_hours"] = hcount(
            (t >= p["dryhot_t_c"]) & (rh <= p["dryhot_rh_pct"]), t.notna() & rh.notna()
        )
        out["C18_calm_hours"] = hcount(w <= p["calm_wind_ms"], w.notna())
        out["C20_freeze_hours"] = hcount(t <= p["freeze_c"], t.notna())

    order = [c.id for c in CANDIDATES if c.id in out]
    return pd.DataFrame(out)[order].sort_index()
