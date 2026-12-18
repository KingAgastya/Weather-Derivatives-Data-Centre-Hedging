import hashlib
import json

import pandas as pd
import pytest

from wxhedge import holdout
from wxhedge.holdout import CUTOFF, HoldoutError, assert_discovery_window, guard_frame


@pytest.fixture
def files(tmp_path, monkeypatch):
    plan = tmp_path / "plan.md"
    plan.write_text("design v1")
    freeze = tmp_path / "freeze.json"
    monkeypatch.delenv(holdout.ENV, raising=False)
    return plan, freeze


def kw(files):
    return {"plan": files[0], "freeze": files[1]}


def test_locked_drops_confirmation_rows(files):
    idx = pd.date_range("2021-12-31 22:00", "2022-01-01 02:00", freq="h", tz="America/New_York")
    s = pd.Series(range(len(idx)), index=idx)
    out = guard_frame(s, **kw(files))
    assert out.index.max() < pd.Timestamp("2022-01-01", tz="America/New_York")
    assert len(out) == 2


def test_period_index_and_date_column(files):
    p = pd.Series([1, 2, 3], index=pd.period_range("2021-11", "2022-01", freq="M"))
    assert list(guard_frame(p, **kw(files)).index.astype(str)) == ["2021-11", "2021-12"]
    df = pd.DataFrame({"date": ["2021-12-31", "2022-01-01"], "x": [1, 2]})
    assert guard_frame(df, date_col="date", **kw(files))["x"].tolist() == [1]


def test_request_window(files):
    assert_discovery_window("2021-01-01", CUTOFF, **kw(files))
    with pytest.raises(HoldoutError):
        assert_discovery_window("2021-12-01", "2022-01-02", **kw(files))


def test_unlock_needs_freeze_and_matching_plan(files, monkeypatch):
    plan, freeze = files
    monkeypatch.setenv(holdout.ENV, "1")
    with pytest.raises(HoldoutError):  # no freeze file
        guard_frame(pd.Series([1], index=pd.DatetimeIndex(["2023-07-01"])), **kw(files))
    freeze.write_text(json.dumps({"plan_sha256": hashlib.sha256(plan.read_bytes()).hexdigest()}))
    s = pd.Series([1], index=pd.DatetimeIndex(["2023-07-01"]))
    assert len(guard_frame(s, **kw(files))) == 1
    plan.write_text("design v2")  # design changed after freeze
    with pytest.raises(HoldoutError):
        guard_frame(s, **kw(files))


def test_env_unset_stays_locked_even_with_freeze(files):
    plan, freeze = files
    freeze.write_text(json.dumps({"plan_sha256": hashlib.sha256(plan.read_bytes()).hexdigest()}))
    s = pd.Series([1], index=pd.DatetimeIndex(["2023-07-01"]))
    assert len(guard_frame(s, **kw(files))) == 0
