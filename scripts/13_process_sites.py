"""Process comparison-site weather (docs/chiller_site_design.md): hourly T/RH/wet-bulb and daily Tmax/Tmin.

Usage: python scripts/13_process_sites.py [station_key ...]     (default: all with raw files present)
Outputs: data/processed/ghcnh_<id>_hourly.parquet, ghcnd_<id>_daily.parquet (settlement stations),
         results/data_quality/sites_hourly_coverage.csv (share of hours with a wet-bulb value, by year)
"""

import sys

import pandas as pd

from wxhedge.data.ghcnh import load_ghcnh, physical_checks, to_hourly
from wxhedge.data.noaa import clean_daily_temperature, load_ghcnd_ncei
from wxhedge.data.sources import COMPARISON_STATIONS
from wxhedge.features.psychrometrics import rel_hum_from_dewpoint_pct, standard_pressure_pa, wet_bulb_c
from wxhedge.paths import DATA_PROCESSED, RAW_NOAA, RESULTS

ELEV_M = {  # NOAA isd-history.csv
    "USW00012839": 1.4, "USW00012888": 1.8, "USW00093067": 1789.2, "USW00003927": 165.7, "USW00012960": 27.5,
}


def main() -> None:
    keys = sys.argv[1:] or list(COMPARISON_STATIONS)
    cov = {}
    for key in keys:
        sid, name = COMPARISON_STATIONS[key]
        src = RAW_NOAA / f"GHCNh_{sid}_por.psv"
        if not src.exists():
            print(f"skip {key}: {src.name} missing")
            continue
        out = DATA_PROCESSED / f"ghcnh_{sid}_hourly.parquet"
        if not out.exists():
            reports, _ = load_ghcnh(src, start="1990-01-01")
            p0 = standard_pressure_pa(ELEV_M[sid])
            h, rep = physical_checks(to_hourly(reports), pressure_hpa=(p0 / 100 - 80, p0 / 100 + 60))
            h["rh_pct"] = rel_hum_from_dewpoint_pct(h["temp_c"], h["dewpoint_c"])
            h["twb_c"] = wet_bulb_c(h["temp_c"], h["rh_pct"], (h["station_pressure_hpa"] * 100).fillna(p0))
            h.to_parquet(out)
            print(key, name, rep)
        h = pd.read_parquet(out)
        cov[key] = h["twb_c"].notna().groupby(h.index.year).mean()
        if key.endswith("settle"):
            daily, qc = clean_daily_temperature(load_ghcnd_ncei(RAW_NOAA / f"ghcnd_ncei_{sid}.csv"))
            daily.to_parquet(DATA_PROCESSED / f"ghcnd_{sid}_daily.parquet")
            v = daily["tavg_c"].notna().groupby(daily.index.year).mean()
            print(key, "daily years < 100 %:", v[(v < 1) & (v.index >= 1990)].round(3).to_dict())
    c = pd.DataFrame(cov).round(3)
    c.to_csv(RESULTS / "data_quality" / "sites_hourly_coverage.csv")
    print(c.to_string())


if __name__ == "__main__":
    main()
