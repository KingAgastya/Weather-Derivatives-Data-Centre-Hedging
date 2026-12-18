# Study 4 Plan: Weather Hedges for a Data Centre Buying Power at Wholesale Prices

**Status:** design draft, 2026-12-18. Nothing here has been run. The design is frozen (with a hash recorded in `docs/research_log.md`) after the discovery phase, before any confirmation data are opened.

**Labels.** ASSUMED marks a chosen value. UNVERIFIED marks a source or fact not yet opened and checked. Observed inputs (prices, weather, gas futures) are real data.

---

## 1. Executive summary

1. A 100 MW (ASSUMED) data centre that buys part of its power at day-ahead wholesale prices carries a large summer bill risk. Heat drives part of it, gas prices drive part, and grid events drive the rest.
2. The study tests three hedges, all fixed before the test data are opened:
   - **W:** weather swaps on CME degree-day or heat indices;
   - **G:** a gas futures strip;
   - **G+W:** both together.
3. **Discovery** covers everything up to 2021, across ten power markets and CME weather cities. Machine learning there is used to design a better contractible heat index. **Confirmation** runs once, on 2022–2026 data in six data-centre markets, chosen in advance, whose later years nobody has looked at.
4. The headline is the strongest hedge that passes the pre-set bar in confirmation. It is stated for the flagship market, which is picked by a rule from the discovery results.
5. **Expected result** (rough judgement before any data, not a forecast):
   - G+W is likely to cut summer budget risk substantially, with weather adding a clear share on top of gas.
   - W alone is likely to reach 10–30 % variance reduction in the less spiky Eastern markets.
   - The width of the uncertainty is set mainly by having only 3–5 untouched summers per market.

---

## 2. Options assessed

Scores are 1 (poor) to 5 (strong). Source checks were made on 2026-12-18.

| # | Direction | Feasibility evidence | Effect | Power | Realism | Data | Decision |
|---|---|---|---|---|---|---|---|
| 1 | Wholesale-priced load in data-centre markets, as a panel | Prices: NYISO 2000–2026 (direct archive); EIA archive copies 2020–2025 for PJM, NYISO, ISO-NE, ERCOT, CAISO; EIA ICE daily on-peak hubs from 2014 or earlier to 2026. Weather: CME weather cities on the CFTC filing. Details in the market table below. | 4 | 4 | 4 | 4 | **Chosen.** This is the core of the study. |
| 2 | Whole bill of a wholesale-exposed facility | Built into the exposure (section 5). Price moves the cost of the whole load, not just the cooling share. | 5 | n/a | 4 | 5 | **Chosen.** |
| 3 | Weekly or daily settlement | CME lists no weekly weather contracts (none in the CFTC filing). OTC weekly swaps are plausible but UNVERIFIED. Daily data give many more observations. | 3 | 5 | 2 | 5 | Daily data used for **discovery and ML only**. Weekly swaps are fallback rung 1. |
| 4 | Tail objectives (CVaR, call options) | Same data. Fits markets where spikes dominate. | 3 | 2 | 4 | 5 | **Secondary** measure and fallback rung 2. |
| 5 | Better-matched indices | Built from NOAA daily records. The Houston leads (heat runs, degree days on daily maximum) are tested only on new markets and years. | 4 | 4 | 3 | 5 | **Chosen:** at most six pre-registered indices (section 6). |
| 6 | Second real data centre with measured power | INL "C3 Datacenter Hourly Power Usage" (Idaho Falls, hourly, Jul 2020–Jan 2026 according to its catalogue listing) is behind a Cloudflare check and is UNVERIFIED. No other long, open, facility-level series was found besides ESIF (already used). | 1 | 1 | 3 | 1 | **Load-shape sensitivity only.** Weather-to-load effects are second-order once price risk is in. |
| 7 | Joint price and weather hedge | No open power forwards were found (as before). NYMEX Henry Hub futures, contracts 1–4 daily, are open from EIA (`RNGC1d`–`RNGC4d.xls`, HTTP 200). | 5 | 4 | 5 | 4 | **Chosen,** using gas futures as the open, tradable price hedge (candidates G and G+W). |
| 8 | Other: a hydro index (snowpack, precipitation) for Mid-C | Mid-C prices depend on hydro. No listed contract; an OTC precipitation index would be new. | 3 | 2 | 2 | 4 | Rejected for the headline. Noted for discussion. |

### Market-by-market check (direction 1)

