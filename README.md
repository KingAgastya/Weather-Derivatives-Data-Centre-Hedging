# Weather Derivatives and Data-Centre Electricity Cost

Can a contract that pays on a weather index (for example cooling degree days, CDD) make a data centre's electricity bill less volatile? If so, under what market conditions, and is the risk it removes worth what it costs?

This project answers that question in four studies, each picking up where the last one left off. It runs from a real facility's measured power, through simulated chiller plants, to wholesale electricity prices in five US markets. All analysis is complete.

## Start here

| If you want… | Open |
|---|---|
| The whole story in plain language (19 pages) | [`Final Project Report.pdf`](Final%20Project%20Report.pdf) |
| The key numbers in tables | [`Spreadsheets.xlsx`](Spreadsheets.xlsx): executive summary, Study 4 confirmation, by-market results and contract sizing, Study 3 wholesale, ESIF exposure, chiller results |
| The final study in detail | [`docs/study4_plan.md`](docs/study4_plan.md) (frozen design), then [`docs/study4_results.md`](docs/study4_results.md) |
| Every decision, result and correction, in date order | [`docs/research_log.md`](docs/research_log.md) |
| What was measured, what was estimated and what was assumed | [`docs/assumptions.md`](docs/assumptions.md) |
| Where each dataset came from | [`docs/data_sources.md`](docs/data_sources.md) |

## Findings at a glance

The test is **variance reduction (VR)**: the share of the cost surprise's variance that the hedge removes. It is always measured on data the hedge was not fitted on.

| Study | Setting | Result |
|---|---|---|
| 1 | ESIF, Golden, Colorado: a real chiller-free HPC data centre, measured hourly power | No index helps. CDD 1.0 % (90 % interval −8 % to +8 %). Weather is a small part of overhead-cost risk. |
| 2 | Simulated water- and air-cooled chiller plants, Denver and Miami, fixed tariff | Nothing clears the usefulness bar (at least 50 % VR, with the lower limit of the interval above 25 %). With realistic operating noise, every total-cost VR lies between −14 % and +3 %. |
| 3 | Constant 1 MW load at Houston Hub day-ahead wholesale prices | Summer CDD 7.2 %, about $1,200 a month of standard deviation per MW. A few extreme price months dominate the risk. |
| 4 | 100 MW data centre, 60 % of its power at day-ahead prices, 5 US markets; discovery to 2021, one frozen test on 2022 onward | Gas futures strip + city-basket CDD swap: **39 %** (80 % interval 18–59 %), about $122k a year. Weather swap alone: **15 %** (9–22 %). Gas alone: fails the pass rule. |
| Pricing | Detrended burn analysis on NOAA records, assumed seller markup | At the assumed markup, the cost ratio (hedge cost per dollar of risk removed) is below one for the Houston summer hedge (0.12), the Study 4 weather swap (0.36) and gas + weather (0.16). |

**In short:** weather barely moves a fixed-tariff bill, so weather hedging fails there. It starts to work once the facility pays wholesale prices, the index is regional, and gas-price risk is hedged separately. The Study 4 result rests on two confirmation summers, so treat it as promising, not settled.

Every number is tagged **observed** (measured), **estimated** (fitted), **assumed** (tariffs, facility size, markups) or **simulated** (the Study 2 plants).

## How the repository maps to the studies

| Study | Design doc (frozen before results) | Scripts | Results | Figures |
|---|---|---|---|---|
| Shared: weather data and indices | [`index_candidates.md`](docs/index_candidates.md) | `01`–`05`, `13` | `results/data_quality/`, `results/indices/` | |
| 1: ESIF | [`index_candidates.md`](docs/index_candidates.md) | `06`–`11` | `results/exposure/`, `results/contest/`, `results/eda/` | `fig_esif_*` |
| 2: chiller plants | [`chiller_site_design.md`](docs/chiller_site_design.md) | `12`, `14`, `15` | `results/chiller/`, `results/chiller_chrono/` | `fig_chiller_layers` |
| 3: Houston wholesale | [`wholesale_design.md`](docs/wholesale_design.md) | `17`, `18` | `results/wholesale/` | `fig_texas_spikes` |
| Pricing and contract size | [`pricing_design.md`](docs/pricing_design.md) | `19`, `20` | `results/pricing/` | |
| 4: five wholesale markets | [`study4_plan.md`](docs/study4_plan.md), frozen in [`study4_freeze.json`](docs/study4_freeze.json) | `21`–`27` | `results/study4/` (start with `confirm_results.csv`) | `study4_*` |

Scripts live in `scripts/` and are numbered in the order they run. `16_report_figures.py` draws the figures.

## Integrity rules

- Index candidates, plant designs, predictions and pass thresholds were written down and frozen **before** the results they govern (the design docs above).
- Hedges are fitted on training data and tested on later, unseen data.
- In Study 4, code refuses to read 2022-onward data unless the plan's hash matches the freeze record and `WXHEDGE_CONFIRM=1` is set (`src/wxhedge/holdout.py`). The confirmation was run once.
- Any change made after seeing results needs a reason independent of the result. It is disclosed, reported beside the original and labelled exploratory.
- Data come only from public sources we could download ourselves.

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
pytest
```

## Reproducing the results

Raw data are not committed. [`docs/data_sources.md`](docs/data_sources.md) lists every source and how each file was obtained. Each raw folder holds a `manifest.json` with the URL, size and SHA-256 of each file (`python scripts/01_acquire_data.py verify`).

| Step | Scripts |
|---|---|
| Acquire and process weather | `01_acquire_data.py`, `02_process_noaa_daily.py`, `03_psychrometrics_check.py`, `04_process_noaa_hourly.py`, `13_process_sites.py` |
| Weather indices | `05_compute_indices.py` |
| Study 1: ESIF | `06_validate_esif.py`, `07_align_esif.py`, `08_eda_figures.py`, `09_build_exposure.py`, `10_index_contest.py`, `11_contest_diagnostics.py` |
| Study 2: chiller plants | `12_chiller_sizing.py`, `14_chiller_contest.py` (`--reps 20 --jobs 8`; add `--it-order chronological` for the load-order check), `15_chiller_diagnostics.py` |
| Study 3: Houston | `17_wholesale_power_check.py` (power check on made-up costs), `18_wholesale_contest.py` |
| Pricing and hedge size | `19_pricing.py`, `20_hedge_sizes.py` |
| Study 4 | `21_acquire_power.py`, `22_acquire_ice_gas_weather.py`, `23_study4_discovery.py`, `24_study4_freeze.py`; then, with `WXHEDGE_CONFIRM=1`, `25_acquire_confirmation.py` and `26_study4_confirm.py`; then `27_study4_contract_sizes.py` |
| Figures | `16_report_figures.py` |

Order matters: script 18 writes the Houston monthly costs that scripts 16, 19 and 20 read. Study 2 takes about 40 minutes on 8 cores.

## Layout

```
Final Project Report.pdf   the written report
Spreadsheets.xlsx          key result tables
src/wxhedge/               Python package: data loaders, psychrometrics, weather indices,
                           exposure model, chiller plant model, hedging, wholesale, Study 4
scripts/                   numbered stage scripts (scripts/legacy/ = superseded Miami pipeline)
tests/                     unit tests (pytest)
docs/                      research log, frozen designs, assumptions, data sources, Study 4 results
results/                   result tables (CSV/JSON), one folder per study
figures/                   figures (PDF and PNG)
config/                    transcribed utility tariff (Study 1)
data/raw, data/processed   local only (git-ignored)
```
