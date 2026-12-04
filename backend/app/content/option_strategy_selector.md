> **Option Strategy Selector** evaluates a stock's option chain and recommends a **defined-risk** options trade that fits your view, timeframe, risk tolerance and **dollar budget**. It returns the **3 best trades, each a different strategy**, sized to your budget, with pros and cons, and a clear pick. Choose a **Quick** read or a full **Deep Scan**.

## At a glance

| | |
|---|---|
| **You provide** | Ticker, direction (up / down / sideways / big move), timeframe, risk tolerance, your max budget in dollars, and the analysis depth (Quick or Deep Scan) |
| **It checks** | Quick: price action, trend, key levels, earnings timing, IV rank and one expiry. Deep Scan adds: momentum detail, momentum, the ceiling, analyst ratings, sentiment, dark-pool flow, options positioning, IV term structure and skew across several expiries |
| **You get back** | A recommendation, market context, a signal scorecard, 3 trade options side by side (each sized to your budget), pros/cons, the reasons other structures were skipped, and a management plan |
| **Structures** | Vertical debit and credit spreads, LEAPS calls, puts and diagonals, butterflies and iron butterflies, iron condors, calendars and diagonals, straddles and strangles. Never naked options. |

## How it decides

The skill decides in three layers, in this order:

1. **Your view picks the strategy family.** Up, down or sideways decides between directional and neutral structures.
2. **Volatility and earnings pick the structure.** IV rank and earnings timing decide whether to **buy premium** (debit) or **sell it** (credit), and which structure fits.
3. **Risk tolerance sets the details.** Strike distance, spread width, the share of your budget used, profit-probability targets, and whether a trade can stay open through earnings.

The market checks have two jobs: they **test your view** and they **place the strikes**. They never quietly replace your opinion. When the data disagrees with you, you're told why and given choices.

## Quick vs Deep Scan

Pick the depth when you run the skill (**Analysis depth**, default **Quick**). Both use the same hard gates, budget rules and strategy matrix, and both return 3 options of different strategies with a recommended pick. The difference is how much evidence is gathered and how many trades are compared.

| What differs | **Quick** | **Deep Scan** |
|---|---|---|
| **Best for** | A fast first look, liquid large caps, small budgets, checking an idea | Bigger budgets, trades near earnings or other events, less liquid names, final check before placing |
| **Time and cost** | Roughly 1–3 minutes; a few data calls | Several minutes; every specialist runs, so it costs more |
| **Data gathered** | Price, trend vs 20/50-day averages, RSI, nearest support and resistance, earnings and ex-dividend dates, IV and IV rank, expected move | Everything in §2: full technicals and dark pool, catalysts and sentiment, analyst view and short interest, IV term structure, skew, IV vs HV, OI walls and max pain, earnings-move history |
| **Option chain** | One expiry, the closest to your timeframe | 2–3 expiries around your timeframe |
| **Scorecard (§4)** | Reduced: trend, momentum and levels only (other signals marked "not checked") | Full scorecard with all modifiers |
| **Candidates (§7)** | One per shortlisted strategy (usually 3–4) | Several per eligible strategy (different expiries and widths), each leg's liquidity checked |
| **Answer** | Labelled "Quick read"; 2–3 pros and cons per option; ends by suggesting a Deep Scan for large or event-sensitive trades | Full pros and cons, a "why not" for every skipped structure, and a complete management plan per option |

**Trade-off:** Quick can miss a signal that changes the picture (an analyst downgrade, heavy put buying, a cheaper expiry next month). Treat a Quick read as a shortlist and run a Deep Scan before committing real money.

## 1. Inputs

| Input | Options | Default |
|---|---|---|
| Ticker | Any optionable stock | Required |
| Direction | Up / Down / Sideways / Big move (direction unknown) | Up |
| Timeframe | Short (up to 3 weeks) / Medium (3–8 weeks) / Long (2–6 months) / LEAPS (over 1 year) | Medium |
| Risk tolerance | Aggressive / Balanced / Conservative | Balanced |
| **Max Budget** | The most you'll put at risk, e.g. "$2,000" (a range like "$1,500–$2,000" also works) | Required: always asked |
| **Analysis depth** | Quick / Deep Scan (see above) | Quick |
| Commission | Per contract, per leg | $0.65 |
| Options approval | | Defined-risk trades only |

