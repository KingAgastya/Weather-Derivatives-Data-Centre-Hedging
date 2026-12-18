"""
Study 4 hold-out guard (docs/study4_plan.md, section 7).

Discovery may use power-price and gas-futures data dated before ``CUTOFF`` only.
Confirmation data (``CUTOFF`` onward) are released only when both:

1. ``docs/study4_freeze.json`` exists and its recorded SHA-256 of
   ``docs/study4_plan.md`` matches the file as it is now (the design has not
   changed since the freeze), and
2. the environment variable ``WXHEDGE_CONFIRM`` is set to ``"1"`` (the single
   confirmation run asks for it on purpose).

Every Study 4 loader of prices or gas futures passes its output through
``guard_frame``; acquisition code calls ``assert_discovery_window`` before
requesting any file.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd

from wxhedge.paths import ROOT

CUTOFF = pd.Timestamp("2022-01-01")
PLAN = ROOT / "docs" / "study4_plan.md"
FREEZE = ROOT / "docs" / "study4_freeze.json"
ENV = "WXHEDGE_CONFIRM"


class HoldoutError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def confirmation_unlocked(plan: Path = PLAN, freeze: Path = FREEZE) -> bool:
    if os.environ.get(ENV) != "1":
        return False
    if not freeze.exists():
        raise HoldoutError(f"{ENV}=1 but {freeze.name} does not exist: freeze the design first.")
    rec = json.loads(freeze.read_text())
    if rec.get("plan_sha256") != _sha256(plan):
        raise HoldoutError("study4_plan.md has changed since the freeze; confirmation stays locked.")
    return True


def _naive(ts: pd.Series | pd.Index) -> pd.Series | pd.Index:
    """Compare on local wall-clock dates: drop any time zone without converting."""
    if getattr(ts.dtype, "tz", None) is not None:
        return ts.tz_localize(None)
    return ts


def guard_frame(df: pd.DataFrame | pd.Series, date_col: str | None = None, **kw) -> pd.DataFrame | pd.Series:
    """Return ``df`` without rows dated on or after ``CUTOFF`` unless confirmation is unlocked.

    Dates are taken from ``date_col`` if given, else from the index (Timestamp or
    Period). Time-zone-aware stamps are compared on their local wall-clock time.
    """
    if confirmation_unlocked(**kw):
        return df
    if date_col is not None:
        d = pd.to_datetime(df[date_col])
        if getattr(d.dtype, "tz", None) is not None:
            d = d.dt.tz_localize(None)
        keep = (d < CUTOFF).to_numpy()
    else:
        idx = df.index
        if isinstance(idx, pd.PeriodIndex):
            keep = idx.end_time < CUTOFF
        else:
            keep = _naive(pd.DatetimeIndex(idx)) < CUTOFF
        keep = pd.Series(keep).to_numpy()
    return df.loc[keep]


def assert_discovery_window(start, end, **kw) -> None:
    """Raise unless the requested period ends before ``CUTOFF`` (or confirmation is unlocked).

    ``end`` is the first instant *not* requested (exclusive).
    """
    if confirmation_unlocked(**kw):
        return
    if pd.Timestamp(end) > CUTOFF or pd.Timestamp(start) >= CUTOFF:
        raise HoldoutError(
            f"Request {start} to {end} reaches the confirmation period (from {CUTOFF.date()}). "
            "Discovery may not request it."
        )
