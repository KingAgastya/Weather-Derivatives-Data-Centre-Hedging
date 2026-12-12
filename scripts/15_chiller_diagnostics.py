"""Why is hedge effectiveness below 1 even without added noise? (Part A diagnostic; changes no rule.)

Layers, energy cost only, water- and air-cooled plants: constant vs ESIF-profile IT; plant weather from the
settlement airport vs the separate plant station. Also compares the two stations' monthly wet-bulb directly.
Output: results/chiller/diagnostics_layers.csv, diagnostics_stations.csv
"""

import importlib.util

import numpy as np
import pandas as pd

from wxhedge.hedging import fit_hedge, seasonal_design, variance_reduction
from wxhedge.paths import DATA_PROCESSED, ROOT

spec_ = importlib.util.spec_from_file_location("c14", ROOT / "scripts" / "14_chiller_contest.py")
c = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(c)


def main():
    blocks = c.it_blocks()
    const = [np.ones(744)]
    rows, st = [], []
    for site, (sid, pid, off, price, dem) in c.SITES.items():
        full = pd.period_range("1995-01", c.TEST[1], freq="M")
        V, meta = c.variants(sid, off)
        A = V.reindex(full)
        A = A - c.trailing(A)
        H = {k: c.lst(pd.read_parquet(DATA_PROCESSED / f"ghcnh_{i}_hourly.parquet"), off)[c.SIM_START:c.TEST[1]]
             for k, i in (("airport", sid), ("plant", pid))}
        both = pd.concat({k: h[["temp_c", "twb_c"]].groupby(h.index.to_period("M")).mean() for k, h in H.items()}, axis=1)
        for v in ("temp_c", "twb_c"):
            x = both.xs(v, axis=1, level=1)
            an = x - x.groupby(x.index.month).transform("mean")
            diff = (x["plant"] - x["airport"]).groupby(x.index.year).mean()
            st.append({"site": site, "var": v, "anomaly_corr": an.corr().iloc[0, 1], "anomaly_sd_airport": an["airport"].std(),
                       "diff_by_year": " ".join(f"{y % 100:02d}:{d:+.1f}" for y, d in diff.items())})
        for plant in ("water", "air"):
            for itn, bl in (("constant", const), ("ESIF profile", blocks)):
                for wx, h in H.items():
                    sim = c.simulate(h, c.PLANTS[plant], bl, price, dem, np.random.default_rng(1000)).reindex(full)
                    y = sim["energy"] - c.trailing(sim[["energy"]])["energy"]
                    des = seasonal_design(full)
                    des["it"] = (sim["it_mw"] - c.trailing(sim[["it_mw"]])["it_mw"]).to_numpy()
                    if itn == "constant":
                        des = des.drop(columns="it")
                    ok = y.notna() & A.notna().all(axis=1)
                    tr, te = y[ok][c.TRAIN[0]:c.TRAIN[1]].index, y[ok][c.TEST[0]:c.TEST[1]].index
                    r = {"site": site, "plant": plant, "IT": itn, "weather": wx}
                    for lab, grp in (("CDD", ["A01_cdd_avg"]), ("dry", c.DRY), ("wet", c.WET)):
                        f = max((fit_hedge(des.loc[tr], A.loc[tr, [v]], y[tr]) for v in A if meta[v] in grp),
                                key=lambda f: f.vr_train)
                        e0, e1 = f.residuals(des.loc[te], A.loc[te, f.index_cols], y[te])
                        r |= {f"{lab}_train": f.vr_train, f"{lab}_test": variance_reduction(e0, e1)}
                    r["sd_test"] = e0.std(ddof=1)
                    rows.append(r)
    with pd.option_context("display.width", 220, "display.max_colwidth", 300, "display.max_columns", 20):
        print(pd.DataFrame(rows).round(2).to_string(index=False))
        print(pd.DataFrame(st).round(3).to_string(index=False))
    pd.DataFrame(rows).to_csv(c.OUT / "diagnostics_layers.csv", index=False, float_format="%.4f")
    pd.DataFrame(st).to_csv(c.OUT / "diagnostics_stations.csv", index=False, float_format="%.4f")


if __name__ == "__main__":
    main()
