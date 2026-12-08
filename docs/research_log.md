# Research Log

Chronological record of decisions, assumptions, limitations and methodology changes.
Newest entries at the bottom. Each entry states what was decided, why, and what evidence it rests on.

---

## 2026-12-07: Stage 0 research-design audit

**Status at start:** handoff document received. No ESIF data downloaded, no models built.

### Findings
- **Repository:** public on GitHub. Two Elsevier PDFs had been committed (copyright risk); they are now untracked and moved to `literature/` (git-ignored). They remain in git history until a history rewrite is approved.
- **Miami pipeline:** it ran successfully (10 raw files, 84,566 hourly rows, 2016-01-01 to 2025-08-27), contrary to the handoff note. Output is unvalidated. Superseded; moved to `scripts/legacy/`.
- **ESIF data hosts:** `data.nlr.gov` returned HTTP 503 (Retry-After 86400) and `data.nrel.gov` failed DNS resolution. Observation period, sampling interval and timestamp timezone remain **unknown**.
- **Facility (NREL/TP-2C00-79712, May 2021; NLR web pages):**
  - Warm-water direct liquid cooling, no compressor-based cooling (no chillers).
  - Heat-rejection hierarchy: building heat reuse, then thermosyphon dry cooler, then evaporative cooling towers.
  - Typical IT load about 2 MW. Trailing-12-month PUE ≤ 1.06 since 2013.
  - HPC system changes: Peregrine (2013 to Aug 2019), Eagle (from Jan 2019).
- **Documentation:**
  - `cooling_kw` includes outdoor-equipment fans, *pipe-trace heaters* (cold-weather load) and the fixed 2.67 kW tower filter pump.
  - `pump_kw` excludes that pump.
  - PUE is described as computed *instantaneously*.

### Decisions
1. **ESIF adopted as the primary case study**, framed as a case study of a chiller-free, liquid-cooled HPC facility. No generalisation to typical data centres.
2. **Refined research question:**
   > For a chiller-free, warm-water-cooled HPC data centre, how much of the variation in weather-associated cooling-overhead electricity cost can be hedged with index contracts settled at a nearby official weather station, and does a dry-bulb + wet-bulb basket reduce basis risk relative to a temperature-only (CDD) contract, out of sample?
3. **Circularity safeguard:** hedges are *evaluated* on an observed exposure that retains the model residual, not on a modelled exposure that is a deterministic function of weather.
4. **Settlement station:** contracts settle on an official NOAA station, not the on-site sensor. The on-site vs. official gap is measured as geographical basis risk.
5. **Pricing:** detrended burn analysis, with a risk loading calibrated (as a range) from CME weather futures where data allow. All results are reported net of liquidity costs: integer contracts, spreads, position caps.
6. **No month/season fixed effects** in the weather-attribution model (they absorb the weather signal). Controls: IT power, day-of-week, regime dummies, slow trend.
7. **Wet-bulb** computed with a pressure-aware psychrometric routine (PsychroLib), not the sea-level Stull approximation.

### Go/no-go gate (after EDA)
If the weather-associated overhead is economically negligible, the study is explicitly reframed as a basis-risk study expressed per MW of IT load.

---

## 2026-12-07: Settlement-station selection

- **Candidates checked** in the GHCN-Daily station list and inventory (NOAA AWS mirror, read 2026-12-07):
  - Rocky Mountain Metropolitan Airport (Broomfield/Jeffco), the closest airport to Golden: **no USW GHCN-Daily station found**.
  - Boulder Municipal AP `USW00000160`: TMAX/TMIN 2017 to 2026 only (too short for pricing).
  - **Denver Intl AP `USW00003017`**: TMAX/TMIN 1994 to 2026.
  - Denver-Stapleton `USW00023062`: 1948 to 2026 inventory, but the airport closed in 1995. Splicing introduces a station-move inhomogeneity.
