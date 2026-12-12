# Data Sources

Raw files are never modified. Each raw folder carries a `manifest.json` (URL, retrieval time, size, SHA-256), written by `src/esif/acquisition.py`.

## 1. NLR ESIF HPC data centre: PUE dataset (primary)
- **Title:** NLR HPC Facility Power Usage Effectiveness (PUE) Data
- **Authors:** Struan Clark, Justin Strelka (National Laboratory of the Rockies)
- **Published:** 2026-01-29 · **Licence:** CC BY 4.0
- **Catalogue pages:**
  - https://data.nlr.gov/submissions/300
  - https://data.openei.org/submissions/8616 (mirror listing; files hosted on data.nrel.gov / data.nlr.gov)
- **Files** (as listed on OpenEI, 2026-12-07):

| Resource | Filename |
|---|---|
| README | `1769711385-README.md` |
| Weather, Parquet | `1757105566-esif.influx.buildingData.outside.combined_2.parquet` |
| Weather, zipped CSV | `1757105566-esif.influx.buildingData.outside.combined.csv.zip` |
| Power, Parquet | `1757103411-esif.influx.buildingData.PUE.combined.parquet` |
| Power, zipped CSV | `1757105566-esif.influx.buildingData.PUE.combined.csv.zip` |

- **Local path:** `data/raw/nlr/`
- **Access status 2026-12-07:** host returning HTTP 503. Files to be downloaded manually and registered with `python scripts/01_acquire_data.py esif --register-only`.
- **Background:** NREL/TP-2C00-79712 (2021), *Artificial Intelligence for Data Center Operations (AI Ops)*, https://docs.nlr.gov/docs/fy21osti/79712.pdf

## 2. NOAA GHCN-Daily: settlement-station temperatures
- **Stations:**
  - Denver Intl AP `USW00003017`: 1994-07-19 onward; 2013 largely missing.
  - Boulder Muni AP `USW00000160`: 2017-10-25 onward; robustness station.
- **URL (used):** https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/USW00003017.csv (NCEI, current)
- **Not used:** AWS mirror `noaa-ghcn-pds/csv/by_station/`, which was stale on 2026-12-07 (data ended 2025-02-06).
- **Local path:** `data/raw/noaa/` (manifest.json). Values are in tenths of °C.

## 3. NOAA hourly (GHCNh): humidity, pressure, wind for hourly and wet-bulb indices
- **URL:** https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_USW00003017_por.psv (425,893,421 bytes; downloaded 2026-12-08; period 1994-03 to 2026-12-05)
- **Local path:** `data/raw/noaa/` (manifest.json). Processed by `scripts/04_process_noaa_hourly.py`.

## ERCOT hub prices (Part B)
- **EIA portal copies:** `data/raw/ercot/eia/`, 27 CSV files, real-time 15-minute and day-ahead hourly, 2020 to March 2025. EIA withdrew the portal; files come from Internet Archive snapshots (exact URLs in `manifest.json`). EIA states the data are preliminary and unverified.
- **Houston day-ahead, 2012-2026:** `data/raw/ercot/hf/`, from https://huggingface.co/datasets/adenny2/ERCOT_AUS_HOU. Third party, no stated licence or provenance; do not redistribute. Verified against EIA for 2020-2025 only.
- **Missing:** see the research log, 2026-12-13.

## 4. Pending / requested
- **CME weather futures and options** (settlements, volume, open interest): via the user's Bloomberg access, at the pricing stage. Licence: no redistribution; stored in git-ignored `data/raw/bloomberg/`.
- **Electricity tariff:** obtained. Xcel/PSCo Electric Rates Summary, effective 2026-10-19, downloaded manually by the user from https://www.xcelenergy.com/company/rates_and_regulations/rates/rate_books into `data/raw/tariff/`. Transcribed to `config/tariff_psco_2026-10-19.json`. ASSUMED for ESIF.
- **NREL SRRL solar irradiance:** needed for candidate C23; not yet sourced.

## Superseded
- **NOAA Global Hourly (ISD), Miami Intl `72202012839`, 2016–2025:** `data/raw/miami/`, `scripts/legacy/`. Not used.
