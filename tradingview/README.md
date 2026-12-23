# Gold Radar for TradingView

Two indicators, one per timeframe (each uses its own tested method):
- `gold_radar.pine`: **H1 swing**, SMC order block + daily EMA 200 + DXY (use on a 1H chart).
- `gold_scalp_fib.pine`: **M15 scalp**, Fibonacci 50-61.8% pullback + EMA 50/200 in London/NY, A+ when the
  daily EMA 200 and DXY agree (use on a 15m chart).

## Gold Radar SMC (H1)

`gold_radar.pine` is a Pine Script v6 indicator that draws the Gold Radar model on your own chart:
liquidity sweeps, BOS/CHoCH, the order-block zone, entry (50% OB), SL, TP1 (2R) and TP2,
plus a status panel with the daily EMA 200 side, the dollar trend (TVC:DXY vs its 20-day EMA),
ADX and which direction is allowed today. It works on the free TradingView plan.

## Add it
1. Open a chart of **OANDA:XAUUSD** on the **1H** timeframe (15m for the scalp indicator).
2. Open **Pine Editor** (bottom of the screen), delete the sample code, paste all of `gold_radar.pine`.
3. Click **Save**, then **Add to chart**. Repeat with `gold_scalp_fib.pine` in a new Pine Editor tab.

## Alerts
Alert (clock icon) → Condition: **Gold Radar** → **Any alert() function call** → once per bar close.
You get a message for each new setup, entry fill, TP1 and close. To be alerted only for setups that
pass the filter, pick **New setup that passes the filter** instead.

## Labels
- **A+**: daily EMA 200 side + against the dollar trend + ADX > 20 (best in testing: 62% win, +0.97R/trade).
- **PASS**: daily EMA 200 side + against the dollar trend (+0.65R/trade, both test years positive).
- **FAILS FILTER**: grey; skip it or use a smaller size.

The indicator re-creates the scanner's logic in Pine, so small differences from the website can
appear (different data feed and candle times). Not financial advice.
