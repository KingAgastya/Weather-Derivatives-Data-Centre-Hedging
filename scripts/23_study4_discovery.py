"""Study 4 discovery (data up to 2021-12-31 only; the hold-out guard enforces it).

Steps (docs/study4_plan.md, sections 6-9; fixed choices in the research log, 2026-12-18):
 1. Monthly costs per market, gas controls, weather indices.
 2. ML on the daily panel (walk-forward R^2: GBM vs linear vs CDD) and SHAP; motivates I6.
 3. I6 (base, run) chosen by pooled walk-forward VR over the long-history Group A markets.
 4. W specification grid (index x structure x notional): pooled Group A walk-forward VR, 80 % interval.
 5. G and G+W walk-forward.
 6. Flagship by rule; kappa for PJM zones; empirical power; final fits frozen to results/study4/discovery_fits.json.

Usage: python scripts/23_study4_discovery.py
"""

from __future__ import annotations

import itertools
import json
import warnings

import numpy as np
import pandas as pd

from wxhedge import study4 as s4
from wxhedge import study4_inputs as inp
from wxhedge import study4_ml as ml
from wxhedge.paths import FIGURES, RESULTS

warnings.filterwarnings("ignore")
OUT = RESULTS / "study4"
FIRST_TEST = 2008
LONG_A = ("NYC", "PJMWEST", "MIDC")  # Mass Hub failed Gate A (78 % of discovery summers complete)
LONG_ALL = LONG_A + ("MASSHUB", "PALOVERDE", "SP15", "HOUSTON")
I6_GRID = list(itertools.product((85.0, 88.0, 90.0, 92.0, 95.0), (1, 2, 3)))
INDICES = ("I1", "I2", "I3", "I4", "I5", "I6")


def wf_w(key: str, spec: s4.Spec, i6, cost=None, home=None) -> pd.DataFrame:
    cost = inp.market_cost(key) if cost is None else cost
    t = s4.w_frame(cost, inp.market_index_table(key, i6, home), inp.gas_prev_spot())
    return s4.walk_forward(t, s4.fit_w, s4.apply_w, spec, FIRST_TEST).assign(market=key)


def wf_g(key: str, spec: s4.Spec | None, i6, cost=None) -> pd.DataFrame:
    cost = inp.market_cost(key) if cost is None else cost
    q = inp.gas_futures_months()
    idx = inp.market_index_table(key, i6) if spec is not None else None
    t = s4.g_frame(cost, q["F_final"], q["F_may"], idx)
    return s4.walk_forward(t, s4.fit_g, s4.apply_g, spec, FIRST_TEST).assign(market=key)


