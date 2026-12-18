"""Study 4: CME contract equivalents of the weather (W) leg, per MW of index-priced load.

The hedge ratio is the frozen full-discovery W coefficient (scaled by kappa for the PJM zones)
times the mean month-start gas price in the confirmation months, giving $ per MW per basket
CDD point. One CME contract pays $20 per point. The smallest facility is the index-priced load
at which each basket city's share of the position reaches half a contract.

Reads results/study4/discovery_fits.json and confirm_residuals_W.csv (written by script 26).
Usage: python scripts/27_study4_contract_sizes.py
"""

from __future__ import annotations

import json

import pandas as pd

from wxhedge import study4 as s4
from wxhedge.paths import RESULTS

OUT = RESULTS / "study4"
CME_DOLLARS_PER_POINT = 20.0
MARKETS = ("NYC", "COMED", "DOM", "PJMWEST", "MIDC")


def main() -> None:
    fits = json.loads((OUT / "discovery_fits.json").read_text())
    w = pd.read_csv(OUT / "confirm_residuals_W.csv", index_col=0)
    rows = []
    for k in MARKETS:
        kappa = fits["kappa"].get(f"{k}_W", 1.0) if s4.MARKETS[k].proxy_of else 1.0
        h = fits["fits"][f"W|{k}"]["beta_full"][-1] * kappa  # $/MW per (basket CDD x $/MMBtu)
        per_pt = h * w.loc[w.market == k, "G"].mean()  # $ per MW per basket CDD point
        n_basket = len(s4.BASKETS[s4.MARKETS[k].basket])
        cpm = per_pt / CME_DOLLARS_PER_POINT
        rows.append({
            "market": k,
            "h_per_point_per_MW": per_pt,
            "contracts_per_MW": cpm,
            "contracts_100MW_facility": cpm * s4.INDEX_MW,
            "min_MW_one_contract_per_city": 0.5 * CME_DOLLARS_PER_POINT * n_basket / abs(per_pt),
        })
    t = pd.DataFrame(rows)
    t.to_csv(OUT / "confirm_contract_sizes.csv", index=False)
    print(t.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
