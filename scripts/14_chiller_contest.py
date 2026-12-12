"""Part A: simulated chiller plants, index contest (spec: docs/chiller_site_design.md, frozen 2026-12-12).

Plant weather comes from a different station than contract settlement. Costs are SIMULATED.
Outputs in results/chiller/: contest.csv (every index, case, noise level), hypotheses.csv, sizes.csv

Exploratory sensitivity (research log, 2026-12-12): --it-order chronological keeps ESIF's load months in
real order and writes to results/chiller_chrono/. The noise draws are the same as in the default run.

Usage: python scripts/14_chiller_contest.py [--reps 20] [--it-order shuffled|chronological]
"""

import argparse
import itertools
import os
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(_v, "1")  # one thread per worker process

import numpy as np
import pandas as pd

from wxhedge.data.noaa import load_ghcnd_other
from wxhedge.exposure import load_tariff
from wxhedge.features.indices import compute_monthly_indices, default_params
from wxhedge.hedging import bootstrap_indices, bootstrap_vr, fit_hedge, lasso_select, ols, seasonal_design
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS, ROOT
from wxhedge.plant import PlantSpec, plant_power

OUT = RESULTS / "chiller"
TRAIN = ("2006-01", "2017-12")
TEST = ("2018-01", "2025-12")
SIM_START = "1996-01"
TRAIL, TRAIL_MIN = 10, 7  # years in the strike; minimum available
N_BOOT = 200  # per replication
psco = load_tariff(ROOT / "config" / "tariff_psco_2026-10-19.json")
SITES = {  # settlement id, plant id, UTC offset, energy $/kWh, demand $/kW by month
    "Denver": ("USW00003017", "USW00093067", -7, psco.energy_per_kwh, {m: psco.demand_rate(m) for m in range(1, 13)}),
    # FPL GSLD-2, Oct 2026: 1.895 + 0.241 + 3.165 c/kWh; $15.23 + 0.55 + 0.17 + 1.66 - 0.11 per kW (ASSUMED mapping)
    "Miami": ("USW00012839", "USW00012888", -5, 0.05301, {m: 17.50 for m in range(1, 13)}),
}
PLANTS = {"water": PlantSpec("water"), "air": PlantSpec("air"),
          "water+economizer": PlantSpec("water", economizer=True), "water+york": PlantSpec("water", tower="york")}
NOISE = {"0x": 0.0, "0.5x": 0.5, "1x": 1.0, "2x": 2.0, "per-MW": None}
WET = ["B12_wbdd", "B13_wbdh", "B14_mean_daily_max_twb"]
DRY = ["A01_cdd_avg", "A02_cdd_max", "A03_warm_nights", "A04_cdh", "A05_mean_temp"]
HI, LO = (50, 60, 70, 80, 90), (10, 20, 30, 40, 50)


def lst(h: pd.DataFrame, off: int) -> pd.DataFrame:
    h = h.copy()
    h.index = (h.index + pd.Timedelta(hours=off)).tz_localize(None)
    return h


