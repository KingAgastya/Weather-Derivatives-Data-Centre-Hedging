import numpy as np
import pandas as pd
import pytest

from wxhedge.data.noaa import clean_daily_temperature, load_ghcnd_ncei, monthly_coverage

CSV = """\
"STATION","DATE","PRCP","PRCP_ATTRIBUTES","TMAX","TMAX_ATTRIBUTES","TMIN","TMIN_ATTRIBUTES"
"X","2020-01-01","0",",,W","  100",",,W","  -50",",,W"
"X","2020-01-02","0",",,W","  200",",I,W","  -40",",,W"
"X","2020-01-04","0",",,W","  -10",",,W","   30",",,W"
"X","2020-01-05","0",",,W","  600",",,W","    0",",,W"
"X","2020-01-06","0",",,W","   50","H,,S,2400","  -10",",,1"
"""


@pytest.fixture
def raw(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text(CSV)
    return load_ghcnd_ncei(p)


def test_units_and_flags(raw):
    assert raw.loc["2020-01-01", "tmax_c"] == 10.0
    assert raw.loc["2020-01-01", "tmin_c"] == -5.0
    assert raw.loc["2020-01-02", "tmax_qflag"] == "I"
    assert raw.loc["2020-01-06", "tmax_mflag"] == "H"
    assert raw.loc["2020-01-06", "tmax_sflag"] == "S"
    assert pd.isna(raw.loc["2020-01-01", "tmax_qflag"])


def test_qc_rules_and_calendar(raw):
    d, rep = clean_daily_temperature(raw)
    assert len(d) == 6  # 2020-01-03 inserted as an explicit missing day
    assert rep["tmax_qflagged_removed"] == 1  # 01-02
    assert rep["tmax_out_of_bounds_removed"] == 1  # 01-05 (60 °C)
    assert rep["tmax_lt_tmin_days_removed"] == 1  # 01-04
    assert d["valid"].tolist() == [True, False, False, False, False, True]
    assert d.loc["2020-01-01", "tavg_c"] == pytest.approx(2.5)
    assert d.loc["2020-01-01", "tavg_f"] == pytest.approx(36.5)
    assert np.isnan(d.loc["2020-01-03", "tavg_c"])
    assert rep["missing_days"] == 4


def test_monthly_coverage(raw):
    d, _ = clean_daily_temperature(raw)
    cov = monthly_coverage(d)
    assert cov.iloc[0].to_dict() == {"days": 6, "valid_days": 2, "complete": False}
