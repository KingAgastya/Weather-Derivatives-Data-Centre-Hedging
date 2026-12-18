"""
Study 4, Stage 1: acquire and check hourly power prices, discovery period only
(docs/study4_plan.md, sections 4 and 7).

Usage (from the repository root, with .venv active):

    python scripts/21_acquire_power.py nyiso    # NYISO MIS day-ahead zonal zips, 2001-01 to 2021-12
    python scripts/21_acquire_power.py eia      # EIA portal copies (Internet Archive), 2020 and 2021
    python scripts/21_acquire_power.py check    # completeness and NYISO cross-check
    python scripts/21_acquire_power.py all

Hold-out: every request passes ``assert_discovery_window`` first; nothing for 2022 or later
is requested, opened or printed. Loaders pass output through ``guard_frame``.

Outputs
  data/raw/nyiso/*.zip, data/raw/eia_archive/*.csv (+ manifest.json; raw files never modified)
  results/study4/data_quality_power.csv     one row per series x local calendar month
  results/study4/nyiso_crosscheck.csv       NYISO MIS against the EIA copy, 2020-2021

Coverage and agreement statistics only: no price levels, no price-weather relationships.
"""

import argparse
import sys

import numpy as np
import pandas as pd

from wxhedge.data import power_markets as pm
from wxhedge.data.acquisition import AcquisitionError, load_manifest, register_file, update_manifest
from wxhedge.paths import RESULTS

OUT = RESULTS / "study4"
NYISO_START, NYISO_END = (2001, 1), (2021, 12)
EIA_FILES = [
    ("pjm", "da"), ("pjm", "rt"), ("isone", "da"), ("nyiso", "da"), ("caiso", "da"),
]


def _months(a, b):
    return [(p.year, p.month) for p in pd.period_range(f"{a[0]}-{a[1]:02d}", f"{b[0]}-{b[1]:02d}", freq="M")]


def acquire_nyiso() -> bool:
    dest = pm.RAW_NYISO
    known = load_manifest(dest)
    recs, ok, n_new = [], True, 0
    for y, m in _months(NYISO_START, NYISO_END):
        res = pm.nyiso_resource(y, m)
        start, end = pm._month_window(y, m)
        path = dest / res.filename
        if path.exists():
            if res.filename not in known:
                recs.append(register_file(path, res.urls[0], res.description))
            continue
        try:
            recs.append(pm.download(res, dest, start, end))
            n_new += 1
            print(f"[download] {res.filename}  {recs[-1].bytes:,} bytes")
        except AcquisitionError as e:
            print(f"[FAILED  ] {e}")
            ok = False
        pm.pause(1.0)
        if len(recs) >= 24:  # write the manifest as we go
            update_manifest(dest, recs)
            recs = []
    if recs:
        update_manifest(dest, recs)
    print(f"NYISO: {n_new} new files; manifest {dest / 'manifest.json'}")
    return ok


def acquire_eia() -> bool:
    dest = pm.RAW_EIA_ARCHIVE
    known = load_manifest(dest)
    recs, ok = [], True
    for iso, kind in EIA_FILES:
        for y in pm.DISCOVERY_YEARS:
            start, end = pm._year_window(y)
            pm.assert_discovery_window(start, end)  # before the CDX lookup too
            file = pm.eia_filename(iso, kind, y)
            path = dest / file
            if path.exists():
                if file not in known:
                    print(f"[present ] {file} (not in manifest; source unknown, registering)")
                    recs.append(register_file(path, None, "EIA portal copy, registered"))
                continue
            try:
                ranked = pm.rank_snapshots(pm.cdx_snapshots(file))
                pm.pause(1.5)
                if not ranked:
                    raise AcquisitionError(f"no Wayback captures for {file}")
                rec = pm.download(pm.eia_resource(file, ranked[:4]), dest, start, end)
                recs.append(rec)
                print(f"[download] {file}  {rec.bytes:,} bytes  {rec.source_url}")
            except (AcquisitionError, OSError, ValueError) as e:
                print(f"[FAILED  ] {file}: {e}")
                ok = False
            pm.pause(2.0)
    if recs:
        update_manifest(dest, recs)
    return ok


def _series() -> list[tuple[str, str, str, pd.Series, str, str]]:
    """(source, market, column, series, first month, last month)."""
    out = []
    ny = pm.load_nyiso()
    for z in ny.columns:
        out.append(("nyiso_mis", "nyiso", z, ny[z], "2001-01", "2021-12"))
    for iso, kind in EIA_FILES + [("ercot", "da")]:
        tz = pm.EIA_ISOS[iso][0]
        try:
            df = pm.load_eia_archive(iso, kind)
        except FileNotFoundError as e:
            print(f"[missing ] {e}")
            continue
        for c in df.columns:
            out.append((f"eia_{kind}", iso, c, df[c], "2020-01", "2021-12"))
    return out


