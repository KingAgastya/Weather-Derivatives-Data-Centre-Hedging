import io
import zipfile

import numpy as np
import pandas as pd
import pytest

from wxhedge import holdout
from wxhedge.data import power_markets as pm
from wxhedge.holdout import HoldoutError


@pytest.fixture(autouse=True)
def locked(monkeypatch):
    monkeypatch.delenv(holdout.ENV, raising=False)


def _nyiso_day(date: str, hours: list[int], zones=("N.Y.C.", "WEST"), quoted=False) -> str:
    """Synthetic NYISO daily CSV; value = 100*row-in-day + zone number, so order is checkable."""
    q = '"' if quoted else ""
    lines = [f'{q}Time Stamp{q},{q}Name{q},{q}PTID{q},{q}LBMP ($/MWHr){q},{q}Marginal Cost Losses ($/MWHr){q},'
             f'{q}Marginal Cost Congestion ($/MWH{q}']
    for i, h in enumerate(hours):
        for k, z in enumerate(zones):
            lines.append(f"{q}{date} {h:02d}:00{q},{q}{z}{q},6175{k},{100 * i + k}.0,0.1,-0.2")
    return "\n".join(lines) + "\n"


def _zip(path, days: dict[str, str]):
    with zipfile.ZipFile(path, "w") as z:
        for name, text in days.items():
            z.writestr(name, text)


def test_nyiso_parse_quoted_and_unquoted():
    a = pm.parse_nyiso_csv(_nyiso_day("07/01/2020", [0, 1]))
    b = pm.parse_nyiso_csv(_nyiso_day("07/01/2020", [0, 1], quoted=True))
    pd.testing.assert_frame_equal(a, b)
    assert list(a.columns) == ["stamp", "zone", "lbmp"]
    assert a["stamp"].iloc[0] == pd.Timestamp("2020-07-01 00:00")


def test_nyiso_clock_changes_and_utc(tmp_path):
    spring = [0, 1, *range(3, 24)]  # 23 hours, 02:00 skipped
    autumn = [0, 1, 1, *range(2, 24)]  # 25 hours, 01:00 repeated
    _zip(tmp_path / "202003" "01damlbmp_zone_csv.zip", {"20200308damlbmp_zone.csv": _nyiso_day("03/08/2020", spring)})
    _zip(tmp_path / "202011" "01damlbmp_zone_csv.zip", {"20201101damlbmp_zone.csv": _nyiso_day("11/01/2020", autumn)})
    s = pm.load_nyiso_zone("N.Y.C.", raw_dir=tmp_path)
    assert str(s.index.tz) == "UTC" and s.index.is_unique
    loc = s.index.tz_convert("America/New_York")
    assert (pd.Series(loc.date).value_counts().sort_index().tolist()) == [23, 25]
    # interval beginning: local 00:00 EST on 8 March = 05:00 UTC
    assert s.index[0] == pd.Timestamp("2020-03-08 05:00", tz="UTC")
    aut = s["2020-11-01"]
    # first 01:00 is EDT (05:00 UTC), second is EST (06:00 UTC), in file order
    assert aut.loc["2020-11-01 05:00+00:00"] == 100.0 and aut.loc["2020-11-01 06:00+00:00"] == 200.0
    assert np.all(np.diff(aut.to_numpy()) == 100)  # consecutive UTC hours keep file order
    assert set(pm.load_nyiso(raw_dir=tmp_path).columns) == {"N.Y.C.", "WEST"}


def test_local_hour_more_than_twice_raises():
    with pytest.raises(ValueError):
        pm.local_beginning_to_utc(pd.Series(pd.to_datetime(["2020-11-01 01:00"] * 3)), "America/New_York")


def test_nyiso_locked_month_never_opened(tmp_path):
    _zip(tmp_path / "20211201damlbmp_zone_csv.zip", {"20211231damlbmp_zone.csv": _nyiso_day("12/31/2021", range(24))})
    _zip(tmp_path / "20220101damlbmp_zone_csv.zip", {"20220101damlbmp_zone.csv": "not even a csv"})
    s = pm.load_nyiso_zone(raw_dir=tmp_path)  # the 2022 zip is skipped, not parsed
    assert len(s) == 24
    assert s.index.tz_convert("America/New_York").max() < pd.Timestamp("2022-01-01", tz="America/New_York")
    with pytest.raises(HoldoutError):
        pm.read_nyiso_zip(tmp_path / "20220101damlbmp_zone_csv.zip")


