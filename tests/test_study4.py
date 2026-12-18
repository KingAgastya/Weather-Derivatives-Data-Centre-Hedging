import numpy as np
import pandas as pd

from wxhedge import study4 as s4


def test_local_month_hours_dst():
    assert s4.local_month_hours(pd.Period("2021-03", "M"), "America/New_York") == 743
    assert s4.local_month_hours(pd.Period("2021-11", "M"), "America/New_York") == 721
    assert s4.local_month_hours(pd.Period("2021-07", "M"), "America/Phoenix") == 744


def test_monthly_cost_hourly_local_boundaries_and_coverage():
    idx = pd.date_range(pd.Timestamp("2021-07-01", tz="America/New_York"),
                        pd.Timestamp("2021-08-01", tz="America/New_York"), freq="h", inclusive="left").tz_convert("UTC")
    c = s4.monthly_cost_hourly(pd.Series(10.0, idx), "America/New_York")
    assert list(c.index.astype(str)) == ["2021-07"] and c.iloc[0] == 7440
    assert np.isnan(s4.monthly_cost_hourly(pd.Series(10.0, idx[30:]), "America/New_York").iloc[0])


def test_monthly_cost_ice_weekdays_and_holidays():
    days = pd.date_range("2021-07-01", "2021-07-31", freq="D")
    p = pd.Series(50.0, days)
    bd = s4.us_business_days(pd.Period("2021-07", "M"))
    assert len(bd) == 21  # July 5 observed holiday
    assert s4.monthly_cost_ice(p).iloc[0] == 50 * 16 * 21
    sparse = p[p.index.day <= 10]
    assert np.isnan(s4.monthly_cost_ice(sparse).iloc[0])


def test_run_flags_and_degree_run():
    f = pd.Series([1, 1, 0, 1, 1, 1, np.nan, 1], dtype=float) == 1
    assert s4.run_flags(f, 3).tolist() == [False, False, False, True, True, True, False, False]
    d = pd.DataFrame({"tmax": [95, 96, 80, 97, 98, 99.0]}, index=pd.date_range("2021-07-01", periods=6))
    assert s4.degree_run_index(d, 90, 3).tolist() == [0, 0, 0, 7, 8, 9]


def test_payoffs():
    a = pd.Series([-2.0, 0.0, 1.0, 3.0, 10.0])
    assert s4.payoff(a, "swap", 1).tolist() == a.tolist()
    assert s4.payoff(a, "call1.0", 1).tolist() == [0, 0, 0, 2, 9]
    assert s4.payoff(a, "spread0.5", 1).tolist() == [0, 0, 0.5, 2, 2]


def _synthetic(n_years=20, beta=300.0, noise=200.0, seed=1):
    rng = np.random.default_rng(seed)
    months = pd.period_range("2000-01", periods=12 * n_years, freq="M")
    idx = pd.DataFrame({"I1": rng.normal(300, 60, len(months))}, index=months)
    gas = pd.Series(rng.uniform(2, 6, len(months)), index=months)
    anom = s4.trailing_anomaly(idx["I1"])
    y = 20000 + 1500 * gas + beta * anom.fillna(0) + rng.normal(0, noise, len(months)) * 30
    return y, idx, gas


def test_walk_forward_recovers_weather_share():
    y, idx, gas = _synthetic()
    t = s4.w_frame(y, idx, gas)
    res = s4.walk_forward(t, s4.fit_w, s4.apply_w, s4.Spec("I1"), 2010)
    true_share = (300 * 60) ** 2 / ((300 * 60) ** 2 + (200 * 30) ** 2)
    assert abs(s4.vr(res["e0"], res["e1"]) - true_share) < 0.12


def test_pooled_vr_and_bootstrap():
    y, idx, gas = _synthetic(seed=2)
    t = s4.w_frame(y, idx, gas)
    res = s4.walk_forward(t, s4.fit_w, s4.apply_w, s4.Spec("I1"), 2010).assign(market="X")
    res2 = res.assign(market="Y")
    both = pd.concat([res, res2])
    assert np.isclose(s4.pooled_vr(both), s4.vr(res["e0"], res["e1"]))
    lo, hi = s4.block_bootstrap(both, n_boot=300)
    assert lo < s4.pooled_vr(both) < hi


def test_gas_model_runs():
    rng = np.random.default_rng(3)
    months = pd.period_range("2000-01", periods=240, freq="M")
    fmay = pd.Series(rng.uniform(2, 6, 240), months)
    f = fmay + rng.normal(0, 0.5, 240)
    y = 10000 + 3000 * f + rng.normal(0, 300, 240)
    t = s4.g_frame(y, f, fmay, None)
    res = s4.walk_forward(t, s4.fit_g, s4.apply_g, None, 2010)
    assert s4.vr(res["e0"], res["e1"]) > 0.8
