"""Hedge sizes: ideal hedge ratio per MW, CME contracts needed, and the effect of whole contracts.

Arithmetic on earlier results (no new test). A CME contract pays $20 per index point. With h* the
minimum-variance ratio and a position h = r x h*, variance reduction is VR(r) = VR* x (2r - r^2).
This identity is exact in the fitting sample and approximate on test data.
Output: results/pricing/hedge_sizes.csv
"""

import numpy as np
import pandas as pd

from wxhedge.paths import RESULTS

CME = 20.0
SIZES_MW = (1, 5, 10, 20, 50)


def main() -> None:
    ex = pd.read_csv(RESULTS / "pricing" / "ex_ante.csv")
    ex = ex[ex.loading == 0.0]
    ch = pd.read_csv(RESULTS / "chiller" / "contest.csv")
    ch = ch[(ch["index"] == "A01_cdd_avg") & (ch.cost == "total") & (ch.noise == "0x")].set_index(["site", "plant"])
    wh = pd.read_csv(RESULTS / "wholesale" / "main.csv")
    wh = wh[wh.variant == "headline"].set_index(["season", "feb2021"])
    es = pd.read_csv(RESULTS / "contest" / "contest_results.csv").set_index("index").loc["A01_cdd_avg"]
    cases = [  # (label, hedge ratio $ per point per MW, test VR at the ideal ratio)
        ("ESIF, Denver CDD", es.hedge_ratio_per_unit_per_mw, es.vr_test),
        ("Miami water-cooled chillers, CDD, no added noise", ch.loc[("Miami", "water"), "hedge_ratio"], ch.loc[("Miami", "water"), "vr_test"]),
        ("Denver air-cooled chillers, CDD, no added noise", ch.loc[("Denver", "air"), "hedge_ratio"], ch.loc[("Denver", "air"), "vr_test"]),
        ("Houston summer, CDD", wh.loc[("summer", "with"), "hedge_ratio"], wh.loc[("summer", "with"), "vr_test"]),
        ("Houston winter, HDD (VR without Feb 2021)", wh.loc[("winter", "with"), "hedge_ratio"], wh.loc[("winter", "without"), "vr_test"]),
    ]
    rows = []
    for label, h, vr in cases:
        for mw in SIZES_MW:
            ideal = mw * h / CME
            n = int(np.round(ideal))
            r = n / ideal if ideal else 0.0
            rows.append({"case": label, "hedge_ratio_per_mw": h, "facility_mw": mw, "ideal_contracts": ideal,
                         "whole_contracts": n, "vr_ideal": vr, "vr_whole": vr * (2 * r - r * r)})
    out = pd.DataFrame(rows)
    out.to_csv(RESULTS / "pricing" / "hedge_sizes.csv", index=False, float_format="%.4f")
    print(out.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
