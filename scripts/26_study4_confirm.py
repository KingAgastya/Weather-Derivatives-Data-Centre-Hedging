"""Study 4 confirmation: run ONCE on 2022+ data with the frozen discovery fits.

Requires docs/study4_freeze.json (matching docs/study4_plan.md) and WXHEDGE_CONFIRM=1.
Pass rules (docs/study4_plan.md, section 8), applied to each candidate W, G, G+W:
  positive: VR > 0.05 and lower 80 % limit > 0, for the pooled Group A panel or the flagship;
  stability: VR > 0 in at least 3 of 5 leave-one-year-out runs (pooled; all runs if fewer years);
  economic: cost ratio < 1 at loading 0.10;
  stronger tier: VR >= 0.25 and lower 80 % limit > 0.10.
Headline: the first passing candidate in the order G+W, W, G.

Usage: WXHEDGE_CONFIRM=1 python scripts/26_study4_confirm.py
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

from wxhedge import study4 as s4
from wxhedge import study4_inputs as inp
from wxhedge.holdout import CUTOFF, FREEZE, confirmation_unlocked
from wxhedge.paths import FIGURES, RESULTS
from wxhedge.wholesale import worst_months_mean

OUT = RESULTS / "study4"
GROUP_A = ("NYC", "COMED", "DOM", "PJMWEST", "MIDC")  # Mass Hub failed Gate A
GAS_COST_PER_MMBTU = 0.005  # ASSUMED round trip
LAMBDA = 0.10


def residuals(fit: dict, base: pd.DataFrame, X: pd.DataFrame, y: pd.Series, kappa: float = 1.0):
    Xb = base[fit["base_cols"]].to_numpy()
    e0 = y.to_numpy() - kappa * Xb @ np.array(fit["beta_base0"])
    Xf = np.column_stack([Xb, X[fit["index_cols"]].to_numpy()])
    e1 = y.to_numpy() - kappa * Xf @ np.array(fit["beta_full"])
    return e0, e1


def confirm_w(key, fits, frz, cost, home=None):
    m = s4.MARKETS[key]
    spec = s4.Spec(*frz["w_spec"].split("-"))
    i6 = tuple(frz["i6"])
    fit = fits[f"W|{key}"]
    idx = inp.market_index_table(m.proxy_of or key, i6, home=home or m.home)
    t = s4.w_frame(cost, idx, inp.gas_prev_spot())
    t = t[t.index >= pd.Period(CUTOFF, "M")].dropna(subset=[spec.index])
    base, X = s4.w_design(t, spec, fit["sigma"])
    kap = frz["kappa"].get(f"{key}_W", 1.0) if m.proxy_of else 1.0
    e0, e1 = residuals(fit, base, X, t["y"], kap)
    h = fit["beta_full"][-1] * kap
    return pd.DataFrame({"e0": e0, "e1": e1, "x": X["x"].to_numpy(), "h": h, "G": t["G"].to_numpy(),
                         "market": key}, index=t.index), spec, idx


def confirm_g(key, fits, frz, cost, with_w: bool):
    m = s4.MARKETS[key]
    spec = s4.Spec(*frz["w_spec"].split("-")) if with_w else None
    i6 = tuple(frz["i6"])
    fit = fits[f"{'G+W' if with_w else 'G'}|{key}"]
    q = inp.gas_futures_months()
    idx = inp.market_index_table(m.proxy_of or key, i6, home=m.home) if with_w else None
    t = s4.g_frame(cost, q["F_final"], q["F_may"], idx)
    t = t[t.index >= pd.Period(CUTOFF, "M")]
    if with_w:
        t = t.dropna(subset=[spec.index])
    base, X = s4.g_design(t, spec, fit["sigma"])
    kap = frz["kappa"].get(f"{key}_G", 1.0) if m.proxy_of else 1.0
    e0, e1 = residuals(fit, base, X, t["y"], kap)
    k_gas = fit["beta_full"][len(fit["base_cols"])] * kap
    h = fit["beta_full"][-1] * kap if with_w else 0.0
    out = pd.DataFrame({"e0": e0, "e1": e1, "k_gas": k_gas, "h": h, "market": key}, index=t.index)
    if with_w:
        out["x"] = X["x"].to_numpy()
        out["Fmay"] = t["Fmay"].to_numpy()
    return out, spec, idx


def weather_cost(res: pd.DataFrame, spec: s4.Spec, idx: pd.DataFrame, sigma: float, m: s4.Market,
                 notional_col: str) -> pd.Series:
    """Expected monthly cost of the weather leg at LAMBDA (+ OTC extra), $ per MW."""
    lam = LAMBDA + (s4.OTC_EXTRA if s4.is_otc(spec, m) else 0.0)
    out = []
    for p, r in res.iterrows():
        _, sd = s4.burn_payoff(idx[spec.index], p, spec.structure, sigma)
        scale = r[notional_col] if spec.notional == "gas" else 1.0
        out.append(abs(r["h"]) * lam * sd * scale)
    return pd.Series(out, index=res.index)


def assess(res: pd.DataFrame, label: str, flagship: str) -> dict:
    v = s4.pooled_vr(res)
    lo, hi = s4.block_bootstrap(res, seed=7)
    loyo = s4.leave_one_year_out(res)
    need = min(3, len(loyo))
    fl = res[res["market"] == flagship]
    fv = s4.vr(fl["e0"], fl["e1"]) if len(fl) > 2 else np.nan
    flo, fhi = s4.block_bootstrap(fl, seed=7) if len(fl) > 2 else (np.nan, np.nan)
    fl_loyo = s4.leave_one_year_out(fl) if len(fl) > 2 else pd.Series(dtype=float)
    # dollars, per MW of index load: mean over markets of SD before/after
    sd0 = res.groupby("market")["e0"].std(ddof=1).mean()
    sd1 = res.groupby("market")["e1"].std(ddof=1).mean()
    cm = float(res["cost"].mean())
    ratio = cm / (sd0 - sd1) if sd0 > sd1 else np.nan
    pos_pool = (v > 0.05) and (lo > 0) and ((loyo > 0).sum() >= need)
    pos_flag = (fv > 0.05) and (flo > 0) and ((fl_loyo > 0).sum() >= min(3, len(fl_loyo)))
    econ = bool(ratio < 1) if not np.isnan(ratio) else False
    return {
        "candidate": label, "vr_pooled": v, "lo80": lo, "hi80": hi, "loyo_min": float(loyo.min()),
        "loyo_pos": int((loyo > 0).sum()), "loyo_n": len(loyo), "vr_flagship": fv, "flag_lo80": flo,
        "flag_hi80": fhi, "flag_loyo_pos": int((fl_loyo > 0).sum()), "flag_loyo_n": len(fl_loyo),
        "sd_before_per_mw": sd0, "sd_after_per_mw": sd1, "exp_cost_month_per_mw": cm, "cost_ratio": ratio,
        "worst10_before_per_mw": worst_months_mean(res["e0"].to_numpy()),
        "worst10_after_cost_per_mw": worst_months_mean((res["e1"] + res["cost"]).to_numpy()),
        "n_months": len(res), "markets": ",".join(sorted(res["market"].unique())),
        "pass_pooled": bool(pos_pool), "pass_flagship": bool(pos_flag), "pass_economic": econ,
        "PASS": bool((pos_pool or pos_flag) and econ),
        "strong_tier": bool((v >= 0.25 and lo > 0.10) or (fv >= 0.25 and flo > 0.10)),
    }


def main() -> None:
    assert confirmation_unlocked(), "confirmation is locked"
    frz = json.loads(FREEZE.read_text())
    disc = json.loads((OUT / "discovery_fits.json").read_text())
    fits, flagship = disc["fits"], disc["flagship"]
    years = {"COMED": (2022, 2023, 2024, 2025), "DOM": (2022, 2023, 2024, 2025)}
    costs = {}
    for k in GROUP_A:
        costs[k] = inp.market_cost(k, years.get(k))
    for k in ("COMED", "DOM"):
        disc_c = inp.market_cost(k, (2020, 2021))
        costs[k] = pd.concat([disc_c, costs[k]]).groupby(level=0).first()
    cov = [{"market": k, "summer_months_2022on": int(c[(c.index >= pd.Period(CUTOFF, "M")) &
                                                       c.index.month.isin(s4.SUMMER)].notna().sum())}
           for k, c in costs.items()]
    pd.DataFrame(cov).to_csv(OUT / "confirm_coverage.csv", index=False)

    rows, allres = [], {}
    # W
    parts, cparts = [], []
    for k in GROUP_A:
        r, spec, idx = confirm_w(k, fits, disc, costs[k])
        r["cost"] = weather_cost(r, spec, idx, fits[f"W|{k}"]["sigma"], s4.MARKETS[k], "G").to_numpy()
        parts.append(r)
    allres["W"] = pd.concat(parts)
    # G and G+W
    for lab, ww in (("G", False), ("G+W", True)):
        parts = []
        for k in GROUP_A:
            r, spec, idx = confirm_g(k, fits, disc, costs[k], ww)
            c = (r["k_gas"].abs() * GAS_COST_PER_MMBTU)
            if ww:
                c = c + weather_cost(r, spec, idx, fits[f"G+W|{k}"]["sigma"], s4.MARKETS[k], "Fmay")
            r["cost"] = c.to_numpy()
            parts.append(r)
        allres[lab] = pd.concat(parts)
    for lab, res in allres.items():
        rows.append(assess(res, lab, flagship))
        res.to_csv(OUT / f"confirm_residuals_{lab.replace('+', 'p')}.csv")
    tab = pd.DataFrame(rows)
    order = ["G+W", "W", "G"]
    passing = [c for c in order if tab.set_index("candidate").loc[c, "PASS"]]
    tab["headline"] = tab["candidate"] == (passing[0] if passing else "")
    tab.to_csv(OUT / "confirm_results.csv", index=False)

    # per market, per candidate
    pm = []
    for lab, res in allres.items():
        for k, g in res.groupby("market"):
            pm.append({"candidate": lab, "market": k, "n": len(g), "vr": s4.vr(g["e0"], g["e1"]),
                       "sd0": g["e0"].std(ddof=1), "sd1": g["e1"].std(ddof=1)})
    pd.DataFrame(pm).to_csv(OUT / "confirm_by_market.csv", index=False)

    # robustness: Dominion on Dulles; leave one market out
    rob = []
    r, spec, idx = confirm_w("DOM", fits, disc, costs["DOM"], home="IAD")
    rob.append({"check": "W, Dominion settled on Dulles (OTC), coefficients as frozen", "vr": s4.vr(r["e0"], r["e1"])})
    for lab, res in allres.items():
        for k in GROUP_A:
            sub = res[res["market"] != k]
            rob.append({"check": f"{lab}, leave out {k}", "vr": s4.pooled_vr(sub)})
    pd.DataFrame(rob).to_csv(OUT / "confirm_robustness.csv", index=False)

    print(tab.T.to_string())
    print("Headline:", passing[0] if passing else "none passed")
    _figure(allres, passing[0] if passing else "W")


def _figure(allres, lab):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    res = allres[lab]
    g = res.groupby(level=0)[["e0", "e1"]].mean() * s4.INDEX_MW / 1e6
    fig, ax = plt.subplots(figsize=(8, 4))
    x = np.arange(len(g))
    ax.bar(x - 0.2, g["e0"], 0.4, label="Unhedged", color="#9aa5b1")
    ax.bar(x + 0.2, g["e1"], 0.4, label=f"Hedged ({lab})", color="#2b6cb0")
    ax.set_xticks(x, [str(p) for p in g.index], rotation=60, fontsize=7)
    ax.axhline(0, color="black", lw=0.6)
    ax.set_ylabel("Bill surprise, $ million per month\n(100 MW data centre, Group A average)")
    ax.set_title("Confirmation summers (2022 on): bill surprise before and after the hedge")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIGURES / "study4_confirmation.png", dpi=150)
    fig.savefig(FIGURES / "study4_confirmation.pdf")
    plt.close(fig)


if __name__ == "__main__":
    main()