| Market (price) | Open prices, years | Settlement city (CME unless noted) | Distance from data-centre cluster | Wholesale exposure realistic? | Role |
|---|---|---|---|---|---|
| **New York** (NYISO zone N.Y.C., day-ahead hourly) | 2000-01 to 2026 (monthly zips, HTTP 200 for 2000-01, 2005-01, 2010-07, 2025-07) | New York LaGuardia (WBAN 14732) | In zone | Yes: New York has retail choice | Group A |
| **Chicago** (PJM ComEd zone, day-ahead hourly) | 2020-01 to 2025-05-02 (EIA archive copy). Later months via PJM Data Miner 2 UI, UNVERIFIED | Chicago O'Hare (94846) | In zone | Yes: Illinois has retail choice | Group A |
| **Northern Virginia** (PJM Dominion zone, day-ahead hourly) | Same as ComEd | Philadelphia (13739), about 220 km; Dulles (93738) as an OTC index | About 220 km to Philadelphia | Scenario: Dominion is a regulated utility | Group A |
| **PJM West** (ICE next-day on-peak, daily) | 2014–2026 checked (199–250 trading days a year); earlier years in EIA's historical zip, start UNVERIFIED | Basket: Philadelphia, Chicago, Cincinnati (93814) | Regional | Proxy for PJM-wide price | Group A; discovery proxy for PJM zones before 2020 |
| **New England** (ICE Mass Hub on-peak daily; EIA ISO-NE hourly 2020 to 2025-04-15) | As PJM West / EIA | Boston Logan (14739) | Regional | Yes: retail choice | Group A |
| **Oregon** (ICE Mid-C on-peak daily) | As PJM West | Portland (24229) | About 30 km to Hillsboro | Scenario | Group A |
| **Phoenix** (ICE Palo Verde on-peak daily) | As PJM West | Las Vegas (23169), about 410 km; Phoenix Sky Harbor (23183) as OTC | 410 km to the CME city | Scenario: APS and SRP are regulated | Group B (reserve) |
| **Southern California** (ICE SP15 on-peak daily; EIA CAISO zones 2020–2025) | As PJM West | Burbank (23152) | Regional | Scenario: direct access is capped | Group B |
| **Northern California / Bay Area** (ICE NP15 on-peak daily) | As PJM West | Sacramento Executive (23232), about 135 km to Santa Clara | 135 km | Scenario | Group B |
| **Dallas** (ERCOT North, EIA archive day-ahead and real-time, 2020 to 2025-03) | 2020–2025 only | Dallas-Fort Worth (03927) | In zone | Yes | Group B: semi-fresh, because Houston (seen) moves with it |
| **Houston** (ERCOT Houston Hub day-ahead, Hugging Face copy) | 2012–2026 | Houston (12960) | In zone | Yes | Discovery only, to 2021. Fully seen in Study 3. |
| MISO (Indiana, Minnesota) | Recent daily files only; history needs an API key; ICE Indiana Hub is sparse | — | — | — | Dropped |
| SPP | EIA archive 2020–2025 | No nearby CME city | — | — | Dropped |

---

## 3. Research questions and hypotheses

Variance reduction (VR) is the share of the variance of the unhedged cost series removed by the hedge, measured on the test months. These are the effect sizes expected before any data, with the reasoning from the four conditions found earlier.

| ID | Question | Direction | Expected size | Reasoning |
|---|---|---|---|---|
| **H-W** | Does a weather swap cut the month-ahead cost surprise in summer (May–Sep)? | VR > 0 | 10–30 % in New York, PJM and New England; lower in the West | (1) Weather moves the price of the whole load, so the exposure is large. (2) The cooling plant no longer matters, because price follows regional demand, and regional demand follows regional heat. (3) Regional heat tracks a nearby CME city closely. (4) These markets have capacity markets and lower price caps than ERCOT, so rare spikes should dominate less than in Houston. Houston's 7 % (CDD) to 20 % (heat runs) is the floor case. |
| **H-G** | Does a gas futures strip, bought on the first trading day of May, cut the June–September budget overrun? | VR > 0 | Large, because gas sets the price level in gas-marginal markets | The power price is roughly a heat rate times the gas price. Changes in the gas level between May and delivery feed straight through. |
| **H-GW** | Do gas futures plus weather swaps together beat gas alone on the same budget risk? | VR(G+W) > VR(G) | Weather adds 5–20 points | Heat and gas surprises are only loosely related in summer, so their contributions mostly add. |
| H-I | Does the best pre-registered heat index (I2–I6) beat standard CDD (I1)? | ΔVR > 0 | 5–15 points | Prices respond to heat in a convex way: hot days and heat runs matter more than average heat. |
| H-P | Is the hedge worth its cost? | Cost ratio < 1 | 0.1–0.5 at loading 0.10 | Houston summer was 0.12, and the exposure here is of similar size. |

