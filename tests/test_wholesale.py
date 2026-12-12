import numpy as np
import pandas as pd
import pytest

from wxhedge.wholesale import (
    futures_payoff, hours_in_month, monthly_cost, season_hedge, to_hourly_mean, trailing_anomaly, worst_months_mean,
)


def utc(a, b, freq="h"):
    return pd.date_range(pd.Timestamp(a, tz="America/Chicago"), pd.Timestamp(b, tz="America/Chicago"),
                         freq=freq, inclusive="left").tz_convert("UTC")


def test_hours_in_month_dst():
    assert hours_in_month(pd.Period("2020-03", "M")) == 743
    assert hours_in_month(pd.Period("2020-11", "M")) == 721
    assert hours_in_month(pd.Period("2020-07", "M")) == 744


def test_flat_price_cost_and_local_month_boundaries():
    p = pd.Series(30.0, index=utc("2020-03-01", "2020-05-01"))
    m = monthly_cost(p)
    assert list(m.index.astype(str)) == ["2020-03", "2020-04"]
    assert m["cost"].tolist() == [30 * 743, 30 * 720]


def test_missing_hours_drop_month_not_fill():
    p = pd.Series(30.0, index=utc("2020-07-01", "2020-08-01"))
    assert np.isclose(monthly_cost(p.iloc[5:])["cost"].iloc[0], 30 * 744)  # 0.7 % missing: scaled
    assert np.isnan(monthly_cost(p.iloc[20:])["cost"].iloc[0])  # 2.7 % missing


def test_hourly_mean_incomplete_hour_missing():
    p = pd.Series(np.arange(8.0), index=utc("2020-07-01", "2020-07-01 02:00", "15min"))
    assert to_hourly_mean(p).tolist() == [1.5, 5.5]
    assert to_hourly_mean(p.iloc[:-1]).isna().tolist() == [False, True]
    with pytest.raises(ValueError):
        to_hourly_mean(p.tz_localize(None))


def test_trailing_anomaly_uses_past_only():
    ix = pd.period_range("2000-01", "2015-12", freq="M")
    x = pd.Series(np.asarray(ix.year, float), ix)
    a = trailing_anomaly(x)
    assert np.isnan(a["2005-12"]) and np.isclose(a["2015-06"], 5.5)


def test_all_hours_future_is_exact_for_constant_load():
    rng = np.random.default_rng(0)
    p = pd.Series(rng.lognormal(3, 1, 744), index=utc("2020-07-01", "2020-08-01"))
    m = monthly_cost(p)
    pay = futures_payoff(m["cost"] / m["hours"], pd.Series(25.0, m.index), m["hours"])
    assert np.isclose((m["cost"] - pay).iloc[0], 25.0 * 744)


def test_season_hedge_recovers_known_ratio():
    rng = np.random.default_rng(1)
    ix = pd.period_range("2011-01", "2025-12", freq="M")
    a = pd.DataFrame({"cdd": rng.normal(0, 60, len(ix))}, ix)
    gas = pd.Series(rng.uniform(2, 6, len(ix)), ix)
    y = 5000 + 300 * np.asarray(ix.month == 8) + 4000 * gas + 25 * a["cdd"] + rng.normal(0, 1, len(ix))
    fit, e0, e1 = season_hedge(y, a, gas, "summer", "2018-12", "2019-01")
    assert np.isclose(fit.hedge_ratios["cdd"], 25, atol=0.05)
    assert len(e0) == 35 and e1.std() < 0.01 * e0.std()


def test_worst_months_mean():
    assert worst_months_mean(np.arange(20.0)) == 18.5
