# Chiller-Site Comparison: Simulation Design

**Status: DRAFT, 2026-12-12.** To be frozen (dated, committed) before any index-versus-cost result is computed for these sites. After that, changes are logged with reasons and the original specification is still reported.

## 1. Questions
1. In a facility whose cooling does respond to weather, how much monthly cost risk can an airport-settled weather index remove out of sample?
2. Does a wet-bulb index or a basket beat CDD, and does that depend on the plant type and climate?
3. Is the risk removed large enough in dollars to be worth hedging?

Question 3 is separate from 1 and 2 on purpose: a hedge can be statistically effective and financially trivial.

## 2. What we already know from a sizing check (no index or hedge involved)
Compressor only, water-cooled plant of section 4, 1 MW constant IT load, fixed tariff energy price. **SIMULATED**, rough: no tower fans, pumps, demand charge, economiser or detrending.

| | Denver (1996-2026) | Miami (2016-2025) |
|---|---|---|
| Mean compressor power per MW of IT | 107 kW | 130 kW |
| SD of monthly anomaly | 0.5 kW | 2.6 kW |
| SD of monthly energy cost per MW of IT | about $16 | about $100 |
| Energy bill for the 1 MW of IT itself, per month | about $32,900 | about $38,700 |

- Miami's weather-driven cost is about six times Denver's, so question 2 should be answerable there.
- It is still only **about 0.3 % of the IT energy bill**. On a fixed tariff, chiller weather risk is likely to be hedgeable but small.
- The larger exposure is probably the electricity *price* when a facility buys at wholesale-indexed rates, because then heat moves the cost of the whole load. Part B tests this.

## 3. Part A: simulated plants on a fixed tariff
Four cases: two climates x two plants. The same plant is used at both sites, so differences come from climate.

| | Water-cooled chiller + tower | Air-cooled chiller |
|---|---|---|
| Denver | A1 | A2 |
| Miami | A3 | A4 |

### Predictions (recorded in advance; each can fail)
- **H1:** A3 (Miami, water-cooled): the best wet-bulb index beats CDD out of sample.
- **H2:** A2 and A4 (air-cooled): wet-bulb indices do *not* beat dry-bulb indices, because the condenser sees dry-bulb temperature.
- **H3:** A1 and A3: the LASSO basket beats CDD.
- **H4:** effectiveness is higher in Miami than in Denver for the water-cooled plant.

## 4. Plant model
Hourly, steady state. Every output is **SIMULATED**; inputs are tagged as below.