H-W, H-G and H-GW are the three headline candidates (section 8). H-I and H-P are supporting results.

---

## 4. Data

Access date for all checks: 2026-12-18. Validation checks apply to every source unless stated:
- coverage of at least 99 % of hours (hourly series) or 90 % of trading days (ICE daily);
- duplicate hours on clock-change days handled as in Study 3;
- consistency between sources where they overlap;
- a provenance manifest (URL, retrieval time, SHA-256) written by `wxhedge.data.acquisition`.

| Source | URL | Coverage and frequency | Licence and terms | Known issues | Specific checks |
|---|---|---|---|---|---|
| NYISO day-ahead zonal LBMP | `http://mis.nyiso.com/public/csv/damlbmp/YYYYMM01damlbmp_zone_csv.zip` | 2000-01 to present, hourly, 15 zones (opened: 2010-07) | Public posting; terms UNVERIFIED; not redistributed | Clock-change hours | Zone N.Y.C. present every month; overlap with the EIA copy 2020–2025 |
| EIA Wholesale Markets portal, Internet Archive copies | `https://web.archive.org/web/<ts>id_/https://www.eia.gov/electricity/wholesalemarkets/csv/<iso>_lmp_da_hr_zones_<year>.csv` | 2020-01 to 2025-05-02 (PJM), 2025-06-25 (NYISO), 2025-04-15 (ISO-NE hubs), 2025-03 (ERCOT); hourly day-ahead and real-time | US government data; EIA calls it preliminary | Withdrawn portal; some gaps (ERCOT August 2023 missing in day-ahead) | PJM zone columns (Dominion, ComEd, AEP and others) confirmed in the 2024 file; check gaps per month |
| PJM Data Miner 2, feed `da_hrl_lmps` (web UI) | `https://dataminer2.pjm.com/feed/da_hrl_lmps` | Fills PJM after 2025-05. Retention window and public export without login are UNVERIFIED (PJM says Data Miner gives "members and non-members" access; the API needs an account) | Internal use only; no redistribution without PJM membership (Data Miner 2 page) | Rate limit of 6 connections a minute for non-members | The researcher tries one manual export (section 16) |
| EIA ICE next-day on-peak daily prices | `https://www.eia.gov/electricity/wholesale/xls/archive/ice_electric-YYYYfinal.xlsx`; `.../ice_electric-historical.zip` (per-hub files to 2013) | Mid-C, Palo Verde, PJM West, Mass Hub, SP15, NP15: 199–250 trading days a year (2019, 2024 checked). Start year of the historical zip UNVERIFIED | ICE data republished by EIA; not redistributed | On-peak block only (16 hours on weekdays); Indiana Hub and ERCOT North are sparse | Days per month; on-peak price against the EIA hourly hub average where both exist (2020–2025) |
| NOAA GHCN-Daily | `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<station>.csv` | Daily Tmax and Tmin. Files present (HTTP 200) for all 13 CME stations plus Dulles, Reagan and Phoenix | US government, public | Missing days | Months with any missing day are not settled (Study 1–3 rule) |
| NOAA GHCNh hourly | `https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/access/by-station/GHCNh_<station>_por.psv` | Hourly temperature and dew point (used in Studies 1–3) | Public | Coverage varies | At least 20 hours a day for daily features |
| NYMEX Henry Hub futures, contracts 1–4 (EIA) | `https://www.eia.gov/dnav/ng/hist_xls/RNGC1d.xls` to `RNGC4d.xls` | Daily settlements from 1993-12 or 1994-01 (contract-dependent). The file metadata says "Latest Data for 4/5/2024": no gas futures after April 2024 from this source | US government | Roll dates | Rebuild each contract month's price path at fixed dates |
| Henry Hub spot (FRED MHHNGSP) | `https://fred.stlouisfed.org/graph/fredgraph.csv?id=MHHNGSP` | Monthly, already in `data/raw/eia/` | Public | — | Robustness only |
| CME weather contract specification | CFTC filing `https://cftc.gov/filings/ptc/ptc0504231542.pdf` (rule 403, text extracted) | 13 US stations; $20 per index point; monthly and seasonal-strip CDD and HDD | Public filing | Contract listings can change | Recheck the listing before the talk |
| ESIF hourly power (third party) | Study 1 source (`docs/data_sources.md`) | 2016–2022, hourly | No licence; not redistributed | — | Load-shape sensitivity only |
| LBNL, *2024 United States Data Center Energy Usage Report* (Shehabi et al., December 2024) | https://escholarship.org/uc/item/32d6m0d1 (DOI 10.71468/P1WC7Q); text read from the LBNL-hosted copy, https://eta-publications.lbl.gov/sites/default/files/2024-12/us_data_center_energy_usage_report_lbnl-2001637.pdf (that copy is marked "embargoed", so cite the eScholarship version) | US data centres used 176 TWh in 2023 (4.4 % of US electricity) and 325–580 TWh projected for 2028; PUE figures as quoted in section 5 | US government-funded report | Fleet averages, not site figures | Used only for the PUE range |
| INL C3 data centre hourly power | `https://nrds.inl.gov/dataset/c3_datacenter_hourly_power_usage` | Hourly, Jul 2020–Jan 2026 per the listing; UNVERIFIED | UNVERIFIED | Cloudflare check blocks automated access; the researcher tries it in a browser | Load-shape sensitivity if obtained |

