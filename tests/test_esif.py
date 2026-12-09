import pandas as pd

from wxhedge.data.esif import interval_mean_of_point_series, regime_labels


def test_regime_boundaries():
    idx = pd.DatetimeIndex(
        ["2022-05-08 23:00", "2022-05-09 00:00", "2023-05-06 00:00", "2024-03-28 00:00", "2024-12-20 00:00"], tz="UTC"
    )
    assert regime_labels(idx).tolist() == ["R1", "R1b", "R2", "R4", "R5"]


def test_interval_mean():
    idx = pd.date_range("2020-01-01", periods=3, freq="h", tz="UTC")
    s = pd.Series([10.0, 20.0, float("nan")], index=idx)
    out = interval_mean_of_point_series(s)
    assert out.iloc[0] == 15.0  # (t + t+1)/2
    assert out.iloc[1] == 20.0  # t+1 missing -> t only
