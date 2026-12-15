# Data Sources

Raw files are never modified. Each raw folder carries a `manifest.json` (URL, retrieval time, size, SHA-256), written by `src/wxhedge/data/acquisition.py` or, for files fetched by hand, with the same fields. Third-party files without a licence are kept locally and never redistributed.

**Project rule (2026-12-15):** only data we can obtain online ourselves. Sources that refuse automated access are not worked around.

## 1. ESIF HPC data centre power and on-site weather (Study 1)
- **Original dataset:** NLR HPC Facility Power Usage Effectiveness (PUE) Data, Struan Clark and Justin Strelka, 2026-01-29, CC BY 4.0. Catalogue: https://data.nlr.gov/submissions/300 (mirror https://data.openei.org/submissions/8616). The file host returned HTTP 503 from 2026-12-07 and the files were never obtained.
- **Used instead:** `esif_hourly_merged.csv`, an hourly aggregation of the NLR minute data by a third party, from https://github.com/asas-01/DC-Carbon-Footprint at commit 0b778e9. Their preparation script was read in full and is stored with the data. No repository licence, so it is not redistributed.
- **Local path:** `data/raw/thirdparty/` (manifest.json).
- **Background:** NREL/TP-2C00-79712 (2021), *Artificial Intelligence for Data Center Operations*, https://docs.nlr.gov/docs/fy21osti/79712.pdf

## 2. NOAA weather
**Daily (GHCN-Daily, NCEI access):** https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<station>.csv

**Hourly (GHCNh):** https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_<station>_por.psv

| Station | Name | Role | Daily | Hourly |
|---|---|---|---|---|
| `USW00003017` | Denver Intl AP | Settlement, Studies 1 and 2 | yes (from 1994-07; 2013 largely missing) | yes |
| `USW00000160` | Boulder Muni AP | Robustness, Study 1 | yes (from 2017-10) | no |
| `USW00093067` | Centennial AP, Denver | Plant weather, Study 2 | no | yes |
| `USW00012839` | Miami Intl AP | Settlement, Study 2 | yes | yes |
| `USW00012888` | Kendall-Tamiami Executive AP | Plant weather, Study 2 | no | yes |
| `USW00012960` | Houston Intercontinental AP | Settlement, Study 3 | yes (from 1969) | yes |
| `USW00003927` | Dallas-Fort Worth Intl AP | Secondary index, Study 3 | yes | yes |

- **Local path:** `data/raw/noaa/` (manifest.json). Daily values are in tenths of °C.
- **Not used:** the AWS mirror `noaa-ghcn-pds/csv/by_station/`, which was stale on 2026-12-07.

## 3. Electricity tariff (Studies 1 and 2)
- Xcel Energy / Public Service Company of Colorado, Electric Rates Summary, effective 2026-10-19. Downloaded by hand from https://www.xcelenergy.com/company/rates_and_regulations/rates/rate_books into `data/raw/tariff/`, transcribed to `config/tariff_psco_2026-10-19.json`. ASSUMED for ESIF.
- Miami: Florida Power & Light GSLD-2 rates, October 2026, entered as constants in `scripts/14_chiller_contest.py`. ASSUMED.

## 4. Chiller performance curves (Study 2)
- EnergyPlus v24.1 chiller dataset, https://github.com/NREL/EnergyPlus/blob/v24.1.0/datasets/Chillers.idf, and the EnergyPlus Engineering Reference. Selection rule: `docs/chiller_site_design.md`.

## 5. ERCOT hub prices (Study 3)
- **Houston Hub day-ahead, hourly, 2012-01 to 2026-05:** `data/raw/ercot/hf/`, from https://huggingface.co/datasets/adenny2/ERCOT_AUS_HOU (revision 66b1137). Third party, with no stated licence or provenance; not redistributed. Matches EIA day-ahead prices within $0.02 in 98.7 % of hours for 2020-2025; earlier years unchecked. **Headline series.**
- **EIA Wholesale Electricity Market Portal, both hubs, 2020-01 to 2025-03:** `data/raw/ercot/eia/`, 27 CSV files (real-time 15-minute, day-ahead hourly). EIA withdrew the portal; the files were taken from Internet Archive snapshots (exact URLs in `manifest.json`). EIA describes the data as preliminary.
- **Not available from open sources:** real-time prices before 2020, North Hub before 2020, and ERCOT futures settlements. Bloomberg did not have the series. ERCOT's and Grid Status's sites refuse automated access.

## 6. Natural gas price (Study 3)
- Henry Hub monthly spot price, FRED series MHHNGSP (source: EIA), https://fred.stlouisfed.org/graph/fredgraph.csv?id=MHHNGSP, saved as `data/raw/eia/fred_MHHNGSP.csv`.
- `data/raw/eia/RNGWHHDm.xls` (EIA's own file) is kept but not used.

## 7. Contract specifications
- CME weather cities: CME filing with the CFTC, 4 May 2023, https://cftc.gov/filings/ptc/ptc0504231542.pdf. Contract value $20 per index point.
- No market prices for weather contracts are used. The seller's markup is assumed (`docs/pricing_design.md`).

## Not obtained
- NREL SRRL solar irradiance (candidate index C23).

## Superseded
- NOAA Global Hourly (ISD), Miami Intl `72202012839`, 2016-2025: `data/raw/miami/`, `scripts/legacy/`. Not used.
