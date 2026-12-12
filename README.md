# Weather Derivatives: Data Centre Cooling-Cost Hedging (ESIF case study)

**Research question (working):** For a chiller-free, warm-water-cooled HPC data centre, how much of the variation in weather-associated cooling-overhead electricity cost can be hedged with index contracts settled at a nearby official weather station, and does a dry-bulb + wet-bulb basket reduce basis risk relative to a temperature-only (CDD) contract, out of sample?

**Empirical setting:** the NLR (formerly NREL) Energy Systems Integration Facility (ESIF) HPC data centre, Golden, Colorado. This is a single-facility case study. ESIF has no chillers and very low overhead (PUE ≈ 1.04), so results are not assumed to generalise to conventional data centres or to other climates.

## Status

| Stage | Status |
|---|---|
| 0: Research-design audit | Done (see `docs/research_log.md`) |
| A: Repo hygiene and documentation | Done |
| B: Acquisition with provenance | Done. NOAA daily + hourly acquired. ESIF: official host offline, so a third-party hourly file is used (see `docs/data_sources.md`) |
| C: Data-quality validation | Done (NOAA, wet-bulb vs NOAA, tariff, ESIF third-party file) |
| Index candidates | 25 pre-registered (frozen 2026-12-08); 23 computed for Denver 1995–2026 |
| D: Weather/power alignment | Done (`data/processed/esif_hourly_aligned.parquet`, regimes R1–R5) |
| E: Exploratory analysis and go/no-go gate | Done: exposure is economically small, so the study is framed as hedge effectiveness / basis risk per MW |
| Exposure definition and train/test split | Done (`wxhedge.exposure`; regimes R1, R1b, R2–R5) |
| Index contest (23 candidates + LASSO basket) | Done: null result. Weather explains ≈ 1–2 % of ESIF overhead-cost risk; no index beats CDD or zero out of sample |
| Chiller-site comparison (Part A, simulated) | Done: null under the frozen rules. No index or basket removes a useful share of cost risk on a fixed tariff |
| Wholesale-indexed power in Texas (Part B) | Design frozen 2026-12-12 (`docs/wholesale_design.md`); code tested on made-up costs; waiting for ERCOT hub prices |
| Pricing, hedge optimisation | Not started (waiting for Bloomberg data) |

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

## Data

Raw data is not committed. To reproduce:

```bash
python scripts/01_acquire_data.py noaa      # NOAA GHCN-Daily settlement stations
python scripts/01_acquire_data.py esif      # ESIF files (or download manually into data/raw/nlr/, then:)
python scripts/01_acquire_data.py esif --register-only
python scripts/01_acquire_data.py verify    # check raw files against SHA-256 manifests
python scripts/02_process_noaa_daily.py     # QC + process settlement-station temperatures
python scripts/03_psychrometrics_check.py   # wet-bulb pressure/formula sensitivity
python scripts/01_acquire_data.py noaa-hourly   # GHCNh hourly (~426 MB)
python scripts/04_process_noaa_hourly.py    # hourly regularisation, wet-bulb, cross-checks
python scripts/05_compute_indices.py        # pre-registered candidate indices (docs/index_candidates.md)
python scripts/06_validate_esif.py          # ESIF third-party file: checks, gaps, timezone, regimes
python scripts/07_align_esif.py             # hourly ESIF power + on-site weather + Denver weather
python scripts/08_eda_figures.py            # EDA figures (figures/) and tables (results/eda/)
python scripts/09_build_exposure.py         # monthly observed overhead-cost exposure
python scripts/10_index_contest.py          # index contest: grids, test VR, bootstrap CIs, LASSO basket
python scripts/11_contest_diagnostics.py    # signal-to-noise ceiling and wrong-year placebo
```

Sources, licences and file lists: `docs/data_sources.md`.

## Layout

```
src/wxhedge/        reusable code (data acquisition; later: validation, indices, pricing, hedging)
scripts/            runnable stage scripts (scripts/legacy/ = superseded Miami pipeline)
tests/              unit tests
docs/               research log, assumptions register, data sources
data/raw|processed  local only (git-ignored)
literature/         local PDFs (git-ignored, copyrighted)
```