- **Decision:** primary settlement station = **Denver International (USW00003017, WMO 72565)**, giving about 31 complete years.
  - Rationale: long, continuous record from a first-order ASOS station of the kind exchange contracts settle on.
  - Cost: about 45–50 km (great-circle, from coordinates) east of Golden, on the plains rather than the foothills. Station elevation is 1,647 m (GHCN metadata); ESIF elevation is not yet sourced. Geographical basis risk is therefore non-trivial and must be measured.
- Boulder Muni is retained as a candidate *robustness* station for the overlap period.

---

## 2026-12-07: Stage A (repo hygiene) and Stage B (acquisition code) done

- **Layout:** installable package `src/wxhedge` (`pip install -e .`), `scripts/`, `tests/`, `docs/`. The package is named `wxhedge` rather than `esif` because it also handles NOAA and, later, CME data.
- **Acquisition** (`src/wxhedge/data/acquisition.py`):
  - Atomic downloads with mirror fallback; HTML error pages rejected.
  - Never overwrites a raw file.
  - SHA-256 manifest per raw folder; `verify` re-hashes files.
  - Manual-download registration for files fetched by hand.
  - 5 unit tests pass.
- **ESIF:** download attempted 2026-12-07 and failed for all 5 files (data.nlr.gov HTTP 503; data.nrel.gov DNS failure). No partial files left. Awaiting manual download.
- **NOAA GHCN-Daily:**
  - The AWS mirror `noaa-ghcn-pds/csv/by_station` is **stale** (Last-Modified 2025-02-09; data end 2025-02-06), so the source was switched to NCEI direct access, which is current to 2026-12-02. The stale AWS copies are kept in `data/raw/noaa/` for provenance but are not used.
  - **Denver Intl USW00003017:** TMAX/TMIN 1994-07-19 to 2026-12-02. Days missing TMAX or TMIN: 1994 = 139 (partial first year), 1995 = 59, **2013 = 274**. No quality-flagged TMAX.
  - **Implication:** 2013 cannot be used for annual or seasonal burn analysis without infilling. **Decision (provisional):** exclude incomplete settlement periods rather than infill. Revisit if the loss of 2013 matters, e.g. via a documented regression infill from Boulder or another nearby station, marked ESTIMATED.
  - **Boulder Muni USW00000160:** 2017-10-25 to 2026-12-02; 14 quality-flagged TMAX values.
  - Mixed source flags (e.g. `W`, `X`, `0`, `1`) indicate that different processing streams feed the record. The most recent values may be provisional; check before using recent months.

---

## 2026-12-07: Git history cleaned

- The root commit was rewritten without the two Elsevier PDFs and force-pushed (with lease). New history: `cf79a4e` (initial, no PDFs), then `abb558b`.
- The local reflog was expired and garbage collected.
- **Residual:** GitHub still served the old commit `002fba6` by direct SHA on 2026-12-07. GitHub keeps unreferenced commits until its own garbage collection runs. Full purge requires a GitHub Support request or deleting and recreating the repo.

## 2026-12-07: Settlement-station temperatures processed (Stage C, NOAA part)

`scripts/02_process_noaa_daily.py` produces `data/processed/ghcnd_*_daily.parquet` and `results/data_quality/*`.

- **Denver Intl USW00003017** (1994-07-19 to 2026-12-02):
  - 0 quality-flagged, 0 out-of-bounds, 0 Tmax<Tmin values.
  - 472 missing days: the partial first year 1994 (139), 1995 (59), 2013 (274).
  - 373 complete months; **29 complete calendar years (1996–2025 excl. 2013)**.
- **Boulder Muni USW00000160** (2017-10-25 onward): 26 quality-flagged values removed; 2 complete calendar years.
- **Denver vs. Boulder** (3,189 overlap days):
  - Daily T_avg correlation 0.990; monthly mean correlation 0.999.
  - Boulder − Denver daily difference: mean +0.34 °C, SD 1.60 °C, 5–95 % range −2.2 to +3.1 °C.
  - *Interpretation:* monthly aggregation removes most of the daily station-to-station noise. Geographical basis risk is likely modest for monthly temperature indices, but this must be confirmed against the ESIF on-site sensor.