def summarise(res: pd.DataFrame, label: dict) -> dict:
    if len(res) < 3:
        return label | {"vr": np.nan, "lo80": np.nan, "hi80": np.nan, "n_months": len(res), "n_markets": 0}
    lo, hi = s4.block_bootstrap(res)
    return label | {"vr": s4.pooled_vr(res), "lo80": lo, "hi80": hi, "n_months": len(res),
                    "n_markets": res["market"].nunique()}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    log = {}

    # 1. coverage of monthly costs
    costs = {k: inp.market_cost(k) for k in s4.MARKETS if k not in ("COMED", "DOM")}
    costs["COMED"], costs["DOM"] = inp.market_cost("COMED"), inp.market_cost("DOM")
    cov = []
    for k, c in costs.items():
        summ = c[c.index.month.isin(s4.SUMMER)]
        cov.append({"market": k, "first": str(c.dropna().index.min()), "last": str(c.dropna().index.max()),
                    "summer_months": int(summ.notna().sum()), "summer_missing": int(summ.isna().sum())})
    pd.DataFrame(cov).to_csv(OUT / "discovery_cost_coverage.csv", index=False)

    # 2. ML on the daily panel
    gas_m = inp.gas_prev_spot().shift(-1, freq="M")  # month's own spot average for the heat-rate target
    mk = {}
    for k in LONG_ALL:
        m = s4.MARKETS[k]
        feats = ml.daily_features(inp.city_daily(m.home), [inp.city_daily(c) for c in s4.BASKETS[m.basket]])
        mk[k] = (inp.daily_price(k), feats)
    panel = ml.panel(mk, gas_m.dropna())
    panel = panel[panel.index.year >= 2002]
    r2 = ml.walk_forward_ml(panel, 2010)
    r2.to_csv(OUT / "ml_walkforward_r2.csv", index=False)
    imp, dep = ml.shap_summary(panel, FIGURES / "study4_shap_tmax.png")
    imp.to_csv(OUT / "ml_shap_importance.csv")
    dep.groupby(pd.cut(dep["tmax"], range(50, 115, 5)))["shap_tmax"].mean().to_csv(OUT / "ml_shap_tmax_profile.csv")
    w = r2["n"]
    log["ml_r2_pooled"] = {c: float(np.average(r2[c], weights=w)) for c in ("r2_gbm", "r2_linear", "r2_cdd")}

    # 3. I6 choice
    rows = []
    for b, r in I6_GRID:
        res = pd.concat([wf_w(k, s4.Spec("I6"), (b, r), costs[k]) for k in LONG_A])
        rows.append(summarise(res, {"base": b, "run": r}))
    i6tab = pd.DataFrame(rows).sort_values("lo80", ascending=False)
    i6tab.to_csv(OUT / "i6_grid.csv", index=False)
    i6 = (float(i6tab.iloc[0]["base"]), int(i6tab.iloc[0]["run"]))
    log["i6"] = i6

    # 4. W grid
    rows, per_market = [], []
    for ix, st, no in itertools.product(INDICES, s4.STRUCTURES, ("const", "gas")):
        spec = s4.Spec(ix, st, no)
        parts = [wf_w(k, spec, i6, costs[k]) for k in LONG_A]
        res = pd.concat(parts)
        rows.append(summarise(res, {"spec": spec.name, "index": ix, "structure": st, "notional": no}))
        for p in parts:
            per_market.append({"spec": spec.name, "market": p["market"].iloc[0], "vr": s4.vr(p["e0"], p["e1"]),
                               "n": len(p)})
    wtab = pd.DataFrame(rows).sort_values("lo80", ascending=False)
    wtab.to_csv(OUT / "w_grid.csv", index=False)
    pd.DataFrame(per_market).to_csv(OUT / "w_grid_by_market.csv", index=False)
    best = wtab.iloc[0]
    wspec = s4.Spec(best["index"], best["structure"], best["notional"])
    log["w_spec"] = wspec.name

    # Group B and Houston, same spec (discovery evidence only)
    other = [summarise(wf_w(k, wspec, i6, costs[k]), {"market": k}) for k in ("MASSHUB", "PALOVERDE", "SP15", "NP15", "HOUSTON")]
    pd.DataFrame(other).to_csv(OUT / "w_other_markets.csv", index=False)

    # 5. G and G+W (G+W weather leg uses the W spec's index and structure, constant notional if gas-scaled)
    gw_spec = wspec
    g_parts = [wf_g(k, None, i6, costs[k]) for k in LONG_A]
    gw_parts = [wf_g(k, gw_spec, i6, costs[k]) for k in LONG_A]
    gres, gwres = pd.concat(g_parts), pd.concat(gw_parts)
    gtab = pd.DataFrame([summarise(gres, {"candidate": "G"}), summarise(gwres, {"candidate": "G+W"})])
    gtab.to_csv(OUT / "g_gw_discovery.csv", index=False)
    wres = pd.concat([wf_w(k, wspec, i6, costs[k]) for k in LONG_A])

    # 6a. flagship: discovery lower limit per eligible market (zones evaluated on PJM West with their home city)
    flag = []
    for k in ("NYC", "COMED", "DOM", "MIDC"):
        m = s4.MARKETS[k]
        res = wf_w("PJMWEST", wspec, i6, costs["PJMWEST"], home=m.home) if m.proxy_of else wf_w(k, wspec, i6, costs[k])
        res = res.assign(market=k)
        flag.append(summarise(res, {"market": k, "evaluated_on": m.proxy_of or k}))
    flagtab = pd.DataFrame(flag).sort_values("lo80", ascending=False)
    flagtab.to_csv(OUT / "flagship_rule.csv", index=False)
    flagship = flagtab.iloc[0]["market"]
    log["flagship"] = flagship

    # 6b. kappa for PJM zones (2020-21 summers): zone all-hours cost / PJM West on-peak cost
    kappa = {}
    for z in ("COMED", "DOM"):
        for season, months in (("W", s4.SUMMER), ("G", s4.GAS_SUMMER)):
            zc, hc = costs[z], costs["PJMWEST"]
            both = pd.concat([zc, hc], axis=1, keys=["z", "h"]).dropna()
            both = both[both.index.month.isin(months)]
            kappa[f"{z}_{season}"] = float(both["z"].mean() / both["h"].mean())
    log["kappa"] = kappa

    # 6c. empirical power: resample discovery walk-forward residuals by (market, year) blocks,
    # n_years per market as in confirmation, apply the frozen pass rule
    def power(res, n_years, n_sim=1000, seed=0):
        rng = np.random.default_rng(seed)
        res = res.assign(year=res.index.year)
        years = sorted(set(res["year"]))
        ok = 0
        for _ in range(n_sim):
            pick = rng.choice(years, size=n_years, replace=True)  # same years for all markets
            b = pd.concat([res[res["year"] == y].assign(rep=i) for i, y in enumerate(pick)])
            b.index = pd.PeriodIndex([pd.Period(year=2000 + r, month=p.month, freq="M")
                                      for r, p in zip(b["rep"], b.index)])
            v = s4.pooled_vr(b)
            lo, _ = s4.block_bootstrap(b, n_boot=300, seed=1)
            ok += (v > 0.05) and (lo > 0)
        return ok / n_sim

    pw = {"W_pooled_5yrs": power(wres, 5, 300), "W_pooled_3yrs": power(wres, 3, 300),
          "G_pooled_2yrs": power(gres, 2, 300), "GW_pooled_2yrs": power(gwres, 2, 300)}
    fl_res = wf_w(flagship if not s4.MARKETS[flagship].proxy_of else "PJMWEST", wspec, i6,
                  costs[flagship if not s4.MARKETS[flagship].proxy_of else "PJMWEST"],
                  home=s4.MARKETS[flagship].home)
    pw["W_flagship"] = power(fl_res, 3 if s4.MARKETS[flagship].proxy_of else 5, 300)
    log["power"] = pw

    # 6d. final fits on all discovery data, frozen
    fits = {}
    def pack(fit, sig):
        return {"base_cols": fit.base_cols, "index_cols": fit.index_cols, "beta_base0": list(map(float, fit.beta_base0)),
                "beta_full": list(map(float, fit.beta_full)), "sigma": None if sig is None else float(sig),
                "n_train": fit.n_train}
    q = inp.gas_futures_months()
    for k in s4.MARKETS:
        m = s4.MARKETS[k]
        src = m.proxy_of or k
        idx = inp.market_index_table(src, i6, home=m.home)
        tw = s4.w_frame(costs[src], idx, inp.gas_prev_spot())
        f, sg = s4.fit_w(tw, wspec)
        fits[f"W|{k}"] = pack(f, sg)
        if k in ("NP15",):
            continue
        tg = s4.g_frame(costs[src], q["F_final"], q["F_may"], idx)
        f, sg = s4.fit_g(tg, None)
        fits[f"G|{k}"] = pack(f, sg)
        f, sg = s4.fit_g(tg, gw_spec)
        fits[f"G+W|{k}"] = pack(f, sg)
    log["fits"] = fits
    log["summaries"] = {"W": summarise(wres, {}), "G": gtab.iloc[0].to_dict(), "G+W": gtab.iloc[1].to_dict()}
    (OUT / "discovery_fits.json").write_text(json.dumps(log, indent=1, default=str))

    print("ML pooled R2:", log["ml_r2_pooled"])
    print("I6:", i6, "| W spec:", wspec.name, "| flagship:", flagship)
    print(wtab.head(8).to_string(index=False))
    print(gtab.to_string(index=False))
    print(flagtab.to_string(index=False))
    print("kappa:", kappa)
    print("power:", pw)


if __name__ == "__main__":
    main()
