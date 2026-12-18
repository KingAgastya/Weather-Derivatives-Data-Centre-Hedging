"""Study 4 inputs: monthly market costs, daily prices, gas and weather indices (all hold-out guarded)."""

from __future__ import annotations

from functools import lru_cache

import pandas as pd

from wxhedge import study4 as s4
from wxhedge.holdout import guard_frame
from wxhedge.paths import DATA_PROCESSED, DATA_RAW
from wxhedge.wholesale import hourly_from_local_hour_ending

ICE_HUB = {"PJMWEST": "PJMWEST", "MASSHUB": "MASSHUB", "MIDC": "MIDC", "PALOVERDE": "PALOVERDE",
           "SP15": "SP15", "NP15": "NP15"}
PJM_COL = {"COMED": "ComEd LMP", "DOM": "Dominion Energy LMP"}


# --- gas -------------------------------------------------------------------------------

@lru_cache(None)
def gas_prev_spot() -> pd.Series:
    """Previous month's Henry Hub spot average ($/MMBtu), indexed by the month it is used in."""
    g = pd.read_csv(DATA_RAW / "eia" / "fred_MHHNGSP.csv", parse_dates=["observation_date"])
    s = pd.Series(g["MHHNGSP"].to_numpy(float), index=g["observation_date"].dt.to_period("M"))
    s = guard_frame(s)  # the spot for month t-1 must itself be before the cutoff in discovery
    out = s.shift(1, freq="M")
    return guard_frame(out)


@lru_cache(None)
def gas_futures_months() -> pd.DataFrame:
    from wxhedge.data.gas import load_gas_futures, monthly_gas_quantities

    q = monthly_gas_quantities(load_gas_futures())
    return guard_frame(q[["F_final", "F_may"]].astype(float))


# --- weather -------------------------------------------------------------------------------

@lru_cache(None)
def city_daily(city: str) -> pd.DataFrame:
    return pd.read_parquet(DATA_PROCESSED / f"ghcnd_{s4.CITY[city]}_daily.parquet")


@lru_cache(None)
def city_table(city: str, i6: tuple[float, int] | None = None) -> pd.DataFrame:
    return s4.city_indices(city_daily(city), i6)


def market_index_table(key: str, i6: tuple[float, int] | None = None, home: str | None = None) -> pd.DataFrame:
    m = s4.MARKETS[key]
    cities = set(s4.BASKETS[m.basket]) | {home or m.home}
    tables = {c: city_table(c, i6) for c in cities}
    return s4.market_indices(m, tables, home)


# --- prices ------------------------------------------------------------------------------

@lru_cache(None)
def houston_hourly() -> pd.Series:
    h = pd.read_csv(DATA_RAW / "ercot" / "hf" / "adenny2_ERCOT_AUS_HOU_merged.csv", low_memory=False)
    h = h.loc[h["Region"] == "HB_HOUSTON", ["Date", "Hour", "Settlement Point Price"]].drop_duplicates()
    s = hourly_from_local_hour_ending(h["Date"], h["Hour"], h["Settlement Point Price"])
    return guard_frame(s)


@lru_cache(None)
def hourly_prices(key: str, years: tuple[int, ...] | None = None) -> pd.Series:
    if key == "NYC":
        from wxhedge.data.power_markets import load_nyiso_zone

        return load_nyiso_zone("N.Y.C.")
    if key in PJM_COL:
        from wxhedge.data.power_markets import load_eia_archive

        yrs = years or (2020, 2021)
        return load_eia_archive("pjm", "da", [PJM_COL[key]], list(yrs))[PJM_COL[key]]
    if key == "HOUSTON":
        return houston_hourly()
    raise KeyError(key)


@lru_cache(None)
def ice_daily(key: str) -> pd.Series:
    from wxhedge.data.ice import load_ice

    d = load_ice(ICE_HUB[key])
    return d["price_wavg"].astype(float)


def market_cost(key: str, years: tuple[int, ...] | None = None) -> pd.Series:
    """Monthly cost, $ per MW of index-priced load."""
    m = s4.MARKETS[key]
    if m.kind == "ice":
        return s4.monthly_cost_ice(ice_daily(key))
    return s4.monthly_cost_hourly(hourly_prices(key, years), m.tz)


def daily_price(key: str) -> pd.Series:
    """Daily mean price by local date (hourly markets) or the on-peak price (ICE)."""
    m = s4.MARKETS[key]
    if m.kind == "ice":
        s = ice_daily(key)
        return s[s.index.day_of_week < 5]
    p = hourly_prices(key)
    loc = p.index.tz_convert(m.tz).tz_localize(None)
    g = pd.Series(p.to_numpy(), index=loc).groupby(loc.normalize())
    return g.mean().where(g.size() >= 23)
