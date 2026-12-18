"""Study 4 ICE and gas-futures loaders: parsing, hub mapping, expiry/roll logic, hold-out (no network)."""

import pandas as pd
import pytest

from wxhedge import holdout
from wxhedge.data import gas, ice
from wxhedge.holdout import CUTOFF


@pytest.fixture(autouse=True)
def locked(monkeypatch):
    monkeypatch.delenv(holdout.ENV, raising=False)


def _serial(d: str) -> int:
    return (pd.Timestamp(d) - pd.Timestamp("1899-12-30")).days


def _ice_raw(rows):
    cols = ["Price hub", "Trade date", "Delivery start date", "Delivery \nend date", "High price $/MWh",
            "Low price $/MWh", "Wtd avg price $/MWh", "Change", "Daily volume MWh", "Number of trades",
            "Number of Companies"]
    return pd.DataFrame(rows, columns=cols)


# --- ICE ----------------------------------------------------------------------------

def test_parse_ice_excel_serials_spellings_and_guard():
    raw = _ice_raw([
        ["Mid C Peak", _serial("2021-12-29"), _serial("2021-12-30"), _serial("2021-12-31"), 3, 1, 2, "na", 800, 2, 2],
        ["Mid C Peak", _serial("2021-12-30"), _serial("2021-12-31"), _serial("2022-01-01"), 3, 1, 2, 0.5, 800, 2, 2],
        ["Mid C Peak", _serial("2021-12-31"), _serial("2022-01-03"), _serial("2022-01-03"), 3, 1, 2, 0.5, 800, 2, 2],
        ["  PJM  WH Real Time Peak ", _serial("2021-12-29"), _serial("2021-12-30"), _serial("2021-12-30"), 3, 1, 2, 1, 1600, 4, 3],
    ])
    df = ice.parse_ice_frame(raw, "synthetic")
    assert len(df) == 2  # both rows delivering into 2022 dropped, including the package ending 2022-01-01
    assert (df["delivery_end"] < CUTOFF).all()
    assert df["hub"].tolist() == ["MIDC", "PJMWEST"]
    assert df.loc[0, "delivery_start"] == pd.Timestamp("2021-12-30")
    assert pd.isna(df.loc[0, "change"])
    assert "n_counterparties" in df


def test_parse_ice_accepts_datetime_cells():
    raw = _ice_raw([["Palo Verde", pd.Timestamp("2005-03-01"), pd.Timestamp("2005-03-02"),
                     pd.Timestamp("2005-03-02"), 3, 1, 2, None, 400, 1, 2]])
    df = ice.parse_ice_frame(raw)
    assert df.loc[0, "trade_date"] == pd.Timestamp("2005-03-01") and df.loc[0, "hub"] == "PALOVERDE"


def test_hub_mapping():
    assert set(ice.HUB_ALIASES.values()) == set(ice.HUBS)
    cases = {
        "Mid Columbia Peak": "MIDC", "Mid C Peak": "MIDC", "PJM West": "PJMWEST",
        "PJM-Wh Real Time Peak": "PJMWEST", "NEPOOL": "MASSHUB", "Nepool MH Da Lmp ": "MASSHUB",
        "Nepool MH DA LMP Peak": "MASSHUB", "SP 15": "SP15", "SP15 EZ Gen DA LMP Peak": "SP15",
        "NP 15 EZ Gen DA LMP Peak": "NP15", "Palo Verde Peak": "PALOVERDE", "Indiana Rt Peak": "INDIANA",
        "ERCOT North 345KV Peak": "ERCOTNORTH",
    }
    for label, key in cases.items():
        assert ice.canonical_hub(label) == key
    with pytest.raises(KeyError):
        ice.canonical_hub("COB Peak")


def test_missing_column_raises():
    with pytest.raises(ValueError):
        ice.normalise_columns(pd.DataFrame({"Price hub": ["x"]}))


def test_one_row_per_delivery_rules():
    T = pd.Timestamp
    base = dict(hub="MIDC", hub_label="Mid C Peak", price_high=3.0, price_low=1.0, price_wavg=2.0,
                n_counterparties=2, change=0.0, source_file="s")
    rows = [
        # verbatim duplicate pair (file overlap): one survives
        dict(trade_date=T("2019-07-01"), delivery_start=T("2019-07-02"), delivery_end=T("2019-07-02"), volume_mwh=800, n_trades=2),
        dict(trade_date=T("2019-07-01"), delivery_start=T("2019-07-02"), delivery_end=T("2019-07-02"), volume_mwh=800, n_trades=2),
        # two assessments of the 5th: the larger volume wins
        dict(trade_date=T("2019-07-03"), delivery_start=T("2019-07-05"), delivery_end=T("2019-07-06"), volume_mwh=40000, n_trades=50),
        dict(trade_date=T("2019-07-04"), delivery_start=T("2019-07-05"), delivery_end=T("2019-07-06"), volume_mwh=400, n_trades=1),
        # package overlapping the previous one
        dict(trade_date=T("2019-07-05"), delivery_start=T("2019-07-06"), delivery_end=T("2019-07-06"), volume_mwh=400, n_trades=1),
        # malformed: end before start
        dict(trade_date=T("2019-07-08"), delivery_start=T("2019-07-20"), delivery_end=T("2019-07-09"), volume_mwh=400, n_trades=1),
    ]
    d = ice.one_row_per_delivery(pd.DataFrame([{**base, **r} for r in rows]))
    assert list(d.index) == [T("2019-07-02"), T("2019-07-05"), T("2019-07-06")]
    assert d.loc["2019-07-02", "n_assessments"] == 1
    assert d.loc["2019-07-05", "volume_mwh"] == 40000 and d.loc["2019-07-05", "n_assessments"] == 2
    assert bool(d.loc["2019-07-05", "multi_day"]) and d.loc["2019-07-05", "n_delivery_days"] == 2
    assert bool(d.loc["2019-07-06", "overlaps_previous"]) and not bool(d.loc["2019-07-02", "overlaps_previous"])


