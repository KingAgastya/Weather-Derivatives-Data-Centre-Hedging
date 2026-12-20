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

---

## 2026-12-09: ESIF data source substituted (third-party hourly aggregation)

- **Status:** data.nlr.gov still HTTP 503; no Wayback copy. The user reports the official files will not become available. The dataset DOI is 10.7799/3015212.
- **Substitute:** `esif_hourly_merged.csv` from github.com/asas-01/DC-Carbon-Footprint @0b778e9. It is identical (SHA-256) to the copy in AdyaS2010/Data-Center-Carbon-Footprint @150ef4b.
  - It holds hourly means built by a third party from the **raw NLR minute data** (CC BY). Their pipeline (`data/raw/thirdparty/asas_01_prepare_data.py`) was read in full and is stored with the data.
  - **Rules:** drop minute rows with missing/negative components, IT ≤ 0, or PUE outside [1.0, 1.5]; weather from 2015 onward only; hourly mean if ≥ 50 % of minutes survive; inner join of power and weather; hourly PUE filtered to [1.0, 1.5].
  - **Facts learned from it:** 1-minute sampling; 4,569,543 power and 4,034,917 weather rows; the raw weather columns are actually `outdoor_air_temp/_humidity` (the documentation says `outside_*`). A second project (zano0/datacenter-energy-health-check) also reports a `ere` column and a 1970 placeholder row.
- **Limitations accepted:**
  - We cannot audit minute-level data.
  - Gaps are implicit (failed hours simply absent).
  - Hourly means understate sub-hourly peaks (relevant for the demand charge).
  - No `energy_reuse` or original `pue`.
  - Not redistributed (no repo licence); kept in git-ignored `data/raw/thirdparty/`.
  - If the official files appear, re-run from raw and use this file as a cross-check.

## 2026-12-09: ESIF validation (Stage C) and alignment (Stage D)

- 66,925 hours, 2016-06-12 to 2025-08-29 UTC; 82.9 % of the span.
  - 71 gaps ≥ 24 h (10,998 h), including most of Aug–Sep 2020, early Jul 2021, mid Jul 2022.
  - The producer's overhead/PUE recompute exactly; no negatives.
- **Timezone verified as UTC:**
  - Diurnal temperature peak at 21 UTC at both ESIF and Denver Intl.
  - Lagged correlation with Denver: 0.969 at lag 0, 0.970 at +1 h, consistent with hour-beginning interval means vs. instantaneous NOAA readings.
- **Tower filter pump:** `cooling_kw` 1st percentile 2.77 kW (min 0 during outages), consistent with the documented constant 2.67 kW booked to `cooling_kw`.
- **On-site vs. Denver:** hourly temperature ESIF − Denver mean +0.93 °C, SD 2.93, r = 0.969; monthly mean r = 0.998; RH 6.7 points lower on-site.
- **On-site sensor faults:** e.g. 2020-07-30, stuck near 31 °C overnight while Denver was 16 °C. 302 hours flagged (`esif_wx_suspect`: |diff| > 10 °C or RH ≤ 0); flagged, not deleted.
- **Operating regimes** (step changes in daily medians):

| Regime | Starts | Change |
|---|---|---|
| R1 | start | IT ~0.9–1.3 MW |
| R2 | 2023-05-06 | IT step to ~1.9 MW |
| R3 | 2023-09-14 | IT step to ~3.4 MW |
| R4 | 2024-03-28 | `hvac_kw` step from ~12 to ~200 kW, then ~110 kW from 2025; stays high even when IT drops to ~400 kW, so it is not IT-heat-driven: probably a newly metered or reconfigured load (cause unknown) |

  - Pump power also rose from ~10 to ~40 kW over 2022–23.
- **Alignment** (`scripts/07_align_esif.py` → `data/processed/esif_hourly_aligned.parquet`):
  - ESIF hour-beginning means.
  - Denver values = mean of the readings at t and t+1 h.
  - On-site wet-bulb at Denver's observed pressure scaled by the standard-atmosphere ratio to 1,830 m.
  - No interpolation.

## 2026-12-09: Exploratory response and GO/NO-GO GATE (preliminary, not the final exposure model)

- **Binned medians** (unflagged hours):
  - **R1:** `cooling_kw` is **U-shaped**: peak 16 kW at 0–5 °C (pipe-trace freeze protection), 7 kW mild, 10 kW hot. `pump_kw` rises 7.5 → 17.6 kW from cold to hot. `hvac_kw` is flat. Plug/light is higher in cold (generator crank-case heater). Total overhead varies only ~10 kW across temperature.
  - **R4:** `cooling_kw` rises 5 → 31 kW from mild to hot. `pump_kw` is flat at ~40. `hvac_kw` is erratic (114–165 kW), likely confounded by operational changes.
- **Preliminary magnitude estimate:**
  - **Method:** OLS of (cooling + pump + plug/light) kW on hinge functions of temperature (Denver + 0.93 °C) plus IT power, within regime. Then replay Denver 1996–2025 hourly weather at the regime's median IT. Weather effect = response(actual) − response(month×hour climatological normal). hvac is excluded pending investigation.

| | R4 (current, IT 2.61 MW) | R1 (IT 1.10 MW) |
|---|---|---|
| Model R² | 0.42 | 0.28 |
| SD of monthly weather-associated energy, summer | 1,638 kWh | 620 kWh |
| Same in $ at $0.045/kWh | **$74** | $28 |
| SD of monthly weather-associated energy, winter | 634 kWh ($29) | 373 kWh ($17) |
| SD of annual weather-associated energy cost | **$234** | $84 |
| 95th pct of summer-month peak weather-associated kW | 18.7 kW (≤ $625 demand charge, an upper bound) | 7.5 kW |

