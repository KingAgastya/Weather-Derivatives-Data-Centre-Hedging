# Study 4 Results: Weather and Gas Hedges for a Wholesale-Exposed Data Centre

**Status:** confirmed. These are the results of the single confirmation run (2026-12-18), on 2022+ data that no part of the design had seen. The design, the choice of hedge and the pass rules were frozen first (`docs/study4_freeze.json`, commit 92101e7).

## Headline

> **A gas futures strip plus a swap on a basket of CME city cooling degree days cut the summer power-budget risk of a 100 MW data centre buying at wholesale prices by 39 % (80 % range 18–59 %), for about $122,000 a year.**

- Evidence: five Eastern and Western US power markets, summers 2022–2023.
- The monthly standard deviation of the budget overrun fell from $0.77 million to $0.57 million.
- The average of the worst 10 % of months fell from $2.44 million to $1.94 million, after paying for the hedge.

Three hedges were tested, all fixed before the test data were opened:
- **G+W, gas strip plus weather swap:** passed, at the strong tier.
- **W, weather swap alone:** passed.
- **G, gas strip alone:** did not pass.

## The setting

- **Facility (assumed):**
  - 100 MW of computing load running flat, 24 hours a day.
  - PUE of 1.25, within the 2024 Berkeley Lab report's range for large facilities.
  - 60 % of the power bought at the day-ahead wholesale price, the other 40 % at a fixed price.
  - That leaves 75 MW exposed to wholesale prices. Percentage results do not depend on the 60 %; dollar figures scale with it.
- **Markets (observed prices):**

  | Market | Price series | Data |
  |---|---|---|
  | New York City | NYISO zone J | hourly |
  | Chicago | PJM ComEd zone | hourly |
  | Northern Virginia | PJM Dominion zone | hourly |
  | PJM West hub | ICE | daily on-peak |
  | Oregon | Mid-C | daily on-peak |

- **Contracts:**
  - **Weather leg:** a monthly swap on the equal-weight cooling-degree-day basket of the CME weather cities in each region: Philadelphia, Chicago and Cincinnati for PJM; LaGuardia, Philadelphia and Boston for New York; Portland, Sacramento, Burbank and Las Vegas for the West. Its size is set at the start of each month in proportion to the gas price.
  - **Gas leg:** NYMEX Henry Hub futures for June to September, bought on the first trading day of May.
  - **Pricing:** fair value from 30 years of NOAA records (detrended burn analysis), plus an assumed seller's markup of 0.10 standard deviations of the index.
- **Measure:** variance reduction (VR), the share of the month-to-month variance of the budget overrun that the hedge removes. The pass bar was fixed in advance: VR above 5 %, the lower end of the 80 % bootstrap range above zero, stable when any one year is left out, and expected cost below the risk removed.

## Results (confirmation)

| | G+W: gas strip plus weather swap | W: weather swap alone | G: gas strip alone |
|---|---|---|---|
| Risk measured | June–Sep budget overrun (budget set 1 May) | Month-ahead bill surprise, May–Sep | June–Sep budget overrun |
| Test period | Summers 2022–2023, 27 market-months | Summers 2022–2026, 74 market-months | Summers 2022–2023, 30 market-months |
| **VR, pooled** | **39 %** (18–59 %) | **15 %** (9–22 %) | 4 % (−28 % to 32 %) |
| VR with each year left out | 9 % and 33 % | 6–22 %, positive in all 5 | one of 2 positive |
| SD per month, 100 MW | $0.77M → $0.57M | $0.76M → $0.70M | $0.77M → $0.69M |
| Worst 10 % of months, after cost | $2.44M → $1.94M | $2.23M → $2.19M | $2.46M → $2.02M |
| Expected cost a year | about $122k | about $105k | about $7k |
| Cost ÷ monthly risk removed | 0.16 | 0.36 | 0.02 |
| **Verdict** | **Pass (strong tier)** | **Pass** | Fail |

Ranges are 80 % block-bootstrap intervals over market-summers.

**By market:**

