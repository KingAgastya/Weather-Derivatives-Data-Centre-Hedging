"""
Study 4, Stage 1: acquire and check discovery-period data (docs/study4_plan.md, section 4).

Usage (from the repository root, with .venv active):

    python scripts/22_acquire_ice_gas_weather.py download   # ICE, gas futures, GHCN-Daily
    python scripts/22_acquire_ice_gas_weather.py process    # GHCN-Daily -> parquet
    python scripts/22_acquire_ice_gas_weather.py report     # coverage summary
    python scripts/22_acquire_ice_gas_weather.py all

Hold-out (docs/study4_plan.md, section 7; wxhedge.holdout):
* ICE: only the historical zip and the 2014-2021 "final" files are requested, each after
  ``assert_discovery_window`` on the calendar span it covers. 2022+ files are never fetched.
* Gas futures: EIA publishes each contract series as one full-history file, so the file
  necessarily contains confirmation-period rows. The window asserted is the discovery
  window that will be *used*; the loader (wxhedge.data.gas) truncates to before
  2022-01-01 with ``guard_frame`` immediately on read. Nothing dated 2022+ is printed.
* Weather (NOAA) is not locked.

Outputs
  data/raw/ice/, data/raw/gas/ (+ manifest.json); data/raw/noaa/ghcnd_ncei_<id>.csv
  data/processed/ghcnd_<id>_daily.parquet (existing files are left as they are)
  results/study4/data_quality_ice_gas_noaa.csv            one row per series
  results/study4/ice_trading_days_by_year.csv            per hub and year
  results/study4/noaa_complete_share_by_year.csv          per station and year, 1990+
  results/study4/ice_hub_mapping.csv                      raw hub label -> canonical key

Coverage statistics only: no price levels and no price-weather relationships.
"""

import argparse
import sys

import pandas as pd

from wxhedge.data.acquisition import AcquisitionError, download_resource, register_file, update_manifest
from wxhedge.data.gas import RAW_GAS, load_gas_futures, monthly_gas_quantities, nymex_holidays, observed_holidays
from wxhedge.data.ice import HUB_NOTES, HUBS, RAW_ICE, coverage_by_year, load_ice, read_ice_all
from wxhedge.data.noaa import clean_daily_temperature, load_ghcnd_ncei
from wxhedge.data.sources import (
    GAS_FUTURES_RESOURCES,
    ICE_RESOURCES,
    STUDY4_NOAA_RESOURCES,
    STUDY4_STATIONS,
)
from wxhedge.holdout import CUTOFF, assert_discovery_window
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

OUT = RESULTS / "study4"
GAS_FIRST_REQUESTED = "1990-01-01"


def _fetch(res, dest, timeout=300.0):
    path = dest / res.filename
    if path.exists():
        rec = register_file(path, res.urls[0], res.description)
        print(f"[present ] {dest.name}/{res.filename}")
        return rec
    rec = download_resource(res, dest, timeout=timeout)
    print(f"[download] {dest.name}/{res.filename}  {rec.bytes / 1e6:.2f} MB")
    return rec


def _acquire(items, dest):
    recs, ok = [], True
    for res, start, end in items:
        assert_discovery_window(start, end)
        try:
            recs.append(_fetch(res, dest))
        except AcquisitionError as e:
            print(f"[FAILED  ] {e}")
            ok = False
    if recs:  # known files keep their original record; update_manifest refuses hash changes
        update_manifest(dest, recs)
    return ok


def download() -> bool:
    ok = _acquire(ICE_RESOURCES, RAW_ICE)
    ok &= _acquire([(r, GAS_FIRST_REQUESTED, CUTOFF) for r in GAS_FUTURES_RESOURCES], RAW_GAS)
    # NOAA is not price data; no hold-out window applies.
    recs = []
    for res in STUDY4_NOAA_RESOURCES:
        try:
            recs.append(_fetch(res, RAW_NOAA))
        except AcquisitionError as e:
            print(f"[FAILED  ] {e}")
            ok = False
    update_manifest(RAW_NOAA, recs)
    return ok