def variants(sid: str, off: int) -> tuple[pd.DataFrame, dict]:
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
    daily = daily.join(load_ghcnd_other(RAW_NOAA / f"ghcnd_ncei_{sid}.csv"), how="left")
    daily = daily[daily.index >= "1995-01-01"]
    h = lst(pd.read_parquet(DATA_PROCESSED / f"ghcnh_{sid}_hourly.parquet"), off)
    h = h[h.index >= "1995-01-01"]
    d_tr, h_tr = daily[TRAIN[0]:TRAIN[1]], h[TRAIN[0]:TRAIN[1]]
    q = lambda s, p: float(np.nanpercentile(s, p))  # noqa: E731
    dm = h_tr[["twb_c", "dewpoint_c"]].resample("D").mean()
    base = default_params()
    base["heatwave_tmax_c"] = q(d_tr.loc[d_tr.index.month.isin([6, 7, 8, 9]), "tmax_c"], 95)
    grids = {
        "tmax_base_c": (d_tr["tmax_c"], HI, ["A02_cdd_max"]),
        "tmin_base_c": (d_tr["tmin_c"], HI, ["A03_warm_nights"]),
        "cdh_base_c": (h_tr["temp_c"], HI, ["A04_cdh"]),
        "hot_day_tmax_c": (d_tr["tmax_c"], HI, ["A06_hot_days", "A07_longest_hot_run"]),
        "switch_temp_c": (h_tr["temp_c"], HI, ["A09_hours_above_switch"]),
        "wbdd_base_c": (dm["twb_c"], HI, ["B12_wbdd"]),
        "wbdh_base_c": (h_tr["twb_c"], HI, ["B13_wbdh"]),
        "dpdd_base_c": (dm["dewpoint_c"], HI, ["B15_dpdd"]),
        "calm_wind_ms": (h_tr["wind_ms"], LO, ["C18_calm_hours"]),
        "freeze_c": (h_tr["temp_c"], LO, ["C20_freeze_hours"]),
    }
    gridded = {i for g in grids.values() for i in g[2]} | {"B17_dry_hot_hours"}
    b = compute_monthly_indices(daily, h, base)
    cols = {c: b[c] for c in b if c not in gridded}
    meta = {c: c for c in cols}
    runs = [({p: q(s, v)}, ids) for p, (s, vals, ids) in grids.items() for v in vals]
    runs += [({"dryhot_t_c": q(h_tr["temp_c"], a), "dryhot_rh_pct": q(h_tr["rh_pct"], r)}, ["B17_dry_hot_hours"])
             for a, r in itertools.product((50, 70, 90), (10, 30, 50))]
    for par, ids in runs:
        r = compute_monthly_indices(daily, h, base | par)
        for i in ids:
            n = f"{i}@" + "/".join(f"{v:.1f}" for v in par.values())
            cols[n], meta[n] = r[i], i
    v = pd.DataFrame(cols)
    return v.drop(columns=["C21_snowfall"], errors="ignore"), meta


def trailing(x: pd.DataFrame) -> pd.DataFrame:
    """Mean of the same calendar month over the previous 10 years (known in advance)."""
    lags = [x.shift(12 * k) for k in range(1, TRAIL + 1)]
    n = sum(a.notna().astype(int) for a in lags)
    return (sum(a.fillna(0) for a in lags) / n).where(n >= TRAIL_MIN)


def it_blocks() -> list[np.ndarray]:
    """Observed ESIF R1 calendar months of hourly IT, divided by the regime mean (>= 95 % complete)."""
    e = pd.read_parquet(DATA_PROCESSED / "esif_hourly_aligned.parquet")
    s = e.loc[e["regime"] == "R1", "it_power_kw"]
    s = s / s.mean()
    s = s.asfreq("h")
    return [g.interpolate().ffill().bfill().to_numpy() for _, g in s.groupby([s.index.year, s.index.month])
            if len(g) >= 28 * 24 and g.notna().mean() >= 0.95]


def esif_noise() -> tuple[np.ndarray, float]:
    """(relative residuals of ESIF monthly energy cost, residual SD in kW per MW of IT); R1 training window."""
    e = pd.read_parquet(DATA_PROCESSED / "exposure_monthly.parquet")
    e.index = pd.PeriodIndex(e.index, freq="M")
    e = e[e["sample"] == "train"]
    b = seasonal_design(e.index)
    b["it"] = e["it_mw"].to_numpy()
    r = e["energy_cost"].to_numpy() - b.to_numpy() @ ols(b.to_numpy(), e["energy_cost"].to_numpy())
    r = r * np.sqrt(len(r) / (len(r) - b.shape[1]))
    kw = r.std() / psco.energy_per_kwh / 730.5 / e["it_mw"].mean()
    return r / e["energy_cost"].mean(), float(kw)