Direction, Timeframe, Risk tolerance and Analysis depth are picked from a list; Ticker and Max Budget are typed.

**How the Max Budget is read**

- **A range:** the low end is the floor, the high end is the ceiling.
- **One amount** (the usual way): that's the ceiling, and the floor is 75% of it.
- **"Investment" means maximum loss including round-trip fees**, not just the premium. That keeps debit and credit trades comparable. No trade ever goes over the ceiling.

## 2. Data gathering

*This is the Deep Scan. A Quick read gathers only the essentials listed in the comparison above, in one round, and pulls one expiry.*

**Round 1, in parallel**

| Specialist | Covers | Details |
|---|---|---|
| Technical Analyst | Trend, momentum, levels, dark pool | Price vs 20/50/200-day moving averages and slopes; RSI(14); MACD vs signal; ADX; ATR(14) as % of price; support S1/S2, resistance R1/R2; ceiling (52-week high, all-time high, or a level rejected 3+ times); volume vs 50-day average; dark pool: short-volume ratio vs its 20-day average, ATS share of volume, block prints over the last 10 sessions; average absolute earnings move over the last 8 quarters |
| News Analyst | Catalysts and sentiment | Next earnings date (confirmed or estimated); ex-dividend date; other events (FDA, investor day, CPI/FOMC); news and social sentiment over 7 and 30 days; unusual options activity |
| Finance Analyst | Analyst view | Buy/hold/sell counts; mean, high and low price targets; rating and target changes in the last 90 days; EPS estimate revisions; short interest (% of float, days to cover) |

**Round 2: Strategy Optimizer** (given the Round 1 findings) pulls chain data for the expiries that match the timeframe: ATM IV per expiry (term structure), 52-week IV rank and percentile, 20/30-day historical volatility, 25-delta skew, expected move, open interest by strike (call wall, put wall, max pain) and bid-ask spreads. It then builds the trades with the rules below.

## 3. Hard gates

Checked before anything is scored.

| Check | Rule | If it fails |
|---|---|---|
| Stock liquidity | Average daily volume ≥ 1M shares | Warn; monthly expiries only |
| Option liquidity | OI ≥ 500 at each strike (100 absolute minimum); bid-ask ≤ 10% of mid per leg (≤ 5% for 4-leg trades). LEAPS: OI ≥ 100 and bid-ask ≤ 15% | Fewer legs (spread instead of condor), monthly expiries, or decline |
| Event in window | Earnings or ex-dividend before expiry? | Apply the earnings rules (§5) |
| Assignment risk | No short in-the-money call held over an ex-dividend date | Change the expiry or strike |

## 4. Signal scorecard

Each factor is scored from **−2 (bearish)** to **+2 (bullish)**.

| Factor | Weight | +2 (bullish) | 0 | −2 (bearish) |
|---|---|---|---|---|
| Trend / price action | 25% | Price > 20 > 50 > 200-day MA, all rising | Mixed or flat | Below all MAs, falling |
| Momentum | 15% | RSI 55–70, MACD above signal and rising | RSI 45–55 | RSI 30–45, MACD below signal |
| Room to run | 15% | Distance to R1 ≥ 2× distance to S1, or a breakout above the ceiling on > 1.5× volume | Mid-range | Pinned under the ceiling with < 0.5× expected move of headroom |
| Analysts | 10% | Upgrades or target raises in 90 days; mean target ≥ 15% above price | Stable | Downgrades; mean target below price |
| Sentiment | 10% | Positive and improving | Mixed | Negative and worsening |
| Dark pool | 10% | Short-volume ratio below its 20-day average, blocks at or above price on up days | In line | Short-volume ratio > 10 pts above average, blocks below bid |
| Options positioning | 15% | Call OI building above price, put/call < 0.7, call skew bid | Neutral | Put skew steepening, put OI building, put/call > 1.2 |

**Modifiers**

- **Exhaustion:** RSI above 75 or below 25 moves the momentum score 1 point toward 0.
- **Squeeze / contrarian flag:** short interest above 20% of float, or extreme put/call or social readings. Flagged, not scored.
- **Dark-pool caveat:** much short volume is market-maker hedging, and ATS data is weekly with a 2–4 week lag. Only relative changes count, never on their own.

