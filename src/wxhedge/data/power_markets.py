"""
Study 4 hourly day-ahead power prices, discovery period only (docs/study4_plan.md, sections 4 and 7).

Sources
-------
* NYISO day-ahead zonal LBMP, monthly zips from the NYISO MIS archive
  (``http://mis.nyiso.com/public/csv/damlbmp/YYYYMM01damlbmp_zone_csv.zip``), one CSV per day.
* EIA Wholesale Markets portal CSVs (portal withdrawn), via Internet Archive copies,
  ``<iso>_lmp_<kind>_hr_<group>_<year>.csv``. ERCOT copies already sit in ``data/raw/ercot/eia``.

Time-stamp conventions (checked against the files, see ``scripts/21_acquire_power.py``)
---------------------------------------------------------------------------------------
* NYISO MIS: ``Time Stamp`` is Eastern prevailing local time, *interval beginning*. Every day
  starts at 00:00 and ends at 23:00 (no 24:00). On the spring change 02:00 is absent (23 rows);
  on the autumn change 01:00 appears twice (25 rows). The first 01:00 in file order is taken as
  daylight time (EDT) and the second as standard time (EST). This is confirmed against the
  EIA copy, which carries UTC stamps.
* EIA archive: ``UTC Timestamp (Interval Ending)`` is used; interval beginning = it minus one
  hour. Files are split by *local* calendar year (the 2021 file ends with the hour beginning
  2021-12-31 23:00 local).

Hold-out
--------
Prices dated 2022-01-01 or later are locked. Files for 2022+ are never opened
(``assert_discovery_window`` is called per file before it is read), and every returned frame
passes ``guard_frame`` on the market's local wall-clock time (the dating convention of the
ISOs and of the EIA files), then is converted to UTC. The last few hours of 2021-12-31 local
therefore keep UTC stamps on 2022-01-01; they are 2021 prices.

All loaders return hourly prices in $/MWh indexed by tz-aware UTC *interval-beginning* stamps.
"""

from __future__ import annotations

import io
import re
import time
import types
import zipfile
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from unittest import mock

import pandas as pd
import requests

from wxhedge.data import acquisition
from wxhedge.data.acquisition import Resource
from wxhedge.holdout import confirmation_unlocked, CUTOFF, assert_discovery_window, guard_frame
from wxhedge.paths import DATA_RAW

RAW_NYISO = DATA_RAW / "nyiso"
RAW_EIA_ARCHIVE = DATA_RAW / "eia_archive"
RAW_ERCOT_EIA = DATA_RAW / "ercot" / "eia"

USER_AGENT = "wxhedge-research-data-fetch/1.0 (academic weather-derivatives study; low request rate)"

NYISO_URL = "http://mis.nyiso.com/public/csv/damlbmp/{y:04d}{m:02d}01damlbmp_zone_csv.zip"
NYISO_TZ = "America/New_York"

EIA_BASE = "https://www.eia.gov/electricity/wholesalemarkets/csv/"
WAYBACK = "https://web.archive.org/web/{ts}id_/" + EIA_BASE + "{file}"
CDX = "https://web.archive.org/cdx/search/cdx"

# iso -> (time zone, file group, raw folder)
EIA_ISOS = {
    "pjm": ("America/New_York", "zones", RAW_EIA_ARCHIVE),
    "isone": ("America/New_York", "hubs", RAW_EIA_ARCHIVE),
    "nyiso": ("America/New_York", "zones", RAW_EIA_ARCHIVE),
    "caiso": ("America/Los_Angeles", "zones", RAW_EIA_ARCHIVE),
    "ercot": ("America/Chicago", "hubs", RAW_ERCOT_EIA),
}
EIA_UTC_COL = "UTC Timestamp (Interval Ending)"
EIA_TITLE_LINES = 3
DISCOVERY_YEARS = (2020, 2021)


# --------------------------------------------------------------------------- helpers

