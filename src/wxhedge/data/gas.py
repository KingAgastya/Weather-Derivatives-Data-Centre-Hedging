"""
NYMEX Henry Hub natural gas futures, contracts 1-4, daily (EIA series RNGC1-RNGC4).

Source files: data/raw/gas/RNGC{1..4}d.xls (``wxhedge.data.sources.GAS_FUTURES_RESOURCES``),
sheet "Data 1": two title rows, then ``Date`` and the settlement price in $/MMBtu.
EIA defines contract k as the k-th nearest delivery month: on any trade date contract 1
is the next calendar month's contract until it expires, then the following one.

Hold-out: each EIA file holds the full history, including confirmation-period rows. The
reader passes every series through ``wxhedge.holdout.guard_frame`` on the trade date as
soon as it is parsed, so nothing dated 2022-01-01 or later leaves this module (unless the
confirmation run is unlocked). Derived monthly quantities are also restricted to delivery
months that end before the cutoff: F(t) for January 2022 is not computed in discovery,
even though its last trading day falls in December 2021.

Expiry convention (NYMEX NG): trading terminates three business days before the first
calendar day of the delivery month (equivalently, on the third-last business day of the
prior month). ``last_trade_date`` implements this for any holiday list. Calendars:

* ``federal_holidays``: the US federal calendar (pandas ``USFederalHolidayCalendar``),
  the simple approximation. Against the EIA trade dates it is wrong in identifiable
  ways: it misses Good Friday (CME energy closed; e.g. April 2013 contract) and treats a
  Saturday New Year's Day observed on 31 December as a closure (CME open; e.g.
  2010-12-31). Missing a closure can put the computed date one business day *after* the
  true expiry, when contract 1 has already rolled to the next month.
* ``nymex_holidays`` (primary): the federal calendar adjusted toward the exchange calendar:
  Columbus Day, Veterans Day, Juneteenth before 2022 and New Year's Day observed on
  31 December removed; Good Friday and three market-wide closures seen in the data added
  (1994-04-27, 2001-09-11 to 09-14, 2004-06-11). Only Memorial Day, Thanksgiving,
  Christmas, Good Friday and ad-hoc closures can fall in the last three business days of
  a month, so these are the only adjustments that can move an expiry. Still an
  approximation (UNVERIFIED against CME's published expiry calendar).
* ``observed_holidays``: weekdays with no EIA row. Reported for comparison only, because
  the EIA files miss some trading days (most days after Thanksgiving, e.g.) and carry rows
  on some exchange holidays (e.g. 2018-12-25, 2019-11-28).

The expiry used is the earlier of the ``nymex_holidays`` and federal dates. A date before
the true expiry still prices month t's contract (at worst one day early), whereas a date
after it prices the next month's. In 1994-2021 the two differ only where the federal
calendar misses a closure (Good Friday, 1994-04-27), so the NYMEX date is used, and for
the January contracts after a Saturday New Year's Day (1994, 2000, 2005, 2011), where the
earlier federal date is used. The EIA files have no 31 December row in 1993, 1999 and
2004, so the federal date is probably right there; in 2010 they have one, so January 2011
is probably priced one trading day before its final settlement. If the expiry has no EIA
row, ``F_final`` is taken from the last EIA row before it (at most three business days
back, still the same contract) and ``F_fallback`` is set.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd
from pandas.tseries.holiday import GoodFriday, USFederalHolidayCalendar
from pandas.tseries.offsets import CustomBusinessDay

from wxhedge.holdout import CUTOFF, confirmation_unlocked, guard_frame
from wxhedge.paths import DATA_RAW

RAW_GAS = DATA_RAW / "gas"
CONTRACTS = (1, 2, 3, 4)
STRIP_MONTHS = (6, 7, 8, 9)  # June-September, bought on the first trading day of May


def parse_eia_futures_sheet(raw: pd.DataFrame, name: str) -> pd.Series:
    """Parse an EIA 'Data 1' sheet read with ``header=2`` (columns: Date, value); guarded."""
    if raw.shape[1] < 2:
        raise ValueError("EIA sheet needs a date and a value column")
    date = pd.to_datetime(raw.iloc[:, 0], errors="coerce")
    val = pd.to_numeric(raw.iloc[:, 1], errors="coerce")
    s = pd.Series(val.to_numpy(), index=pd.DatetimeIndex(date, name="date"), name=name)
    s = guard_frame(s[s.index.notna()])  # hold-out first; nothing below sees later rows
    s = s.dropna().sort_index()
    if s.index.duplicated().any():
        raise ValueError(f"{name}: duplicate dates")
    return s


def load_gas_futures(raw_dir: Path = RAW_GAS) -> pd.DataFrame:
    """Daily settlements, columns c1..c4 ($/MMBtu), indexed by trade date; guarded."""
    cols = {}
    for k in CONTRACTS:
        raw = pd.read_excel(raw_dir / f"RNGC{k}d.xls", sheet_name="Data 1", header=2, engine="xlrd")
        cols[f"c{k}"] = parse_eia_futures_sheet(raw, f"c{k}")
    return guard_frame(pd.concat(cols, axis=1).sort_index())


# --- expiry and roll -----------------------------------------------------------------

def federal_holidays(start="1990-01-01", end="2035-12-31") -> pd.DatetimeIndex:
    return USFederalHolidayCalendar().holidays(start=start, end=end)


SPECIAL_CLOSURES = pd.DatetimeIndex(
    ["1994-04-27", "2001-09-11", "2001-09-12", "2001-09-13", "2001-09-14", "2004-06-11"]
)


def nymex_holidays(start="1990-01-01", end="2035-12-31") -> pd.DatetimeIndex:
    """Approximate NYMEX energy closures (adjustments listed in the module docstring)."""
    fed = USFederalHolidayCalendar().holidays(start=start, end=end, return_name=True)
    drop = fed.str.contains("Columbus|Veterans") | (
        fed.str.contains("Juneteenth") & (fed.index.year < 2022)
    ) | ((fed == "New Year's Day") & (fed.index.month == 12))
    keep = pd.DatetimeIndex(fed.index[~drop.to_numpy()])
    gf = pd.DatetimeIndex(GoodFriday.dates(start, end))
    sp = SPECIAL_CLOSURES[(SPECIAL_CLOSURES >= pd.Timestamp(start)) & (SPECIAL_CLOSURES <= pd.Timestamp(end))]
    return keep.union(gf).union(sp)


def observed_holidays(trade_dates: Iterable, start=None, end=None) -> pd.DatetimeIndex:
    """Weekdays inside [start, end] (default: the data span) with no observation."""
    td = pd.DatetimeIndex(trade_dates).normalize().unique()
    start = pd.Timestamp(start) if start is not None else td.min()
    end = pd.Timestamp(end) if end is not None else td.max()
    return pd.bdate_range(start, end).difference(td)


def last_trade_date(delivery_month, holidays: Iterable | None = None) -> pd.Timestamp:
    """Final trading day of the NG contract for ``delivery_month``: the third business day
    before the first calendar day of that month. ``holidays`` default: US federal."""
    first = pd.Period(delivery_month, freq="M").start_time.normalize()
    if holidays is None:
        holidays = federal_holidays(first - pd.Timedelta(days=40), first)
    cbd = CustomBusinessDay(holidays=list(pd.DatetimeIndex(holidays)))
    return (first - 3 * cbd).normalize()


def _allowed_months(months: pd.PeriodIndex) -> pd.PeriodIndex:
    """Delivery months the hold-out lets discovery compute (month must end before CUTOFF)."""
    if confirmation_unlocked():
        return months
    return months[months.end_time < CUTOFF]


def monthly_gas_quantities(fut: pd.DataFrame, months: pd.PeriodIndex | None = None) -> pd.DataFrame:
    """Per delivery month t (PeriodIndex 'M'):

    * ``expiry``: last trading day. The rule is applied on all three calendars
      (``expiry_nymex``, ``expiry_federal``, ``expiry_observed``); ``expiry`` is the
      earlier of the ``nymex_holidays`` and federal dates (see module docstring).
    * ``F_final``: contract 1 settlement on ``expiry`` (the final settlement F(t));
      ``F_date`` the date used and ``F_fallback`` True if ``expiry`` had no EIA row.
    * For June-September only: ``strip_date`` (first trading day of May of that year with
      all four contracts priced), ``strip_contract`` (k = month - 5) and ``F_may``
      (contract k on ``strip_date``), i.e. F(t | May).

    Months whose expiry or strip date is outside the data are left NaN. Months that do not
    end before the hold-out cutoff are not computed at all.
    """
    fut = guard_frame(fut)
    td = fut.index.normalize()
    if months is None:
        months = pd.period_range(td.min().to_period("M") + 1, td.max().to_period("M") + 2, freq="M")
    months = _allowed_months(pd.PeriodIndex(months, freq="M"))
    lo, hi = td.min() - pd.Timedelta(days=60), td.max() + pd.Timedelta(days=90)
    hol = nymex_holidays(lo, hi)
    hol_fed = federal_holidays(lo, hi)
    hol_obs = observed_holidays(td)
    c1 = fut["c1"].dropna()
    rows = []
    for t in months:
        e_ny, e_fed, e_obs = (last_trade_date(t, h) for h in (hol, hol_fed, hol_obs))
        e = min(e_ny, e_fed)  # too early still prices month t's contract; too late does not
        row = {
            "month": t,
            "expiry": e,
            "expiry_nymex": e_ny,
            "expiry_federal": e_fed,
            "expiry_observed": e_obs,
            "F_date": pd.NaT,
            "F_fallback": False,
            "F_final": float("nan"),
            "strip_date": pd.NaT,
            "strip_contract": pd.NA,
            "F_may": float("nan"),
        }
        if c1.index.min() <= e <= c1.index.max():
            prior = c1.loc[:e]
            d = prior.index[-1]
            # fall back at most 3 business days: before expiry, contract 1 is still month t
            if d == e or d >= e - 3 * CustomBusinessDay(holidays=list(hol)):
                row.update(F_date=d, F_fallback=bool(d != e), F_final=float(prior.iloc[-1]))
        if t.month in STRIP_MONTHS:
            may = fut.loc[f"{t.year}-05-01":f"{t.year}-05-31", ["c1", "c2", "c3", "c4"]].dropna()
            if len(may):
                d0 = may.index[0]
                k = t.month - 5
                # contract 1 on d0 must be June: the May contract expired before May 1
                if last_trade_date(pd.Period(f"{t.year}-05", "M"), hol) < d0:
                    row.update(strip_date=d0, strip_contract=k, F_may=float(may.at[d0, f"c{k}"]))
        rows.append(row)
    out = pd.DataFrame(rows).set_index("month")
    out.index = pd.PeriodIndex(out.index, freq="M")
    out["expiry_differs_federal"] = out["expiry"] != out["expiry_federal"]
    out["expiry_differs_observed"] = out["expiry"] != out["expiry_observed"]
    return guard_frame(out)
