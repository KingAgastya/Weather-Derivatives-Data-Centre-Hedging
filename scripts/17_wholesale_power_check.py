"""Part B: can the frozen summer test detect a weather effect? Real weather, MADE-UP costs.

No ERCOT price is used. For a range of true weather shares of monthly cost variance, simulate cost =
weather part + noise, run the frozen summer hedge (docs/wholesale_design.md), and count how often the
lower 90 % limit clears zero (prediction B1) and how often the "useful" threshold is met.
Output: results/wholesale/power_check_synthetic.csv
"""

import numpy as np
import pandas as pd

from wxhedge.features.indices import compute_monthly_indices
from wxhedge.hedging import bootstrap_indices, bootstrap_vr
from wxhedge.paths import DATA_PROCESSED, RESULTS
from wxhedge.wholesale import SEASONS, season_hedge, trailing_anomaly

STATIONS = {"Dallas": "USW00003927", "Houston": "USW00012960"}
SHARES = (0.0, 0.1, 0.2, 0.3, 0.5, 0.7)
N_SIM, N_BOOT = 400, 500


def noise(kind: str, n: int, rng) -> np.ndarray:
    if kind == "normal":
        return rng.standard_normal(n)
    z = rng.lognormal(0, 1.2, n)  # occasional very expensive months
    return (z - np.exp(0.72)) / np.sqrt((np.exp(1.44) - 1) * np.exp(1.44))


def main() -> None:
    rows, full = [], pd.period_range("2011-01", "2025-12", freq="M")
    for city, sid in STATIONS.items():
        daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
        cdd = compute_monthly_indices(daily, None)["A01_cdd_avg"]
        a = trailing_anomaly(cdd).reindex(full)
        s = a[a.index.month.isin(SEASONS["summer"])]
        print(f"{city}: summer CDD anomaly SD {s.std():.0f}, months {s.notna().sum()}")
        for kind in ("normal", "spiky"):
            for share in SHARES:
                det, use, vr = [], [], []
                for i in range(N_SIM):
                    rng = np.random.default_rng(i)
                    y = np.sqrt(share) * a / s.std() + np.sqrt(1 - share) * noise(kind, len(full), rng)
                    gas = pd.Series(rng.standard_normal(len(full)), full)  # irrelevant control
                    _, e0, e1 = season_hedge(y, a.to_frame("cdd"), gas, "summer", "2018-12", "2019-01")
                    b = bootstrap_vr(e0.to_numpy(), e1.to_numpy(), bootstrap_indices(len(e0), N_BOOT, seed=i))
                    v, lo = 1 - e1.var() / e0.var(), np.percentile(b, 5)
                    det.append(lo > 0)
                    use.append(v >= 0.5 and lo > 0.25)
                    vr.append(v)
                rows.append({"city": city, "noise": kind, "true_share": share, "median_vr_test": np.median(vr),
                             "p_detect_B1": np.mean(det), "p_useful": np.mean(use), "n_test": len(e0)})
    r = pd.DataFrame(rows)
    (RESULTS / "wholesale").mkdir(parents=True, exist_ok=True)
    r.to_csv(RESULTS / "wholesale" / "power_check_synthetic.csv", index=False, float_format="%.3f")
    print(r.round(2).to_string(index=False))


if __name__ == "__main__":
    main()