**Composite** = Σ(weight × score), from −2 to +2: **≥ +0.75 bullish**, **≤ −0.75 bearish**, otherwise neutral. A sideways reading also needs ADX < 20, clear support and resistance, and a shrinking ATR.

| Composite vs your view | What happens |
|---|---|
| **Agrees** | Your risk level is used as given |
| **Neutral** | One step more conservative (Aggressive → Balanced → Conservative), or strikes further from price |
| **Disagrees** (opposes your view by ≥ 0.75) | A warning with the 3 strongest opposing signals, plus three choices: the Conservative version of your trade, the trade the data supports, and a trigger level to wait for. Your view is never overridden silently. |

## 5. Volatility and earnings

- **IV rank** = (IV − 52-week low) ÷ (52-week high − 52-week low)
- **Expected move (EM)** = price × IV × √(DTE ÷ 365), or about ATM straddle price × 0.85

| Signal | Reading | What it means |
|---|---|---|
| IV rank | < 30 | **Buy premium:** debit spreads, long butterflies, calendars, long straddles |
| IV rank | 30–50 | Either; lean toward debit spreads |
| IV rank | > 50 | **Sell premium:** credit spreads, iron condors, iron butterflies |
| IV ÷ 20-day HV | > 1.25 rich, < 0.9 cheap | Confirms the IV-rank bias |
| Term structure | Front month > back month by > 10% | An event is priced in; a calendar becomes a deliberate IV-crush trade |
| Skew | Steep put skew | Bull put credit spreads pay more; put debit spreads cost more |

**Earnings rules.** Compare the front-expiry straddle's implied move with the average absolute move over the last 8 quarters:

- **Implied > 1.2× history:** sell premium with defined risk (iron condor or iron butterfly).
- **Implied < 0.8× history:** buy a straddle or strangle.
- **In between:** no volatility edge; skip the earnings play.
- **By risk level:** Conservative uses an expiry before earnings, or enters after the report. Balanced holds through only with defined risk. Aggressive may hold through.
- **Pre-earnings long straddle:** enter 5–10 days before the report and exit before it, to capture the IV run-up and avoid the crush. Only Aggressive holds through.

## 6. Strategy matrix

| View | Risk | Low IV (buy premium) | High IV (sell premium) |
|---|---|---|---|
| Up | Aggressive | OTM call debit spread (long 0.35–0.40Δ, short at R1 or ceiling), or call butterfly at the target | Bull put credit spread, short 0.35–0.40Δ; call broken-wing butterfly |
| Up | Balanced | ATM call debit spread (long 0.50–0.55Δ, short at R1), width ≈ 1× EM | Bull put credit spread, short 0.25–0.30Δ, below S1 |
| Up | Conservative | ITM call debit spread (long 0.65–0.70Δ, short ATM or slightly OTM) | Bull put credit spread, short 0.15–0.20Δ, below S2 and outside 1 SD of EM |
| Down | Aggressive | OTM put debit spread, short leg at S1, or put butterfly at the target | Bear call credit spread, short 0.35–0.40Δ |
| Down | Balanced | ATM put debit spread, short leg at S1 | Bear call credit spread, short 0.25–0.30Δ, above R1 |
| Down | Conservative | ITM put debit spread | Bear call credit spread, short 0.15–0.20Δ, above the ceiling or R2 |
| Sideways | Aggressive | ATM long butterfly at the pin level | Iron butterfly, wings ±1× EM |
| Sideways | Balanced | ATM calendar (sell 20–30 DTE, buy 50–60 DTE) | Iron condor, shorts 0.20–0.25Δ, just outside S1/R1 |
| Sideways | Conservative | Double calendar at S1/R1, or pass (little edge in low IV) | Wide iron condor, shorts 0.10–0.16Δ, outside S2/R2 and 1 SD |
| Big move | Aggr. / Bal. / Cons. | Long strangle / long straddle / small long straddle | Usually pass: IV is already expensive |

| Timeframe | Days to expiry | Notes |
|---|---|---|
| Short (≤ 3 weeks) | 7–21 | Debit spreads and butterflies. Conservative: no condors under 14 DTE (gamma risk). |
| Medium (3–8 weeks) | 30–60 | Best for credit spreads and condors (about 45 DTE) and calendars (short 30 / long 60) |
| Long (2–6 months) | 60–180 | Debit spreads and diagonals (long 90–180 DTE at 0.70Δ, short 30 DTE OTM, rolled monthly). No condors over 60 DTE. |
| **LEAPS (over 1 year)** | 365+ (usually the January LEAPS 1–2 years out) | Long deep-ITM call or put (0.70–0.80Δ), wide LEAPS debit spreads, LEAPS diagonals ("poor man's covered call"). No credit spreads, condors, butterflies or straddles. See below. |

