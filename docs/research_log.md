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