- **Denver warming trend:** OLS on annual mean T_avg over 29 complete years gives **+0.48 °C/decade** (point estimate, no standard error yet).
  - About 1.4 °C over the record, so **detrending before burn analysis is essential**. Using undetrended history would underprice cooling-index calls.
  - The trend estimate itself is uncertain and partly urban/local; test the robustness of pricing to the detrending method.
  - (A first run wrongly counted the partial year 2026 as complete and gave +0.65 °C/decade; fixed by requiring full calendar years.)
- **Descriptive monthly CDD** (base 65 °F, undetrended):
  - Jul mean 323, SD 64; Aug mean 263, SD 66; Jun mean 146, SD 68; Sep mean 102, SD 45. Oct–Apr ≈ 0.
  - So a CDD hedge is only meaningful **Jun–Sep**. At $20/CDD, one contract's monthly payoff SD is roughly $1,300, a useful yardstick for the materiality gate.
  - Base 65 °F is a market convention, not an ESIF-justified threshold.

## 2026-12-07: Wet-bulb method validated

- `wxhedge.features.psychrometrics` implements ASHRAE equations via PsychroLib at site pressure from the standard atmosphere.
- Reproduces the textbook sea-level value (25 °C, 50 % RH gives 17.9 °C). Saturated air gives T_wb = T. Ordering T_dp ≤ T_wb ≤ T holds on random inputs. 7 tests.
- **Site elevation:** NREL SRRL (same campus, mesa top) is 1,828.8 m; ESIF is lower; exact value not sourced. Sensitivity (`scripts/03_psychrometrics_check.py`) over 1,730–1,830 m: wet-bulb changes by ≤ 0.10 °C (mean 0.03 °C). **Negligible; assumption #4 closed.**
- **Ignoring altitude would matter:**
  - Sea-level pressure overstates wet-bulb by 0.54 °C on average (up to 1.9 °C).
  - Stull (2011) overstates it by 0.47 °C on average (up to 2.4 °C; 0.71 °C mean for T ≥ 20 °C).
  - This confirms the decision not to reuse the legacy Miami formula.
- Denver Intl also has a NOAA daily average wet-bulb (AWBT) for 2006–2024. It will serve as an independent cross-check once the hourly (GHCNh) data are processed.

## 2026-12-07: Electricity tariff, status

- Xcel Energy (Public Service Co. of Colorado) publishes a "Summary of Electric Rates" (latest listed: as of 2026-10-19) and the Electric Rate Book. Both are Salesforce-hosted links that need a browser; scripted retrieval returned an empty shell page.
- OpenEI USURDB entries found were either the wrong schedule (NMTR, non-metered) or 404.
- **Action:** the user downloads the PDF manually.
- **Methodological note:**
  - The ESIF sample spans years with different tariffs, and Xcel's Electric Commodity Adjustment (ECA) changes frequently. The primary specification will therefore use a **constant representative energy price**, with a sensitivity range. That makes L proportional to weather-associated kWh: a volume hedge.
  - The applicable schedule (Secondary, Primary or Transmission General) depends on ESIF's service voltage, which is unknown, so it is ASSUMED.
  - Demand charges are a candidate extension.

---

## 2026-12-08: Electricity tariff transcribed (step 1)