For debit trades, the expiry lasts about **1.5× the expected thesis timeline**.

**LEAPS (over 1 year)**

Long-dated options for a thesis that needs a year or more to play out, or as a cheaper, defined-risk substitute for owning the stock.

| | Rule |
|---|---|
| **Expiry** | More than 365 days out; the nearest January LEAPS that is at least 1.5× the thesis timeline |
| **Structures** | **Long deep-ITM call or put** (0.70–0.80Δ): moves almost like the stock, maximum loss is the premium. **LEAPS debit spread**: long 0.70–0.80Δ, short at a multi-month target or the ceiling; cheaper, capped gain. **LEAPS diagonal** ("poor man's covered call"): long LEAPS call at 0.75–0.85Δ, sell a 30–45 DTE call at 0.20–0.30Δ above R1 each month to cut the cost. Sideways: long-dated calendar or diagonal, or pass. |
| **Skipped** | Credit spreads, iron condors, butterflies and straddles: little time decay to collect and capital tied up for a long time |
| **Volatility** | Vega is large: buy when IV rank is under about 40. When IV is high, spreads are favoured over single long options. |
| **Earnings** | Several reports fall inside the window, so they don't block the trade; dates are listed, and Conservative risk leans to spreads or deeper ITM strikes |
| **Sizing** | Maximum loss is the debit plus fees, sized to your Max Budget; the answer compares the cost per contract with 100 shares (capital saved and leverage) |
| **Dividends** | Long calls don't receive dividends (the yield lost is shown); a diagonal's in-the-money short call is closed or rolled before an ex-dividend date |

## 7. Choosing the top 3

1. **List candidates** for your view from the matrix, for the current IV regime and the next-closest one.

   | View | Candidates |
   |---|---|
   | Up | Call debit spread, bull put credit spread, call butterfly or broken-wing butterfly, call diagonal or calendar |
   | Down | Put debit spread, bear call credit spread, put butterfly, put diagonal or calendar |
   | Sideways | Iron condor, iron butterfly or long butterfly, ATM calendar or double calendar, credit spread against the stronger level |
   | Big move | Long straddle, long strangle, reverse iron condor |

2. **Size each to your budget** (§9). Drop any that can't fit the range or fail a quality check.
3. **Score each out of 100:**

   | Criterion | Points | What earns them |
   |---|---|---|
   | Fit with your view and the signals | 25 | The trade's delta matches the composite score |
   | Fit with the volatility regime | 20 | Buys premium when IV is low, sells when high; handles earnings correctly |
   | Strike placement | 15 | Strikes on or beyond support, resistance, the ceiling, OI walls or block-print levels |
   | Payoff quality | 15 | Probability of profit and reward:risk meet the risk-level targets |
   | Liquidity and fees | 10 | Tight bid-ask spreads; fees under 2% of capital at risk |
   | Budget fit | 10 | Uses 85–100% of the range at a sensible contract count |
   | Simplicity and event risk | 5 | Few legs, few adjustments, no unplanned earnings exposure |

4. **Pick three different strategy types:** debit vertical, credit vertical, butterfly or iron butterfly, iron condor, calendar or diagonal, straddle or strangle. Two variants of one type can't both make the list. Debit and credit spreads count as different types, since they react to volatility in opposite ways.
5. **Recommend the highest score.** Within 3 points, the tie goes to the smaller maximum loss, then fewer legs, then better liquidity.
6. **Explain the rejects** with a one-line "why not" each. If fewer than 3 trades pass, only those are shown, with the reason. The list is never padded with weak trades.

## 8. Placing strikes

- **Debit spread short leg:** at or just inside resistance or the ceiling (support for bearish trades). Don't pay for a move past a level the chart says is unlikely to break.
- **Credit spread short strike:** beyond both the support/resistance level and the delta target. Conservative takes whichever is further from price; Aggressive whichever is closer.
- **Butterfly center:** the target price: the nearest of the analyst mean target (if within 1.5× EM), R1, max pain near expiry, or a dark-pool block cluster.
- **Condor short strikes:** outside S1/R1 and outside the call and put walls (high-OI strikes tend to pin price).
- **Calendar strike:** the expected pin level.
- **Dark-pool block clusters:** secondary support or resistance.

