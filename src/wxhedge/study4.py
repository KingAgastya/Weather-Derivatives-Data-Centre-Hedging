"""
Study 4 core: exposure, weather indices, payoff structures, hedge fits, walk-forward
evaluation and bootstraps (design: docs/study4_plan.md; fixed choices: research log 2026-12-18).

Units: costs are $ per month per MW of index-priced load. Facility dollars = x INDEX_MW.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from wxhedge.features.indices import c_to_f, monthly_daily
from wxhedge.hedging import fit_hedge
from wxhedge.wholesale import trailing_anomaly

# --- Facility (ASSUMED) ---------------------------------------------------------
IT_MW, PUE, INDEX_SHARE = 100.0, 1.25, 0.60
INDEX_MW = IT_MW * PUE * INDEX_SHARE  # 75 MW bought at the index price

SUMMER = (5, 6, 7, 8, 9)  # W (month-ahead)
GAS_SUMMER = (6, 7, 8, 9)  # G, G+W (budget fixed on the first trading day of May)
CME_DOLLARS = 20.0
ICE_PEAK_HOURS = 16

# --- Markets ---------------------------------------------------------------------
CITY = {
    "ATL": "USW00013874", "BOS": "USW00014739", "BUR": "USW00023152", "ORD": "USW00094846",
    "CVG": "USW00093814", "DFW": "USW00003927", "IAH": "USW00012960", "LAS": "USW00023169",
    "MSP": "USW00014922", "LGA": "USW00014732", "PHL": "USW00013739", "PDX": "USW00024229",
    "SAC": "USW00023232", "IAD": "USW00093738", "DCA": "USW00013743", "PHX": "USW00023183",
}
CME_CITIES = {"ATL", "BOS", "BUR", "ORD", "CVG", "DFW", "IAH", "LAS", "MSP", "LGA", "PHL", "PDX", "SAC"}

BASKETS = {  # I4, equal weights (fixed 2026-12-18, before any discovery result)
    "PJM": ("PHL", "ORD", "CVG"),
    "NY": ("LGA", "PHL", "BOS"),
    "NE": ("BOS", "LGA"),
    "WEST": ("PDX", "SAC", "BUR", "LAS"),
    "ERCOT": ("DFW", "IAH"),
}


@dataclass(frozen=True)
class Market:
    key: str
    label: str
    kind: str  # "hourly" | "ice"
    tz: str
    home: str  # city for local indices I1, I2, I3, I5
    basket: str  # key into BASKETS for I4
    group: str  # "A" | "B" | "D" (discovery only)
    flagship: bool = False
    proxy_of: str | None = None  # PJM zones: scaled from this market's model
    alt_home: tuple[str, ...] = field(default_factory=tuple)  # robustness stations


MARKETS = {
    m.key: m
    for m in (
        Market("NYC", "New York (NYISO N.Y.C.)", "hourly", "America/New_York", "LGA", "NY", "A", True),
        Market("COMED", "Chicago (PJM ComEd)", "hourly", "America/New_York", "ORD", "PJM", "A", True, "PJMWEST"),
        Market("DOM", "Northern Virginia (PJM Dominion)", "hourly", "America/New_York", "PHL", "PJM", "A", True,
               "PJMWEST", ("IAD",)),
        Market("PJMWEST", "PJM West hub (ICE)", "ice", "America/New_York", "PHL", "PJM", "A"),
        Market("MASSHUB", "New England (ICE Mass Hub)", "ice", "America/New_York", "BOS", "NE", "X"),  # failed Gate A
        Market("MIDC", "Oregon (ICE Mid-C)", "ice", "America/Los_Angeles", "PDX", "WEST", "A", True),
        Market("PALOVERDE", "Phoenix (ICE Palo Verde)", "ice", "America/Phoenix", "LAS", "WEST", "B", False, None,
               ("PHX",)),
        Market("SP15", "Southern California (ICE SP15)", "ice", "America/Los_Angeles", "BUR", "WEST", "B"),
        Market("NP15", "Bay Area (ICE NP15)", "ice", "America/Los_Angeles", "SAC", "WEST", "B"),
        Market("HOUSTON", "Houston (ERCOT, seen in Study 3)", "hourly", "America/Chicago", "IAH", "ERCOT", "D"),
    )
}

# --- Exposure ----------------------------------------------------------------------


def local_month_hours(period: pd.Period, tz: str) -> int:
    a = pd.Timestamp(period.start_time.date(), tz=tz)
    b = pd.Timestamp((period + 1).start_time.date(), tz=tz)
    return int((b - a) / pd.Timedelta(hours=1))


def monthly_cost_hourly(price_utc: pd.Series, tz: str, min_cov: float = 0.99) -> pd.Series:
    """$ per MW per local calendar month; months below ``min_cov`` of their hours are NaN (no infilling)."""
    s = price_utc.dropna()
    local = s.index.tz_convert(tz)
    months = local.tz_localize(None).to_period("M")
    g = s.groupby(months)
    out = pd.DataFrame({"n": g.size(), "mean": g.mean()})
    out["hours"] = [local_month_hours(p, tz) for p in out.index]
    return (out["mean"] * out["hours"]).where(out["n"] >= min_cov * out["hours"]).rename("cost")


def us_business_days(period: pd.Period) -> pd.DatetimeIndex:
    from pandas.tseries.holiday import USFederalHolidayCalendar

    days = pd.date_range(period.start_time, period.end_time.normalize(), freq="D")
    hol = USFederalHolidayCalendar().holidays(days[0], days[-1])
    return days[(days.day_of_week < 5) & ~days.isin(hol)]


def monthly_cost_ice(price_daily: pd.Series, min_cov: float = 0.90) -> pd.Series:
    """On-peak block cost, $ per MW per month: mean daily on-peak price x 16 h x weekday count.

    ``price_daily`` is indexed by delivery day (one value per delivered day). A month needs at
    least ``min_cov`` of its US business days priced. Off-peak hours are not in the data.
    """
    s = price_daily.dropna()
    s = s[s.index.day_of_week < 5]
    months = s.index.to_period("M")
    rows = {}
    for p, v in s.groupby(months):
        bd = us_business_days(p)
        n = v.index.normalize().isin(bd).sum()
        rows[p] = v.mean() * ICE_PEAK_HOURS * len(bd) if n >= min_cov * len(bd) else np.nan
    out = pd.Series(rows, name="cost", dtype=float)
    out.index = pd.PeriodIndex(out.index, freq="M")
    return out


# --- Weather indices -------------------------------------------------------------------


def daily_f(daily: pd.DataFrame) -> pd.DataFrame:
    """Daily °F frame on a complete calendar (invalid days NaN)."""
    d = daily.copy()
    d.index = pd.DatetimeIndex(d.index)
    full = pd.date_range(d.index.min(), d.index.max(), freq="D")
    d = d.reindex(full)
    ok = d["valid"].fillna(False).astype(bool)
    tx = c_to_f(d["tmax_c"]).where(ok)
    tn = c_to_f(d["tmin_c"]).where(ok)
    return pd.DataFrame({"tmax": tx, "tmin": tn, "tavg": (tx + tn) / 2})


def run_flags(flag: pd.Series, min_len: int) -> pd.Series:
    """True on days that belong to a run of at least ``min_len`` consecutive True days (NaN breaks runs)."""
    f = flag.fillna(False).astype(bool).to_numpy()
    out = np.zeros(len(f), dtype=bool)
    i = 0
    while i < len(f):
        if f[i]:
            j = i
            while j < len(f) and f[j]:
                j += 1
            if j - i >= min_len:
                out[i:j] = True
            i = j
        else:
            i += 1
    return pd.Series(out, index=flag.index)


def heat_threshold(d: pd.DataFrame, start: int = 1991, end: int = 2021, q: float = 0.90) -> float:
    """I3 threshold: 90th percentile of May-Sep Tmax over the discovery climatology (weather only)."""
    m = d[(d.index.year >= start) & (d.index.year <= end) & d.index.month.isin(SUMMER)]
    return float(m["tmax"].quantile(q))


def degree_run_index(d: pd.DataFrame, base: float, min_run: int) -> pd.Series:
    """Daily Tmax degree-days above ``base`` counted only on days in runs >= ``min_run`` above base (I6 family)."""
    ex = (d["tmax"] - base).clip(lower=0)
    in_run = run_flags(d["tmax"] > base, min_run)
    return (ex * in_run).where(d["tmax"].notna())


def city_indices(daily: pd.DataFrame, i6: tuple[float, int] | None = None) -> pd.DataFrame:
    """Monthly I1, I2, I3, I5 (and I6 if given) for one station; months with any missing day are NaN."""
    d = daily_f(daily)
    thr = heat_threshold(d)
    hot = (d["tmax"] >= thr).where(d["tmax"].notna())
    run = run_flags(hot, 3).astype(float).where(d["tmax"].notna())
    cols = {
        "I1": (d["tavg"] - 65).clip(lower=0).where(d["tavg"].notna()),
        "I2": (d["tmax"] - 90).clip(lower=0).where(d["tmax"].notna()),
        "I3": run,
        "I5": (d["tavg"] - 75).clip(lower=0).where(d["tavg"].notna()),
    }
    if i6 is not None:
        cols["I6"] = degree_run_index(d, *i6)
    return pd.DataFrame({k: monthly_daily(v, "sum") for k, v in cols.items()})


def market_indices(m: Market, city_tables: dict[str, pd.DataFrame], home: str | None = None) -> pd.DataFrame:
    """I1, I2, I3, I5, I6 at the home city; I4 = equal-weight basket mean of I1."""
    h = city_tables[home or m.home]
    out = h.copy()
    out["I4"] = pd.concat([city_tables[c]["I1"] for c in BASKETS[m.basket]], axis=1).mean(axis=1, skipna=False)
    return out


# --- Payoffs -------------------------------------------------------------------------

STRUCTURES = ("swap", "call0.5", "call1.0", "spread0.5")


def payoff(anom: pd.Series, structure: str, sigma: float) -> pd.Series:
    """Payoff per unit notional on the index anomaly A (index minus trailing normal).

    swap: A.  callK: max(A - K sigma, 0).  spreadK: call K capped at K + 2 sigma.
    ``sigma`` is the training-period SD of A (season months), fixed before the test.
    """
    if structure == "swap":
        return anom
    if structure.startswith("call"):
        k = float(structure[4:])
        return (anom - k * sigma).clip(lower=0)
    if structure.startswith("spread"):
        k = float(structure[6:])
        return (anom - k * sigma).clip(lower=0, upper=2 * sigma)
    raise ValueError(structure)


# --- Hedge models ----------------------------------------------------------------------


@dataclass(frozen=True)
class Spec:
    """A W hedge specification (index, payoff structure, notional)."""

    index: str  # I1..I6
    structure: str = "swap"
    notional: str = "const"  # "const" | "gas" (notional x gas price known at month start)

    @property
    def name(self) -> str:
        return f"{self.index}-{self.structure}-{self.notional}"


def month_dummies(months: pd.PeriodIndex, season: tuple[int, ...]) -> pd.DataFrame:
    return pd.DataFrame({f"m{k}": (months.month == k).astype(float) for k in season}, index=months)


def w_frame(cost: pd.Series, idx: pd.DataFrame, gas_final: pd.Series) -> pd.DataFrame:
    """Season months with cost, gas G(t) and trailing anomalies of every index."""
    anom = pd.DataFrame({c: trailing_anomaly(idx[c]) for c in idx.columns})
    t = pd.concat([cost.rename("y"), gas_final.rename("G"), anom], axis=1)
    t = t[t.index.month.isin(SUMMER)]
    return t.dropna(subset=["y", "G"])


def w_design(t: pd.DataFrame, spec: Spec, sigma: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    base = month_dummies(t.index, SUMMER)
    base["G"] = t["G"].to_numpy()
    x = payoff(t[spec.index], spec.structure, sigma)
    if spec.notional == "gas":
        x = x * t["G"]
    return base, pd.DataFrame({"x": x.to_numpy()}, index=t.index)


def fit_w(train: pd.DataFrame, spec: Spec):
    tr = train.dropna(subset=[spec.index])
    sigma = float(tr[spec.index].std(ddof=1))
    base, X = w_design(tr, spec, sigma)
    return fit_hedge(base, X, tr["y"]), sigma


def apply_w(fit, sigma: float, test: pd.DataFrame, spec: Spec) -> pd.DataFrame:
    te = test.dropna(subset=[spec.index])
    base, X = w_design(te, spec, sigma)
    e0, e1 = fit.residuals(base, X, te["y"])
    return pd.DataFrame({"e0": e0, "e1": e1, "x": X["x"].to_numpy()}, index=te.index)


def g_frame(cost: pd.Series, gas_final: pd.Series, gas_may: pd.Series, idx: pd.DataFrame | None) -> pd.DataFrame:
    """June-Sep months with cost, F(t) final settlement, F(t | May) strip price and index anomalies."""
    parts = [cost.rename("y"), gas_final.rename("F"), gas_may.rename("Fmay")]
    if idx is not None:
        parts.append(pd.DataFrame({c: trailing_anomaly(idx[c]) for c in idx.columns}))
    t = pd.concat(parts, axis=1)
    t = t[t.index.month.isin(GAS_SUMMER)]
    return t.dropna(subset=["y", "F", "Fmay"])


def g_design(t: pd.DataFrame, spec: Spec | None, sigma: float | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    base = month_dummies(t.index, GAS_SUMMER)
    base["Fmay"] = t["Fmay"].to_numpy()
    X = pd.DataFrame({"gas": (t["F"] - t["Fmay"]).to_numpy()}, index=t.index)
    if spec is not None:
        x = payoff(t[spec.index], spec.structure, sigma)
        if spec.notional == "gas":
            x = x * t["Fmay"]  # notional fixed at budget time
        X["x"] = x.to_numpy()
    return base, X


def fit_g(train: pd.DataFrame, spec: Spec | None):
    tr = train if spec is None else train.dropna(subset=[spec.index])
    sigma = None if spec is None else float(tr[spec.index].std(ddof=1))
    base, X = g_design(tr, spec, sigma)
    return fit_hedge(base, X, tr["y"]), sigma


def apply_g(fit, sigma, test: pd.DataFrame, spec: Spec | None) -> pd.DataFrame:
    te = test if spec is None else test.dropna(subset=[spec.index])
    base, X = g_design(te, spec, sigma)
    e0, e1 = fit.residuals(base, X, te["y"])
    return pd.DataFrame({"e0": e0, "e1": e1}, index=te.index)


# --- Evaluation ----------------------------------------------------------------------


def vr(e0, e1) -> float:
    e0, e1 = np.asarray(e0, float), np.asarray(e1, float)
    return float(1 - np.var(e1, ddof=1) / np.var(e0, ddof=1))


def pooled_vr(res: pd.DataFrame) -> float:
    """Pooled across markets: 1 - sum of within-market centred SS (hedged) / (unhedged)."""
    g = res.groupby("market")
    ss = lambda c: g[c].apply(lambda v: float(((v - v.mean()) ** 2).sum())).sum()  # noqa: E731
    return float(1 - ss("e1") / ss("e0"))


def block_bootstrap(res: pd.DataFrame, n_boot: int = 2000, seed: int = 0, level: float = 0.80) -> tuple[float, float]:
    """Interval for the pooled VR, resampling (market, year) blocks (one block = one market's season).

    Residuals are centred on each market's full-sample mean, as in ``pooled_vr``.
    """
    rng = np.random.default_rng(seed)
    mu0 = res.groupby("market")["e0"].transform("mean")
    mu1 = res.groupby("market")["e1"].transform("mean")
    d = pd.DataFrame({"d0": (res["e0"] - mu0) ** 2, "d1": (res["e1"] - mu1) ** 2,
                      "blk": res["market"].astype(str) + "|" + res.index.year.astype(str)}, index=res.index)
    ss = d.groupby("blk")[["d0", "d1"]].sum().to_numpy()
    k = len(ss)
    pick = rng.integers(0, k, size=(n_boot, k))
    s0, s1 = ss[pick, 0].sum(axis=1), ss[pick, 1].sum(axis=1)
    stats = 1 - s1 / s0
    a = (1 - level) / 2
    return float(np.quantile(stats, a)), float(np.quantile(stats, 1 - a))


def leave_one_year_out(res: pd.DataFrame) -> pd.Series:
    years = sorted(set(res.index.year))
    return pd.Series({y: pooled_vr(res[res.index.year != y]) for y in years})


def walk_forward(frame: pd.DataFrame, fit_fn, apply_fn, spec, first_test_year: int) -> pd.DataFrame:
    """Expanding-window, one year at a time: fit on all years before y, evaluate on year y."""
    out = []
    for y in sorted(set(frame.index.year)):
        if y < first_test_year:
            continue
        tr, te = frame[frame.index.year < y], frame[frame.index.year == y]
        if len(te) == 0 or len(tr) < 15:
            continue
        fit, sig = fit_fn(tr, spec)
        out.append(apply_fn(fit, sig, te, spec))
    return pd.concat(out) if out else pd.DataFrame(columns=["e0", "e1"])


# --- Pricing: detrended burn analysis of the payoff (as scripts/19_pricing.py) ------------

LOADINGS = (0.0, 0.05, 0.10, 0.20, 0.30)
OTC_EXTRA = 0.05
WINDOW, MIN_YEARS = 30, 20


def burn_payoff(index: pd.Series, p: pd.Period, structure: str, sigma: float) -> tuple[float, float]:
    """(fair value, SD) of the payoff for month p from the previous 30 years, detrended to year p.

    The anomaly is measured against the trailing 10-year normal known at p, exactly as the hedge settles.
    """
    yrs = np.arange(p.year - WINDOW, p.year)
    v = index.reindex([pd.Period(year=y, month=p.month, freq="M") for y in yrs]).to_numpy(float)
    ok = ~np.isnan(v)
    if ok.sum() < MIN_YEARS:
        return np.nan, np.nan
    b = np.polyfit(yrs[ok], v[ok], 1)
    sims = v[ok] - np.polyval(b, yrs[ok]) + np.polyval(b, p.year)
    normal = index.reindex([pd.Period(year=y, month=p.month, freq="M") for y in range(p.year - 10, p.year)]).mean()
    pay = payoff(pd.Series(sims - normal), structure, sigma).to_numpy()
    return float(pay.mean()), float(pay.std(ddof=1))


def is_otc(spec: Spec, m: Market) -> bool:
    if spec.index in ("I1",):
        return m.home not in CME_CITIES
    if spec.index == "I4":
        return not all(c in CME_CITIES for c in BASKETS[m.basket])
    return True
