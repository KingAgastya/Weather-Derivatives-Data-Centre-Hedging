import numpy as np
import pandas as pd
import pytest

from wxhedge.exposure import Tariff, daily_exposure, monthly_exposure, sample_label

TARIFF = Tariff(
    energy_per_kwh=0.05,
    distribution_demand_per_kw=5.0,
    gt_demand_summer_per_kw=20.0,
    gt_demand_winter_per_kw=10.0,
    summer_months=(6, 7, 8, 9),
)


def _hourly(start_local: str, hours: int, overhead=10.0, it=1000.0, regime="R1"):
    # local MST wall clock -> UTC (+7 h)
    idx = pd.date_range(pd.Timestamp(start_local) + pd.Timedelta(hours=7), periods=hours, freq="h", tz="UTC")
    df = pd.DataFrame({"overhead_kw": overhead, "it_power_kw": it, "regime": regime}, index=idx)
    df["total_kw"] = df["overhead_kw"] + df["it_power_kw"]
    return df


def test_daily_uses_local_days_and_scales_partial_days():
    df = _hourly("2017-07-01", 48)
    df = df.drop(df.index[30:32])  # day 2 has 22 hours
    d = daily_exposure(df)
    assert list(d.index) == [pd.Timestamp("2017-07-01"), pd.Timestamp("2017-07-02")]
    assert d["n_hours"].tolist() == [24, 22]
    assert np.allclose(d["overhead_kwh"], 240.0)  # scaled to 24 h


def test_daily_drops_incomplete_days_and_regime_changes():
    df = _hourly("2017-07-01", 48)
    df = df.drop(df.index[24:30])  # day 2 has 18 hours
    assert len(daily_exposure(df)) == 1
    df = _hourly("2017-07-01", 24)
    df.iloc[12:, df.columns.get_loc("regime")] = "R2"
    assert len(daily_exposure(df)) == 0


def test_monthly_full_month_equivalent_and_demand_allocation():
    df = _hourly("2017-07-01", 20 * 24)  # 20 complete days of July
    peak_time = df.index[100]
    df.loc[peak_time, "it_power_kw"] = 5000.0  # facility peak hour
    df.loc[peak_time, "overhead_kw"] = 12.0
    df["total_kw"] = df["overhead_kw"] + df["it_power_kw"]
    m = monthly_exposure(df, TARIFF, min_days=15)
    row = m.iloc[0]
    assert row["n_days"] == 20
    mean_daily = (10.0 * (20 * 24 - 1) + 12.0) / 20
    assert row["overhead_kwh"] == pytest.approx(mean_daily * 31)
    assert row["peak_overhead_kw"] == 12.0  # overhead at the facility peak, not overhead's own max
    assert row["demand_cost"] == pytest.approx(12.0 * 25.0)  # summer rate
    assert row["total_cost"] == pytest.approx(row["energy_cost"] + row["demand_cost"])


def test_monthly_min_days_rule():
    df = _hourly("2017-01-01", 14 * 24)
    assert len(monthly_exposure(df, TARIFF, min_days=15)) == 0
    m = monthly_exposure(df, TARIFF, min_days=10)
    assert m["demand_rate"].iloc[0] == 15.0  # winter rate


def test_sample_labels():
    days = pd.to_datetime(["2016-06-11", "2016-06-12", "2019-12-31", "2020-01-01", "2022-05-08", "2022-05-09"])
    assert list(sample_label(days)) == ["excluded", "train", "train", "test", "test", "excluded"]
    assert list(sample_label(days, ["R1", "R1", "R1", "R1", "R1", "R1b"]))[-1] == "post"