## 9. Sizing to your budget

| Structure | Capital at risk per contract |
|---|---|
| Debit spread, butterfly, calendar, diagonal, long straddle or strangle | Net debit × 100 |
| Credit spread | (Strike width − credit) × 100 |
| Iron condor or iron butterfly | (Wider wing width − total credit) × 100 |

1. **Price realistically:** mid price plus 25% of the bid-ask spread against you.
2. **Add fees:** risk per contract = capital at risk + round-trip fees (legs × $0.65 × 2).
3. **Count contracts:** floor(budget ceiling ÷ risk per contract).
4. **Check the total:** contracts × risk per contract must not exceed the ceiling, and should reach the floor. If it's below the floor, adjust the spread width, then move a strike one increment, then move the expiry one step; otherwise drop the candidate. If even 1 contract is over the ceiling, narrow the width or drop it as too expensive for this budget.
5. **Fee check:** fees over 5% of capital at risk (common with small multi-leg trades) means wider strikes or fewer legs.

**What risk tolerance controls** (your budget sets the dollar amount):

| Rule | Conservative | Balanced | Aggressive |
|---|---|---|---|
| Share of your range used | Low end to midpoint (keeps cash for rolls) | Up to about 90% | Up to 100% |
| Target probability of profit | ≥ 70% | 50–65% | 30–50% |
| Minimum credit (credit trades) | ≥ 20–25% of width | ≥ 33% of width | ≥ 40% of width |
| Minimum reward:risk (debit trades) | ≥ 1:1 | ≥ 1.5:1 | ≥ 2.5:1 |
| Hold through earnings | No | Defined risk only | Yes |
| Naked (undefined-risk) options | Never | Never | Never |

**Honesty check:** delta-based probability of profit is risk-neutral, so expected value is roughly zero before any edge. The edge has to come from IV vs realized volatility, event pricing, or the directional view. A trade that's negative after slippage is rejected.

**Early assignment:** with American-style options, an early assignment can briefly need more capital than your budget, even though the spread's maximum loss doesn't change. This is flagged whenever a short leg is in the money or an ex-dividend date falls in the window.

## 10. Pros and cons

Each option gets these general points **plus at least one specific to the trade** (e.g. "short leg sits at R1, $108" or "long leg spans the earnings date").

| Structure | Pros | Cons |
|---|---|---|
| Debit spread | Max loss and profit known up front; cheaper than a single option; little IV exposure | Profit capped at the short strike; needs the move in time; time decay works against you |
| Credit spread | High probability of profit; wins if the stock goes sideways or your way; time decay helps | Small gain vs a larger loss; poor value when IV is low; gap risk through the short strike |
| Butterfly | Very high reward:risk; cheap | Needs price near the center near expiry; small gains before then; 4 legs mean more fees and slippage |
| Iron condor | Profits across a range; time decay and falling IV both help | Loses on a breakout; needs adjustments; 4 legs |
| Calendar or diagonal | Rising IV helps; low breakeven; can sell new short options each month | Profit isn't fixed; falling IV or a big move hurts; needs active management |
| Straddle or strangle | Profits from a big move either way | Expensive; IV crush after earnings; time decay hurts every day |

## 11. Managing the trade

Always included in the answer.

| Structure | Take profit | Stop | Time rule |
|---|---|---|---|
| Debit spread | 50–75% of max gain | Lose 50% of the debit, or a close through the invalidation level | Exit with ⅓ of the time left if the move hasn't started |
| Credit spread | 50% of the credit | 2× the credit, or a close through the short strike | Close or roll at 21 DTE |
| Iron condor / iron fly | 50% (25–35% for an iron fly) | 2× the credit; if one side is tested, roll the untested side closer | 21 DTE |
| Butterfly | 50–100% return on the debit | 50% of the debit | Close in the final 5–7 days unless pinned at the center |
| Calendar / diagonal | 20–35% of the debit | 40–50% of the debit, or price > 1× EM from the strike | Close before the front-month expiry |
| Long straddle / strangle | 25–50% | 40–50% of the debit | Exit before the IV crush; time stop at 50% of DTE |
| LEAPS (long option, spread or diagonal) | 50–100% of the debit (spreads: 50–75% of max gain) | 35–50% of the debit, or a weekly close through the invalidation level | Review at each earnings report; roll or close with about 6 months left. Diagonal: roll the short call at 50% profit or 7–10 days before it expires |