---

## 5. Exposure definition

**The facility (base case, all ASSUMED):**
- 100 MW of IT load running flat, 24 hours a day. Data centres run close to flat; the ESIF profile scaled up is a sensitivity case.
- PUE (total facility power divided by IT power) of 1.25, so 125 MW drawn from the grid. The basis is the 2024 LBNL report: "the average PUE across hyperscale and colocation data centers is under 1.4" in 2023, and "by 2028, the average PUE falls to between 1.15 and 1.35".
- 60 % of the energy bought at the day-ahead price for its zone or hub (an index or LMP pass-through retail contract, available in retail-choice states). The other 40 % is bought at a fixed price.

**Monthly cost of the index-priced share, market m, month t:**

  C(m,t) = sum over hours h of [ 0.60 × 125 MW × P(m,h) ]

In ICE-only markets, the sum covers the on-peak hours in the data.

The fixed-price share has no variance, so VR is the same whatever the wholesale share. Only the dollar figures scale. Dollar results are given for the 100 MW facility and per MW of index-priced load.

**Two risk horizons:**

1. **Month-ahead surprise (used by W).**
   - Baseline at month start: B(m,t) = μ(m, calendar month) + β(m) × G(t). Here G(t) is the previous month's average Henry Hub spot price (FRED MHHNGSP, as in Study 3), known before the month starts. EIA's NYMEX futures files end in April 2024, so the futures final settlement is used only as a discovery robustness check.
   - Surprise: S(m,t) = C(m,t) − B(m,t). This isolates the part of the bill a weather contract can address.
2. **Budget horizon (used by G and G+W).**
   - On the first trading day of May, the operator fixes a June–September budget from the gas futures strip on that day. Contracts 1–4 cover exactly June to September.
   - Budget: Bud(m,t) = μ(m, calendar month) + β(m) × F(t | May).
   - Overrun: R(m,t) = C(m,t) − Bud(m,t). This is what a finance team reports against.

**Why this is realistic.** Large customers in retail-choice states (New York, Illinois, New England, Texas, parts of PJM) can buy index-priced power. Operators budget months ahead and hedge fuel-driven price moves.

The two things that would most change a real decision:
- the wholesale share, which scales every dollar figure;
- in Northern Virginia, Phoenix, Oregon and California, the fact that most large customers buy from regulated utilities. In those markets the exposure is a scenario: the same facility on a wholesale contract.

---

## 6. Indices and contracts

**Pre-registered indices.** Each is computed per city (or basket) and per calendar month from NOAA daily records, using the CME convention T = (Tmax + Tmin)/2.

| ID | Index | Contract | Why |
|---|---|---|---|
| I1 | CDD, base 65 °F | **CME listed** (13 cities) | Benchmark |
| I2 | Degree days on daily maximum, base 90 °F | OTC | Afternoon peaks set peak prices. Lead from Houston, tested only on new markets and years |
| I3 | Heat-run days: days in runs of 3 or more with Tmax above the city's discovery-period 90th percentile | OTC | Sustained heat drains reserves. Lead from Houston, likewise |
| I4 | Load-weighted CME basket: PJM (Philadelphia, Chicago, Cincinnati), New England (Boston), New York (LGA) | **CME listed** (a basket of listed contracts) | Price follows demand across the whole grid region |
| I5 | High-base CDD, base 75 °F | OTC | Convex response: only hot days move price much |
| I6 | One learned index, designed from the ML results in discovery (section 7), written as a simple rule | OTC | Captures the shape the data show |

