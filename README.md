# Weather Derivatives and Data-Centre Electricity Cost

**Question:** can contracts that pay on a weather index reduce the risk in a data centre's electricity cost, and does a basket of indices do better than the standard cooling-degree-day (CDD) contract? Is the risk removed large enough in dollars to matter?

All analysis is complete. The write-up is in progress. Decisions, results and corrections are logged in date order in `docs/research_log.md`.

## Findings

| Study | Setting | Result (test period, variance reduction) |
|---|---|---|
| 1 | ESIF, Golden, Colorado: a real chiller-free HPC data centre, measured hourly power | No index helps. CDD 1.0 % (90 % interval -8 % to +8 %). Weather is about 1-2 % of overhead-cost risk. |
| 2 (Part A) | Simulated water- and air-cooled chiller plants, Denver and Miami, fixed tariff | Nothing "useful" (at least 50 % VR with a lower limit above 25 %). With ESIF-sized noise, every total-cost VR lies between -14 % and +3 %. The result holds with computing load in its real order. |
| 3 (Part B) | Constant 1 MW load at Houston Hub day-ahead wholesale prices | Summer CDD 7.2 % (about $1,200 a month of SD per MW). Winter HDD 1 % with February 2021, 19 % without it. Rare price spikes dominate the risk. |
| 4 | 100 MW data centre, 60 % at day-ahead prices, 5 US markets; discovery to 2021, one frozen test on 2022+ | Gas strip + CME city-basket CDD swap: **39 %** (80 % range 18–59 %), summers 2022–23, about $122k a year. Weather swap alone: **15 %** (9–22 %), 2022–26. Gas alone: no pass. See `docs/study4_results.md`. |
| Pricing | Detrended burn analysis on NOAA records, assumed seller's markup | Only the Texas summer hedge is clearly worth its cost (about $700 a year per MW at a 0.10 SD loading). ESIF would need about 8 MW of computing to hold one CME contract. |

Labels throughout: **observed** (measured data), **estimated**, **assumed** (tariffs, markups), **simulated** (Study 2 plants).

## Integrity rules
- Index candidates, plant designs, predictions and thresholds were frozen before the results they govern (`docs/index_candidates.md`, `docs/chiller_site_design.md`, `docs/wholesale_design.md`, `docs/pricing_design.md`).
- Hedges are tested on data not used to fit them, against observed cost where it exists.
- A change made after seeing results needs a reason independent of the result. It must be disclosed, reported beside the original, and labelled exploratory (research log, 2026-12-12).
- Data: only sources we can obtain online ourselves (research log, 2026-12-15).

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

## Reproducing

Raw data are not committed. `docs/data_sources.md` lists every source and how each file was obtained. Each raw folder has a `manifest.json` with URL, size and SHA-256 (`python scripts/01_acquire_data.py verify`).

| Step | Scripts |
|---|---|
| Acquire and process weather | `01_acquire_data.py`, `02_process_noaa_daily.py`, `03_psychrometrics_check.py`, `04_process_noaa_hourly.py`, `13_process_sites.py` |
| Weather indices | `05_compute_indices.py` |
| Study 1: ESIF | `06_validate_esif.py`, `07_align_esif.py`, `08_eda_figures.py`, `09_build_exposure.py`, `10_index_contest.py`, `11_contest_diagnostics.py` |
| Study 2: chiller plants | `12_chiller_sizing.py`, `14_chiller_contest.py` (`--reps 20 --jobs 8`; add `--it-order chronological` for the load-order check), `15_chiller_diagnostics.py` |
| Study 3: Texas | `17_wholesale_power_check.py` (made-up costs), `18_wholesale_contest.py` |
| Pricing and hedge size | `19_pricing.py`, `20_hedge_sizes.py` |
| Study 4 | `21_acquire_power.py`, `22_acquire_ice_gas_weather.py`, `23_study4_discovery.py`, `24_study4_freeze.py`, then `WXHEDGE_CONFIRM=1` for `25_acquire_confirmation.py` and `26_study4_confirm.py` ; `27_study4_contract_sizes.py` |
| Paper (PDF, Studies 1–4) | `28_build_paper.py` |
| Final report, redesigned (same text, new layout) | `30_build_final_report.py` |
| Figures | `16_report_figures.py` |

Order matters: 18 writes the Houston monthly costs used by 16, 19 and 20. Study 2 takes about 40 minutes on 8 cores.

## Layout

```
src/wxhedge/        package: data loading, psychrometrics, indices, exposure, plant model, hedging, wholesale
scripts/            numbered stage scripts (scripts/legacy/ = superseded Miami pipeline)
tests/              unit tests
docs/               research log, frozen designs, assumptions, data sources
results/            result tables (CSV) by study
figures/            figures (PDF and PNG)
config/             transcribed tariff
data/raw|processed  local only (git-ignored)
literature/         local PDFs (git-ignored, copyrighted)
```
