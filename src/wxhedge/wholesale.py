"""Wholesale-priced power exposure and its hedges (spec: docs/wholesale_design.md, frozen 2026-12-12).

Prices enter as tz-aware UTC series in $/MWh; months are calendar months in Texas local time.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .hedging import HedgeFit, fit_hedge

TZ = "America/Chicago"
SEASONS = {"summer": (5, 6, 7, 8, 9), "winter": (11, 12, 1, 2, 3)}


def to_hourly_mean(price: pd.Series) -> pd.Series:
    """Average sub-hourly prices to hours. An hour with missing intervals is left missing."""
    if price.index.tz is None:
        raise ValueError("price index must be tz-aware UTC")
    if price.index.has_duplicates:
        raise ValueError("duplicate timestamps in price series")
    g = price.sort_index().groupby(price.sort_index().index.floor("h"))
    n = g.count()
    return g.mean().where(n == n.max())


def hours_in_month(p: pd.Period) -> int:
    """Hours in a local calendar month, counting daylight-saving changes."""
    a = pd.Timestamp(p.start_time, tz=TZ)
    b = pd.Timestamp((p + 1).start_time, tz=TZ)
    return int((b - a) / pd.Timedelta(hours=1))


def monthly_cost(price_hourly: pd.Series, load_mw: pd.Series | float = 1.0, min_cov: float = 0.99) -> pd.DataFrame:
    """Monthly cost of a load at hourly prices, scaled to the full month; NaN below ``min_cov``."""
    c = (price_hourly * load_mw).dropna()
    per = c.index.tz_convert(TZ).tz_localize(None).to_period("M")
    g = c.groupby(per)
    out = pd.DataFrame({"n": g.size(), "mean": g.mean()})
    out["hours"] = [hours_in_month(p) for p in out.index]
    out["cost"] = (out["mean"] * out["hours"]).where(out["n"] >= min_cov * out["hours"])
    return out[["cost", "hours", "n"]]


def trailing_anomaly(x: pd.Series, years: int = 10, min_years: int = 7) -> pd.Series:
    """Index minus the mean of the same calendar month over the previous ``years`` years."""
    lags = pd.concat([x.shift(12 * k) for k in range(1, years + 1)], axis=1)
    return x - lags.mean(axis=1).where(lags.notna().sum(axis=1) >= min_years)


def season_design(months: pd.PeriodIndex, gas_prev: pd.Series) -> pd.DataFrame:
    """Month effects for the season's months plus the previous month's gas price."""
    d = pd.DataFrame({f"m{m}": (months.month == m).astype(float) for m in sorted(set(months.month))}, index=months)
    d["gas_prev"] = gas_prev.reindex(months).to_numpy()
    return d


def season_hedge(
    y: pd.Series, anomaly: pd.DataFrame, gas_prev: pd.Series, season: str, train_end: str, test_start: str
) -> tuple[HedgeFit, pd.Series, pd.Series]:
    """Fit on training months, return (fit, unhedged test residuals, hedged test residuals)."""
    t = pd.concat([y.rename("y"), gas_prev.rename("gas"), anomaly], axis=1).dropna()
    t = t[t.index.month.isin(SEASONS[season])]
    X, A = season_design(t.index, t["gas"]), t[list(anomaly.columns)]
    tr, te = t.index <= pd.Period(train_end, "M"), t.index >= pd.Period(test_start, "M")
    fit = fit_hedge(X[tr], A[tr], t.loc[tr, "y"])
    e0, e1 = fit.residuals(X[te], A[te], t.loc[te, "y"])
    ix = t.index[te]
    return fit, pd.Series(e0, ix), pd.Series(e1, ix)


def worst_months_mean(x: np.ndarray, share: float = 0.10) -> float:
    """Mean of the largest ``share`` of values (at least one month)."""
    k = max(1, int(np.ceil(share * len(x))))
    return float(np.sort(np.asarray(x))[-k:].mean())


def futures_payoff(settle: pd.Series, entry: pd.Series, hours: pd.Series, mw: pd.Series | float = 1.0) -> pd.Series:
    """Payoff of buying ``mw`` of a monthly future: (average delivered price - entry price) x hours."""
    return (settle - entry) * hours * mw


def hourly_from_local_hour_ending(dates: pd.Series, hour_ending: pd.Series, price: pd.Series) -> pd.Series:
    """Hourly prices labelled by local date and hour ending ("01:00".."24:00") -> UTC hour-beginning index.

    Exact duplicate rows must be removed first. On the autumn clock change the repeated hour appears
    twice; the first occurrence is taken as daylight time, the second as standard time.
    """
    beg = pd.to_datetime(dates.to_numpy(), format="%m/%d/%Y") + pd.to_timedelta(
        hour_ending.str[:2].astype(int).to_numpy() - 1, unit="h")
    beg = pd.Series(beg)
    first = (beg.groupby(beg).cumcount() == 0).to_numpy()
    if (beg.groupby(beg).size() > 2).any():
        raise ValueError("an hour appears more than twice")
    utc = pd.DatetimeIndex(beg).tz_localize(TZ, ambiguous=first, nonexistent="raise").tz_convert("UTC")
    s = pd.Series(price.to_numpy(dtype=float), index=utc).sort_index()
    if s.index.has_duplicates:
        raise ValueError("duplicate UTC hours")
    return s