**Payoff structures**, each pre-registered for every index:
- linear swap;
- call with strike at the fair value plus k standard deviations (k chosen in discovery);
- call spread capped at a second strike.

**Notional.** Fixed at the start of each month, either a constant or gas-scaled (h × G(t)), chosen in discovery. A notional set from a price known at month start is contractible.

**Contract terms:**
- calendar month;
- settlement on GHCN-Daily final data;
- CME size of $20 per index point for listed cities;
- OTC indices assumed to settle the same way on the named NOAA station.

**Gas leg (G and G+W).** NYMEX Henry Hub futures, June to September contracts bought on the first trading day of May, held to final settlement. The size per market is fitted in discovery.

---

## 7. Model and estimation

**W, month-ahead:**

  S(m,t) = h(m) × N(t) × A(m,t) + e(m,t)

- A(m,t) is the index anomaly against its trailing 10-year mean for that calendar month (at least 7 years), as in Study 3.
- N(t) is 1, or G(t) if gas scaling is chosen.
- The hedged cost is S − h × N × A, with h frozen from discovery.

**G and G+W, budget horizon:**

  R(m,t) = k(m) × [F(t) − F(t | May)] + h(m) × N(t) × A(m,t) + e(m,t)

- F(t) is the final settlement of month t's gas contract.
- G alone sets h = 0.
- The weather increment is VR(G+W) − VR(G).

**Machine learning in discovery only.** Its job is to find the shape of the weather-price link and turn it into a contract, not to forecast.

1. Build a daily panel: market × day of the price surprise (daily cost minus its baseline). Features:
   - Tmax, Tmin, dew point and THI;
   - heat lags of 1–3 days and run length;
   - the number of CME cities in the region above 90 °F at once;
   - day of week and holidays.
2. Fit gradient-boosted trees (scikit-learn `HistGradientBoostingRegressor`, the same method as LightGBM, which needs a system library not installed here) with yearly walk-forward splits (train up to year y, validate on y+1). Never use random K-fold.
3. Read SHAP values and permutation importance. Write the main pattern as one rule, for example "degree hours above 92 °F at LGA on days in a heat run". That rule is I6.
4. Choose the payoff (swap, call or spread), strike and notional by minimising walk-forward hedged variance (CVaR as a check) on monthly sums.
5. Benchmark every ML-derived hedge against I1 CDD and a linear model on the same splits. It goes forward only if it beats both in the walk-forward results.

**Overfitting controls:**
- No more than 3 hedge parameters per market (h, and a strike or cap if used).
- Discovery has 8–21 summers per market (NYISO 21; ICE hubs at least 8; PJM zones 2), so PJM-zone ratios are shrunk toward the PJM West ICE estimate.
- All choices are logged in `docs/research_log.md` as they are made.

**Split** (fixed now):

| Phase | Data used | Markets |
|---|---|---|
| Discovery | Everything dated up to **2021-12-31** | All markets in section 2, including Group B, and Houston to 2021 |
| Confirmation, Group A (primary) | 2022-01 to the last complete month (G and G+W: summers 2022 and 2023 only, because the open gas futures end in April 2024). New York, PJM West, Mass Hub and Mid-C: summers 2022–2026. PJM zones: 2022–2024, plus 2025–2026 if the Data Miner 2 export works | New York, Chicago, Northern Virginia, PJM West, New England, Oregon |
| Reserve, Group B | 2022 onward, untouched by the main confirmation | Phoenix, Southern California, Bay Area, Dallas |

**Normals and trends.** Index anomalies use a trailing 10-year mean. Contract fair values use a detrended 30-year burn analysis (section 10).

**Hold-out guard.** A new loader function refuses any price row dated 2022 or later unless `docs/study4_freeze.json` exists. That file holds the SHA-256 of this design, the discovery choices and the code commit, and it is written before confirmation.

---

## 8. Success criteria and the headline claim

All thresholds are fixed now, before any confirmation data are opened.

| Criterion | Rule |
|---|---|
| **Positive result** | Test VR above 0.05, and the lower limit of the 80 % interval (bootstrap over market-year blocks, 2,000 resamples) above 0. This applies to the pooled Group A panel or to the flagship market. |
| **Stability** | VR above 0 in at least 3 of 5 leave-one-year-out runs |
| **Economic** | Cost ratio (expected monthly hedge cost ÷ monthly SD removed) below 1 at loading 0.10. The mean of the worst 10 % of months falls after cost. |
| **Practical** | One whole CME contract is worth holding at a facility of 20 MW or less |
| **Stronger tier** (wording only) | VR at least 0.25, lower 80 % limit above 0.10 |