## 12. What you get back

1. **Depth label** ("Quick read" or "Deep Scan") and **recommendation** (1–2 lines): *"Recommended: Option A – [structure]: [contracts] × [strikes / expiry], $[total] at risk ([x]% of your $[min]–$[max] range)"*, and whether the signals agree, are neutral, or disagree with your view.
2. **Market context:** price, trend, RSI, S1/S2, R1/R2/ceiling, earnings date (inside or outside the window), analyst consensus and target, sentiment, dark-pool read, IV rank, IV/HV, expected move.
3. **Scorecard** with the composite score.
4. **The 3 options side by side:** strategy, legs, contracts, net debit or credit, total investment including fees, % of budget used, max profit, max loss, breakeven(s), probability of profit, reward:risk, net delta and vega, profit-target and stop prices, exit date, and score.
5. **Pros and cons** for each option, including trade-specific points.
6. **Why the recommended trade wins**, and a one-line "why not" for each structure that was skipped.
7. **Management plan** and invalidation levels for each option.
8. **Data timestamps and a disclaimer.** Dark-pool and analyst data lag. Chain snapshots should be taken during market hours, because pre-market spreads are wide.

## Worked example

*Made-up stock "XYZ". Option prices are illustrative Black-Scholes-style estimates, not real quotes.*

*Shown as a Deep Scan. A Quick read would reach the same family of trades from one expiry and a reduced scorecard, with shorter pros and cons.*

**Setup:** XYZ at $100. View: **Up**. Timeframe: 6 weeks (42 DTE). Risk: **Balanced**. Budget: **$1,500–$2,000**.

**Market read:** IV rank 22 (low) and IV 30%, so EM ≈ 100 × 0.30 × √(42/365) ≈ $10. R1 $108, ceiling $112, S1 $95. Earnings in 60 days, outside the window. Composite **+0.9**: agrees with the view. Low IV favors buying premium.

| | **Option A (recommended)** | Option B | Option C |
|---|---|---|---|
| Strategy | Call debit spread | Call butterfly | Call diagonal |
| Legs | Buy 100 C / sell 108 C, 42 DTE | Buy 100 C / sell 2× 108 C / buy 116 C, 42 DTE | Buy 95 C (90 DTE) / sell 108 C (30 DTE) |
| Cost per contract | $2.60 debit + $2.60 fees = $262.60 | $2.00 debit + $5.20 fees = $205.20 | $8.40 debit + $2.60 fees = $842.60 |
| Contracts | 7 | 9 | 2 |
| Total at risk | **$1,838** (92% of $2,000) | $1,847 (92%) | $1,685 (84%) |
| Max profit (after fees) | ≈ $3,760 above $108 | ≈ $5,350 at exactly $108 | Open-ended; depends on rolling the short call |
| Breakeven | $102.60 | ≈ $102 and ≈ $114 | ≈ $103 at the front expiry |
| Reward:risk | ≈ 2:1 | ≈ 2.9:1 at the center | Not fixed |
| Score | **82** | 74 | 68 |

**Why A:** the best fit with low IV and the bullish read, with a short leg at R1 ($108), a known maximum, two legs and tight fees. B pays more only if XYZ pins near $108 at expiry. C needs active monthly management.

**Why not:** a bull put credit spread (the credit is about 28% of the width in low IV, under Balanced's 33% minimum); an iron condor (the view is directional); a long straddle (direction is known and there's no event in the window).

**Plan for A:** take profit when the spread is worth about $5.30–6.65; exit at about $1.30, or on a daily close below $95.

## Limits

- The framework and its thresholds are **common practitioner rules of thumb, not backtested values**. Treat them as a starting point.
- **LEAPS** trade thinner, so fills can be worse than the mid price shown, and a year or more of decay and volatility changes makes the estimates rougher.
- A **Quick** read checks fewer signals and one expiry, so it can miss information a Deep Scan would catch.
- Dark-pool and analyst data lag, and IBKR or delayed data can make Greeks and IV approximate.
- Recommendations are research, not advice; nothing is ever placed as an order.
