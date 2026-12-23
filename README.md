# Gold SMC Radar

A gold (GC=F) scanner built on **Smart Money Concepts**, with one combined dashboard
(H1 swing, M15 scalp and signal tracking) refreshed every hour.

1. **Fair Value Gap (FVG)**: 3-candle gap (`low[t] > high[t-2]` / `high[t] < low[t-2]`)
2. **Liquidity sweep**: price takes out a swing high/low (stop hunt)
3. **Break of Structure (BOS)** / CHoCH: a candle *closes* beyond the last swing
4. **Order Block (OB)**: the last opposite candle before the impulse that made the BOS

## H1 swing model (`scan.py`)
**BUY:** sell-side liquidity swept → bullish BOS → unmitigated bullish OB → limit entry at 50% of the OB.
SL beyond the sweep (+0.25 ATR), TP1 = 2R (close half, move SL to break-even), TP2 = leg high / 3R.
**SELL:** mirror image. Grade: sweep + BOS + OB = **B** (3/5), +1 with FVG confluence, +1 with the daily bias → **A+**.

## M15 scalping model (`scalp.py`)
**Gold (since Dec 2026): Fibonacci 50-61.8% pullback + EMA 50/200** (`smc/scalp.py`), London + New York
session (07:00-17:00 UTC). Wave = last confirmed 15m swing high/low (5 bars each side). Leading: price pulls
back into 50-61.8% of the leg and a candle closes back with the leg. Lagging: price > EMA50 > EMA200 for
buys (mirror for sells). SL beyond the last 5 candles + 0.25 ATR (min 1.5 ATR), half at 1.5R, rest at 3R,
time exit after 32 candles. **A+ / Recommended** = also on the daily EMA 200 side and against the DXY trend.
60 days of 15m gold: 31 trades, 48% win, +15.6R, max DD 2.5R; A+ 18 trades, +16.4R (+0.91R per trade in
both halves). Chosen from 27 textbook combinations in `research/method_hunt.py` (see below).

**Bitcoin and WTI** keep the older **1H Order Block zone + 15m CHoCH/BOS** model (`smc/scalp_smc.py`): the
Fibonacci model lost money there (-8.6R and -7.8R in 60 days). Enter at the close of the 15m candle that
breaks structure, SL beyond the 15m high/low inside the zone, half at 1.5R, rest at 3R.

## Indicator filters (`smc/indicators.py`)
Gold rule since Dec 2026: **trade on the daily EMA200 side AND against the dollar trend**
(DXY daily close vs its 20-day EMA: dollar up = gold sells only, dollar down = gold buys only).
"A+" = also 1H ADX(14) > 20. Tested walk-forward in `research/daily_method.py` (2 years of 1H gold,
thresholds chosen on year 1, judged on year 2):

| Filter (H1 swing) | Trades/week | Win | Avg/trade | Max DD | Year 1 / Year 2 | Decision |
|---|---|---|---|---|---|---|
| None | 1.68 | 41% | +0.27R | 8.5R | +22 / +33.5 | baseline |
| Daily EMA200 + ADX > 20 (old rule) | 0.59 | 49% | +0.58R | 5R | +20 / +22.5 | replaced |
| **Daily EMA200 + DXY** | **0.67** | **51%** | **+0.65R** | **5R** | **+26.5 / +28** | **Used ("Passes filter")** |
| **Daily EMA200 + DXY + ADX > 20** | 0.38 | 62% | +0.97R | 3R | +21.5 / +25 | **Used ("A+")** |
| Trades against DXY | 0.20 | 24% | -0.16R | 7.5R | -1.5 / -2.5 | filtered out |
| US 10-year yield alignment | 0.34 | 57% | +0.79R | 5R | +27 / +6 | weaker in year 2, not used |
| Daily ATR exhaustion | | | | | | cut trades without gain, rejected |
| OTE 62-79% entry | | | | | | worse than 50% OB, rejected |
| Previous-day high/low sweep | ~0.9 | | +0.1-0.2R | | | too weak alone, rejected |
| RSI divergence | | | | | | scalp -4.1R, rejected |
| London/NY session | | | | | | did not help, rejected |

DXY is robust to the EMA length (20/50/100 all give +0.86 to +0.97R aligned, about 0R against).
Scalp "Recommended" uses the same rule. The DXY filter applies to gold only (not Bitcoin or WTI).

## Method hunt, Dec 2026 (`research/method_hunt.py`)
Leading triggers (RSI pullback, Stochastic cross, Bollinger re-entry, daily pivot S/R, Fibonacci 50-61.8%) x
lagging confirmations (EMA 200, EMA 50/200, MACD, ADX+DI, Supertrend, daily EMA200 + DXY), walk-forward:
exit and session chosen on the first half, judged on the second.
- **H1 (2 years):** the SMC order block + daily EMA200 + DXY stayed best (+0.58R / +0.78R per trade, 56% win
  in the second half). Best textbook H1 method: Bollinger re-entry + EMA 200 in the NY session (+0.29R / +0.62R).
- **M15 (60 days):** Fibonacci 50-61.8% + EMA 50/200 in London/NY (+0.37R / +0.97R, ~3 trades a week), positive
  with EMA 200, DXY, ADX and Supertrend filters too (not with MACD). Results: `research/method_hunt.json`.

## Scalping research, Nov 2026 (`research/`)
Seven M15 methods were tested walk-forward on 60 days of 15m data with 0.4 points of cost per trade
(`research/scalp_research.json`). Only the 1H zone + 15m CHoCH model held up:

| Strategy | Test trades | Test R | Verdict |
|---|---|---|---|
| 1H zone + 15m CHoCH (daily-aligned) | 11 | +8.4R | Passed, 24/24 settings profitable |
| Asian range sweep | 18 | +7.7R | Failed on 2 years of 1H (3/36 settings profitable) |
| SMC 15m + 1H bias | 9 | +0.5R | No edge |
| EMA pullback | 52 | -0.5R | Failed |
| NY opening range breakout | 22 | -6.0R | Failed |
| Bollinger mean reversion | 58 | -5.0R | Failed |
| FVG continuation | 16 | -8.3R | Failed |

## Combined dashboard (`radar.py`, `smc/tracking.py`)
`python radar.py` runs the H1 scan, the M15 scan and the tracking, and writes **one** file,
`reports/bundle.json`, which the dashboard reads (each key is one dataset). `dashboard.html` is a copy of the page.

Tracking rebuilds every signal with the scanner's rules and judges it:
**Success** = entry hit, then price moves **100 pips ($10; 1 pip = $0.10)** in our favour before the stop ·
**Fail** = stop first, or out of time (H1 72 hours, M15 24 hours) · **Running** · **Waiting** · **Not executed**.
Tables: status per hour (24 hours), daily record (date, signals, entries, success, fail), signal log.

## Run
```bash
pip install pandas numpy requests
python radar.py             # everything, writes reports/bundle.json
python scan.py              # H1 swing report only
python scalp.py             # M15 scalp report only
```
Exit code `2` = a swing ENTRY TRIGGER or a fresh scalp ENTRY.

> Data: Yahoo Finance GC=F (gold futures), a few dollars off broker spot XAUUSD. Settings were chosen on
> the same history they are tested on, so live results may be weaker. Not financial advice.

## Public website (GitHub Pages)
`.github/workflows/radar.yml` runs `radar.py` for gold and bitcoin every 15 minutes (four rounds per run, because GitHub often starts scheduled runs late),
builds the site with `tools/build_site.py` (dashboard.html + `site/dash.js` runtime + `vendor/` libraries)
and publishes it to **https://ksexpressresources-dev.github.io/Gold-Trading/**. The page refreshes itself every 5 minutes
and can be installed on a phone with "Add to Home Screen".

One-time setup in GitHub:
1. **Settings → Pages → Build and deployment → Source: GitHub Actions**
2. Optional, for spot XAU/USD prices: **Settings → Secrets and variables → Actions → New repository secret**
   `TWELVEDATA_API_KEY` = your Twelve Data key (without it the scanner uses GC=F futures).

## Bitcoin (BTCUSD)
The same two models run on Bitcoin (`python radar.py --asset BTC`, settings in `smc/instruments.py`), shown on the same site under the **Bitcoin** tab (or directly at `btc.html`) with a bolder palette and glass tabs.

| BTC check (Yahoo BTC-USD) | Trades | Total R | Decision |
|---|---|---|---|
| H1 swing, no filter (2 years) | 254 | +21R | Used, thin edge (+0.08R/trade) |
| H1 swing + gold's filter | 79 | +3R (year 2 -8R) | Rejected |
| M15 scalp, recommended (daily EMA200 side) | 12 | +4R | Used |
| M15 scalp, against daily EMA200 | 18 | -10R | Avoid |

Success target on BTC = a **$150** move (about the same 0.27% as gold's 100 pips). Cost per scalp trade: $25.
$ risk per 0.01 lot = stop distance × 0.01. Bitcoin trades 24/7, so the workflow now runs every 15 minutes every day.

## One link for all markets
**https://ksexpressresources-dev.github.io/Gold-Trading/** opens the combined page: a liquid-glass **Gold | Bitcoin | WTI** tab bar
(a water droplet slides to the chosen market and ripples on tap), with every dashboard kept loaded underneath so switching
is instant. The last choice is remembered; `#gold`, `#btc` or `#wti` in the link opens a specific market.
`gold.html`, `btc.html` and `wti.html` still work on their own.

## WTI crude oil
Same models on WTI (`python radar.py --asset WTI`, Yahoo `CL=F` futures), on the **WTI** tab with an ocean palette.

| WTI check | Trades | Total R | Decision |
|---|---|---|---|
| H1 swing, all setups (2 years) | 214 | -33.5R | **Fails**: shown with a warning, information only |
| H1 swing + ADX > 20 | 133 | +7.5R (year 1 -5R) | Not consistent, not used |
| M15 scalp, recommended (daily EMA200) | 9 | +4.9R | Used (very small sample) |
| M15 scalp, against daily EMA200 | 5 | -1.7R | Avoid |

Success target = **25 pips ($0.25)**, 1 pip = $0.01. $ risk per 0.01 lot (10 barrels) = stop distance × 10. Cost per scalp trade: $0.04.

## Matching your broker's price
Gold uses COMEX futures (GC=F) unless a Twelve Data key is set. Since Dec 2026 the futures are **shifted to an
estimated spot price** automatically: gap = price x 2.5% per year x days to the contract's expiry (Yahoo names
the contract, e.g. "Gold Feb 27"). Calibrated on XM (4 Dec, ~$20 gap) and OANDA (23 Dec, ~$16 gap); the result
was within about $1 of OANDA:XAUUSD. Override the carry with the `GOLD_CARRY` environment variable.
WTI uses NYMEX futures (CL=F), which sit a little away from broker CFD prices. Each market page has a **Match my broker** button: type the price your broker
(e.g. XM MT5) shows, and the difference is saved on that device and applied to every price on the page (chart, zones,
entry, SL, TP, tables). Reset puts it back. The big price number is the latest live price from each scan.