| Component | Specification | Tag and source |
|---|---|---|
| Chiller equations | `P = Q_avail/COP_ref x EIRFT x EIRFPLR x cycling`; `Q_avail = Q_ref x CAPFT`; condenser variable is *entering* water temperature | EnergyPlus Engineering Reference (read through a summary; confirm against the text before freezing) |
| Water-cooled chiller | `Carrier 19XR 1407kW/6.04COP/VSD` | EnergyPlus v24.1 `datasets/Chillers.idf`. Selection rule: centrifugal, variable speed, valid to >= 29 C condenser water and >= 10 C chilled water. Exactly one of 162 entries qualifies |
| Curve validity | Condenser water 12.78-32.22 C, chilled water 4.44-10 C, part load 0.20-1.04. Inputs are clamped to this range, and the share of clamped hours is reported | Same dataset |
| Chilled water supply | 10 C (top of the curve's valid range) | ASSUMED. DOE guide recommends 55 F (12.8 C) or higher, which this curve cannot represent |
| Tower approach | 6 F (3.3 C) to wet-bulb | ASSUMED; midpoint of the 5-7 F in the DOE/NREL *Best Practices Guide for Energy-Efficient Data Center Design* (2024) |
| Tower robustness | YorkCalc variable approach | EnergyPlus Engineering Reference, 27 coefficients |
| Waterside economiser | Off in the primary case; on as a variant at both sites | DOE guide: best suited where wet-bulb is < 55 F for >= 3,000 h/yr |
| Air-cooled chiller | **OPEN:** the EnergyPlus file has no air-cooled entry; need published DOE-2 / COMNET air-cooled curves | To source before freezing |
| Pumps, tower fan, room fans | **OPEN:** need citable values. DOE guide gives 0.75 W/cfm as "good" airflow efficiency | To source before freezing |

**Plausibility check, not a tuning target:** total cooling-plant efficiency should fall near the DOE guide's benchmarks (0.8 kW/ton good practice, 0.6 better).

## 5. Avoiding a built-in answer
A simulated cost is a formula of weather, so an index on the same weather would hedge it almost perfectly by construction. Two sources of real-world mismatch are therefore required:

1. **Geographical basis risk, from observed data.** The plant runs on a *different* station from the one that settles the contract.
   - Miami: plant at Kendall-Tamiami Executive (WBAN 12888) or Opa-locka (12882); settlement at Miami Intl (12839).
   - Denver: plant at Centennial (93067) or Rocky Mountain Metro (03065); settlement at Denver Intl (03017).
   - The non-settlement stations start in 2006 in NOAA's station list; their hourly coverage is still to be checked.
2. **Operational noise, calibrated to ESIF.** Residuals of ESIF's observed overhead (R1 training window, after season and IT) are expressed as a fraction of mean overhead and resampled in blocks.
   - ESIF is a different cooling design, so this transfer is ASSUMED.
   - Report results at 0x, 0.5x, 1x and 2x noise. The 0x case is an upper bound, never the headline.

**IT load:** ESIF's observed hourly profile shape, normalised to a 1 MW mean within each operating regime and resampled in blocks. It is treated as known in advance, as in the ESIF analysis.

## 6. Evaluation
- **Contracts, candidates and selection** follow `docs/index_candidates.md`: A01 stays at 65 F; LASSO basket; all candidates reported.
- **Parameter grids:** the ESIF grids are Denver-specific, so each site uses the 50th, 60th, 70th, 80th and 90th percentile of its own training-period daily or hourly distribution.
- **Known-in-advance level (strike):** trailing 10-year calendar-month mean, for cost and for index, so a predictable warming trend is not counted as hedgeable risk.
- **Split:** train 2006-2017, test 2018-2025, subject to the station coverage check. Denver 2013 is missing from the daily settlement record and is excluded.
- **Measures:**
  - Test variance reduction with 90 % bootstrap interval; paired comparison with CDD.
  - Dollars per MW per month, and as a share of both cooling cost and total electricity bill.
  - Net of a risk loading and spread once pricing is done.
- **Meaning of "useful":** test variance reduction >= 50 % with the lower 90 % limit above 25 %. This threshold is our own choice. Dollar size is reported next to it and not folded in.
- **Tariffs:** Denver as for ESIF. Miami: FPL GSLD-2, October 2026 insert: demand $15.23/kW plus adders, energy 1.895 + environmental 0.241 + fuel 3.165 = 5.30 cents/kWh. ASSUMED; column mapping to be confirmed against the approved tariff sheet.

## 7. Part B (proposed): wholesale-indexed power in Texas
- **Exposure:** electricity cost of a constant 1 MW load at ERCOT hub prices. Prices are **OBSERVED**; only the facility is hypothetical.
- **Sites:** Houston and Dallas.
- **Why it may matter more:** heat raises the price paid on the whole load, not just the cooling share.
- **Why it may fail:**
  - Price spikes also come from outages, low wind and winter storms. February 2021 alone may dominate the variance, so results are reported with and without it.
  - Electricity futures are the natural hedge for price risk. Weather contracts must be compared with them, not only with no hedge.
- **Needs:** ERCOT "Historical RTM/DAM Load Zone and Hub Prices" files. ERCOT refuses automated access (HTTP 403), so these must be downloaded manually.

## 8. Contract availability
CME's May 2023 filing with the CFTC for the Boston, Burbank, Houston and Philadelphia listing gives the settlement stations for its US cities. Dallas-Fort Worth (03927) and Houston Intercontinental (12960) are on the list. **Neither Denver nor Miami is**, so contracts there would be over the counter, with higher cost. Current listings are to be confirmed from the Bloomberg data.

## 9. Limits to state in any write-up
- Part A is a simulation: it shows what hedging could achieve for a plausible plant, not what a real facility achieved.
- Steady-state model; no equipment faults, staging or operator behaviour beyond the resampled noise.
- Fixed tariffs in Part A remove price risk by design.
- Two climates and one chiller model do not represent all data centres.

## Sources
- EnergyPlus v24.1 `Chillers.idf`: https://github.com/NREL/EnergyPlus/blob/v24.1.0/datasets/Chillers.idf
- EnergyPlus Engineering Reference: https://bigladdersoftware.com/epx/docs/24-1/engineering-reference/
- DOE/NREL Best Practices Guide (July 2024): https://www.energy.gov/sites/default/files/2024-07/best-practice-guide-data-center-design.pdf
- FPL business rates, October 2026: https://www.fpl.com/content/dam/fplgp/us/en/rates/pdf/business-rates-oct2026.pdf
- CME filing with the CFTC: https://cftc.gov/filings/ptc/ptc0504231542.pdf