**Three candidates:** W, G and G+W. Each is judged on its own against these criteria, and all three run once.
- The write-up leads with the one that passes. If several pass, the order is G+W, then W, then G.
- If only G passes, the talk reports that weather added nothing beyond gas.
- The paper says in one line that three pre-registered hedges were tested and which passed. The others go in the presenter's notes.

**Why these thresholds.** The bar is deliberately loose, so that any real, repeatable risk reduction counts as a result. The 80 % interval with three candidates gives up to about a 27 % chance that a hedge with no real effect passes; the VR and stability rules lower that somewhat. The cost-ratio rule ties a pass to money: a hedge whose expected cost is less than the risk it removes is one an operator would consider. Stating the tier reached keeps the slide wording in line with the number.

**Flagship rule.** The flagship is the Group A data-centre market (Northern Virginia, Chicago, New York, Oregon) with the highest lower 80 % VR limit in **discovery** walk-forward for the leading candidate. It is frozen with the design.

**Title-slide claim (template):**
> "A summer [index] swap on [city] weather, [with/without] a gas strip, cuts the summer power-bill risk of a 100 MW data centre in [market] by **X %** (Y–Z %), for about **$A a year**."

- **Chart:** monthly overrun before and after the hedge, confirmation summers only.
- X, Y, Z and A are placeholders until confirmation.

---

## 9. Power analysis

**Method now.** A Fisher-z approximation for the test that the hedge-cost correlation is above zero. A VR of v corresponds to a correlation of √v. The test is passed when the lower limit of the 80 % interval is above zero (one-sided 10 %).

| True VR | Flagship, 15 months (PJM zone, 3 summers) | Flagship, 25 months (5 summers) | Pooled Group A, effective 80 months |
|---|---|---|---|
| 0.10 | 44 % | 60 % | 94 % |
| 0.15 | 55 % | 74 % | 99 % |
| 0.20 | 65 % | 84 % | >99 % |
| 0.30 | 80 % | 95 % | >99 % |

The pooled panel meets the 80 % target at any effect of 0.10 or more. A single PJM-zone flagship needs a true VR near 0.30, or the extra 2025–2026 summers.

**Method before freezing.** A simulation in the style of `scripts/17_wholesale_power_check.py`, using:
- the discovery effect size;
- the number of confirmation months per market;
- the cross-market correlation of residuals measured in discovery;
- heavy-tailed noise resampled from discovery residuals.

**Gate:** at least 80 % power for the pooled primary test. If the flagship's power is below 80 %, the slide leads with the pooled result.

---

## 10. Pricing and cost

- **Weather legs:** detrended burn analysis, as in `scripts/19_pricing.py`. The fair strike is a linear trend through the 30 previous years of the index, evaluated at the contract year; σ is the SD of the detrended values. The price paid is the fair strike plus λσ.
- **Loading λ (ASSUMED):** 0, 0.05, **0.10 (central)**, 0.20 and 0.30. OTC indices (I2, I3, I5, I6 and non-CME cities) get an extra 0.05.
- **Gas leg (ASSUMED):** round-trip cost of $0.005 per MMBtu; no risk premium.
- **Reported:** expected hedging cost per year (facility and per MW), the cost ratio, and VR and worst-10 %-months mean before and after cost in the confirmation months.
- **Contracts:** h ÷ $20 CME contracts per month, and the smallest facility for which one whole contract is worth holding (`scripts/20_hedge_sizes.py`).

---

## 11. Robustness checks

- Real-time instead of day-ahead prices (EIA copies, 2022–2025).
- Block bootstrap with 2-month and whole-summer blocks.
- Leave one market out of the pooled panel.
- On-peak-only cost in the hourly markets, to match the ICE markets.
- Settlement station: Dulles (OTC) against Philadelphia (CME) for Northern Virginia; Phoenix against Las Vegas.
- PUE 1.1 and 1.5; facility size 20–300 MW (dollar figures and whole contracts).
- ESIF (and INL C3, if obtained) load shape instead of a flat load.
- Contracts rounded to whole numbers.

---

## 12. Main risks