| Market | G+W | W | Comment |
|---|---|---|---|
| Chicago (flagship) | 84 % (4 months) | 28 % (11 months) | Strongest market; very few months for G+W |
| Northern Virginia | 70 % (4) | 22 % (11) | Same PJM basket as Chicago |
| PJM West hub | 60 % (8) | 11 % (21) | |
| New York City | −24 % (8) | 16 % (25) | The weather leg works here; the gas leg hurt in 2022–2023 |
| Oregon (Mid-C) | −19 % (3) | 0 % (6) | Hydro-driven prices; heat is not the main risk |

- **Leave one market out:** G+W VR stays between 22 % and 55 %, and W between 13 % and 18 %. Neither result rests on a single market.
- **Flagship:** Chicago was named the flagship before the test. Its numbers are the best in the panel, but the flagship's own stability rule fails because it has so few months (G+W: 4 months, one per summer left). The headline therefore uses the pooled panel, as the rule allows.

**Contract size** (`results/study4/confirm_contract_sizes.csv`, script 27; corrected 2026-12-20). The weather leg is sized on the gas price, so its contract count moves with gas:

| Hedge | Weather leg, CME contracts per MW of wholesale load (East) | 100 MW facility, per month | Gas leg, NYMEX contracts per month (East) |
|---|---|---|---|
| G+W (headline) | 4.9–5.5 (PJM West 2.4, Mid-C 1.0) | about 370–410 | 34–48 for each of Jun–Sep |
| W alone | 3.6–4.1 (PJM West 1.9, Mid-C 0.1) | about 270–310 | none |

G+W's weather leg is larger because it is sized on the May strip price (about $5–6 in 2022–23), while W uses the previous month's spot price (about $3.6–4.1 on average). An earlier version of this section gave the W numbers for both. Each city's position reaches half a contract at about 0.3 MW (G+W) or 0.4 MW (W), so the size rule is easily met. At 100 MW, the position is likely larger than CME weather futures trade, so a large operator would buy it over the counter.

## What discovery found (before the test)

- **Machine learning:** a gradient-boosted tree model of daily price against weather (2002–2021, walk-forward) explained 22 % of the daily heat-rate surprise. A linear model explained 7 %, and CDD alone did worse than no model at all.
- **The model's main signal:** how many cities in the region are hot at the same time mattered more than the temperature at any one airport. Prices rise slowly with heat up to about 80 °F, and much faster above 85 °F.
- **Why the basket won:** of 48 candidate contracts, the regional CME basket with gas-scaled size was best, at 37 % VR in discovery.

## What is assumed

| Item | Value | Basis | If varied |
|---|---|---|---|
| Facility size | 100 MW of IT | Typical large facility | Dollars scale linearly; VR unchanged |
| PUE | 1.25 | LBNL 2024: under 1.4 for hyperscale and colocation in 2023; 1.15–1.35 by 2028 | Dollars scale; VR unchanged |
| Share bought at wholesale | 60 % | Scenario | Dollars scale; VR unchanged |
| Seller's markup on weather leg | 0.10 index SD (+0.05 over the counter) | No open market prices | At 0.30, the G+W cost ratio is about 3 times larger, still well below 1 |
| Gas trading cost | $0.005 per MMBtu | Assumed round trip | Negligible |

## Limitations that would change a decision

1. **The G+W headline rests on two summers.** Open gas futures settlements end in April 2024, so the gas leg could be tested only on 2022–2023 (27 market-months). The weather-only result covers five summers and is the steadier of the two.
2. **Size and liquidity.** A 100 MW operator needs a few hundred contracts a month. That is realistic only over the counter, at a price the open data cannot show.

The study also missed its pre-set power target (52–78 % chance of detecting the discovery-sized effect). Both passes happened despite that.

## Changes made along the way

These are logged in `docs/research_log.md` and recorded in the freeze file:
- **Mass Hub dropped:** New England (Mass Hub) failed the pre-set data-completeness check, so it was dropped before the test.
- **Fewer Chicago and Virginia summers:** the archived PJM zone files cover 2022–2024 with gaps, so Chicago and Virginia have 11 test months each.
- **Equal-weight baskets:** the city baskets are equal-weighted, because no open load weights were fixed in advance.
- **scikit-learn for the ML:** LightGBM was replaced by scikit-learn's equivalent gradient-boosted trees, because LightGBM needs a system library that isn't installed.

