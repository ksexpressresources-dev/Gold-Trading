"""M15 scalping model: Fibonacci 50-61.8% pullback + EMA 50/200 trend (Dec 2026).

Research (research/method_hunt.py, 60 days of 15m gold, 0.4 pt cost, walk-forward):
  textbook leading triggers (RSI, Stochastic, Bollinger, pivots, Fibonacci) x lagging filters
  (EMA 200, EMA 50/200, MACD, ADX, Supertrend, daily EMA200 + DXY). The Fibonacci pullback
  confirmed by the EMA 50/200 stack in the London + New York session was the best stand-alone
  M15 method: first half +0.37R/trade, second half +0.97R/trade (53% win), ~3 trades a week,
  max DD 2.3R; it stayed positive with EMA200, DXY, ADX and Supertrend filters too.
  (The old model, 1H order block + 15m CHoCH, depended on H1 zones and traded ~1.4 times a week.)

Rules
  wave     : last confirmed 15m swing high and swing low (5 bars each side) define the leg
  leading  : price pulls back into 50-61.8% of the leg (not deeper than ~72%) and a candle
             closes back in the leg's direction (bullish close for buys, bearish for sells)
  lagging  : EMA 50 and EMA 200 stacked with the trade (price > EMA50 > EMA200 for buys)
  session  : the signal candle closes between 07:00 and 17:00 UTC (15:00-01:00 MYT)
  exits    : entry at the next open; SL beyond the last 5 candles' extreme + 0.25 ATR (at least
             1.5 ATR); TP 3R, half can be taken at 1.5R; time exit after 32 candles (8h)
States per leg
  WATCH     trend and leg are valid, waiting for the pullback into the Fibonacci zone
  IN ZONE   price is in the zone, waiting for the confirmation candle
  ENTRY     confirmation candle just closed -> enter now
  IN TRADE  entered earlier, still open
  WIN/LOSS/TIME EXIT finished; INVALID (leg broken before entry); REPLACED (new leg)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import engine
from .indicators import Filters


@dataclass
class ScalpConfig:
    rr: float = 3.0               # final target, in R
    half_rr: float = 1.5          # optional partial
    swing: int = 5                # bars each side to confirm a 15m swing
    fib_lo: float = 0.5           # zone = 50% ...
    fib_hi: float = 0.618         # ... to 61.8% of the leg
    max_depth: float = 0.718      # deeper pullback = no trigger
    sl_bars: int = 5
    sl_buf_atr: float = 0.25
    min_sl_atr: float = 1.5
    max_hold: int = 32            # 15m bars (8 hours)
    session: tuple = (7, 17)      # UTC hours of the signal candle
    max_wait: int = 96            # bars a leg stays tradable (24h)
    cost: float = 0.4             # spread + slippage, points


def _sessions(ts: pd.Timestamp) -> str:
    h = ts.hour
    if 12 <= h < 21:
        return "New York" if h >= 13 else "London/NY overlap"
    if 7 <= h < 12:
        return "London"
    if h >= 22 or h < 7:
        return "Asia"
    return "Closed"


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def run(m15: pd.DataFrame, h1: pd.DataFrame, d1: pd.DataFrame,
        cfg: ScalpConfig | None = None, dxy: pd.DataFrame | None = None) -> dict:
    cfg = cfg or ScalpConfig()
    o, h, l, c = (m15[k].to_numpy() for k in ("open", "high", "low", "close"))
    t15 = m15.index
    n, w = len(m15), cfg.swing
    a15 = engine.atr(m15)
    e50, e200 = _ema(c, 50), _ema(c, 200)
    st15 = engine.run(m15, engine.Config(swing_len=2))      # chart context only (BOS/CHoCH marks)
    filt = Filters(d1, h1, dxy)
    hr = t15.hour

    rows: list[dict] = []
    last_hi = last_lo = None
    cur = None            # the leg being watched
    busy_until = -1       # one trade at a time
    for t in range(2 * w, n):
        p = t - w
        new_leg = False
        if h[p] == h[p - w:t + 1].max():
            last_hi, new_leg = (p, h[p]), True
        if l[p] == l[p - w:t + 1].min():
            last_lo, new_leg = (p, l[p]), True
        if new_leg and last_hi and last_lo:
            (ih, ph), (il, pl) = last_hi, last_lo
            rng = ph - pl
            if cur is not None and cur["state"] in ("WATCH", "IN ZONE"):
                cur["state"] = "REPLACED"
            cur = None
            if rng > 0:
                sd = 1 if il < ih else -1          # low then high = up leg -> buy the pullback
                if sd > 0:
                    z_top, z_bot, inval = ph - cfg.fib_lo * rng, ph - cfg.fib_hi * rng, ph - cfg.max_depth * rng
                    origin = pl
                else:
                    z_bot, z_top, inval = pl + cfg.fib_lo * rng, pl + cfg.fib_hi * rng, pl + cfg.max_depth * rng
                    origin = ph
                cur = dict(side="BUY" if sd > 0 else "SELL", sd=sd, grade="FIB", htf_aligned=False,
                           zone_bottom=z_bot, zone_top=z_top, h1_sl=origin, h1_tp1=ph if sd > 0 else pl,
                           fib_depth=inval, leg_high=ph, leg_low=pl, rng=rng, born=t,
                           created=t15[t] + pd.Timedelta("15min"), state="WATCH", touch=None, ext=None,
                           entry_t=None, entry=None, sl=None, tp=None, tp_half=None, exit_t=None,
                           result_r=None, risk=None)
                rows.append(cur)
        if cur is None or cur["state"] not in ("WATCH", "IN ZONE"):
            continue
        r, sd, rng = cur, cur["sd"], cur["rng"]
        if t - r["born"] > cfg.max_wait:
            r["state"] = "EXPIRED"; continue
        # leg broken (price beyond its origin) before an entry
        if (sd > 0 and l[t] < r["leg_low"]) or (sd < 0 and h[t] > r["leg_high"]):
            r["state"] = "INVALID"; continue
        z_near = r["zone_top"] if sd > 0 else r["zone_bottom"]
        touched = (l[t] <= z_near) if sd > 0 else (h[t] >= z_near)
        if touched and r["state"] == "WATCH":
            r["state"], r["touch"] = "IN ZONE", t15[t]
        deep_ok = (l[t] >= r["fib_depth"] - 0.1 * rng) if sd > 0 else (h[t] <= r["fib_depth"] + 0.1 * rng)
        candle_ok = (c[t] > o[t] and c[t] > z_near - 0.05 * rng) if sd > 0 else (c[t] < o[t] and c[t] < z_near + 0.05 * rng)
        trend_ok = (c[t] > e50[t] > e200[t]) if sd > 0 else (c[t] < e50[t] < e200[t])
        ses_ok = cfg.session[0] <= hr[t] < cfg.session[1]
        if not (touched and deep_ok and candle_ok and trend_ok and ses_ok) or t <= busy_until:
            continue
        # ---- entry ----
        live = t == n - 1
        e = c[t] if live else o[t + 1]
        ext = l[max(0, t - cfg.sl_bars + 1):t + 1].min() if sd > 0 else h[max(0, t - cfg.sl_bars + 1):t + 1].max()
        sl = ext - sd * cfg.sl_buf_atr * a15[t]
        if (e - sl) * sd < cfg.min_sl_atr * a15[t]:
            sl = e - sd * cfg.min_sl_atr * a15[t]
        risk = (e - sl) * sd
        tp = e + sd * cfg.rr * risk
        r.update(entry_t=t15[t], entry=e, sl=sl, tp=tp, tp_half=e + sd * cfg.half_rr * risk, risk=risk,
                 ext=ext, state="ENTRY" if live else "IN TRADE")
        res, k = None, t
        for k in range(t + 1, min(n, t + 1 + cfg.max_hold)):
            if (sd > 0 and l[k] <= sl) or (sd < 0 and h[k] >= sl):
                res = -1.0; break
            if (sd > 0 and h[k] >= tp) or (sd < 0 and l[k] <= tp):
                res = cfg.rr; break
        if res is not None:
            r.update(state="WIN" if res > 0 else "LOSS", exit_t=t15[k], result_r=res - cfg.cost / risk)
        elif t + cfg.max_hold < n:
            kk = t + cfg.max_hold
            r.update(state="TIME EXIT", exit_t=t15[kk], result_r=(c[kk] - e) * sd / risk - cfg.cost / risk)
        busy_until = k if res is not None else t + cfg.max_hold
        cur = None

    for r in rows:
        fl = filt.at(r["entry_t"] + pd.Timedelta("15min") if r["entry_t"] is not None else t15[-1] + pd.Timedelta("15min"), r["side"])
        r["ema200_d"], r["adx"] = fl["ema200_d"], fl["adx"]
        r["dxy_ok"], r["dxy_trend"] = fl["dxy_ok"], fl["dxy_trend"]
        r["daily_ok"] = fl["swing_ok"]
        sd = r.pop("sd")
        i = min(n - 1, t15.searchsorted(r["entry_t"]) if r["entry_t"] is not None else n - 1)
        r["ema_ok"] = bool((c[i] > e50[i] > e200[i]) if sd > 0 else (c[i] < e50[i] < e200[i]))
        # every entry already has the EMA 50/200 stack; "Recommended" (A+) also agrees with the
        # daily EMA 200 + DXY rule: +0.91R/trade in both test halves (18 trades) vs +0.50R for all
        r["reco"] = bool(r["ema_ok"] and r["daily_ok"])
        r["htf_aligned"] = bool(r["daily_ok"])
        r["grade"] = "A+" if r["ema_ok"] and r["daily_ok"] else "A" if r["ema_ok"] else "B"

    done = [r for r in rows if r["result_r"] is not None]
    rr = np.array([r["result_r"] for r in done]) if done else np.array([])
    aligned = np.array([r["result_r"] for r in done if r["reco"]]) if done else np.array([])
    eq = np.cumsum(rr) if len(rr) else np.array([0.0])
    stats = {
        "trades": int(len(rr)), "win_rate": float((rr > 0).mean() * 100) if len(rr) else None,
        "total_r": float(rr.sum()) if len(rr) else None, "avg_r": float(rr.mean()) if len(rr) else None,
        "max_dd_r": float((np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()) if len(rr) else None,
        "aligned_trades": int(len(aligned)),
        "aligned_win": float((aligned > 0).mean() * 100) if len(aligned) else None,
        "aligned_r": float(aligned.sum()) if len(aligned) else None,
        "median_sl": float(np.median([r["risk"] for r in done])) if done else None,
    }
    return {"rows": rows, "stats": stats, "st15": st15, "atr15": float(a15[-1]),
            "session": _sessions(t15[-1]), "trend15": st15.trend,
            "trend1h": ("bull" if c[-1] > e50[-1] > e200[-1] else "bear" if c[-1] < e50[-1] < e200[-1] else "mixed"),
            "ema50": float(e50[-1]), "ema200": float(e200[-1])}