| Risk | Effect | Mitigation |
|---|---|---|
| Non-weather price spikes (outages, transmission) dominate a summer, as August 2023 did in Houston | VR collapses in that market | Summer focus; capacity-market regions; a pooled panel; the call structure; leave-one-year-out reported |
| Gas price regime shifts (2022) | Price level swamps weather | Gas baseline; gas-scaled notional; G and G+W candidates |
| Few untouched summers for PJM zones (3, or 5 with Data Miner 2) | Flagship test underpowered | Pooled primary; extra summers from Data Miner 2 |
| ICE data are on-peak and daily only | Coarser exposure in four markets | Check against EIA hourly 2020–2025; on-peak robustness in hourly markets |
| Liquidity | A 100 MW facility needs on the order of 100 CME contracts a month (Houston was 1.36 per MW of load); open interest in weather contracts is thin | Report OTC as the realistic route and keep the 0.05 OTC loading |

---

## 13. Fallback ladder

Each rung uses data not touched by the earlier rungs.

1. **Weekly OTC swaps** on the leading discovery index. Data: Group B markets, 2022–2026.
2. **Tail objective:** a call or call spread chosen to cut CVaR (the mean of the worst 10 % of months). Data: Dallas (ERCOT North) 2022–2025. Labelled semi-fresh, because Houston moves with it.
3. **Winter, without storm months** (HDD and cold runs). Data: Group A winters 2022–2026, excluding PJM January 2024, which was seen during source checks.
4. **Summer 2027** in Group A, run once when it completes (October 2027).
5. **Exploratory report:** the best discovery result, labelled as such, with what confirmation showed and the next setting to try.

---

## 14. Reuse of existing code

| Reuse | From |
|---|---|
| Monthly cost, trailing anomaly, worst-months mean, local-hour conversion (generalised beyond `America/Chicago`) | `src/wxhedge/wholesale.py` |
| Hedge fit, VR, block bootstrap, LASSO selection | `src/wxhedge/hedging.py` |
| CDD, Tmax degree days, heat runs, THI | `src/wxhedge/features/indices.py` |
| NOAA loaders, provenance manifests | `src/wxhedge/data/noaa.py`, `ghcnh.py`, `acquisition.py` |
| Power simulation | `scripts/17_wholesale_power_check.py` |
| Burn-analysis pricing, hedge sizes | `scripts/19_pricing.py`, `scripts/20_hedge_sizes.py` |

**New code:**
- **Loaders:** NYISO monthly zips; a generic EIA-archive CSV reader (wide zone columns); ICE workbooks (new dependencies xlrd and openpyxl); PJM Data Miner 2 export; NYMEX gas contracts 1–4.
- **Panel and guard:** the market panel builder, and the hold-out guard with `study4_freeze.json`.
- **Models:** a daily feature builder and a gradient-boosting/SHAP module (new dependencies scikit-learn and shap); the payoff optimiser (strike, cap, notional); the pooled market-year block bootstrap.
- **Scripts:** `21_acquire_markets.py` to `27_confirm.py`, plus tests for each loader and for the guard.

---

## 15. Step-by-step work plan

| Stage | Work | Go/no-go check |
|---|---|---|
| 0 | Researcher tries the PJM Data Miner 2 export and the INL C3 page; dependencies installed | Decide on the PJM 2025–2026 summers and on INL |
| 1 | Acquire all data up to 2021-12-31 through the guard; write manifests | **Gate A:** every Group A market has at least 95 % complete discovery summers; ICE and EIA agree where they overlap |
| 2 | Discovery: baselines, indices, ML, payoff choice, walk-forward results, research log | — |
| 3 | Power simulation; choose the flagship by rule; write `study4_freeze.json` (design hash, chosen hedges, parameters) | **Gate B:** pooled power at least 80 %. If not, move up the fallback ladder before freezing |
| 4 | Acquire confirmation data (2022 onward); quality checks only | **Gate C:** data complete. Confirmation months are fixed by the completeness rule alone |
| 5 | Run `27_confirm.py` once: W, G, G+W, pricing, robustness | Criteria in section 8 |
| 6 | Write-up and slides; fallback rung if needed | — |

---

## 16. Open questions for the researcher

1. Open the PJM Data Miner 2 page in a browser. Can you export `da_hrl_lmps` for the Dominion and ComEd zones from May 2025 onward without an account? Do the terms allow use in a club talk? (Redistribution is barred; showing results is a separate question.)
2. Open the INL C3 data-centre page in a browser. Is the hourly file downloadable?
3. Is the base facility right: 100 MW of IT, PUE 1.25, 60 % at wholesale prices?
4. The relaxed bar accepts up to about a 27 % chance that a hedge with no real effect passes. Confirm you accept this before the freeze.
5. If only the gas hedge (G) passes, do you want to present it, or move to the fallback ladder?
6. ~~Packages~~ Answered 2026-12-18: scikit-learn, shap, xlrd and openpyxl added.