def _eia_text(tz: str, utc_end_start: str, n: int, cols=("ComEd LMP", "Dominion Energy LMP")) -> str:
    ue = pd.date_range(utc_end_start, periods=n, freq="h", tz="UTC")
    lb = (ue - pd.Timedelta(hours=1)).tz_convert(tz).tz_localize(None)
    head = ["PJM Hourly Day-Ahead LMP for zones", "Hourly day-ahead LMP", "Source: EIA collected from PJM",
            "UTC Timestamp (Interval Ending),Local Timestamp Eastern Time (Interval Beginning),"
            "Local Timestamp Eastern Time (Interval Ending),Local Date,Hour Number," + ",".join(cols)]
    rows = [f"{u:%Y-%m-%d %H:%M:%S},{b:%Y-%m-%d %H:%M:%S},,{b:%Y-%m-%d},1," + ",".join(f"{i + k / 10:.2f}" for k in range(len(cols)))
            for i, (u, b) in enumerate(zip(ue.tz_localize(None), lb))]
    return "\n".join(head + rows) + "\n"


def test_eia_parse_interval_beginning_and_columns():
    df = pm.parse_eia_csv(_eia_text("America/New_York", "2020-07-01 05:00", 3), "America/New_York")
    assert list(df.columns) == ["ComEd LMP", "Dominion Energy LMP"]
    assert df.index[0] == pd.Timestamp("2020-07-01 04:00", tz="UTC")  # interval ending minus 1 h
    one = pm.parse_eia_csv(_eia_text("America/New_York", "2020-07-01 05:00", 3), "America/New_York", ["ComEd LMP"])
    assert list(one.columns) == ["ComEd LMP"]
    with pytest.raises(KeyError):
        pm.parse_eia_csv(_eia_text("America/New_York", "2020-07-01 05:00", 3), "America/New_York", ["AEP LMP"])


def test_eia_guard_drops_local_2022_and_year_lock(tmp_path):
    # rows from local 2021-12-31 22:00 to 2022-01-01 02:00 (EST = UTC-5)
    (tmp_path / "pjm_lmp_da_hr_zones_2021.csv").write_text(_eia_text("America/New_York", "2022-01-01 04:00", 5))
    df = pm.load_eia_archive("pjm", "da", years=[2021], raw_dir=tmp_path)
    assert len(df) == 2
    assert df.index.tz_convert("America/New_York").max() == pd.Timestamp("2021-12-31 23:00", tz="America/New_York")
    (tmp_path / "pjm_lmp_da_hr_zones_2022.csv").write_text(_eia_text("America/New_York", "2022-07-01 05:00", 3))
    with pytest.raises(HoldoutError):
        pm.load_eia_archive("pjm", "da", years=[2021, 2022], raw_dir=tmp_path)


def test_eia_duplicates():
    t = _eia_text("America/New_York", "2020-07-01 05:00", 3)
    lines = t.splitlines()
    dup = "\n".join(lines + [lines[-1]]) + "\n"
    assert len(pm.parse_eia_csv(dup, "America/New_York")) == 3  # exact duplicate dropped
    bad = "\n".join(lines + [lines[-1].replace("2.00", "9.00")]) + "\n"
    with pytest.raises(ValueError):
        pm.parse_eia_csv(bad, "America/New_York")


def test_download_refuses_locked_window(tmp_path):
    with pytest.raises(HoldoutError):
        pm.download(pm.nyiso_resource(2022, 1), tmp_path, "2022-01-01", "2022-02-01")
    assert not any(tmp_path.iterdir())


def test_rank_snapshots_largest_then_latest():
    assert pm.rank_snapshots([("2024", 10), ("2025", 12), ("2026", 12), ("2023", 11)]) == ["2026", "2025", "2023", "2024"]


def test_monthly_completeness_dst_months():
    idx = pd.date_range(pd.Timestamp("2020-03-01", tz="America/New_York"),
                        pd.Timestamp("2020-05-01", tz="America/New_York"), freq="h", inclusive="left").tz_convert("UTC")
    s = pd.Series(1.0, index=idx).drop(idx[100:105])
    c = pm.monthly_completeness(s, "America/New_York", "2020-03", "2020-05")
    assert c["hours_expected"].tolist() == [743, 720, 744]
    assert c["hours_present"].tolist() == [738, 720, 0]
    assert c["passes_99"].tolist() == [True, True, False]
