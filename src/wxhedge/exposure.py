"""Observed weather exposure of ESIF overhead cost (definitions fixed in the research log, 2026-12-09).

Everything here is computed from *observed* power. Prices are held at one assumed tariff, so
variation in cost is variation in overhead volume (and in the overhead share of the billing peak).

Time convention: days and months are local standard time (MST = UTC-7, no DST), matching the
index calculations in ``wxhedge.features.indices``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

MST_OFFSET = pd.Timedelta(hours=-7)

# Fixed 2026-12-09 (revised the same day for regime R1b), before any hedge estimation
# (docs/research_log.md). Only regime R1 days inside these windows are train/test.
TRAIN_START = pd.Timestamp("2016-06-12")
TRAIN_END = pd.Timestamp("2019-12-31")  # inclusive
TEST_START = pd.Timestamp("2020-01-01")
TEST_END = pd.Timestamp("2022-05-08")  # inclusive; R1b starts 2022-05-09 00:00 UTC
MIN_HOURS_PER_DAY = 22
MIN_DAYS_PER_MONTH = 15
MIN_DAYS_PER_MONTH_ROBUST = 25


@dataclass(frozen=True)
class Tariff:
    """Prices used to turn overhead volume into cost. ASSUMED (see config provenance)."""

    energy_per_kwh: float
    distribution_demand_per_kw: float
    gt_demand_summer_per_kw: float
    gt_demand_winter_per_kw: float
    summer_months: tuple[int, ...]

    def demand_rate(self, month: int) -> float:
        gt = self.gt_demand_summer_per_kw if month in self.summer_months else self.gt_demand_winter_per_kw
        return self.distribution_demand_per_kw + gt


def load_tariff(path: Path, energy_case: str = "central") -> Tariff:
    cfg = json.loads(Path(path).read_text())
    spec = cfg["primary_specification"]
    sched = cfg["schedules"][spec["schedule"]]
    return Tariff(
        energy_per_kwh=float(spec["energy_price_sensitivity_per_kwh"][energy_case]),
        distribution_demand_per_kw=float(sched["distribution_demand_per_kw_month"]),
        gt_demand_summer_per_kw=float(sched["gt_demand_per_kw_month"]["summer"]),
        gt_demand_winter_per_kw=float(sched["gt_demand_per_kw_month"]["winter"]),
        summer_months=tuple(spec["summer_months_assumed"]),
    )


def local_standard_naive(index: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """UTC-aware index -> naive MST wall-clock index."""
    if index.tz is None:
        raise ValueError("expected a tz-aware (UTC) index")
    return (index.tz_convert("UTC") + MST_OFFSET).tz_localize(None)


def sample_label(day: pd.Timestamp | pd.Series | pd.DatetimeIndex, regime=None):
    """'train' / 'test' for R1 days inside the fixed windows, else 'post' (R2-R5) or 'excluded'."""
    day = pd.to_datetime(day)
    s = pd.Series(np.asarray(day), dtype="datetime64[ns]")
    out = np.where(
        (s >= TRAIN_START) & (s <= TRAIN_END),
        "train",
        np.where((s >= TEST_START) & (s <= TEST_END), "test", "excluded"),
    )
    if regime is not None:
        reg = np.asarray(regime)
        out = np.where(reg == "R1", out, "post")
    return out


def daily_exposure(hourly: pd.DataFrame, min_hours: int = MIN_HOURS_PER_DAY) -> pd.DataFrame:
    """Daily overhead energy from hourly power (kW == kWh per hour).

    A day is complete if it has >= ``min_hours`` valid overhead hours; its energy is the mean
    hourly overhead x 24 (scaled for the few missing hours). Incomplete days are dropped.
    The regime is the day's modal regime; a day spanning a regime change is dropped.
    """
    df = hourly[["overhead_kw", "it_power_kw", "regime"]].copy()
    df = df[df["overhead_kw"].notna()]
    df["day"] = local_standard_naive(df.index).normalize()
    g = df.groupby("day")
    out = pd.DataFrame(
        {
            "n_hours": g["overhead_kw"].size(),
            "overhead_kw_mean": g["overhead_kw"].mean(),
            "it_kw_mean": g["it_power_kw"].mean(),
            "n_regimes": g["regime"].nunique(),
            "regime": g["regime"].agg(lambda s: s.mode().iloc[0]),
        }
    )
    out = out[(out["n_hours"] >= min_hours) & (out["n_regimes"] == 1)].drop(columns="n_regimes")
    out["overhead_kwh"] = out["overhead_kw_mean"] * 24.0
    out["sample"] = sample_label(out.index, out["regime"])
    return out


def monthly_exposure(
    hourly: pd.DataFrame,
    tariff: Tariff,
    min_days: int = MIN_DAYS_PER_MONTH,
    min_hours: int = MIN_HOURS_PER_DAY,
) -> pd.DataFrame:
    """Monthly observed overhead cost, full-month equivalent (research log 2026-12-09).

    energy: mean daily overhead kWh over complete days x days in month x energy price.
    demand: overhead kW in the hour of the month's highest ``total_kw`` (observed hours of
            complete days) x demand rate. Allocation assumption; hourly, not 15-min.
    """
    daily = daily_exposure(hourly, min_hours=min_hours)
    complete_days = set(daily.index)

    h = hourly[["overhead_kw", "total_kw"]].dropna().copy()
    h["day"] = local_standard_naive(h.index).normalize()
    h = h[h["day"].isin(complete_days)]
    h["month"] = h["day"].dt.to_period("M")
    # Highest facility-total hour per month (first occurrence on ties).
    peak = h.sort_values("total_kw", ascending=False, kind="stable").groupby("month").head(1).set_index("month")

    daily = daily.copy()
    daily["month"] = daily.index.to_period("M")
    g = daily.groupby("month")
    m = pd.DataFrame(
        {
            "n_days": g.size(),
            "daily_kwh_mean": g["overhead_kwh"].mean(),
            "it_mw": g["it_kw_mean"].mean() / 1000.0,
            "regime": g["regime"].agg(lambda s: s.mode().iloc[0]),
            "sample": g["sample"].agg(lambda s: s.mode().iloc[0]),
        }
    )
    m["days_in_month"] = [p.days_in_month for p in m.index]
    m["overhead_kwh"] = m["daily_kwh_mean"] * m["days_in_month"]
    m["peak_overhead_kw"] = peak["overhead_kw"].reindex(m.index)
    m["peak_total_kw"] = peak["total_kw"].reindex(m.index)
    m["energy_cost"] = m["overhead_kwh"] * tariff.energy_per_kwh
    m["demand_rate"] = [tariff.demand_rate(p.month) for p in m.index]
    m["demand_cost"] = m["peak_overhead_kw"] * m["demand_rate"]
    m["total_cost"] = m["energy_cost"] + m["demand_cost"]
    m["calendar_month"] = m.index.month
    m = m[m["n_days"] >= min_days]
    return m.drop(columns="daily_kwh_mean")