## Files

- **Design:** `docs/study4_plan.md`, `docs/study4_freeze.json`
- **Discovery:** `results/study4/w_grid.csv`, `g_gw_discovery.csv`, `ml_walkforward_r2.csv`, `flagship_rule.csv`, `figures/study4_shap_tmax.png`
- **Confirmation:**
  - tables: `results/study4/confirm_results.csv`, `confirm_by_market.csv`, `confirm_robustness.csv`, `confirm_contract_sizes.csv`
  - figure: `figures/study4_confirmation.png`
- **Code:** `src/wxhedge/study4*.py`, `src/wxhedge/holdout.py`, `scripts/21`–`26`

---

## Slides (finance club, 7 slides)

**1. Title: "Hedging the AI power bill with weather and gas"**
- Headline: a gas strip plus a city-basket weather swap cut a 100 MW data centre's summer power-budget risk by 39 % (18–59 %), for about $122k a year.
- Chart: `figures/study4_confirmation.png`.
- *Presenter's note:*
  - Three hedges were fixed in advance: weather alone, gas alone, and both. Both-together and weather-alone passed; gas alone did not (4 %, range −28 % to 32 %).
  - Earlier studies (a real data centre in Colorado, simulated cooling plants, Houston) found weather explained only 1–20 %. That is why this study moved to wholesale-price exposure.

**2. The problem**
- 75 MW bought at wholesale prices: summer bill surprises with an SD of about $0.77M a month, and worst months near $2.4M.
- Drivers: heat across the region, the gas price, grid events.
- *Presenter's note:* the facility, PUE and the 60 % wholesale share are assumptions. Prices and weather are real public data. VR does not depend on the 60 %.

**3. The hedge**
- A monthly swap on the cooling-degree-day basket of CME cities (Philadelphia, Chicago, Cincinnati for PJM), sized to the gas price; plus a May-to-September Henry Hub futures strip.
- *Presenter's note:*
  - Machine learning showed that regional heat (how many cities are hot at once) moves prices more than one airport does; that is why the basket won.
  - The trees explained 22 % of daily price surprises, against 7 % for a linear model.
  - LightGBM was swapped for scikit-learn's equivalent for a technical reason.

**4. How we avoided cherry-picking**
- Discovery used data to 2021. Everything was then frozen and hashed, and the test ran once on 2022+ data.
- "Tried 48 contracts, froze the winner, tested it once on years it had never seen."
- *Presenter's note:*
  - The pass bar was deliberately loose (80 % range), so up to about a 1-in-4 chance that a useless hedge passes. This is why the strong tier matters: G+W cleared VR ≥ 25 % with the lower limit above 10 %.
  - Mass Hub failed a data-completeness check and was dropped before the test.
  - The power target was not met; the test ran anyway.

**5. The result**
- G+W: 39 % (18–59 %). Weather alone: 15 % (9–22 %), positive in every year left out.
- By market: Chicago 84 %, Virginia 70 %, PJM West 60 %.
- *Presenter's note:*
  - The G+W test uses only 2022–2023, because open gas futures data end in April 2024.
  - It doesn't work in Oregon (hydro-driven) or, for the gas leg, in New York.
  - Chicago's 84 % is on 4 months only, so the headline uses the pooled panel.
  - Weather alone, one summer at a time: 48 % in 2022, 6 % in 2023, −18 % in 2024, 34 % in 2025 and −11 % in 2026. It helps over several summers, not every summer.

**6. Is it worth it?**
- Cost about $122k a year against $0.2M a month of SD removed: cost ratio 0.16.
- The worst-month average falls by about $0.5M after cost.
- *Presenter's note:*
  - The markup is assumed, because no open weather-contract prices exist.
  - At about 370–410 CME contracts a month for the weather leg (plus 34–48 gas futures per summer month), the realistic route is over the counter.

**7. Takeaways**
- Weather hedges work when the exposure is the whole bill at wholesale prices, the index is regional, and prices follow heat (PJM, New York), not hydro (Oregon).
- Next: test G+W again in summer 2027, and source a longer gas-futures history.
- *Presenter's note:* the four conditions from Studies 1–3, and how this setting meets them.