def _year_window(year: int) -> tuple[str, str]:
    return f"{year:04d}-01-01", f"{year + 1:04d}-01-01"


def _month_window(year: int, month: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    a = pd.Timestamp(year=year, month=month, day=1)
    return a, a + pd.offsets.MonthBegin(1)


def local_beginning_to_utc(stamps: pd.Series, tz: str) -> pd.DatetimeIndex:
    """Local interval-beginning wall-clock stamps (in file order) -> tz-aware UTC index.

    A stamp that appears twice (the repeated hour on the autumn change) is daylight time on
    its first occurrence and standard time on its second. A stamp in the skipped spring hour,
    or appearing more than twice, raises ``ValueError``.
    """
    s = pd.Series(pd.to_datetime(stamps).to_numpy())
    k = s.groupby(s).cumcount().to_numpy()
    if (k > 1).any():
        raise ValueError("a local hour appears more than twice")
    idx = pd.DatetimeIndex(s).tz_localize(tz, ambiguous=(k == 0), nonexistent="raise")
    return idx.tz_convert("UTC")


def _guard_local(obj: pd.DataFrame | pd.Series, tz: str):
    """Hold-out guard on local wall-clock time, then return with a UTC index."""
    loc = obj.copy()
    loc.index = loc.index.tz_convert(tz)
    loc = guard_frame(loc)
    loc.index = loc.index.tz_convert("UTC")
    return loc


@contextmanager
def _polite_requests():
    """Make ``acquisition.download_resource`` send a descriptive User-Agent."""
    shim = types.SimpleNamespace(
        get=lambda url, **kw: requests.get(url, headers={"User-Agent": USER_AGENT}, **kw),
        RequestException=requests.RequestException,
    )
    with mock.patch.object(acquisition, "requests", shim):
        yield


def download(resource: Resource, dest: Path, start, end, timeout: float = 120.0):
    """``download_resource`` after checking the request stays inside the discovery window."""
    assert_discovery_window(start, end)
    with _polite_requests():
        return acquisition.download_resource(resource, dest, timeout=timeout)


# --------------------------------------------------------------------------- NYISO MIS

def nyiso_filename(year: int, month: int) -> str:
    return f"{year:04d}{month:02d}01damlbmp_zone_csv.zip"


def nyiso_resource(year: int, month: int) -> Resource:
    return Resource(
        filename=nyiso_filename(year, month),
        urls=(NYISO_URL.format(y=year, m=month),),
        description=f"NYISO day-ahead zonal LBMP, {year:04d}-{month:02d} (daily CSVs, Eastern, interval beginning)",
    )


_NYISO_NAME = re.compile(r"^(\d{4})(\d{2})01damlbmp_zone_csv\.zip$")


def _nyiso_zip_month(path: Path) -> tuple[int, int] | None:
    m = _NYISO_NAME.match(path.name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def parse_nyiso_csv(text: str) -> pd.DataFrame:
    """One NYISO daily zone CSV -> columns stamp (naive local), zone, lbmp, in file order.

    Columns are taken by position (Time Stamp, Name, PTID, LBMP) because older headers are
    truncated or quoted differently.
    """
    df = pd.read_csv(io.StringIO(text), header=0, usecols=[0, 1, 3], dtype={1: str})
    df.columns = ["stamp", "zone", "lbmp"]
    df["stamp"] = pd.to_datetime(df["stamp"], format="%m/%d/%Y %H:%M")
    df["lbmp"] = pd.to_numeric(df["lbmp"], errors="coerce")
    return df


def read_nyiso_zip(path: Path) -> pd.DataFrame:
    """All daily CSVs in one monthly zip, in date order; refuses months in the hold-out."""
    ym = _nyiso_zip_month(path)
    if ym is None:
        raise ValueError(f"not a NYISO monthly zone zip: {path.name}")
    a, b = _month_window(*ym)
    assert_discovery_window(a, b)  # never open a locked month
    with zipfile.ZipFile(path) as z:
        members = sorted(n for n in z.namelist() if n.lower().endswith(".csv"))
        frames = [parse_nyiso_csv(z.read(n).decode("utf-8", errors="replace")) for n in members]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["stamp", "zone", "lbmp"])


def nyiso_long_to_wide(long: pd.DataFrame, tz: str = NYISO_TZ) -> pd.DataFrame:
    """Long (stamp, zone, lbmp) in file order -> wide zones x UTC interval-beginning hours."""
    cols = {}
    for zone, g in long.groupby("zone", sort=True):
        idx = local_beginning_to_utc(g["stamp"], tz)
        s = pd.Series(g["lbmp"].to_numpy(dtype=float), index=idx)
        if s.index.has_duplicates:
            raise ValueError(f"duplicate UTC hours for zone {zone}")
        cols[zone] = s.sort_index()
    wide = pd.DataFrame(cols).sort_index()
    wide.index.name = "utc_begin"
    return wide


@lru_cache(maxsize=2)
def _load_nyiso_cached(raw_dir: str) -> pd.DataFrame:
    paths = sorted(p for p in Path(raw_dir).glob("*damlbmp_zone_csv.zip") if _nyiso_zip_month(p))
    unlocked = confirmation_unlocked()
    paths = [p for p in paths if unlocked or _month_window(*_nyiso_zip_month(p))[1] <= CUTOFF]  # 2022+ only after the freeze
    if not paths:
        raise FileNotFoundError(f"no NYISO zips in {raw_dir}")
    long = pd.concat([read_nyiso_zip(p) for p in paths], ignore_index=True)
    return _guard_local(nyiso_long_to_wide(long), NYISO_TZ)


def load_nyiso(raw_dir: Path = RAW_NYISO) -> pd.DataFrame:
    """All NYISO zones, hourly day-ahead LBMP ($/MWh), UTC interval-beginning index."""
    return _guard_local(_load_nyiso_cached(str(Path(raw_dir).resolve())).copy(), NYISO_TZ)


def load_nyiso_zone(zone: str = "N.Y.C.", raw_dir: Path = RAW_NYISO) -> pd.Series:
    """One NYISO zone, hourly day-ahead LBMP ($/MWh), UTC interval-beginning index."""
    wide = load_nyiso(raw_dir)
    if zone not in wide.columns:
        raise KeyError(f"zone {zone!r} not found; have {list(wide.columns)}")
    return wide[zone].dropna().rename(zone)


# --------------------------------------------------------------------------- EIA archive

def eia_filename(iso: str, kind: str, year: int) -> str:
    if iso not in EIA_ISOS:
        raise KeyError(f"unknown iso {iso!r}")
    return f"{iso}_lmp_{kind}_hr_{EIA_ISOS[iso][1]}_{year}.csv"


def cdx_snapshots(file: str, timeout: float = 60.0) -> list[tuple[str, int]]:
    """(timestamp, length) of HTTP-200 Wayback captures of an EIA portal file."""
    r = requests.get(
        CDX,
        params={"url": "eia.gov/electricity/wholesalemarkets/csv/" + file,
                "fl": "timestamp,statuscode,length", "filter": "statuscode:200"},
        headers={"User-Agent": USER_AGENT}, timeout=timeout,
    )
    r.raise_for_status()
    out = []
    for line in r.text.strip().splitlines():
        ts, code, length = line.split()
        out.append((ts, int(length)))
    return out


def rank_snapshots(snaps: list[tuple[str, int]]) -> list[str]:
    """Largest capture first (the full-year copy), latest first among equal sizes."""
    return [ts for ts, _ in sorted(snaps, key=lambda x: (x[1], x[0]), reverse=True)]


def eia_resource(file: str, timestamps: list[str]) -> Resource:
    return Resource(
        filename=file,
        urls=tuple(WAYBACK.format(ts=ts, file=file) for ts in timestamps),
        description="EIA Wholesale Markets portal CSV via Internet Archive (largest capture first)",
        expect_binary=True,
    )


def parse_eia_csv(text_or_path, tz: str, columns: list[str] | None = None) -> pd.DataFrame:
    """EIA portal CSV (3 title lines, then header) -> wide price frame, UTC interval-beginning index.

    ``columns`` selects price columns by their header names (e.g. "ComEd LMP"); default: every
    column ending in "LMP". Exact duplicate rows are dropped; conflicting duplicates raise.
    """
    src = io.StringIO(text_or_path) if isinstance(text_or_path, str) and "\n" in text_or_path else text_or_path
    df = pd.read_csv(src, skiprows=EIA_TITLE_LINES)
    df.columns = [c.strip() for c in df.columns]
    if EIA_UTC_COL not in df.columns:
        raise ValueError(f"missing {EIA_UTC_COL!r}; header is {list(df.columns)}")
    price_cols = [c for c in df.columns if c.endswith("LMP")] if columns is None else list(columns)
    missing = [c for c in price_cols if c not in df.columns]
    if missing:
        raise KeyError(f"columns not in file: {missing}")
    t = pd.to_datetime(df[EIA_UTC_COL]).dt.tz_localize("UTC") - pd.Timedelta(hours=1)
    out = df[price_cols].apply(pd.to_numeric, errors="coerce")
    out.index = pd.DatetimeIndex(t, name="utc_begin")
    out = out.reset_index().drop_duplicates().set_index("utc_begin")
    if out.index.has_duplicates:
        raise ValueError("conflicting duplicate UTC hours")
    return _guard_local(out.sort_index(), tz)


def load_eia_archive(
    iso: str, kind: str = "da", columns: list[str] | None = None,
    years: list[int] | tuple[int, ...] = DISCOVERY_YEARS, raw_dir: Path | None = None,
) -> pd.DataFrame:
    """Hourly prices from EIA portal copies for ``years``, UTC interval-beginning index.

    Each year is checked against the hold-out before its file is opened, so a 2022+ year raises
    ``HoldoutError`` (even where the file exists on disk, as for ERCOT).
    """
    tz, _, default_dir = EIA_ISOS[iso]
    d = Path(raw_dir) if raw_dir is not None else default_dir
    frames = []
    for y in years:
        assert_discovery_window(*_year_window(int(y)))
        p = d / eia_filename(iso, kind, int(y))
        if not p.exists():
            raise FileNotFoundError(p)
        frames.append(parse_eia_csv(p, tz, columns))
    out = pd.concat(frames).sort_index()
    if out.index.has_duplicates:  # year files should not overlap
        out = out[~out.index.duplicated(keep="first")]
    return _guard_local(out, tz)


# --------------------------------------------------------------------------- checks

def monthly_completeness(s: pd.Series, tz: str, start: str, end: str) -> pd.DataFrame:
    """Share of hours with a price per local calendar month in [start, end] ("YYYY-MM")."""
    months = pd.period_range(start, end, freq="M")
    loc = s.dropna().index.tz_convert(tz).tz_localize(None).to_period("M")
    n = pd.Series(1, index=loc).groupby(level=0).size().reindex(months, fill_value=0)
    hours = [int((pd.Timestamp((p + 1).start_time, tz=tz) - pd.Timestamp(p.start_time, tz=tz)) / pd.Timedelta(hours=1))
             for p in months]
    out = pd.DataFrame({"month": months.astype(str), "hours_expected": hours, "hours_present": n.to_numpy()})
    out["share_present"] = out["hours_present"] / out["hours_expected"]
    out["passes_99"] = out["share_present"] >= 0.99
    return out


def pause(seconds: float = 1.0) -> None:
    time.sleep(seconds)