def process_noaa() -> None:
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    for sid in STUDY4_STATIONS:
        out = DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet"
        if out.exists():
            print(f"[present ] {out.name}")
            continue
        daily, _ = clean_daily_temperature(load_ghcnd_ncei(RAW_NOAA / f"ghcnd_ncei_{sid}.csv"))
        daily.to_parquet(out)
        print(f"[written ] {out.name}")


def _gas_latest_data_note(path) -> str:
    """'Latest Data for' cell of the EIA Contents sheet (metadata, not a price)."""
    c = pd.read_excel(path, sheet_name="Contents", header=None, engine="xlrd")
    for i, row in c.iterrows():
        vals = [str(v) for v in row.tolist()]
        if any("Latest Data for" in v for v in vals):
            j = [k for k, v in enumerate(vals) if "Latest Data for" in v][0]
            return str(c.iat[i + 1, j])
    return "unknown"


def _years_list(ys) -> str:
    return " ".join(str(int(y)) for y in ys) if len(ys) else "none"


def report_ice() -> list[dict]:
    allrows = read_ice_all(RAW_ICE)
    m = (allrows.groupby(["hub", "hub_label"])
         .agg(rows=("hub", "size"), first_delivery=("delivery_start", "min"), last_delivery=("delivery_end", "max"))
         .reset_index())
    m["source_files"] = [
        "; ".join(sorted(allrows.loc[(allrows.hub == h) & (allrows.hub_label == lbl), "source_file"].unique()))
        for h, lbl in zip(m.hub, m.hub_label)
    ]
    m.to_csv(OUT / "ice_hub_mapping.csv", index=False)

    out, per_year = [], []
    for hub in HUBS:
        d = load_ice(hub)
        cov = coverage_by_year(d)
        first, last = d.index.min(), d["delivery_end"].max()
        full = cov.loc[(cov.index > first.year) & (cov.index < last.year)]  # whole years only
        low = cov.index[cov["coverage"] < 0.90]
        per_year.append(cov.assign(hub=hub).reset_index())
        out.append({
            "kind": "ice_next_day_on_peak", "series": hub, "name": HUB_NOTES.get(hub, ""),
            "first_date": first.date(), "last_date": last.date(), "n_obs": len(d),
            "median_obs_per_full_year": float(full["rows"].median()) if len(full) else float("nan"),
            "median_coverage_full_years": round(float(full["coverage"].median()), 3) if len(full) else float("nan"),
            "years_below_90pct": _years_list(low),
            "notes": f"multi-day deliveries {int(d.multi_day.sum())}; deliveries with >1 assessment "
                     f"{int((d.n_assessments > 1).sum())}; trade after delivery start {int(d.trade_after_start.sum())}; "
                     f"overlapping packages {int(d.overlaps_previous.sum())}; rows under a possible earlier product "
                     f"label {int(d.regime_label.sum())}. Coverage = assessments / (weekdays - NERC holidays).",
        })
        print(f"[ice] {hub:10s} {first.date()} .. {last.date()}  n={len(d):5d}  "
              f"median/yr={out[-1]['median_obs_per_full_year']}  <90%: {out[-1]['years_below_90pct']}")
    pd.concat(per_year).to_csv(OUT / "ice_trading_days_by_year.csv", index=False)
    return out


