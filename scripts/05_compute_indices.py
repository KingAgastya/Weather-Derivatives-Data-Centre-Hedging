"""
Step 3: compute all computable candidate indices for the settlement station.

Usage:  python scripts/05_compute_indices.py

Uses DEFAULT_PARAMS (provisional conventions, never fitted to ESIF).
Outputs
  data/processed/indices_monthly_USW00003017.parquet
  results/indices/coverage.csv          valid months per index
  results/indices/descriptives_JJAS.csv  Jun–Sep mean/SD/min/max per index
  results/indices/corr_JJAS.csv          Spearman correlation between indices, Jun–Sep
Weather-only descriptives: no ESIF data are used, so this does not inform index selection.
"""

import pandas as pd

from wxhedge.data.noaa import load_ghcnd_other
from wxhedge.data.sources import SETTLEMENT_STATION
from wxhedge.features.indices import CANDIDATES, compute_monthly_indices, to_local_standard
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

COOLING_MONTHS = [6, 7, 8, 9]


def main():
    daily = pd.read_parquet(DATA_PROCESSED / f"ghcnd_{SETTLEMENT_STATION}_daily.parquet")
    other = load_ghcnd_other(RAW_NOAA / f"ghcnd_ncei_{SETTLEMENT_STATION}.csv")
    daily = daily.join(other, how="left")
    hourly = pd.read_parquet(DATA_PROCESSED / f"ghcnh_{SETTLEMENT_STATION}_hourly.parquet")
    hourly = to_local_standard(hourly)

    idx = compute_monthly_indices(daily, hourly)
    idx = idx[idx.index >= pd.Period("1995-01", "M")]  # station record starts mid-1994
    idx.index.name = "month"
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    idx.to_parquet(DATA_PROCESSED / f"indices_monthly_{SETTLEMENT_STATION}.parquet")

    out = RESULTS / "indices"
    out.mkdir(parents=True, exist_ok=True)
    spec = {c.id: c for c in CANDIDATES}
    cov = pd.DataFrame(
        {
            "unit": [spec[c].unit for c in idx],
            "valid_months": idx.notna().sum(),
            "first": [idx[c].first_valid_index() for c in idx],
            "last": [idx[c].last_valid_index() for c in idx],
        }
    )
    cov.to_csv(out / "coverage.csv")

    jjas = idx[idx.index.month.isin(COOLING_MONTHS)]
    desc = jjas.describe().T[["count", "mean", "std", "min", "max"]].round(2)
    desc.to_csv(out / "descriptives_JJAS.csv")
    corr = jjas.corr(method="spearman").round(2)
    corr.to_csv(out / "corr_JJAS.csv")

    not_computed = [c.id for c in CANDIDATES if c.id not in idx]
    print(f"computed {idx.shape[1]} indices over {len(idx)} months; not computed: {not_computed}")
    print("\ncoverage:\n", cov.to_string())
    print("\nJun-Sep descriptives:\n", desc.to_string())
    print("\nJun-Sep Spearman correlation with A01_cdd_avg:\n", corr["A01_cdd_avg"].sort_values().to_string())


if __name__ == "__main__":
    main()
