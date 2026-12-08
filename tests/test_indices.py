"""Index formulas checked against hand-calculated answers."""

import numpy as np
import pandas as pd
import pytest

from wxhedge.features import indices as ix


def f_to_c(f):
    return (np.asarray(f, dtype=float) - 32) * 5 / 9


def june_daily(tavg_f=65.0, tmax_c=25.0, tmin_c=10.0):
    idx = pd.date_range("2020-06-01", "2020-06-30", freq="D")
    d = pd.DataFrame(index=idx)
    d["tavg_c"] = f_to_c(np.full(len(idx), tavg_f))
    d["tmax_c"] = tmax_c
    d["tmin_c"] = tmin_c
    return d


# --- building blocks ---------------------------------------------------------


def test_excess_deficit_keep_nan():
    s = pd.Series([60.0, 65.0, 70.0, np.nan])
    assert ix.excess(s, 65).tolist()[:3] == [0, 0, 5] and np.isnan(ix.excess(s, 65).iloc[3])
    assert ix.deficit(s, 65).tolist()[:3] == [5, 0, 0]


def test_runs():
    f = pd.Series([True, True, False, True, True, True, False, True])
    assert ix.longest_run(f) == 3
    assert ix.days_in_runs(f, 3) == 3
    assert ix.days_in_runs(f, 2) == 5
    assert ix.days_in_runs(f, 1) == 6
    assert ix.longest_run(pd.Series([True, np.nan, True], dtype=object)) == 1  # NaN breaks a run


def test_thi_known_value():
    # (1.8*30+32) - (0.55-0.0055*50)*(1.8*30-26) = 86 - 0.275*28 = 78.3
    assert ix.thi(30.0, 50.0) == pytest.approx(78.3)


# --- the CDD example used to explain the project -----------------------------


def test_cdd_hand_example():
    d = june_daily()  # every day exactly 65 °F -> contributes 0
    d.iloc[0, 0] = f_to_c(70.0)
    d.iloc[1, 0] = f_to_c(80.0)
    d.iloc[2, 0] = f_to_c(60.0)
    out = ix.compute_monthly_indices(d, hourly=None)
    assert out.loc["2020-06", "A01_cdd_avg"] == pytest.approx(20.0)  # 5 + 15 + 0
    assert out.loc["2020-06", "C19_hdd"] == pytest.approx(5.0)  # the 60 °F day


def test_incomplete_month_is_nan():
    d = june_daily(tavg_f=75.0)
    d.iloc[10, 0] = np.nan
    out = ix.compute_monthly_indices(d, hourly=None)
    assert np.isnan(out.loc["2020-06", "A01_cdd_avg"])


def test_hot_days_runs_heatwave():
    d = june_daily(tmax_c=25.0)
    d.iloc[[0, 1, 2, 3, 10, 11], d.columns.get_loc("tmax_c")] = 35.0
    out = ix.compute_monthly_indices(d, hourly=None, params={"heatwave_tmax_c": 34.0})
    row = out.loc["2020-06"]
    assert row["A06_hot_days"] == 6
    assert row["A07_longest_hot_run"] == 4
    assert row["A08_heatwave_days"] == 4  # the 2-day run is too short
    assert row["A02_cdd_max"] == pytest.approx(6 * 5.0)  # 35 - 30 on six days
    assert row["A10_mean_dtr"] == pytest.approx((24 * 15 + 6 * 25) / 30)


# --- hourly aggregation --------------------------------------------------------


def test_local_standard_time_month_boundary():
    h = pd.DataFrame({"x": [1.0]}, index=pd.DatetimeIndex(["2020-07-01 06:00"], tz="UTC"))
    assert ix.to_local_standard(h).index[0] == pd.Timestamp("2020-06-30 23:00")


def test_hourly_sum_scaled_for_missing_hours():
    idx = pd.date_range("2020-06-01 00:00", "2020-06-30 23:00", freq="h")
    s = pd.Series(1.0, index=idx)
    s.iloc[:36] = np.nan  # 5 % missing -> still above 90 % coverage
    out = ix.monthly_hourly(s, "sum", min_coverage=0.9)
    assert out.loc["2020-06"] == pytest.approx(720.0)
    s.iloc[:100] = np.nan  # ~14 % missing -> below coverage
    assert np.isnan(ix.monthly_hourly(s, "sum", min_coverage=0.9).loc["2020-06"])


def test_hourly_indices_integration():
    idx = pd.date_range("2020-06-01 00:00", "2020-06-30 23:00", freq="h")
    h = pd.DataFrame(index=idx)
    h["temp_c"] = 20.0  # 2 °C above CDH base all month
    h["twb_c"] = 13.0
    h["dewpoint_c"] = 5.0
    h["rh_pct"] = 30.0
    h["wind_ms"] = 1.0  # calm
    out = ix.compute_monthly_indices(june_daily(), h)
    row = out.loc["2020-06"]
    assert row["A04_cdh"] == pytest.approx(2.0 * 720)
    assert row["A09_hours_above_switch"] == 720  # 20 >= 15
    assert row["B12_wbdd"] == pytest.approx(1.0 * 30)  # daily mean 13 vs base 12
    assert row["B13_wbdh"] == 0  # 13 < 15
    assert row["B14_mean_daily_max_twb"] == pytest.approx(13.0)
    assert row["B15_dpdd"] == 0
    assert row["B17_dry_hot_hours"] == 0  # 20 °C < 27 °C
    assert row["C18_calm_hours"] == 720
    assert row["C20_freeze_hours"] == 0


def test_registry_ids_unique_and_25_candidates():
    ids = [c.id for c in ix.CANDIDATES]
    assert len(ids) == 25 and len(set(ids)) == 25