def test_nerc_holidays_and_expected_days():
    h = ice.nerc_holidays("2021-01-01", "2021-12-31")
    assert list(h.strftime("%m-%d")) == ["01-01", "05-31", "07-05", "09-06", "11-25", "12-25"]
    assert ice.expected_trading_days(2021) == 261 - 5  # 12-25 was a Saturday


# --- gas ----------------------------------------------------------------------------

def test_parse_eia_sheet_truncates_at_cutoff():
    raw = pd.DataFrame({"Date": pd.to_datetime(["2021-12-30", "2021-12-31", "2022-01-03", "2023-05-01"]),
                        "v": [1.0, 2.0, 3.0, 4.0]})
    s = gas.parse_eia_futures_sheet(raw, "c1")
    assert list(s.index) == [pd.Timestamp("2021-12-30"), pd.Timestamp("2021-12-31")]


def test_last_trade_date_rule():
    fed = gas.federal_holidays()
    ny = gas.nymex_holidays()
    assert gas.last_trade_date("2021-05", fed) == pd.Timestamp("2021-04-28")  # May 1 a Saturday
    assert gas.last_trade_date("2020-07", fed) == pd.Timestamp("2020-06-26")
    assert gas.last_trade_date("2019-12", ny) == pd.Timestamp("2019-11-26")  # Thanksgiving 11-28 skipped
    # Good Friday 2013-03-29: closed on the exchange, not a federal holiday
    assert gas.last_trade_date("2013-04", ny) == pd.Timestamp("2013-03-26")
    assert gas.last_trade_date("2013-04", fed) == pd.Timestamp("2013-03-27")
    # New Year 2011 on a Saturday: federal observes 2010-12-31, the exchange did not
    assert gas.last_trade_date("2011-01", ny) == pd.Timestamp("2010-12-29")
    assert gas.last_trade_date("2011-01", fed) == pd.Timestamp("2010-12-28")


def _synthetic_futures(start="2018-11-01", end="2021-12-31"):
    """Business days on the NYMEX calendar; contract k's price encodes its delivery month
    as yyyymm, rolling the day after each expiry, so the right contract is identifiable."""
    hol = gas.nymex_holidays()
    days = pd.bdate_range(start, end).difference(hol)
    rows = []
    for d in days:
        m = d.to_period("M") + 1
        if d > gas.last_trade_date(m, hol):
            m += 1
        rows.append({f"c{k}": float((m + k - 1).year * 100 + (m + k - 1).month) for k in gas.CONTRACTS})
    return pd.DataFrame(rows, index=pd.DatetimeIndex(days, name="date"))


def test_final_settlement_and_may_strip_pick_the_right_contract():
    fut = _synthetic_futures()
    q = gas.monthly_gas_quantities(fut)
    ok = q.dropna(subset=["F_final"])
    expected = ok.index.year * 100 + ok.index.month
    assert (ok["F_final"].to_numpy() == expected.to_numpy()).all()
    assert len(ok) >= 36
    summer = q[q.index.month.isin(gas.STRIP_MONTHS) & (q.index.year >= 2019)]
    assert (summer["F_may"].to_numpy() == (summer.index.year * 100 + summer.index.month).to_numpy()).all()
    assert (summer["strip_date"].dt.month == 5).all()
    assert summer["strip_contract"].tolist() == [1, 2, 3, 4] * 3
    assert q.loc["2021-06", "strip_date"] == pd.Timestamp("2021-05-03")  # May 1-2 2021 a weekend


def test_fallback_when_expiry_row_missing():
    fut = _synthetic_futures()
    e = gas.last_trade_date("2020-12", gas.nymex_holidays())
    q = gas.monthly_gas_quantities(fut.drop(index=e))
    r = q.loc["2020-12"]
    assert bool(r["F_fallback"]) and r["F_date"] < e and r["F_final"] == 202012


def test_monthly_quantities_stop_before_cutoff():
    # Input ends 2021-12-31, which already contains the January-2022 expiry (2021-12-29),
    # but delivery months from 2022-01 are confirmation data and must not be produced.
    q = gas.monthly_gas_quantities(_synthetic_futures())
    assert q.index.max() == pd.Period("2021-12", "M")
    q2 = gas.monthly_gas_quantities(_synthetic_futures(), months=pd.period_range("2021-11", "2022-03", freq="M"))
    assert list(q2.index.astype(str)) == ["2021-11", "2021-12"]


def test_guard_drops_2022_rows_from_futures_frame():
    idx = pd.bdate_range("2021-12-27", "2022-01-07")
    fut = pd.DataFrame({f"c{k}": 1.0 for k in gas.CONTRACTS}, index=idx)
    out = holdout.guard_frame(fut)
    assert out.index.max() == pd.Timestamp("2021-12-31")