- **Comparison:** one CME-style CDD contract ($20 per degree day) has a summer-month payoff SD of about $1,300 at Denver. **ESIF's weather-associated cost variability is roughly 5–50 % of a single minimum contract**, and about 0.01–0.1 % of an estimated >$1M annual bill.
- **GATE DECISION: economically immaterial for ESIF.** As pre-agreed, the study is reframed:
  1. the immaterial exposure is a primary finding ("chiller-free liquid cooling largely removes weather risk from the electricity bill"), quantified per MW of IT;
  2. hedge effectiveness, index selection and basis risk are analysed as **scale-free** quantities (variance reduction, payoff correlation), with fractional contract sizes allowed in the analysis but the integer-contract reality reported;
  3. the comparative chiller-facility extension (Denver/Miami, simulated, driven by ESIF's real IT profile) becomes the main route to economic relevance.
- **Also a substantive finding:** ESIF's exposure is **two-sided**. The cold-side freeze-protection load is comparable to the hot-side response, so a cooling-only (CDD) hedge misses part of it. The pre-registered C19/C20 cold-side indices become important.

---

## 2026-12-09: Exploratory analysis (step 1 of the remaining plan)

**Scope rule:** EDA uses the full sample descriptively. **No index, threshold or model choice is taken from it**; those follow `docs/index_candidates.md` on the training window only.

- **Regime split refined:** HVAC steps again on 2024-12-20 (~180 → ~110 kW), so **R5** starts 2024-12-20 (`REGIME_STARTS`).
- **Figures:**
  - `figures/fig_esif_timeline`: monthly medians of IT and each overhead component, with regime lines.
  - `figures/fig_esif_response`: cross-season medians by 5 °C bin, regimes R1/R4/R5.
- **Cross-season response** (includes seasonal control schedules):
  - `cooling_kw` rises steeply with heat in R4/R5 (~4 → ~30 kW). In R1 it is U-shaped, with a cold-side freeze-protection peak at 0–5 °C.
  - `pump_kw` rises with heat in R1 (~7 → ~18 kW) and is flat in R4/R5.
  - **`hvac_kw` falls in warm weather** (R4: ~193 → ~166 kW; R5: ~117 → ~96 kW).
  - **Total overhead is nearly flat across temperature** within each regime (R1 ~30–40 kW; R4 ~232–243 kW; R5 ~162–177 kW): components offset each other.
- **HVAC load (R4/R5) investigated:**
  - Its diurnal profile is flat (146–147 kW at every hour) while cooling's varies 8.6–18.4 kW.
  - Daily Spearman ρ with temperature is −0.46 (R4) and −0.39 (R5).
  - **Within-month response** (month fixed effects): −7.9 kW for a 30 °C vs. 15 °C day in R4; −1.5 kW in R5.
  - **Interpretation:** largely a **seasonal schedule** (control settings by season), with a modest within-month weather response in R4. HVAC is weather-associated, mostly in the *opposite* direction to cooling, so it must be inside the exposure boundary.
- **Within-month (month-fixed-effects) daily response, 30 °C vs. 15 °C day,** total overhead (`results/eda/within_month_response.csv`):

| Regime | Total overhead | Components |
|---|---|---|
| R1 | **+3.3 kW** | pumps +3.6 |
| R4 | **+1.0 kW** | cooling +8.7, HVAC −7.9 |
| R5 | **+0.8 kW** | |

  - **Cold side** (0 °C vs. 5 °C day): R4 overhead +2.7 kW; R1 −0.1 kW.
- **Implications for the exposure definition (Stage 4):**
  1. **Exposure = total overhead** (`cooling + hvac + pump + plug_and_light`), not `cooling_kw`. Cooling alone would overstate weather exposure several-fold, because HVAC offsets it.
  2. **Weather risk = deviation from the calendar-month normal.** A predictable seasonal schedule is not hedgeable risk.
  3. **Bracketing:** the true monthly-anomaly response lies between the within-month estimate (may miss responses to sustained month-long heat) and the cross-season estimate (contaminated by schedules). The preliminary gate figure ($74/summer-month SD in R4) used a cross-season curve, so it is likely an **upper bound**. This strengthens the immaterial-exposure finding.
  4. Regimes are short after 2023 (R2 3.0k, R3 4.4k, R4 6.1k, R5 5.9k hours), so regime-specific weather responses after 2023 rest on ~1 summer each.

---

## 2026-12-09: Sample split and exposure definition (fixed before any hedge is estimated)

Recorded **before** any hedge ratio, index threshold or exposure model is estimated. Inputs used to make these choices: data coverage counts and the EDA (which motivated the exposure *definition*, not any parameter). No hedge performance was looked at.

### Usable sample (coverage, not outcomes)
- **Complete day:** a local-standard-time (MST) day with ≥ 22 valid hours of `overhead_kw`. Day totals are scaled to 24 h.

| Regime | Complete days |
|---|---|
| R1 | 1,740 |
| R2 | 119 |
| R3 | 179 |
| R4 | 248 |
| R5 | 243 |

- **Monthly coverage is patchy in R1.** Only 39 R1 months have ≥ 90 % of hours, so a whole-month completeness rule would discard too much.
- **Usable month:** ≥ 15 complete days.
  - Monthly exposure is the **full-month equivalent**: mean daily value over complete days × days in month.
  - The index is the **actual full-month contract value** (`indices_monthly.parquet`), as a real contract would settle.
  - Missing days add noise to the exposure, which lowers measured effectiveness (conservative). They cannot create spurious correlation, because the index does not depend on which days are missing.
  - **Robustness:** ≥ 25 complete days.
- **Usable months under this rule:**

| Regime | Usable months |
|---|---|
| R1 | 62 (19 Jun–Sep) |
| R2 | 4 |
| R3 | 7 |
| R4 | 9 |
| R5 | 8 |

### Split (changed from the earlier 2016–2022 / 2023–2025 proposal)
- **Primary analysis is R1 only**, 2016-06-12 to 2023-05-05: the only regime long enough to estimate a hedge.
  - Earlier proposal, now rejected: test on 2023–2025. That would test an R1-trained hedge on four different facility configurations (IT ×2–3, HVAC load ×15), confounding hedge quality with structural change.
- **Train:** 2016-06-12 to 2020-12-31. That is 1,147 complete days and 40 usable months.
- **Test:** 2021-01-01 to 2023-05-05. That is 593 complete days and 22 usable months.
  - Test summer months are few (≈ 6), so the test is low-powered. Results get bootstrap CIs and are described as such.
- **Robustness:** leave-one-year-out (blocked by calendar year) within R1.
- **Secondary, descriptive:** R2–R5 (2023-05-06 to 2025-08). Do hedges designed on R1 survive a facility reconfiguration, unscaled and scaled per MW of IT? This is a test of *model risk from structural change*, not of hedge quality.

### Exposure (what is hedged)
- **Boundary:** total overhead = `cooling + hvac + pump + plug_and_light` (EDA: components offset; cooling alone overstates exposure).
- **Prices:** held fixed at the 2026-10-19 PSCo Primary General tariff for every month (assumed). This isolates *volume* risk from weather; tariff changes over time are not weather risk.
  1. **Energy:** overhead kWh × $0.045/kWh (central; sensitivity $0.0316 / $0.06093).
  2. **Demand (allocation assumption):** overhead kW in the hour of the month's facility (`total_kw`) peak × ($6.68 + $26.77 summer / $20.09 winter) per kW-month.
     - Uses hourly data; the tariff bills on 15-min peaks, so this is approximate.
     - Over observed hours only.
  - Report energy-only and energy + demand separately.
- **Weather risk = deviation from what is known in advance:** calendar month and IT load.
  - The hedge regression is `C_t = α_month + b·IT_t + h·P_t + e_t`, fitted on training months. Equivalent to hedging anomalies.
  - **Hedge effectiveness in test:** VR = 1 − Var(e | trained h) / Var(e | h = 0). Both use the training-fitted α, b, so no test information is used.
- **Circularity safeguard:** the hedged quantity C_t is **observed** cost, never model output.
  - The physical exposure model (daily overhead vs. weather) is used only for (a) geographical-basis decomposition (on-site vs. Denver weather) and (b) extending exposure over 30 years of Denver weather for pricing/CVaR scenarios. Those uses are labelled **modelled**.
- **Per-MW reporting:** exposure and hedge ratios are also reported per MW of mean IT load, for scaling. Whether weather sensitivity actually scales with IT is tested on R2–R5, not assumed.

### Revision, same day: new regime R1b, split moved (still before any hedge estimation)
- **What triggered it:** building the exposure table showed R1 test months with mean overhead 44.6 kW vs. 31.8 kW in training, and unexplained monthly cost SD $910 vs. $202. That is a descriptive statistic of the exposure; **no hedge, index correlation or hedge ratio had been computed.**
- **Diagnosis: `pump_kw` operating change.**
  - From the week of **2022-05-09**, pump power toggles between ~20 and ~40 kW; from 2023-01 it sits at ~35–37 kW even on sub-zero days.
  - Before that, daily pump power was 6–10 kW on cold days, and share of hours > 30 kW was ≤ 2 %/year in 2016–2021, vs. 28 % in 2022 and 69 % in 2023.
  - IT load did not change, and the step appears at all temperatures, so it is not a weather response.
  - Cause unknown; not attributed to any specific system change (unverified).
- **New regime R1b** = 2022-05-09 to 2023-05-05 (`REGIME_STARTS`). It joins R2–R5 in the secondary "structural change" set.
- **Revised split (supersedes the one above):**

| | Window | Usable months | Summer months |
|---|---|---|---|
| Train | 2016-06-12 to 2019-12-31 | 30 | 11 |
| Test | 2020-01-01 to 2022-05-08 | 22 | 5 |

  - Rejected alternative: train to 2020-12, test 2021-01 to 2022-05-08. That would leave only 12 test months and 3 summers.
  - Robustness unchanged: leave-one-year-out within R1 (2016–2022-05).
- **Exposure size after the revision** (`results/exposure/exposure_summary.csv`, central price):

| Sample | Mean total overhead cost / month | Unexplained SD (after calendar month + IT) | Per MW of IT |
|---|---|---|---|
| Train (R1) | $2,124 | $218 | $216 |
| Test (R1) | $2,266 | $253 | $216 |

  - Train and test are now consistent.
  - The demand component (overhead at the facility-peak hour) is more variable than the energy component (residual SD $176 vs. $92 in train). Much of it is likely timing noise, not weather. To be tested.
  - "Unexplained SD" is the **ceiling** on what any weather hedge could remove. The weather part is some fraction of it.
- **Effect on EDA numbers:** the R1 within-month response of total overhead (30 °C vs. 15 °C day) falls from +3.3 kW to **+1.5 kW** once R1b is excluded, so part of the earlier figure was the 2022 pump change. R4/R5 numbers are unchanged. `results/eda/` has been regenerated.
- **Observed, worth keeping:** R1's weather response is not stationary even before R1b. The summer pump response grows from 2016 (hot-day median ~11 kW) to 2021 (~22 kW), alongside the IT increase in late 2018. A hedge ratio trained on 2016–2019 may under-hedge 2020–2022. Per-MW scaling is one candidate fix; it will be tested, not assumed.

---

## 2026-12-09: Index contest protocol details (recorded before running it)

### Regression (revises "α_month" above, before any estimate; reason: degrees of freedom)
- With 30 training months, 12 calendar-month dummies + IT + intercept + index leaves ~16 degrees of freedom. The month effects would be estimated from 2–3 observations each.
- **Primary:** `C_t = s(t) + b·IT_t + h·A_t + e_t`.
  - `s(t)` = intercept + annual and semi-annual harmonics (sin/cos of 2πm/12 and 4πm/12).
  - `A_t` = index **anomaly**: monthly index − its 1995–2019 mean for that calendar month at Denver.
  - A_t has zero expected value by construction, so h is identified only from weather *surprises*, like a contract struck at the expected index.
- **Robustness:** 12 calendar-month dummies instead of s(t).
- **Exposure:** primary = `total_cost` (energy + demand), central price. Also reported: `energy_cost` alone.
- **Contract design:** a year-round strip of monthly contracts, one hedge ratio per index. Summer-only indices are 0 (anomaly ≈ 0) in winter, so they simply do nothing there.

### Effectiveness measures
- **In training:** in-sample VR = 1 − SSR(with index) / SSR(without index), same s(t) and IT terms.
- **In test:** all coefficients frozen from training.
  - e₀ = test cost − no-hedge training fit; e_h = test cost − hedged training fit.
  - **VR_test = 1 − Var(e_h)/Var(e₀)** (primary; a level shift is not hedgeable risk). The MSE version is also reported.
  - VR can be negative: a hedge that adds risk.
- **Uncertainty:** 2,000 bootstrap resamples of test months (iid; block length 3 as robustness).
  - Comparisons with A01 are **paired** (same resamples).
  - **Report:** VR_test, 90 % CI, P(VR > VR_A01).
- **Costs:** contracts are not yet priced. This stage reports *gross* effectiveness; the "beats A01 after OTC cost" test happens at the pricing stage.

### Parameter grids (≤ 5 values; chosen by training in-sample VR)

| Parameter | Index | Values |
|---|---|---|
| `tmax_base_c` | A02 | 26, 28, 30, 32, 34 |
| `tmin_base_c` | A03 | 8, 10, 12, 14, 16 |
| `cdh_base_c` | A04 | 14, 18, 22, 26, 30 |
| `hot_day_tmax_c` | A06, A07 | 29.0, 30.5, 32.2, 34.0, 35.5 |
| `wbdd_base_c` | B12 | 6, 8, 10, 12, 14 |
| `wbdh_base_c` | B13 | 8, 10, 12, 15, 18 |
| `dpdd_base_c` | B15 | 0, 4, 7, 10, 13 |
| `dryhot_t_c` × `dryhot_rh_pct` | B17 | {24, 27, 30} × {15, 20, 30} |
| `calm_wind_ms` | C18 | 0.5, 1.0, 1.5, 2.0, 3.0 |
| `freeze_c` | C20 | −20, −15, −10, −5, 0 |

- **Fixed:**
  - A01, C19: 65 °F.
  - B16: 72.
  - A08 min run: 3 days.
  - A05, A10, A11, C21, C22, C24 have no parameters.
- **A08 threshold:** 95th percentile of Denver Jun–Sep T_max over the training window (2016-06-12 to 2019-12-31).
- **A09 switch-over (physics rule):**
  - Breakpoint of daily R1-training `cooling_kw` vs. on-site daily mean temperature: two-segment fit, breakpoint on a 1 °C grid 8–24 °C, days ≥ 5 °C (to exclude the trace-heater cold side).
  - Hedge performance is not used.
  - Converted to the Denver scale by subtracting the training-window mean ESIF−Denver temperature difference.

### Basket
- LASSO on standardised index anomalies (training months), with s(t) and IT unpenalised (partialled out first).
- λ chosen by leave-one-year-out CV within training; then refit by OLS on the selected indices ("relaxed LASSO") to give hedge ratios.
- Code: own coordinate-descent implementation (no extra dependency), unit-tested against a closed-form case.
- Indices with incomplete training coverage are excluded from the basket. C21 snowfall is excluded too: its summer SNOW reports are missing.

---

## 2026-12-09: Index contest results (step 4): a well-identified null

Scripts: `scripts/10_index_contest.py`, `scripts/11_contest_diagnostics.py`. Outputs: `results/contest/`. All 23 computable candidates are reported (C23, C25 not computed).

### Rule-based parameters (training only)
- **A08:** heatwave threshold = 36.1 °C (95th percentile of Denver Jun–Sep T_max, 2016-06-12 to 2019-12-31).
- **A09:** breakpoint of daily `cooling_kw` vs. on-site temperature = 13 °C. Minus the ESIF−Denver offset (+1.24 °C), that gives **11.8 °C** at Denver.
- **Grid choices** (best training VR; `grid_training_vr.csv`): A02 32 °C, A03 16 °C, A04 14 °C, A06/A07 34.0/32.2 °C, B12 14 °C, B13 18 °C, B15 0 °C, B17 24 °C/15 %, C18 3.0 m/s, C20 0 °C. Several land on a grid edge, consistent with fitting noise.

### Main result (total cost, harmonic baseline, train 30 months → test 22 months)
- **CDD (A01) benchmark:** VR_train 1.7 %, **VR_test 1.0 %** (90 % CI −8 % to +8 %).
- **No candidate is reliably better than A01 or than zero.**
  - Test VR ranges from −12 % (A11) to +14 % (C18 calm hours, CI −8 % to +28 %, P(beats A01) = 0.88). Every 90 % CI contains 0.
  - Leave-one-year-out across all R1: VR between −12 % and +18 % (C22 precipitation). The leaders differ by specification:
    - month dummies: C18, A10;
    - energy-only cost: A06;
    - ≥ 25-day months: C22, C20.
  - No index leads consistently.
- **LASSO basket:** selected one index, A11 (within-month temperature SD), with a *negative* hedge ratio. **VR_test −12 %.** The basket does not beat CDD.

### Why the null is informative, not just underpowered
1. **Signal-to-noise** (`diagnostics_signal.csv`):
   - Within a month, daily Denver temperature adds only 9 % explanatory power for daily overhead energy (869 training days).
   - Aggregated to months, the implied weather-driven energy cost has SD **$10** (within-month response) to **$13** (cross-season response).
   - The unexplained monthly cost has SD **$90** (energy) and **$230** (energy + demand).
   - Even a *perfect* weather index could therefore remove at most ≈ **1–2 %** of energy-cost risk and ≈ **0.3 %** of total-cost risk.
   - The contest outcome is what the physics predicts.
2. **Placebo** (`diagnostics_placebo*.csv`):
   - Training VR of real weather vs. the same calendar months from 20 wrong years: mean across indices 6.6 % real vs. 4.3 % placebo. The real mean is exceeded by 2 of 20 placebo shifts, so p ≈ 0.14, not significant.
   - **CDD: real 1.7 % vs. placebo median 2.1 %.**
   - A few indices beat all or almost all placebos *in training* (A08, A11; A05, A10, C19 at 5 %). That is about what chance gives across 22 indices, and none of them held up in test.
3. **Where the non-weather variance comes from (observed):**
   - Most monthly variation is not weather: the demand component (overhead at the hour of the facility peak), IT-driven pump and cooling activity, and operating changes.
   - Only 9 % of *daily* overhead variation within a month is linked to temperature.

### Interpretation for the paper
- **ESIF answer to the research question.** At a chiller-free, warm-water-cooled facility, **weather-index hedging of overhead cost is ineffective**: not because indices are badly designed, but because weather accounts for ≈ 1–2 % of overhead-cost risk.
- **Basket vs. CDD.** The CDD-vs-basket question cannot be discriminated here: every index is near zero.
- **Implication for the comparative extension.** Weather-index hedging can only matter where weather drives a large share of cost variation (chiller plants, hot-humid climates). That is the motivation for the simulated chiller-site comparison (step 8), where basket vs. CDD can be tested with meaningful signal.
- **Caveats:**
  - 22 test months with 5 summers.
  - Third-party hourly data.
  - Tariff assumed.
  - The demand component is an allocation assumption. Its noise dominates total-cost risk, and energy-only results lead to the same conclusion.

---

## 2026-12-12: Chiller-site comparison, draft design (step 8)

- **Draft:** `docs/chiller_site_design.md`. Not frozen: air-cooled curves, pump/fan values and station coverage are still open.
- **Purpose stated by the user:** show a case where weather derivatives work. **Safeguard:** plant, noise, predictions and the "useful" threshold are fixed before any index result; plant inputs are not tuned to improve hedging.
- **Sizing check** (`scripts/12_chiller_sizing.py`, SIMULATED, compressor only, no index used): SD of monthly weather-driven energy cost per MW of IT is about $16 in Denver and $100 in Miami, against IT energy bills of about $33k and $39k per month.
  - So on a fixed tariff, chiller weather risk is about 0.3 % of the IT energy bill even in Miami.
  - Motivates a proposed Part B: wholesale-indexed power in Texas, where weather can move the price of the whole load. Not yet agreed with the user.
- **Chiller choice by rule:** one of 162 EnergyPlus entries covers the needed temperatures (Carrier 19XR 1407 kW, VSD). An earlier candidate was rejected because its curve stops at 23.9 C condenser water.
- **CME cities** (CFTC filing, May 2023): 13 US stations. Denver and Miami are not among them; Dallas and Houston are.
- **ERCOT price archive:** automated download refused (HTTP 403); manual download needed.

### Same day: Part B agreed; Part A design frozen before any index result
- The user agreed to add Part B (wholesale-indexed power in Texas). It waits for manual ERCOT downloads.
- Open Part A inputs closed with published values (`docs/chiller_site_design.md`, section 4; code `src/wxhedge/plant.py`).
- **Noise transfer disclosed as decisive:** percentage scaling caps Miami variance reduction near 1 %, per-MW scaling near 47 % (arithmetic on signal and noise sizes, no index used). The drafted percentage rule stays as the headline; the per-MW rule and the break-even noise are reported beside it.
- H1-H4 judged at 0x noise, usefulness at 1x. Reason: at 1x percentage noise the ranking of indices cannot be identified.
- The published Carrier curves return 1.5 % more power than nominal at their own reference point. Left as published.

---

## 2026-12-12: Part A results (simulated chiller plants, frozen specification)

`scripts/14_chiller_contest.py` (20 draws; train 135-140 months, test 88-96), `scripts/15_chiller_diagnostics.py`. Outputs: `results/chiller/`. All costs SIMULATED.

**Data:** split kept as planned. Miami's plant station has 75 % of hours in 2025, so Miami has 88 test months.

### Frozen headline: null
- **No index or basket meets the "useful" threshold** (variance reduction >= 50 %, lower limit > 25 %) in any site, plant, cost or noise case.
- **Total cost, 1x noise:** every reported index is between about -0.14 and +0.02; all intervals include zero.
- **Total cost, 0x noise:** best is about 0.16-0.17 (Miami, air-cooled); CDD in Miami water-cooled is 0.10 [-0.08, 0.23].
- **Dollars:** Miami water-cooled with no added noise, CDD lowers monthly SD from $471 to $448 per MW of IT.

### Predictions (judged at 0x noise, total cost)
| | Verdict | Evidence |
|---|---|---|
| H1 wet-bulb beats CDD, Miami water-cooled | Not supported | difference -0.03 [-0.14, 0.09] |
| H2 wet-bulb does not beat dry-bulb, air-cooled | Consistent, but weak: no significant difference either way | Denver -0.13 [-0.37, 0.17]; Miami -0.03 [-0.17, 0.11] |
| H3 basket beats CDD, water-cooled | Not supported | Miami -0.05 [-0.30, 0.11]; Denver: basket empty in 6 of 20 draws, mean variance reduction -0.03 |
| H4 effectiveness higher in Miami than Denver, water-cooled | Not supported | intervals overlap; on energy-only cost Denver is the higher of the two |

### Why, from the layer diagnostic (exploratory)
1. **Peak-demand charge:** overhead at the facility's peak hour depends on when computing load happens to peak. Including it cuts no-noise variance reduction from 0.2-0.4 (energy only) to 0-0.17.
2. **Computing-load swings** that a linear IT term does not fully remove.
3. **Station mismatch:** monthly anomaly correlations between the paired airports are 0.94-0.97.
4. With steady IT and settlement at the plant's own airport, energy-only test values are 0.75 (wet-bulb, Miami water-cooled) and 0.83 (CDD, Miami air-cooled), so the code and physics behave as expected.

### Exploratory, not a pre-declared test
- **Denver, water-cooled, energy-only, 0x noise: wet-bulb 0.40 [0.17, 0.63] against CDD 0.01 [-0.04, 0.06].** CDD fits a dry climate's tower plant poorly.
- THI (B16) is the best Miami index in test, but was identified only by looking at test results. Not a claim.

### Break-even noise (`breakeven_noise.csv`, approximate)
- Under the frozen specification there is none: effectiveness is below 50 % before noise is added.
- In the idealised energy-only case, non-weather variation must stay below roughly 1 % of overhead energy cost. ESIF's is 8.7 %.

### Corrections to earlier reasoning
- The noise-transfer assumption was called decisive. It is not the only obstacle: effectiveness is already low at 0x noise.

### Limits
- ESIF computing-load months are shuffled at random, which likely exaggerates month-to-month swings relative to a steady commercial facility. Kept because it was frozen.
- The demand result depends on the assumed allocation (overhead at the facility peak hour) and on one real facility's load profile.

### Correction (found while writing the mid-project review)
- The ranges above covered only some of the reported rows. From the full `results/chiller/contest.csv`:
  - **Total cost, 1x noise:** -0.14 to +0.03 (not +0.02). The top value is in Denver, water-cooled with economiser.
  - **Total cost, 0x noise:** the best value is 0.18 (THI, Miami air-cooled), not 0.16-0.17. Its lower limit, 0.007, is the only one above zero for total cost. THI was not the index chosen in training, and about 25 rows were compared per case, so it is not a claim.
- No conclusion changes: still far below the 50 % threshold.
- Figures for the review: `scripts/16_report_figures.py`.

---

## 2026-12-12: Part B design frozen; rule for changing assumptions

- **Part B frozen** before any hub price was loaded: `docs/wholesale_design.md` (exposure, seasons, split, rival hedge, predictions B1-B5, list of secondary variants).
- **Changing an assumption after seeing results** (question from the user). Allowed only if:
  1. the reason is independent of the result, and we would accept it whichever way the result moved;
  2. it is disclosed, including that results had been seen;
  3. the original result is still reported beside it;
  4. the changes are listed before rerunning, with no searching for the best;
  5. the revised analysis is exploratory until confirmed on data that did not motivate it.
- **One planned change for Part A under this rule:** use ESIF's computing-load months in true chronological order instead of shuffled. Reason: shuffling breaks real month-to-month persistence. Not yet run.
- **Ruled out:** switching the headline noise rule to per-MW because it favours hedging.

### Part B code and detection check (no ERCOT price used)
- Code: `src/wxhedge/wholesale.py`, `tests/test_wholesale.py` (58 tests pass in total). Detection check: `scripts/17_wholesale_power_check.py`, real Dallas/Houston CDD with MADE-UP costs (`results/wholesale/power_check_synthetic.csv`).
- **False alarms:** with no weather effect, the B1 rule triggers in 3-4 % of simulations.
- **Detection at one hub** (35 test months), by the true weather share of cost variance:
  - 10 %: 25-47 %; 30 %: 57-79 %; 50 %: 82-94 %. The higher figures are for spiky noise.
  - So an effect below roughly 30-50 % of variance can easily be missed. A null in Part B would not prove that there is no effect. The design is unchanged.
- Limits of the check: noise is independent of weather and between months, which real prices need not be.
- **EIA checked as a price source:** only a daily ICE index for ERCOT North peak, no Houston hub, no hourly data (page read by a web agent; files not opened). Not adequate. Prices still needed from Bloomberg.

---

## 2026-12-12: Part A sensitivity, rules written before running (computing load in real order)

**Status: exploratory.** The frozen Part A results had already been seen. They stay the headline and are not overwritten. The user approved the run.

- **The one change:** simulated months take ESIF's computing-load months in their real order instead of at random.
- **Sequence:** the same 27 usable months as before (2016-09 to 2022-02; at least 28 days and 95 % complete), in date order, skipping the incomplete months between them, repeated end to end over 1996-2025.
- **Starting points:** draw r of 20 starts at month floor(27 r / 20) of the sequence, so all 20 starts differ.
- **Unchanged:** plants, weather, tariff, indices, split, noise rule, "useful" threshold. The operating-noise draws are the same as in the original run, so the two runs differ only in load order.
- **Reported whatever the result:** CDD, best dry, best wet and basket for every site and plant, beside the original, plus the count of "useful" cases over all rows. Outputs: `results/chiller_chrono/`.
- **Reason, checked on the load data only:** monthly mean load has a lag-1 correlation of 0.62 in real order (0 on average when shuffled).
- **Limits known in advance:**
  - Only 27 of the roughly 70 months in the period are usable, so the sequence repeats about 13 times and the skipped gaps are closed up.
  - Each repeat adds an artificial drop in load (1.23 to 0.72 of the mean).
  - A repeating load makes the training and test periods see the same load pattern.
- No other variant will be run on this question without a new dated entry first.

### Result (20 draws, 1,624 rows, `results/chiller_chrono/`): conclusions unchanged
EXPLORATORY, SIMULATED. Original (shuffled) beside real order:

| Variance reduction in test | Shuffled | Real order |
|---|---|---|
| "Useful" cases | 0 of 1,624 | 0 of 1,624 |
| Total cost, 1x noise, range over all rows | -0.14 to +0.03 | -0.16 to +0.03 |
| Total cost, 0x noise, best row (THI, Miami air-cooled, picked by looking at test results) | 0.18 | 0.22 [0.06, 0.35] |
| CDD, Miami water-cooled, total, 0x | 0.10 [-0.08, 0.23] | 0.11 [-0.11, 0.27] |
| CDD, Miami air-cooled, total, 0x | 0.16 [-0.05, 0.32] | 0.19 [-0.08, 0.39] |
| Wet-bulb, Denver water-cooled, energy only, 0x | 0.40 [0.17, 0.63] | 0.41 [0.20, 0.61] |

- **Load order was not the main obstacle.** With no operating noise, unhedged total-cost SD falls about 4-11 % in seven of the eight cases and rises 1 % in the other (Denver, water-cooled with economiser). With 1x noise it falls by 1-2 %.
- The expected direction (hedging looks somewhat better) appears only weakly, and not in every case.
- H1 and H3 remain unsupported: all wet-bulb vs. CDD and basket vs. CDD intervals include zero.
- The limits stated before the run still apply (27 months, repeated about 13 times). This does not show what a steadier commercial load would give.

---

## 2026-12-13: Part B price data from sources other than ERCOT's site

No price was compared with weather. Only completeness and agreement between sources were checked.

| Source | Content | Status |
|---|---|---|
| EIA Wholesale Electricity Market Portal (withdrawn; files read from Internet Archive copies) | Houston and North hubs: real-time 15-minute 2020-01-01 to 2025-03-20; day-ahead hourly 2020-01-01 to 2025-03-17 | Downloaded, 27 files |
| Hugging Face `adenny2/ERCOT_AUS_HOU` (provenance not documented by its author) | Houston Hub hourly, 2012-01 to 2026-05; no North Hub | Downloaded |

- **The Hugging Face series is day-ahead, not real-time.** Against EIA day-ahead (43,915 common hours, 2020 to 2025-02): correlation 1.000, 98.7 % of hours within $0.02. Against EIA real-time: correlation 0.91. Its 2012-2019 part has no independent check.
- **Completeness:**
  - EIA real-time misses 81 of about 183,000 intervals (16 in February 2021).
  - EIA day-ahead misses 1,344 hours, including all of August 2023.
  - Hugging Face 2012-2019 misses only the skipped spring clock-change hours; it has repeated rows on autumn clock-change days, to be handled.
- **Open check:** EIA labels its series "LMP". Contracts settle on settlement point prices, which include scarcity adders. Whether the EIA series includes them must be confirmed.
- **Still missing for the frozen primary analysis:** real-time prices 2011-2019 at both hubs (all of training, plus 2019 of test), and real-time from 2025-03-21. Also North day-ahead 2011-2019, Houston day-ahead 2011, and all futures.
- **Not used:** ERCOT's own site and Grid Status's site (both refuse automated access); Internet Archive copies of ERCOT report files (request declined by the permission check). A public GitHub project (`nks1216/energy`) holds copies of ERCOT's real-time files for 2021-2025; not downloaded.
- **Correction:** the earlier note said EIA had no Houston or hourly prices. That covered only EIA's ICE page. This separate portal had both.
- The frozen design is unchanged, and Part B has not been run.
- **Henry Hub monthly price:** EIA file `RNGWHHDm.xls` downloaded to `data/raw/eia/`. Not yet read or checked: the old Excel format needs an extra Python package, which is not installed.

---

## 2026-12-15: Data rule and Part B amendment

- **Project rule (user):** use only data we can find online ourselves straight away. If a site refuses automated access, the user tries it; if neither of us can open it, look for another source. Bloomberg did not have the ERCOT series.
- **Part B amended and re-frozen before any result:** `docs/wholesale_design.md`, Amendment 1. Houston day-ahead prices 2012-2026; North Hub and the futures rival dropped. A quick search found no free source of ERCOT futures settlements.
- **Gas price:** Henry Hub monthly from FRED (MHHNGSP, an EIA series), `data/raw/eia/fred_MHHNGSP.csv`. The EIA Excel file is no longer needed.
- **Pricing stage, later:** CME settlement data are no longer expected. Prices will come from burn analysis on public weather records, with a stated range of markups.

---

## 2026-12-15: Part B results (Houston day-ahead, Amendment 1)

`scripts/18_wholesale_contest.py`; outputs in `results/wholesale/` (main, predictions, loyo, candidates). Prices OBSERVED (third party); 1 MW load hypothetical. 172 months from 2012-01 to 2026-04, none missing. Train 2012-2018 (35 summer, 35 winter months); test 2019 to 2026-04 (35 summer, 38 winter).

- **Loader detail:** on autumn clock-change days the file crosses two price rows with two ancillary-service rows. Duplicates are therefore judged on date, hour and price only. This is how rule 7 of the amendment was applied.

### Headline: weather contracts help, but only a little
| Test (Houston, 1 MW) | VR | 90 % interval | Monthly SD of surprise cost |
|---|---|---|---|
| Summer, CDD | 0.072 | 0.057 to 0.159 | $32,780 -> $31,581 |
| Winter, HDD, with Feb 2021 | 0.013 | 0.012 to 0.269 | $159,532 -> $158,473 |
| Winter, HDD, without Feb 2021 | 0.193 | 0.055 to 0.316 | $8,531 -> $7,663 |
| Year-round, with Feb 2021 | 0.015 | 0.012 to 0.161 | $116,671 -> $115,805 |

- **No row is "useful"** (VR of at least 0.5 with a lower limit above 0.25).
- **Predictions:**
  - B1 (summer CDD lowers risk): supported at Houston.
  - B2 (SD reduction above $23): supported; $1,199 a month per MW, about 50 times Part A's figure, because price risk covers the whole load.
  - B5 (winter benefit depends on Feb 2021): not supported. Winter HDD helps more *without* that month (0.19) than with it (0.01): the storm is far too large for a degree-day contract to offset.
  - B3 and B4 were not run (no futures data).
- **Leave one test year out (summer):** VR stays between 0.061 and 0.115.

### Caveat found after the run (EXPLORATORY diagnostic)
- One month dominates each season's unhedged surprise: **August 2023 is 65 %** of summer's sum of squares (the hedge removes $5k of a $172k surprise) and **February 2021 is 99.7 %** of winter's.
- The iid and block bootstrap intervals are therefore unreliable: the point estimate sits next to the lower limit. B1's "lower limit above zero" should be read with this in mind. Leaving out 2023 gives a VR of 0.115, so the small positive effect does not rest on that month.

### Secondary variants (pre-declared)
- **S1** (real-time EIA prices, 2020 to 2025-02, day-ahead coefficients): summer 0.101; winter without Feb 2021 0.292.
- **S2** (Dallas and Houston average index): summer 0.167 [0.133, 0.381]; winter without Feb 2021 0.227.
- **S3** (CDD call above normal + 0.5 SD): -0.013, no help.
- **S4** (yearly re-estimation): summer 0.242 [0.070, 0.355]; winter unstable (-0.72 without Feb 2021).
- **S5** (full candidate list, summer):
  - The training choice and the LASSO basket are both the longest run of hot days (35.6 C): test VR 0.204 [0.158, 0.347].
  - Highest test value: CDD on daily maximum, 0.390 [0.204, 0.442]. Not claimed: picked by looking at test results.

### Interpretation
- At wholesale prices, weather does move the cost of the whole load, and summer weather contracts remove a small but consistent share of it: about 7 % with CDD, up to 20 % with heat-run indices.
- Most risk comes from rare price spikes (scarcity events) that degree days do not capture.
- Limits:
  - One hub and day-ahead prices from a third party, unchecked before 2020.
  - No futures comparison, so we cannot say whether a power future would do better (by arithmetic it would, for a constant load).
  - Results are before contract premium.

---

## 2026-12-15: Pricing stage design frozen

- `docs/pricing_design.md`, frozen before any price was computed. Detrended burn analysis on public NOAA records (30 years; Denver at least 20, as its record starts in 1994). Assumed risk loading of 0-0.30 index SDs. Predictions P1-P3.
- No exchange data are used (open-data rule), so the market risk premium is an assumed range.

### Pricing results (`scripts/19_pricing.py`, `results/pricing/`)
Loading ASSUMED; strikes from public NOAA records. Implementation note: months with any missing day are dropped, which is stricter than the design's 90 % rule.

**Expected cost at a loading of 0.10 SD (ex ante, per MW):**
| Case | Contracts per MW | Expected cost per year | Monthly SD removed | Cost ratio |
|---|---|---|---|---|
| ESIF, Denver CDD | 0.06 | $26 | $1 | 1.80 |
| Miami water-cooled, 0x noise | 0.18 | $193 | $24 | 0.68 |
| Miami water-cooled, 1x noise | 0.25 | $270 | none (SD rises) | n/a |
| Houston summer CDD | 1.36 | $704 | $1,199 | 0.12 |
| Houston winter HDD | 1.08 | $853 | $1,058 | 0.16 |

- **P1 supported:** the Texas summer cost ratio stays below 1 up to a loading of 0.30 (0.35 there).
- **P2 supported:** realised worst-10 %-months mean $83,310 -> $79,713 at a loading of 0.10.
- **P3 not supported, narrowly:** 2 of 9 cases at 1x noise have a ratio below 1. Denver air-cooled: 0.94, $25 of SD removed. Denver water-cooled with York tower: 0.91, $2.5 removed. Both are negligible in dollars.
- **Realised Texas summer:** the test summers were hotter than the trend-adjusted fair strike, so the hedge *earned* $615 a month on average even after loading. This is luck, not an expected gain. The mean also includes the difference between the two fitted baselines.
- **Texas winter, without February 2021:** after cost, the worst-month mean rises from $15,412 to $15,656, so the winter hedge does not lower the bad months.
- **Contract size:** ESIF would need about 16 MW of computing for one whole CME contract. Houston needs about 0.7 MW. Integer contracts are only practical in Texas.
- **Fair strike vs trailing 10-year mean (Houston summer):** 555 vs 540 CDD. The trend matters: a trailing-mean strike underprices warm months.

### Hedge sizes (`scripts/20_hedge_sizes.py`, `results/pricing/hedge_sizes.csv`; arithmetic, no new test)
- **Ideal CME contracts per MW:** ESIF 0.06; Miami water-cooled 0.18; Denver air-cooled 0.51; Houston summer 1.36; Houston winter 1.08.
- **Rounding to whole contracts** keeps the variance reduction at VR* x (2r - r^2), where r is the ratio of the position held to the ideal one. Loss is small once about two contracts are needed. Below about half a contract nothing can be held, and holding one contract when about 0.5 is ideal removes almost nothing.
- **Smallest facility that can hold one contract** (ideal at least 0.5): ESIF about 8 MW of computing; Miami water-cooled about 3 MW; Houston about 0.4 MW.

---

## 2026-12-18: Study 4 plan drafted (design only, nothing run)

- **Plan:** `docs/study4_plan.md`. A day-ahead-priced data centre (100 MW of IT, PUE 1.25, 60 % at wholesale prices; all ASSUMED) in a panel of power markets with CME weather cities. Three headline candidates: weather swaps (W), a gas futures strip (G), and both (G+W).
- **Split, fixed now:**
  - Discovery: all data up to 2021-12-31.
  - Confirmation: 2022 onward, run once, in Group A (New York, Chicago/ComEd, Northern Virginia/Dominion, PJM West, New England, Oregon/Mid-C).
  - Group B (Phoenix, Southern California, Bay Area, Dallas) is held in reserve for the fallback ladder.
  - Houston is discovery only, to 2021.
- **User decisions:**
  - The headline market is chosen by a frozen rule from discovery results.
  - The slides lead with whichever candidate passes; the paper names all three.
  - The pass bar is relaxed: VR above 0.05 with the lower 80 % limit above 0, stable in 3 of 5 leave-one-year-out runs, cost ratio below 1 at loading 0.10.
  - No multiple-testing correction. The user was told the false-pass chance across the three candidates is up to about 27 %.
  - Floor: a positive point estimate alone does not count.
- **Missing price data are not modelled and treated as observed.** Observed proxies are used instead (ICE PJM West for PJM zones before 2020).
- **Sources checked** (see the plan's section 4):
  - NYISO zonal day-ahead 2000–2026.
  - EIA portal archive copies 2020 to 2025-05-02 (PJM), 2025-06-25 (NYISO), 2025-04-15 (ISO-NE).
  - EIA ICE on-peak daily hubs.
  - NYMEX gas contracts 1–4 (EIA).
  - The CME list of 13 stations, from the CFTC filing text.
  - NOAA station files.
  - LBNL 2024 PUE figures.
  - Not usable or UNVERIFIED: PJM Data Miner 2 public export, INL C3 (Cloudflare), MISO history, CAISO OASIS before 2025.
- **Outcome data seen during source checks (disclosed):**
  - About 460 hours of PJM zone day-ahead prices for 1–22 January 2024, printed while checking the format;
  - one ICE row each for January 2019 and January 2024;
  - one NYISO day (2010-07-01).
  - None were compared with weather. The primary test is summer. Fallback rung 3 (winter) excludes PJM January 2024.

### Same day: Stage 1 started
- The user approved the new packages. LightGBM needs the OpenMP system library (libomp), which is not installed, so scikit-learn's `HistGradientBoostingRegressor` (the same method) is used instead. Added to requirements: scikit-learn, shap, xlrd, openpyxl.
- **Hold-out guard:** `src/wxhedge/holdout.py`, with tests. Price and gas rows dated 2022-01-01 or later are dropped unless `docs/study4_freeze.json` matches the current plan hash and `WXHEDGE_CONFIRM=1` is set.
- Discovery data acquisition delegated to two sub-agents (hourly power prices; ICE daily hubs, gas futures and NOAA weather), both bound by the guard.
- The EIA gas futures files hold the full history. The loader truncates them on read; rows from 2022 on are not inspected.

### Same day: Study 4 discovery choices fixed before any discovery result (`src/wxhedge/study4.py`)
- **Exposure:**
  - 75 MW bought at index prices (100 MW IT × PUE 1.25 × 60 %; ASSUMED).
  - Hourly markets: the full local calendar month; a month needs at least 99 % of its hours.
  - ICE markets: on-peak block (16 h × US business days); a month needs at least 90 % of business days priced.
- **Seasons:** W uses May–Sep. G and G+W use Jun–Sep, the months the May gas strip (contracts 1–4) covers.
- **Indices:**
  - Indices are computed at the home city; the I3 threshold is the 1991–2021 May–Sep 90th percentile of Tmax at each city.
  - Home cities: NYC → LGA; ComEd → ORD; Dominion → PHL (IAD as robustness); PJM West → PHL; Mass Hub → BOS; Mid-C → PDX; Palo Verde → LAS (PHX as robustness); SP15 → BUR; NP15 → SAC; Houston → IAH.
  - **Change from the plan:** I4 baskets use equal weights rather than load weights, because no open city load weights were fixed in advance. The baskets are: PJM = PHL, ORD, CVG; NY = LGA, PHL, BOS; NE = BOS, LGA; WEST = PDX, SAC, BUR, LAS; ERCOT = DFW, IAH.
- **I6 family:** Tmax degree-days above a base, counted only on days in runs of at least r days above that base. Base ∈ {85, 88, 90, 92, 95} °F, r ∈ {1, 2, 3}. The ML results (SHAP) motivate the family; (b, r) are picked by walk-forward VR in discovery.
- **Structures:** swap; calls at 0.5 and 1.0 training SD; call spread from 0.5 to 2.5 SD. Notional is constant or gas-scaled. Up to 3 hedge parameters.
- **PJM zones:** each zone's model is the PJM West ICE model scaled by κ, the ratio of the zone's mean all-hours summer cost to the hub's mean on-peak summer cost (2020–21). In discovery, the zones inherit PJM West's walk-forward score, evaluated with the zone's own home-city index.
- **Evaluation:**
  - Walk-forward by year, expanding window. Test years start once at least 15 season months of training exist, and no earlier than 2008.
  - Pooled VR = 1 − Σ within-market centred SS (hedged) / Σ (unhedged).
  - The 80 % interval comes from 2,000 bootstrap resamples of (market, year) blocks.
- **W selection:** the specification with the highest pooled Group A walk-forward lower 80 % limit across the long-history Group A markets (NYC, PJM West, Mass Hub, Mid-C), applied to every market.

### Same day: gas data limit found during Stage 1 (decided before any discovery result)
- EIA's NYMEX futures files (RNGC1–4) say "Latest Data for 4/5/2024". There are no open futures settlements after April 2024; the date was read from file metadata, not from any price row.
- **Decision:**
  - W's month-start gas control becomes the previous month's Henry Hub spot average (FRED MHHNGSP, the Study 3 convention), available to 2026. The futures-based control stays a discovery robustness check.
  - G and G+W are confirmed on the summers of 2022 and 2023 only. No spot proxy is used for the budget strip, because a strike from spot on 1 May is not a tradable price.
- **ICE coverage (sub-agent report):**
  - PJM West, Mid-C and Palo Verde are complete from 2002.
  - Mass Hub is below 90 % in 2003–05, 2018, 2020 and 2021. SP15 breaks in 2009-04 (zone to hub).
  - NP15, Indiana and ERCOT North are sparse. NP15 is weak for Group B.
  - Weekend packages are flagged. The hub-label continuity of PJM West before 2005 is UNVERIFIED.
- **Gas futures:** contract 1 starts in 1994; the expiry calendar is approximated (Good Friday added). January 2011 is likely priced one trading day early.

### Same day: Stage 1 power data and Gate A
- **Power sub-agent:**
  - NYISO MIS 2001-01 to 2021-12: 252 of 252 months complete. It matches the EIA copy exactly at lag 0 (10,609 hours).
  - EIA archive copies for 2020 start only in September or October 2020 (PJM day-ahead from 2020-09-05), so the PJM zones have **one** discovery summer (2021). κ for ComEd and Dominion therefore rests on 2021.
- **Gate A** (at least 95 % of discovery summer months complete; summer months with a usable cost):
  - NYC 105 of 105, PJM West 105 of 105, Mid-C 101 of 105 (96 %), ComEd and Dominion 5 of 5 in 2021: **pass**.
  - **Mass Hub 82 of 105 (78 %): fail.**
  - Applying the pre-stated gate, Mass Hub is dropped from Group A (no confirmation run) and from the W selection set. It stays as discovery evidence only.
  - A first discovery pass had already run with Mass Hub in the selection set. Its results were seen: the top W specification was I4-swap-gas, pooled walk-forward VR 0.37 [0.21, 0.46] over NYC, PJM West, Mass Hub and Mid-C. Selection is now rerun without Mass Hub. The change follows the gate rule and would be made whichever way it moved the result.
- **ML first pass (seen, discovery):** walk-forward R² of the daily heat-rate surprise, 2010–2021. The gradient-boosted trees beat the linear model and CDD alone in every year. The SHAP heat profile is flat below 80 °F and rises steeply above 85 °F, which supports convex and basket indices.

### Same day: discovery complete; frozen choices
See the "Freeze record" section in `docs/study4_plan.md`: W = I4-swap-gas; I6 = (95 °F, runs of 2 or more); flagship = ComEd (tie with Dominion, broken for realism); κ values; Gate B not met (power 52–78 %); confirmation goes ahead with the fallbacks in reserve.

**Other discovery markets, same W spec:**
- Mass Hub 0.43, Houston 0.13, Palo Verde 0.07, SP15 0.10.
- NP15: no usable test years.
- Mid-C alone: 0.08 (−0.06 to 0.21). Hydro-driven, as expected.

---

## 2026-12-18: Study 4 confirmation (single run, after freeze 92101e7)

- **Data:** confirmation data were downloaded only after the freeze.
  - NYISO: 59 monthly zips, 2022-01 to 2026-11.
  - EIA archive copies of PJM zones: 2022–2025.
  - ICE: 2022–2025 final files and the current 2026 file.
  - Summer months passing the completeness rules: NYC 25; ComEd and Dominion 11 each (July 2022 and July–September 2023 missing in the archive copies; 2025 and later absent); PJM West 21; Mid-C 12.
  - The gas strip exists for 2022–2023 only.
- **Results** (`results/study4/confirm_results.csv`), pooled Group A, 80 % interval:
  - **G+W:** VR 0.390 (0.183–0.594). Leave-one-year-out 0.093 and 0.332. Cost ratio 0.16. **PASS, strong tier, headline.**
  - **W:** VR 0.154 (0.087–0.225). Leave-one-year-out 0.06–0.22, all 5 positive. Cost ratio 0.36. **PASS.** Single summers: 0.48, 0.06, −0.18, 0.34, −0.11 (2022–2026).
  - **G:** VR 0.035 (−0.28 to 0.32). **FAIL.**
  - **Flagship, Chicago:** G+W 0.84 (0.67–0.93, 4 months); W 0.28 (0.02–0.45, 11 months). The flagship stability rule fails for lack of months; the pass comes from the pooled panel.
  - **By market:** G+W works in PJM (0.60–0.84) but not in NYC (−0.24) or Mid-C (−0.19). W is positive in NYC, ComEd, Dominion and PJM West, and about 0 in Mid-C.
  - **Leave one market out:** G+W 0.22–0.55; W 0.13–0.18.
- **Dollars, 100 MW facility (75 MW at index), G+W:**
  - SD of the monthly overrun: $0.77M → $0.57M.
  - Mean of the worst 10 % of months after cost: $2.44M → $1.94M.
  - Expected cost about $122k a year.
  - The weather leg needs about 3.6–4.1 CME contracts per MW in the Eastern markets.
- **Robustness entry that should be ignored:** the Dulles check for Dominion is uninformative, because I4 uses the basket cities, not the home station. It gives the same 0.220.
- **Write-up:** `docs/study4_results.md`, including the slide outline.

## 2026-12-20: correction, Study 4 contract sizes

- **Error:** `confirm_contract_sizes.csv` (script 27) held the weather-swap-alone (W) position only. The paper, `docs/study4_results.md` and the deck presented those figures (3.6–4.1 CME contracts per MW in the East; about 270–310 a month for 100 MW) as the weather leg of the G+W headline hedge.
- **Fix:** script 27 now reads the positions actually held in the confirmation (h × gas price, from the residual files of script 26) for both candidates.
  - G+W weather leg: 4.9–5.5 contracts per MW in the East (PJM West 2.4, Mid-C 1.0); about 370–410 a month for 100 MW.
  - W: 3.6–4.1, unchanged.
  - The G+W leg is larger because it is sized on the May strip price (about $5–6), not the month-start spot price.
- **Gas leg** (frozen fits, reported for the first time): 34–48 NYMEX contracts for each of June–September in the East.
- **Unaffected:** variance reductions, dollar figures and cost ratios. They were computed from the actual positions; only the reported contract counts were mislabelled.