---

## Freeze record (2026-12-18, after discovery, before any confirmation data)

Discovery outcome. These choices are fixed; every number below is discovery walk-forward, not confirmation.

- **Gate A (data):** NYC, PJM West, Mid-C, ComEd and Dominion pass. **Mass Hub fails**, with only 78 % of discovery summer months complete. It is dropped from Group A, so Group A for confirmation is NYC, ComEd, Dominion, PJM West and Mid-C.
- **I6:** degree-days on daily maximum above 95 °F, counted only on days in runs of 2 or more.
- **W:** I4-swap-gas, a swap on the equal-weight CDD basket of CME cities, with notional scaled by the month-start gas price. Pooled walk-forward VR 0.37, 80 % interval 0.19–0.47 (NYC, PJM West, Mid-C).
- **G:** VR 0.38 (0.19–0.51). **G+W:** VR 0.65 (0.53–0.72). The G+W weather leg is the same I4 gas-scaled swap.
- **Flagship:** ComEd and Dominion tie at a lower limit of 0.31, because both use the same PJM basket on PJM West prices. The tie is broken for **Chicago (ComEd)**: it is a retail-choice market where wholesale exposure is real, and O'Hare is an exact CME station. Northern Virginia would be a scenario.
- **κ, from 2021 only** (the EIA copies start in autumn 2020): ComEd 1.69, Dominion 1.93 for W; 1.68 and 1.87 for G.
- **Gate B (power) not met.** Estimated pass probability with the frozen rule is: W pooled 52 %, G 55 %, G+W 78 %, W flagship 68 %.
  - The plan said to move up the fallback ladder in that case.
  - Instead, the one confirmation run goes ahead as frozen, and the fallback rungs stay in reserve if it fails.
  - Reason: low power raises the chance of missing a real effect. It does not make a pass less trustworthy.
- **ML:** walk-forward R² of the daily heat-rate surprise is 0.22 for gradient-boosted trees, 0.07 for the linear model and −0.05 for CDD alone (2010–2021). The trees beat both benchmarks in every year. SHAP puts the number of hot basket cities as the top weather feature, ahead of local temperature, which is why the basket index won.

## Presentation outline (finance club, 7 slides)

All numbers on slides are **PLACEHOLDERS** until confirmation.

**Slide 1: Title.**
- "Weather hedges for AI-era data centres: [market] summer bill risk cut by [X %] (PLACEHOLDER)."
- Chart: monthly overrun before and after the hedge.
- *Presenter's note:* the headline is the hedge that passed a test fixed in advance. Three hedges were tested: weather, gas, and both. Name the other two and their results here if asked.

**Slide 2: The problem.**
- A 100 MW data centre buying at wholesale prices: summer bill SD of [$S per month] (PLACEHOLDER).
- Where the risk comes from: heat, gas, grid events (bar chart).
- *Presenter's note:* the facility is assumed; prices and weather are real. VR does not depend on the wholesale share, only the dollar figures do.

**Slide 3: The hedge.**
- Contract card: CME [city] [index], $20 per index point, [N] contracts a month (PLACEHOLDER), plus the gas strip if used.
- *Presenter's note:* why this index. Show the discovery pattern from the ML (the SHAP plot) in one sentence.

**Slide 4: How we avoided cherry-picking.**
- Timeline: discovery up to 2021, freeze, a single confirmation run on 2022–2026.
- "Tried many things, froze the winner, tested once on unseen years."
- *Presenter's note:* the pass bar and its false-pass chance (up to about 27 % across three candidates), stated plainly. Any assumption revised after results goes here, with the earlier result.

**Slide 5: The result.**
- VR [X %] ([Y–Z %]), SD [$before → $after] per month, worst-month mean [$ → $] (all PLACEHOLDER).
- Pooled panel beside the flagship.
- *Presenter's note:* leave-one-year-out range; markets where it did not work.

**Slide 6: Is it worth it?**
- Cost [$A a year] against risk removed [$B] (PLACEHOLDER); cost ratio [r].
- The smallest facility that can hold one whole contract.
- *Presenter's note:* the loading is assumed, because no open market prices exist for weather contracts. Give the result at λ = 0 and 0.30.

**Slide 7: Takeaways.**
- When weather hedges work: wholesale exposure, regional heat index, summer, not spike-dominated.
- What to try next (the next fallback rung).
- *Presenter's note:* Studies 1–3 (ESIF, chiller plants, Houston) as the "why it didn't work before" backstory, in one line each.
