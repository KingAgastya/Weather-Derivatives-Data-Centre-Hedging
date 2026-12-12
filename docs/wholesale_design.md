# Part B: Wholesale-Priced Power in Texas, Design

**Status: FROZEN 2026-12-12, before any ERCOT hub price was loaded or analysed for this project.** Later changes are logged with reasons, and this specification is still reported.

**What we already knew when freezing (disclosed):**
- General public knowledge: Texas prices spike in extreme heat and cold; February 2021 was extreme; price caps changed (the high offer cap was cut from $9,000 to $5,000/MWh on 2022-01-01).
- While checking whether a free EIA file of ERCOT North peak prices was usable, we saw that it is sparse and stops in 2019. No price was compared with weather.
- Part A's results, which make a positive result here more welcome. That is the reason for freezing.

## 1. Questions
1. How much monthly cost risk can a listed weather contract remove for a facility paying wholesale prices?
2. Does it add anything beyond the natural hedge, a power future?

## 2. Exposure
- **Primary:** electricity cost of a constant 1 MW load, `C_t = sum of hourly price x 1 MWh`. Prices OBSERVED; facility hypothetical. Any flat load scales linearly.
- **Hubs and weather stations:** North Hub with Dallas-Fort Worth (USW00003927); Houston Hub with Houston Intercontinental (USW00012960). Both stations are on CME's May 2023 list.
- **Price:** real-time hub price, 15-minute values averaged to hours. Reason: listed ERCOT futures are understood to settle on real-time prices (to be confirmed from the contract specification). Day-ahead price is a robustness check.
- **Months:** calendar months in Texas local time. A month needs at least 99 % of its hours; cost is scaled to the full month. No infilling.

## 3. Hedge model
Summer (May-Sep) and winter (Nov-Mar) are fitted separately, matching the listed CDD and HDD seasons. April and October are unhedged.

`C_t = month effect + g x gas_(t-1) + h x A_t + e_t`

- `gas_(t-1)`: Henry Hub average of the **previous** month, so nothing unknown at the start of the month is used.
- `A_t`: CDD (summer) or HDD (winter) minus its trailing 10-year mean for that calendar month.
- **Split:** train 2011-2018, test 2019 to the last complete month. Coefficients frozen.
- **Measure:** test variance reduction (VR), 90 % bootstrap interval over months (2,000 resamples); year-block resampling as robustness.
- **Also reported:** dollar SD before and after, per MW; mean cost of the worst 10 % of months before and after.

## 4. The rival: power futures
Run when futures settlements are available.
- **Surprise cost:** `Y_t = C_t - F_t x hours`, with `F_t` the last settlement before the delivery month starts.
- **Hedges compared on Y_t:** (a) none; (b) weather contract; (c) 1 MW of the hub future; (d) both. Same months, paired bootstrap.
- **Logical point, stated now:** if an all-hours future settles on the same hub price, it removes a constant load's price risk *exactly*. Weather contracts cannot beat that. They can matter only if
  - only peak-hour futures are usable, leaving off-peak risk; or
  - futures cost more (premium, spread), which needs the pricing stage; or
  - load itself rises with heat, so a fixed futures volume is too small on the most expensive days.
- **Secondary case for the last point:** 1 MW of constant computing load plus the Part A water-cooled plant, hedged with futures at its training-period average load for that calendar month. Plant weather is the settlement airport (no second station processed), so this is optimistic about weather contracts.

## 5. Predictions (each can fail)
A prediction is *supported* only if it holds at **both** hubs, *partly supported* if at one.

- **B1:** In summer, CDD lowers risk: test VR has a lower 90 % limit above zero.
- **B2:** The summer reduction in monthly SD exceeds $23 per MW, the figure for CDD in Part A (Miami, water-cooled, no noise).
- **B3:** The hub future beats CDD on surprise cost (paired interval excludes zero).
- **B4:** With an all-hours future in place, CDD adds nothing for a constant load (true by arithmetic; a code check). With a *peak-hours* future only, CDD does not significantly improve on the future.
- **B5:** Any winter benefit of HDD depends on February 2021: without that month its interval includes zero.

**"Useful"** keeps Part A's meaning: test VR of at least 50 % with a lower limit above 25 %.

## 6. Reporting rules
- Winter and year-round results are shown **with and without February 2021**. With it is the headline, because a real buyer would have paid it.
- Influence check: summer VR recomputed leaving out each test year in turn.
- All of the following are reported whichever way they come out, and labelled secondary: day-ahead price; average of the Dallas and Houston index; a CDD call (pays above normal + 0.5 SD); yearly re-estimated coefficients; the full candidate list and LASSO basket under the Part A rules.
- No other variants without a dated log entry made before running them.

## 7. Data needed
| Data | Source | Status |
|---|---|---|
| Hourly or 15-minute real-time and day-ahead prices, Houston and North hubs, 2011 on | ERCOT, Bloomberg, or another publisher of the same data | Not in hand |
| Monthly ERCOT North and Houston futures settlements, with volume and open interest | Bloomberg | Not in hand |
| Henry Hub spot price, monthly | EIA (public) | To download |
| Dallas and Houston weather | NOAA | In hand |

## 8. Limits known in advance
- About 35 summer months in the test period, across several market-rule changes.
- The hedge ratio is linear, while prices respond to heat non-linearly. The call option variant addresses this only in part.
- A wholesale-indexed contract is one procurement choice. Many facilities buy at fixed prices.