def simulate(h, spec, blocks, price, dem, rng, start=None) -> pd.DataFrame:
    """Monthly simulated cost for one draw of the IT profile. Months need >= 90 % of hours.

    start=None draws load months at random; an integer runs them in order from that position, repeating.
    """
    first = h.index[0].to_period("M").ordinal
    it = np.empty(len(h))
    for per, pos in h.groupby(h.index.to_period("M")).indices.items():
        i = rng.integers(len(blocks))  # always drawn, so later noise draws match between the two orders
        if start is not None:
            i = (start + pd.Period(per, "M").ordinal - first) % len(blocks)
        b = blocks[i]
        it[pos] = 1000.0 * np.resize(b, len(pos))
    r = plant_power(it, h["temp_c"], h["twb_c"], 1000.0 * np.percentile(np.concatenate(blocks), 99.9), spec)
    d = pd.DataFrame({"overhead": r["overhead"], "cooling": r["overhead"] - r["room_fan"], "it": it,
                      "total": r["overhead"] + it}, index=h.index).dropna()
    per = d.index.to_period("M")
    g = d.groupby(per)
    m = g.mean()
    m["n"] = g.size()
    m["hours"] = [p.days_in_month * 24 for p in m.index]
    m["peak_overhead"] = d["overhead"].to_numpy()[[p[np.argmax(d["total"].to_numpy()[p])] for p in g.indices.values()]]
    m = m[m["n"] >= 0.9 * m["hours"]]
    m["energy"] = m["overhead"] * m["hours"] * price
    m["demand"] = m["peak_overhead"] * [dem[p.month] for p in m.index]
    m["it_mw"] = m["it"] / 1000.0
    m["it_bill"] = m["it"] * m["hours"] * price + m["it"] * [dem[p.month] for p in m.index]
    return m