def check() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for source, market, col, s, a, b in _series():
        tz = pm.NYISO_TZ if source == "nyiso_mis" else pm.EIA_ISOS[market][0]
        c = pm.monthly_completeness(s, tz, a, b)
        c.insert(0, "series", col)
        c.insert(0, "market", market)
        c.insert(0, "source", source)
        rows.append(c)
    q = pd.concat(rows, ignore_index=True)
    q.to_csv(OUT / "data_quality_power.csv", index=False)

    print("\nCompleteness (local calendar months; a month passes at >= 99 % of hours).")
    print("Series of one source and market with the same failing months are grouped:")
    for (src, mk), g in q.groupby(["source", "market"], sort=False):
        bad = g[~g["passes_99"]]
        fails = {se: ", ".join(f"{m} ({v:.1%})" for m, v in zip(x["month"], x["share_present"]))
                 for se, x in bad.groupby("series", sort=False)}
        n_series, n_months = g["series"].nunique(), g["month"].nunique()
        head = f"  {src}/{mk}: {n_series} series x {n_months} months ({g['month'].min()} to {g['month'].max()})"
        print(head + (": all months pass" if not fails else ""))
        patterns: dict[str, list[str]] = {}
        for se, pat in fails.items():
            patterns.setdefault(pat, []).append(se)
        for pat, ss in patterns.items():
            print(f"    failing for {len(ss)} series: {pat}")
        ok = sorted(set(g["series"]) - set(fails))
        if fails and ok:
            print(f"    all months pass for: {', '.join(ok)}")

    crosscheck()


def crosscheck() -> None:
    mis = pm.load_nyiso_zone("N.Y.C.")
    eia = pm.load_eia_archive("nyiso", "da")
    col = [c for c in eia.columns if "NEW YORK CITY" in c.upper() or c.upper().startswith(("N.Y.C", "NYC"))]
    if not col:
        print(f"\nCross-check skipped: no N.Y.C. column in EIA NYISO file ({list(eia.columns)})")
        return
    e = eia[col[0]].dropna()
    rows = []
    for lag in (-1, 0, 1):  # lag of the EIA series in hours; 0 should win if conventions agree
        j = pd.concat([mis.rename("mis"), e.shift(lag, freq="h").rename("eia")], axis=1, join="inner").dropna()
        rows.append({"eia_column": col[0], "lag_hours": lag, "n_hours": len(j),
                     "corr": j["mis"].corr(j["eia"]),
                     "share_within_0.02": float((j["mis"] - j["eia"]).abs().le(0.02 + 1e-9).mean())})
    # autumn clock change: the two 01:00 hours (EDT then EST) are 05:00 and 06:00 UTC
    dst = []
    for d in ("2020-11-01", "2021-11-07"):
        ix = pd.DatetimeIndex([f"{d} 05:00", f"{d} 06:00"], tz="UTC")
        if ix.isin(mis.index).all() and ix.isin(e.index).all():
            dst.append(bool(np.allclose(mis[ix].to_numpy(), e[ix].to_numpy(), atol=0.02)))
    x = pd.DataFrame(rows)
    x["mis_months_overlap"] = f"{mis.index.min()}..{mis.index.max()}"
    x["autumn_repeat_hour_matches"] = ";".join(map(str, dst))
    x.to_csv(OUT / "nyiso_crosscheck.csv", index=False)
    print(f"\nNYISO N.Y.C., MIS archive vs EIA copy ({col[0]}), 2020-2021:")
    print(x[["lag_hours", "n_hours", "corr", "share_within_0.02"]].to_string(index=False))
    print(f"Autumn repeated 01:00 hours agree with EIA UTC stamps (2020, 2021): {dst}")
    # spring and autumn day lengths in the MIS series
    loc = mis.index.tz_convert(pm.NYISO_TZ)
    per_day = pd.Series(1, index=loc.date).groupby(level=0).size()
    print("Day lengths on clock-change days (2020, 2021):",
          {str(d): int(per_day.get(pd.Timestamp(d).date(), 0))
           for d in ("2020-03-08", "2020-11-01", "2021-03-14", "2021-11-07")})


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["nyiso", "eia", "check", "all"])
    a = ap.parse_args()
    ok = True
    if a.what in ("nyiso", "all"):
        ok &= acquire_nyiso()
    if a.what in ("eia", "all"):
        ok &= acquire_eia()
    if a.what in ("check", "all"):
        check()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