def report_gas() -> list[dict]:
    fut = load_gas_futures(RAW_GAS)
    assert fut.index.max() < CUTOFF, "gas futures not truncated at the hold-out cutoff"
    q = monthly_gas_quantities(fut)
    assert q.index.max().end_time < CUTOFF
    obs_closed = observed_holidays(fut.index)
    gaps = obs_closed.difference(nymex_holidays(fut.index.min(), fut.index.max()))
    strip = q[q.index.month.isin([6, 7, 8, 9])]
    out = []
    for k in (1, 2, 3, 4):
        c = fut[f"c{k}"].dropna()
        note = _gas_latest_data_note(RAW_GAS / f"RNGC{k}d.xls")
        out.append({
            "kind": "nymex_ng_futures", "series": f"c{k}", "name": f"Henry Hub futures contract {k} (EIA RNGC{k})",
            "first_date": c.index.min().date(), "last_date": c.index.max().date(), "n_obs": len(c),
            "median_obs_per_full_year": float(c.groupby(c.index.year).size().iloc[1:].median()),
            "median_coverage_full_years": float("nan"), "years_below_90pct": "",
            "notes": f"loaded truncated before {CUTOFF.date()} (guard_frame); EIA Contents sheet 'Latest Data for': {note}",
        })
        print(f"[gas] c{k} first {c.index.min().date()}  last kept {c.index.max().date()}  n={len(c)}")
    out.append({
        "kind": "nymex_ng_monthly", "series": "F_final, F_may", "name": "final settlement and May strip",
        "first_date": str(q.index.min()), "last_date": str(q.index.max()), "n_obs": int(q["F_final"].notna().sum()),
        "median_obs_per_full_year": float("nan"), "median_coverage_full_years": float("nan"), "years_below_90pct": "",
        "notes": f"F(t) for {int(q.F_final.notna().sum())} of {len(q)} delivery months "
                 f"(fallback to an earlier EIA row: {' '.join(map(str, q.index[q.F_fallback]))}); "
                 f"expiry differs from federal-calendar rule: {' '.join(map(str, q.index[q.expiry_differs_federal]))}; "
                 f"from observed calendar: {int(q.expiry_differs_observed.sum())} months; "
                 f"May strip for {int(strip.F_may.notna().sum())} Jun-Sep months, "
                 f"{int(strip.strip_date.dt.year.min())}-{int(strip.strip_date.dt.year.max())}; "
                 f"weekdays without EIA rows that are not on the NYMEX calendar: {len(gaps)}",
    })
    print(f"[gas] monthly quantities {q.index.min()} .. {q.index.max()}; fallbacks {int(q.F_fallback.sum())}; "
          f"weekday EIA gaps not on NYMEX calendar {len(gaps)}")
    return out


def report_noaa() -> list[dict]:
    out, per_year = [], []
    for sid, name in STUDY4_STATIONS.items():
        d = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
        d90 = d.loc["1990-01-01":]
        yr = d90.groupby(d90.index.year)["valid"].agg(days="size", valid="sum")
        yr["complete_share"] = yr["valid"] / yr["days"]
        per_year.append(yr.assign(station=sid).reset_index(names="year"))
        mon = d90.groupby(d90.index.to_period("M"))["valid"].all()
        summer = mon[mon.index.month.isin([5, 6, 7, 8, 9])]
        low = yr.index[yr["complete_share"] < 0.99]
        out.append({
            "kind": "ghcnd_daily", "series": sid, "name": name,
            "first_date": d.index.min().date(), "last_date": d.index.max().date(), "n_obs": int(d["valid"].sum()),
            "median_obs_per_full_year": float(yr["valid"].iloc[:-1].median()),
            "median_coverage_full_years": round(float(yr["complete_share"].iloc[:-1].median()), 4),
            "years_below_90pct": _years_list(yr.index[yr["complete_share"] < 0.90]),
            "notes": f"since 1990: complete-day share {d90['valid'].mean():.4f}; years <99%: {_years_list(low)}; "
                     f"May-Sep months with a missing day (not settleable): {int((~summer).sum())} of {len(summer)}"
                     + (f" ({' '.join(map(str, summer.index[~summer]))})" if (~summer).sum() else ""),
        })
        print(f"[noaa] {sid} {name[:28]:28s} {d.index.min().date()} .. {d.index.max().date()}  "
              f"1990+ share {d90['valid'].mean():.4f}  years<99%: {_years_list(low)}")
    pd.concat(per_year).to_csv(OUT / "noaa_complete_share_by_year.csv", index=False)
    return out


def report() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = report_ice() + report_gas() + report_noaa()
    p = OUT / "data_quality_ice_gas_noaa.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    print(f"written: {p}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["download", "process", "report", "all"])
    a = ap.parse_args()
    ok = True
    if a.step in ("download", "all"):
        ok = download()
    if a.step in ("process", "all"):
        process_noaa()
    if a.step in ("report", "all"):
        report()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