def run_case(args) -> tuple[list, list, list]:
    """All replications for one site and plant."""
    site, plant, reps, order = args
    blocks = it_blocks()
    rel, kw_per_mw = esif_noise()
    rows, hyp, sizes = [], [], []
    sid, pid, off, price, dem = SITES[site]
    spec = PLANTS[plant]
    V, meta = variants(sid, off)
    full = pd.period_range("1995-01", TEST[1], freq="M")
    A = V.reindex(full)
    A = A - trailing(A)
    h = lst(pd.read_parquet(DATA_PROCESSED / f"ghcnh_{pid}_hourly.parquet"), off)
    h = h[SIM_START:TEST[1]]
    acc = {}  # (cost, noise, index) -> list of dicts
    for rep in range(reps):
        rng = np.random.default_rng(1000 + rep)
        sim = simulate(h, spec, blocks, price, dem, rng,
                       rep * len(blocks) // reps if order == "chronological" else None).reindex(full)
        eps = rng.choice(rel - rel.mean(), len(full))
        for nl, k in NOISE.items():
            f = eps * k if k is not None else eps / rel.std() * kw_per_mw / sim["overhead"].mean()
            for cname, cost in (("total", sim["energy"] + sim["demand"]), ("energy", sim["energy"])):
                if cname == "energy" and nl not in ("0x", "1x", "per-MW"):
                    continue
                c = cost * (1 + f)
                y = c - trailing(c.to_frame("c"))["c"]
                ok = y.notna() & sim["it_mw"].notna()
                itd = sim["it_mw"] - trailing(sim[["it_mw"]])["it_mw"]
                keep = [v for v in A if A.loc[TRAIN[0]:TRAIN[1], v].std() > 0]
                ok &= A[keep].notna().all(axis=1)
                tr, te = y[ok][TRAIN[0]:TRAIN[1]].index, y[ok][TEST[0]:TEST[1]].index
                des = seasonal_design(full)
                des["it"] = itd.to_numpy()
                pick = {}
                for v in keep:
                    fit = fit_hedge(des.loc[tr], A.loc[tr, [v]], y[tr])
                    if meta[v] not in pick or fit.vr_train > pick[meta[v]][1].vr_train:
                        pick[meta[v]] = ([v], fit)
                if cname == "total" and nl in ("0x", "1x", "per-MW"):
                    cols = [p[0][0] for p in pick.values()]
                    sel, _, _ = lasso_select(des.loc[tr], A.loc[tr, cols], y[tr], np.asarray(tr.year), 20)
                    if sel:
                        pick["BASKET"] = (sel, fit_hedge(des.loc[tr], A.loc[tr, sel], y[tr]))
                for lab, grp in (("BEST_WET", WET), ("BEST_DRY", DRY), ("BEST_SINGLE", list(meta.values()))):
                    pick[lab] = max((pick[i] for i in set(grp) if i in pick), key=lambda t: t[1].vr_train)
                rs = bootstrap_indices(len(te), N_BOOT, seed=rep)
                for i, (cols, fit) in pick.items():
                    e0, e1 = fit.residuals(des.loc[te], A.loc[te, cols], y[te])
                    acc.setdefault((cname, nl, i), []).append({
                        "boot": bootstrap_vr(e0, e1, rs), "vr": 1 - e1.var(ddof=1) / e0.var(ddof=1),
                        "vr_train": fit.vr_train, "sd0": e0.std(ddof=1), "sd1": e1.std(ddof=1),
                        "cols": " + ".join(cols), "h": fit.hedge_ratios.iloc[0], "ntr": len(tr), "nte": len(te)})
        if rep == 0:
            t = sim[TRAIN[0]:TEST[1]]
            sizes.append({"site": site, "plant": plant, "overhead_kw": t["overhead"].mean(),
                          "cooling_kw": t["cooling"].mean(), "overhead_cost": (t["energy"] + t["demand"]).mean(),
                          "it_bill": t["it_bill"].mean(), "months": int(t["energy"].notna().sum())})
    for (cname, nl, i), L in acc.items():
        b = np.concatenate([x["boot"] for x in L])
        mode = pd.Series([x["cols"] for x in L]).mode()[0]
        rows.append({"site": site, "plant": plant, "cost": cname, "noise": nl, "index": i, "chosen": mode,
                     "vr_train": np.mean([x["vr_train"] for x in L]), "vr_test": np.mean([x["vr"] for x in L]),
                     "lo90": np.percentile(b, 5), "hi90": np.percentile(b, 95),
                     "sd_unhedged": np.mean([x["sd0"] for x in L]), "sd_hedged": np.mean([x["sd1"] for x in L]),
                     "hedge_ratio": np.mean([x["h"] for x in L]), "n_train": L[0]["ntr"], "n_test": L[0]["nte"]})
    for name, a, bb in (("wet - CDD", "BEST_WET", "A01_cdd_avg"), ("wet - dry", "BEST_WET", "BEST_DRY"),
                        ("basket - CDD", "BASKET", "A01_cdd_avg")):
        for nl in ("0x", "1x", "per-MW"):
            La, Lb = acc.get(("total", nl, a), []), acc[("total", nl, bb)]
            if len(La) != len(Lb):
                hyp.append({"site": site, "plant": plant, "noise": nl, "comparison": name,
                            "note": f"basket empty in {len(Lb) - len(La)} of {len(Lb)} draws"})
                continue
            d = np.concatenate([x["boot"] - z["boot"] for x, z in zip(La, Lb)])
            hyp.append({"site": site, "plant": plant, "noise": nl, "comparison": name, "diff": d.mean(),
                        "lo90": np.percentile(d, 5), "hi90": np.percentile(d, 95)})
    print("done", site, plant, flush=True)
    return rows, hyp, sizes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--it-order", choices=["shuffled", "chronological"], default="shuffled")
    args = ap.parse_args()
    reps = args.reps
    out = OUT if args.it_order == "shuffled" else RESULTS / "chiller_chrono"
    out.mkdir(parents=True, exist_ok=True)
    blocks = it_blocks()
    rel, kw_per_mw = esif_noise()
    print(f"IT blocks: {len(blocks)} months; ESIF noise: {rel.std():.3f} relative, {kw_per_mw:.2f} kW per MW")
    cases = [(s, p, reps, args.it_order) for s in SITES for p in PLANTS]
    with ProcessPoolExecutor(max_workers=args.jobs, mp_context=get_context("spawn")) as ex:
        parts = list(ex.map(run_case, cases))
    rows, hyp, sizes = (list(itertools.chain.from_iterable(p[i] for p in parts)) for i in range(3))
    res, hyp, sizes = pd.DataFrame(rows), pd.DataFrame(hyp), pd.DataFrame(sizes)
    res.to_csv(out / "contest.csv", index=False, float_format="%.4f")
    hyp.to_csv(out / "hypotheses.csv", index=False, float_format="%.4f")
    sizes.to_csv(out / "sizes.csv", index=False, float_format="%.2f")
    with pd.option_context("display.width", 230, "display.max_columns", 30, "display.max_rows", 400, "display.max_colwidth", 45):
        print(sizes.round(1).to_string(index=False))
        k = res["index"].isin(["A01_cdd_avg", "BEST_DRY", "BEST_WET", "BASKET"]) & (res["cost"] == "total")
        print(res[k].round(3).to_string(index=False))
        print(hyp.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
