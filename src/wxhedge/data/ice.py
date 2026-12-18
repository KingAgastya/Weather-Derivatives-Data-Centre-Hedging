"""
EIA-republished ICE next-day on-peak daily electricity prices (Study 4, docs/study4_plan.md s.4).

Sources (data/raw/ice/, catalogued in ``wxhedge.data.sources.ICE_RESOURCES``):

* ``ice_electric-historical.zip``: one .xls per hub, 2001 (2006 for Indiana, 2009-04 for
  NP15) to deliveries of 2014-01-02.
* ``ice_electric-YYYYfinal.xls`` (2014-2016) / ``.xlsx`` (2017-2021): one sheet per year,
  all hubs stacked.

Every file has the same 11 fields; only spelling differs (``Delivery \\nend date``,
``Number of Companies`` vs ``Number of counterparties``), which ``normalise_columns``
removes. Dates arrive as datetimes or as Excel serial numbers; both are handled.

Hold-out: every parsed frame is passed through ``wxhedge.holdout.guard_frame`` on the
*delivery end* date immediately after parsing, so no delivery on or after 2022-01-01 is
ever returned (unless the confirmation run is unlocked). Files for 2022 onward are not
read even if present.

Hub labels change over time. ``HUB_ALIASES`` maps every label seen in the discovery files
to a canonical key; an unknown label raises, so a new spelling cannot slip in unmapped.
``HUB_NOTES`` records the labels that may mark a change of product rather than a relabel
(the raw label is kept on every row as ``hub_label`` so these can be split later):

* SP15: the zip holds two files. ``SP 15_1 Hub.xls`` (labels ``SP 15``, ``SP-15 Peak``;
  sheet "SP 15 Ends March 2009") is the pre-nodal SP15 zone; ``SP 15_2 Hub.xls``
  (``SP-15 Gen DA LMP Peak``; sheet "SP 15 DA LMP starts April 2009") is the SP15
  Existing-Zone generation trading hub priced off the CAISO day-ahead LMP that began with
  the April 2009 market redesign (MRTU). They are joined as one series with a structural
  break at 2009-04; ``SP15 EZ Gen DA LMP Peak`` (2014 on) is treated as a relabel of the
  latter.
* MASSHUB: ``NEPOOL`` (2001 to 2003-02) predates ISO-NE Standard Market Design (March
  2003) and is a pool-wide price, not the Mass Hub LMP; later labels are Mass Hub DA LMP.
* PJMWEST: ``PJM West`` (to 2005-01-03) then ``PJM Wh Real Time Peak`` and spellings of
  it; assumed to be the Western Hub throughout (UNVERIFIED for the 2001-2004 label).
* INDIANA: ``Indiana`` (2006 to 2013-01) then ``Indiana Rt Peak`` / ``Indiana Hub RT
  Peak``; the two labels overlap 2012-12-04 to 2013-01-07 with identical rows.
* NP15, MIDC, PALOVERDE, ERCOTNORTH: spelling changes only.

One row per delivery
--------------------
Several assessments can name the same delivery start (trades made the business day
before a holiday and again on it, a file overlap, or a verbatim duplicate). Verbatim
duplicates are dropped; among the rest the row with the largest volume is kept, then a
row whose trade date is not after the delivery start, then the earliest trade date.
``n_assessments`` counts the candidates. Rows whose delivery end precedes their start
(one seen: Mid-C, start 2020-04-11, end 2020-03-31) are dropped. A delivery whose start
falls inside the previous row's package is kept and flagged ``overlaps_previous``.
Western hubs (on-peak is Monday to Saturday there) trade multi-day packages, mostly
Friday-Saturday, and holiday packages occur everywhere; these keep their start and end
and carry ``multi_day = True``.
"""

from __future__ import annotations

import io
import re
import zipfile
from functools import lru_cache
from pathlib import Path

import pandas as pd

from wxhedge.data.sources import ICE_DISCOVERY_YEARS, ICE_HISTORICAL, ice_year_filename
from wxhedge.holdout import confirmation_unlocked, guard_frame
from wxhedge.paths import DATA_RAW

