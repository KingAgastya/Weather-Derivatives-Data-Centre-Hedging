"""Study 4: CME contract equivalents of the weather leg, for both W and G+W.

The weather leg is gas-scaled: its payoff in a month is h x (basket CDD anomaly) x (gas price),
in $ per MW of index-priced load. h is the frozen hedge ratio (already scaled by kappa for the
PJM zones) and the gas price is the month-start spot (W) or the May strip price (G+W). Both are
saved, month by month, in the confirmation residual files written by script 26, so this script
reads the positions actually held in the test.

  $ per MW per basket CDD point = h x gas price
  CME contracts per MW          = that / $20 per point (the basket total, split equally across
                                  the basket's cities)
  smallest facility             = index-priced load at which each city's position reaches half
                                  a contract

Correction (2026-12-20): an earlier version reported the W figures only, and they were presented
as the G+W weather leg. G+W's leg is larger because it is sized on the higher May strip price.

Usage: python scripts/27_study4_contract_sizes.py
"""

from __future__ import annotations

import pandas as pd

from wxhedge import study4 as s4
from wxhedge.paths import RESULTS

OUT = RESULTS / "study4"
CME_DOLLARS_PER_POINT = 20.0
MARKETS = ("NYC", "COMED", "DOM", "PJMWEST", "MIDC")
SOURCES = {"W": ("confirm_residuals_W.csv", "G"), "G+W": ("confirm_residuals_GpW.csv", "Fmay")}


def main() -> None:
    rows = []
    for cand, (fname, gas_col) in SOURCES.items():
        r = pd.read_csv(OUT / fname, index_col=0)
        for k in MARKETS:
            m = r[r["market"] == k]
            per_pt = m["h"] * m[gas_col]  # $ per MW per basket CDD point, each test month
            n_city = len(s4.BASKETS[s4.MARKETS[k].basket])
            cpm = per_pt.mean() / CME_DOLLARS_PER_POINT
            rows.append({
                "candidate": cand,
                "market": k,
                "test_months": len(m),
                "dollars_per_point_per_MW": per_pt.mean(),
                "contracts_per_MW": cpm,
                "contracts_per_city_per_MW": cpm / n_city,
                "contracts_100MW_facility": cpm * s4.INDEX_MW,
                "contracts_100MW_min": per_pt.min() / CME_DOLLARS_PER_POINT * s4.INDEX_MW,
                "contracts_100MW_max": per_pt.max() / CME_DOLLARS_PER_POINT * s4.INDEX_MW,
                "min_MW_half_contract_per_city": 0.5 * CME_DOLLARS_PER_POINT * n_city / abs(per_pt.mean()),
            })
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "confirm_contract_sizes.csv", index=False)
    print(t.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