- **Source:** user-downloaded Xcel/PSCo "Electric Rates Summary", effective 2026-10-19 (`data/raw/tariff/`, SHA-256 in manifest). Transcribed to `config/tariff_psco_2026-10-19.json`, with arithmetic checked: subtotal = base × 1.1533 + riders.
- **Key finding: large general-service schedules are dominated by demand charges.**
  - Primary General: demand $6.68 (distribution) + $26.77 summer / $20.09 winter (generation & transmission) per kW-month.
  - Energy only $0.061 on-peak / $0.032 off-peak per kWh, all-in. The on/off-peak gap is entirely the ECA (fuel) rider.
  - Illustration only: +20 kW sustained over a summer month ≈ 20 × 730 h × $0.045 ≈ $660 of energy, and +20 kW on the monthly peak ≈ 20 × $33.45 ≈ $670 of demand charge.
- **Methodological consequence:** the exposure L must include a **demand-charge component**: the weather-associated increase in the monthly peak of total facility load, not only kWh. This is a peak (max) quantity, so it is more sensitive to extreme hours. It supports including hourly/peak indices.
- **Caveat:** ESIF is one building on the NLR campus and is probably not billed standalone. Costs are "as if billed standalone under PG" (ASSUMED). SG and TG are sensitivity cases. The summer-month definition and on-peak hours are not in the summary; Jun–Sep is ASSUMED pending the rate book.

## 2026-12-08: Denver hourly data and wet-bulb (step 2)

- **GHCNh Denver Intl:** 488,656 reports (1994-03 to 2026-12-05).
  - Regularised to 286,899 clock hours. Rule: nearest hour; prefer a report with both T and T_d, then routine over special, then nearest to the hour.
  - QC rejected 493 temperature and 293 dew-point values (non-pass ISD/GHCNh quality codes); 2 out-of-bounds pressures.
  - Temperature coverage ≥ 99.8 % for every full year 1996–2025. **2013 is 100 % complete hourly**, unlike GHCN-Daily, so 2013 daily T_max/T_min could be reconstructed from hourly data if needed (hourly sampling slightly understates true extremes; would be labelled ESTIMATED).
- **Wet-bulb:** ASHRAE/PsychroLib from T and T_d at **observed** station pressure (80.7 % of hours; median 833.8 hPa) with standard-atmosphere fallback (830 hPa at 1,647 m).
- **Cross-checks against NOAA's own derived values:**
  - Hourly, ours − NOAA wet-bulb: mean −0.31 °C, SD 0.17 (n = 226k).
  - Daily mean, ours − GHCN-Daily AWBT: mean −0.33 °C, SD 0.29 (n = 6.5k).
  - **Diagnosis:** NOAA's RH is integer-valued and averages 1.4 points above the ASHRAE value from the same T/T_d. NOAA's wet-bulb fits best with a pressure of about 900 hPa (residual mean −0.11 °C), i.e. not station pressure. The offset grows with temperature (−0.14 °C below 0 °C; −0.54 °C above 30 °C).
  - **Decision:** keep our documented method (ASHRAE, observed pressure). NOAA's derivation is not documented here.
  - **Contract-design implication:** a wet-bulb contract must specify the exact computation (formula, pressure source, rounding), or settlement is ambiguous by about 0.3–0.5 °C in hot conditions.

## 2026-12-08: Index candidates frozen (step 3)

- Pre-registered list of 25 candidates and the selection protocol: `docs/index_candidates.md`, frozen **before** any ESIF data were seen.
- Formulas in `wxhedge.features.indices`; 10 hand-calculated tests (28 tests in total across the project, all passing).
- `scripts/05_compute_indices.py` computed 23 indices for Denver, 1995-03 to 2026-12. Solar is pending SRRL data; drought is discussion only.
- **Weather-only diagnostics** (no ESIF data; Jun–Sep):
  - 7 heat indices have ρ ≥ 0.95 with CDD. Wet-bulb indices ρ 0.75–0.80.
  - 4 principal components explain 90 % of the variance across 21 indices.
  - The selection contest is effectively among about 4 distinct signals, which limits multiple-testing risk but also limits the possible gain from a multi-index basket.
- Nov 2026 hourly coverage is 89 % (< 90 % rule), so hourly-based Nov 2026 values are NaN. Recent data may be provisional.