RAW_ICE = DATA_RAW / "ice"

HUBS = ("MIDC", "PALOVERDE", "PJMWEST", "MASSHUB", "SP15", "NP15", "INDIANA", "ERCOTNORTH")

# Normalised label (lower case, single spaces, stripped) -> canonical hub key.
HUB_ALIASES: dict[str, str] = {
    "mid columbia peak": "MIDC",
    "mid c peak": "MIDC",
    "palo verde": "PALOVERDE",
    "palo verde peak": "PALOVERDE",
    "pjm west": "PJMWEST",
    "pjm wh real time peak": "PJMWEST",
    "pjm-wh real time peak": "PJMWEST",
    "pjm-west real time peak": "PJMWEST",
    "nepool": "MASSHUB",
    "nepool mass hub": "MASSHUB",
    "nepool mh da lmp": "MASSHUB",
    "nepool mh da lmp peak": "MASSHUB",
    "sp 15": "SP15",
    "sp-15 peak": "SP15",
    "sp-15 gen da lmp peak": "SP15",
    "sp15 ez gen da lmp peak": "SP15",
    "np15": "NP15",
    "np 15": "NP15",
    "np 15 ez gen da lmp peak": "NP15",
    "np15 ez gen da lmp peak": "NP15",
    "indiana": "INDIANA",
    "indiana rt peak": "INDIANA",
    "indiana hub rt peak": "INDIANA",
    "ercot north 345kv peak": "ERCOTNORTH",
}

# Labels that mark a possible change of product (see module docstring).
REGIME_LABELS: dict[str, tuple[str, ...]] = {
    "SP15": ("sp 15", "sp-15 peak"),  # pre-April-2009 SP15 zone (pre-MRTU)
    "MASSHUB": ("nepool",),  # pre-SMD pool price, before March 2003
    "PJMWEST": ("pjm west",),  # 2001-2004 label, product UNVERIFIED
}

HUB_NOTES: dict[str, str] = {
    "SP15": "Two files in the historical zip: pre-April-2009 SP15 zone (SP 15_1) and SP15 EZ Gen "
    "hub DA LMP from April 2009 (SP 15_2); joined with a structural break at 2009-04.",
    "MASSHUB": "'NEPOOL' 2001 to 2003-02 predates Standard Market Design; Mass Hub DA LMP after.",
    "PJMWEST": "'PJM West' label to 2005-01-03, then Western Hub real-time peak; continuity assumed.",
    "INDIANA": "Labels 'Indiana' and 'Indiana Rt Peak' overlap 2012-12 to 2013-01 with identical rows.",
    "NP15": "Starts 2009-04 (CAISO nodal market).",
    "ERCOTNORTH": "Sparse; no rows in the 2020-2021 files.",
}

COLUMN_MAP = {
    "price hub": "hub_label",
    "trade date": "trade_date",
    "delivery start date": "delivery_start",
    "delivery end date": "delivery_end",
    "high price $/mwh": "price_high",
    "low price $/mwh": "price_low",
    "wtd avg price $/mwh": "price_wavg",
    "change": "change",
    "daily volume mwh": "volume_mwh",
    "number of trades": "n_trades",
    "number of counterparties": "n_counterparties",
    "number of companies": "n_counterparties",
}
DATE_COLS = ("trade_date", "delivery_start", "delivery_end")
NUM_COLS = ("price_high", "price_low", "price_wavg", "change", "volume_mwh", "n_trades", "n_counterparties")


def _norm(label) -> str:
    return re.sub(r"\s+", " ", str(label)).strip().lower()


def canonical_hub(label: str) -> str:
    """Map a raw ICE 'Price hub' label to its canonical key; raise KeyError if unknown."""
    key = HUB_ALIASES.get(_norm(label))
    if key is None:
        raise KeyError(f"Unmapped ICE hub label {label!r}; add it to HUB_ALIASES deliberately.")
    return key


def normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    cols = {c: COLUMN_MAP.get(_norm(c)) for c in df.columns}
    missing = set(COLUMN_MAP.values()) - {v for v in cols.values() if v}
    if missing:
        raise ValueError(f"ICE sheet lacks columns {sorted(missing)}; got {list(df.columns)}")
    return df.rename(columns=cols)[[v for v in dict.fromkeys(COLUMN_MAP.values())]]


def _to_datetime(s: pd.Series) -> pd.Series:
    """Datetime cells pass through; numeric cells are Excel serial day numbers (1900 system)."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.astype("datetime64[ns]")
    num = pd.to_numeric(s, errors="coerce")
    if num.notna().sum() >= s.notna().sum() and s.notna().any():
        return pd.to_datetime(num, unit="D", origin="1899-12-30")
    return pd.to_datetime(s, errors="coerce")


def parse_ice_frame(raw: pd.DataFrame, source: str = "") -> pd.DataFrame:
    """Standardise one ICE sheet: canonical columns, dates, hub key; guarded on delivery end."""
    df = normalise_columns(raw)
    df = df[df["hub_label"].notna() & (df["hub_label"].astype(str).str.strip() != "")].copy()
    for c in DATE_COLS:
        df[c] = _to_datetime(df[c])
    df = df.dropna(subset=["delivery_start", "delivery_end"])
    # hold-out, before anything else is done: on both ends, in case a row has them swapped
    df = guard_frame(guard_frame(df, date_col="delivery_end"), date_col="delivery_start")
    for c in NUM_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")  # 'na' in 'change' -> NaN
    df["hub_label"] = df["hub_label"].astype(str).str.strip()
    df["hub"] = [canonical_hub(x) for x in df["hub_label"]]
    df["source_file"] = source
    return df.reset_index(drop=True)


def _read_excel(data, name: str) -> pd.DataFrame:
    return pd.read_excel(data, sheet_name=0, engine="xlrd" if name.endswith(".xls") else "openpyxl")


@lru_cache(maxsize=2)
def _read_all_cached(raw_dir: str) -> pd.DataFrame:
    raw_dir = Path(raw_dir)
    parts = []
    with zipfile.ZipFile(raw_dir / ICE_HISTORICAL.filename) as z:
        for name in sorted(z.namelist()):
            if name.lower().endswith(".xls"):
                parts.append(parse_ice_frame(_read_excel(io.BytesIO(z.read(name)), name), f"historical.zip:{name}"))
    years = list(ICE_DISCOVERY_YEARS)
    if confirmation_unlocked():  # 2022+ files are opened only after the freeze
        years += list(range(2022, 2027))
    for y in years:
        for fn in (ice_year_filename(y), f"ice_electric-{y}.xlsx"):
            p = raw_dir / fn
            if p.exists():
                parts.append(parse_ice_frame(_read_excel(p, fn), fn))
                break
    return guard_frame(pd.concat(parts, ignore_index=True), date_col="delivery_end")


def read_ice_all(raw_dir: Path = RAW_ICE) -> pd.DataFrame:
    """All assessments from all discovery files, long format, before de-duplication."""
    return _read_all_cached(str(raw_dir)).copy()


def one_row_per_delivery(df: pd.DataFrame) -> pd.DataFrame:
    """Collapse assessments of one hub to one row per delivery start date (rules in docstring)."""
    if df["hub"].nunique() > 1:
        raise ValueError("one_row_per_delivery expects a single hub")
    key = ["trade_date", "delivery_start", "delivery_end", "price_high", "price_low", "price_wavg",
           "volume_mwh", "n_trades"]
    d = df.drop_duplicates(subset=key).copy()
    d = d[d["delivery_end"] >= d["delivery_start"]]  # malformed rows (end before start) dropped
    d["trade_after_start"] = d["trade_date"] > d["delivery_start"]
    d["n_assessments"] = d.groupby("delivery_start")["delivery_start"].transform("size")
    d = d.sort_values(["delivery_start", "volume_mwh", "trade_after_start", "trade_date"],
                      ascending=[True, False, True, True])
    d = d.drop_duplicates(subset="delivery_start", keep="first")
    d["n_delivery_days"] = (d["delivery_end"] - d["delivery_start"]).dt.days + 1
    d["multi_day"] = d["n_delivery_days"] > 1
    prev_end = d["delivery_end"].shift(1)
    d["overlaps_previous"] = (d["delivery_start"] <= prev_end).fillna(False).astype(bool)
    d["regime_label"] = [
        _norm(lbl) in REGIME_LABELS.get(h, ()) for h, lbl in zip(d["hub"], d["hub_label"])
    ]
    d = d.set_index(pd.DatetimeIndex(d["delivery_start"], name="delivery_date")).sort_index()
    cols = ["delivery_end", "n_delivery_days", "multi_day", "overlaps_previous", "trade_date", "trade_after_start",
            "price_wavg", "price_high", "price_low", "volume_mwh", "n_trades", "n_counterparties",
            "n_assessments", "hub", "hub_label", "regime_label", "source_file"]
    return d[cols]


def load_ice(hub: str, raw_dir: Path = RAW_ICE) -> pd.DataFrame:
    """Daily ICE next-day on-peak series for ``hub`` (a key in ``HUBS``), indexed by delivery date.

    Columns include ``price_wavg`` ($/MWh, volume-weighted average), ``volume_mwh``,
    ``n_trades``, ``delivery_end``, ``multi_day``. Rows delivering on or after the
    hold-out cutoff are removed by ``guard_frame``.
    """
    if hub not in HUBS:
        raise KeyError(f"unknown hub {hub!r}; choose from {HUBS}")
    allrows = read_ice_all(raw_dir)
    sub = allrows[allrows["hub"] == hub]
    if sub.empty:
        raise ValueError(f"no ICE rows for {hub}")
    return guard_frame(one_row_per_delivery(sub), date_col="delivery_end")


def nerc_holidays(start: str | pd.Timestamp, end: str | pd.Timestamp) -> pd.DatetimeIndex:
    """NERC off-peak holidays (New Year, Memorial Day, July 4, Labor Day, Thanksgiving,
    Christmas); a Sunday holiday moves to Monday, a Saturday holiday is not moved."""
    years = range(pd.Timestamp(start).year, pd.Timestamp(end).year + 1)
    out = []
    for y in years:
        fixed = [pd.Timestamp(y, 1, 1), pd.Timestamp(y, 7, 4), pd.Timestamp(y, 12, 25)]
        out += [d + pd.Timedelta(days=1) if d.day_of_week == 6 else d for d in fixed]
        out.append(pd.Timestamp(y, 5, 31) - pd.Timedelta(days=(pd.Timestamp(y, 5, 31).day_of_week) % 7))
        sep1 = pd.Timestamp(y, 9, 1)
        out.append(sep1 + pd.Timedelta(days=(7 - sep1.day_of_week) % 7))
        nov1 = pd.Timestamp(y, 11, 1)
        out.append(nov1 + pd.Timedelta(days=(3 - nov1.day_of_week) % 7 + 21))
    idx = pd.DatetimeIndex(sorted(out))
    return idx[(idx >= pd.Timestamp(start)) & (idx <= pd.Timestamp(end))]


def expected_trading_days(year: int) -> int:
    """Weekdays in ``year`` less NERC holidays falling on weekdays: the number of
    next-day on-peak assessments a fully traded hub would have."""
    days = pd.bdate_range(f"{year}-01-01", f"{year}-12-31")
    return int(len(days.difference(nerc_holidays(f"{year}-01-01", f"{year}-12-31"))))


def coverage_by_year(daily: pd.DataFrame) -> pd.DataFrame:
    """Assessments (rows) per delivery year against ``expected_trading_days``."""
    n = daily.groupby(daily.index.year).size()
    years = range(int(n.index.min()), int(n.index.max()) + 1)
    out = pd.DataFrame({"rows": n.reindex(years, fill_value=0)})
    out["expected"] = [expected_trading_days(y) for y in out.index]
    out["coverage"] = out["rows"] / out["expected"]
    out["multi_day_rows"] = daily.groupby(daily.index.year)["multi_day"].sum().reindex(years, fill_value=0)
    out.index.name = "year"
    return out
