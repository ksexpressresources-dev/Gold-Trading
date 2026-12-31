# Gold Daily Map for MetaTrader 5

`GoldDailyMap.mq5` draws the Gold Radar daily map straight on your MT5 chart, using **your broker's
prices** (e.g. XM `GOLD#`), in Malaysia time (GMT+8). It finds your broker's server time zone by itself.

On the chart:
- Entry zones (SELL 1-3 or BUY 1-3, ★ = most confluence), targets TP1-3, the invalidation line
- Today's Asia range box (07:00-15:00 MYT), London open 16:00 and NY open 21:00 lines,
  London (15:00-18:00) and NY (20:00-23:00) kill zones shaded for the last 3 days
- A trend channel: linear-regression midline with upper / lower lines at ±2 standard deviations over the
  last 96 M30 bars (2 days), extended to the right; the panel says UP / DOWN / SIDEWAYS, the slope in $/hour
  and whether price sits near the upper line, the lower line or the middle
- A panel with the bias (daily EMA 200 + dollar index trend), the London / NY plan, targets and invalidation

Levels: previous day high / low / close, daily pivots, week open, last week's high / low, today's
range, M15 EMA 50/200, round numbers, unfilled H1 fair value gaps and untaken H1 swing highs / lows.
Nearby levels are merged into zones. It redraws every 60 seconds.

## Install (MT5 desktop, Windows or Mac)
1. In MT5: **File → Open Data Folder → MQL5 → Indicators**, and copy `GoldDailyMap.mq5` there.
2. Open **MetaEditor** (F4), open the file and press **Compile** (F7). It should show 0 errors.
3. Back in MT5, **Navigator → Indicators → GoldDailyMap**: drag it onto a **GOLD# M30** chart.
4. Turn on **Chart shift** (toolbar button, or right-click → Properties) so the labels to the right of
   the last candle are visible.
5. If your broker names the dollar index differently, type it in the input `Dollar index symbol`. If the
   broker has no dollar index, the bias uses the daily EMA 200 only (the panel says so).

The MT5 phone app cannot run custom indicators. Use it on MT5 desktop, a Windows VPS, or the web map.
Not financial advice. Always use a stop loss.
