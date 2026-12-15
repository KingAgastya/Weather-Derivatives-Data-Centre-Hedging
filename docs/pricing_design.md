# Pricing Stage: Design

**Status: FROZEN 2026-12-15, before any contract price was computed.** Later changes are logged with reasons, and this specification is still reported.

**Data rule:** open data only (research log, 2026-12-15). No exchange settlement prices are used, so the market's risk premium is **assumed**, as a range.

## 1. Question
Do the hedges found earlier still lower risk once the buyer pays for the contract?

## 2. Contracts priced
The headline contract of each study, held at the hedge ratio already estimated on training data:

| Study | Contract | Settlement station | Hedge ratio source |
|---|---|---|---|
| 1, ESIF | Monthly CDD, all months | Denver Intl `USW00003017` | `results/contest/contest_results.csv` |
| 2, chiller plants | Monthly CDD, all months | Denver Intl `USW00003017`; Miami Intl `USW00012839` | `results/chiller/contest.csv`, total cost, 0x and 1x noise |
| 3, Texas | Monthly CDD, May-Sep; monthly HDD, Nov-Mar | Houston Intercontinental `USW00012960` | refitted exactly as in `scripts/18_wholesale_contest.py` |

CME lists Houston and Dallas but not Denver or Miami, so Studies 1 and 2 would need a private (OTC) contract. That is covered by the upper part of the loading range, not modelled separately.

## 3. Fair value: detrended burn analysis
For a contract on calendar month m of year Y:
1. Take the index for month m in each of the 30 years before Y (Denver: all available years, at least 20; years with under 90 % valid days are dropped).
2. Fit a straight-line trend to those values and evaluate it at year Y. This is the **fair strike** `K_fair`, the expected index value.
3. The SD of the detrended values is `sigma` (index points).

## 4. Price paid
A linear contract (future or swap) bought at strike `K = K_fair + lambda x sigma`.
- `lambda` is the **risk loading**, in SDs of the index: **0, 0.05, 0.10, 0.20, 0.30** (ASSUMED). It also stands in for bid-ask spread and fees.
- With hedge ratio h ($ per index point), the expected cost of hedging a month is `h x lambda x sigma`.

## 5. Measures
- **Ex ante, all studies:** expected yearly hedging cost per MW, and **cost ratio** = monthly expected cost / monthly SD reduction from the earlier test. The SD reduction is a risk measure, not money saved, so a ratio below 1 means the buyer pays less than a dollar a month for each dollar of monthly SD removed. It is a scale for comparison, not a decision rule.
- **Realised, Study 3 only:** in the test months, the hedged surprise cost is recomputed with the real strike in place of the trailing-mean strike used before: `e_net = e_hedged + h x (K - trailing mean)`. Reported: VR, mean cost change, mean of the worst 10 % of months, each against no hedge. February 2021 is shown with and without, as before.
- **Contracts:** `h / 20` CME-size contracts ($20 per degree day) per MW.

## 6. Predictions (each can fail)
- **P1.** Study 3 summer: the cost ratio is below 1 at every loading up to 0.30.
- **P2.** Study 3 summer, realised: at `lambda = 0.10`, the worst-10 %-months mean after cost is below the unhedged one.
- **P3.** Studies 1 and 2 at ESIF-sized noise (1x): no case has both a positive SD reduction and a cost ratio below 1 at `lambda = 0.10`.

## 7. Limits known in advance
- The loading is assumed; with no market prices it cannot be estimated.
- A linear trend over 20-30 years is a simple climate adjustment. Other methods would give somewhat different strikes.
- Study 2's cost ratio uses average hedge ratios and SDs across its 20 simulated draws.
