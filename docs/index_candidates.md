# Pre-registered Weather-Index Candidates

**Frozen:** 2026-12-08, before any ESIF power data were obtained or examined.
Changes after this date must be logged in `docs/research_log.md` with a reason, and results for the original list must still be reported.

Code: `src/wxhedge/features/indices.py` (formulas, `CANDIDATES`, `DEFAULT_PARAMS`). Tests: `tests/test_indices.py`.

## Common conventions
- **Settlement:** calendar month, Denver Intl AP (GHCN `USW00003017`).
- **Day definition:** Local Standard Time (MST, UTC−7; no daylight saving).
- **Daily data:** T_avg = (T_max + T_min)/2. A month with any missing day is not settled (NaN). No infilling.
- **Hourly data:** one value per clock hour (GHCNh, routine report preferred). A month needs ≥ 90 % of its hours; sums and counts are scaled to the full month. A daily statistic from hourly data needs ≥ 20 hours.
- **Wet-bulb:** ASHRAE psychrometrics (PsychroLib) from the T/T_d pair at observed station pressure (standard-atmosphere fallback). See research log 2026-12-08 for the difference from NOAA's own wet-bulb field.

## Candidates (25)

| ID | Index | Unit | Physical rationale at ESIF | Parameter(s) | Status |
|---|---|---|---|---|---|
| A01 | Cooling degree days, daily average | °F-day | Market benchmark (CME convention) | base 65 °F (fixed, convention) | computed |
| A02 | Degree days on T_max | °C-day | Afternoon peaks drive peak heat rejection | base | computed |
| A03 | Degree days on T_min (warm nights) | °C-day | No overnight relief for the dry cooler | base | computed |
| A04 | Cooling degree hours | °C-h | Intraday heat hidden by daily averages | base | computed |
| A05 | Monthly mean temperature | °C | Simple level index | none | computed |
| A06 | Hot-day count | days | Extreme days | T_max threshold | computed |
| A07 | Longest hot-day run | days | Sustained stress | T_max threshold | computed |
| A08 | Heatwave days | days | Days in runs ≥ 3 above threshold | threshold, min run | computed (threshold = placeholder) |
| A09 | Hours above dry-cooler switch-over | h | Hours needing the cooling towers | switch-over temperature | computed (placeholder) |
| A10 | Mean diurnal range | °C | Swings vs. steady heat | none | computed |
| A11 | Within-month SD of T_avg | °C | Volatility | none | computed |
| B12 | Wet-bulb degree days | °C-day | Evaporative tower performance | base | computed |
| B13 | Wet-bulb degree hours | °C-h | As B12, intraday | base | computed |
| B14 | Mean daily max wet-bulb | °C | Worst-case tower conditions | none | computed |
| B15 | Dew-point degree days | °C-day | Moisture load | base | computed |
| B16 | THI degree hours | THI-h | Combined heat-humidity (borrowed livestock index) | base 72 (convention) | computed |
| B17 | Dry-hot hours | h | Hot and dry, so evaporation is efficient (may *lower* cost) | T, RH thresholds | computed |
| C18 | Calm hours | h | Weak natural airflow over outdoor heat-rejection equipment | wind threshold | computed |
| C19 | Heating degree days | °F-day | Pipe-trace heaters in `cooling_kw` (cold-side exposure) | base 65 °F (convention) | computed |
| C20 | Hard-freeze hours | h | Freeze-protection load | threshold | computed |
| C21 | Snowfall total | mm | Icing near outdoor equipment | none | computed (from 2006; SNOW often unreported in summer) |
| C22 | Precipitation total | mm | Rain cools outdoor surfaces | none | computed |
| C23 | Solar radiation | kWh/m² | Solar gain on building and outdoor equipment | none | **not computed:** needs NREL SRRL data |
| C24 | Smoke/haze days (WT08) | days | Filter loading, make-up air (`hvac_kw`) | none | computed (a 0 means "not reported") |
| C25 | Drought | — | Tower water cost (unobserved) | — | **discussion only** |

Group D (hail, tornado, lightning, damaging wind, ice storms, flood, outage-related weather) is **outside the hedge contest**. It is used only for an exploratory check of ESIF power anomalies on severe-weather days, and in the discussion.

## How parameters are set (no fitting to ESIF outcomes outside the training window)
1. **Fixed conventions:** A01 and C19 (65 °F), B16 (72). Never tuned.
2. **Physics-derived:** A09's switch-over temperature is estimated from ESIF operating behaviour in the **training window only**, from the cooling-power response to temperature, not from hedge performance.
3. **Climatology-derived:** A08's threshold is the 95th percentile of Jun–Sep T_max in the training window.
4. **Other bases and thresholds:** chosen from a small pre-declared grid (at most 5 values each) **in the training window only**. The grid is recorded in the log before use.

## Selection protocol
1. Chronological split: an early training window and a later test window. Exact dates are fixed once the ESIF sample period is known, before any modelling.
2. In training: estimate each index's single-contract hedge effectiveness against the *observed* exposure. Then select a small basket with a penalised method (LASSO/elastic net on payoffs), which only admits indices that add information.
3. In test: evaluate every candidate and the selected basket. **Report all**, not only the winners.
4. Benchmark: A01 (CDD) alone. A basket counts as better only if it beats A01 out of sample after the extra OTC cost of non-exchange indices.
5. Uncertainty: bootstrap confidence intervals over months for every comparison.

## Weather-only facts known at freezing (Denver, Jun–Sep 1995–2026, default parameters)
- Many heat indices are near-duplicates of CDD (Spearman ρ ≥ 0.95: A02, A03, A04, A05, A06, A09, B16). Wet-bulb indices are more distinct (ρ 0.75–0.80).
- Across 21 summer indices, 4 principal components explain 90 % of the variation (the first, "general heat", 62 %). So the contest is really between about 4 distinct signals.
- C20 (hard-freeze hours) is always 0 in Jun–Sep, as expected. It only matters in a winter/annual analysis.
