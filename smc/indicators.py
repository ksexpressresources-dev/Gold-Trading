"""Indicator filters that passed walk-forward testing (Nov 2026, research/indicator_filters.py).

Swing 1H (2 years): taking only setups on the trade's side of the DAILY EMA 200 and with
1H ADX(14) > 20 -> 78 of 208 trades, +46R, avg +0.59R (vs +0.30), max DD 5R (vs 8.5R),
profitable in 9 of 10 quarters. Scalp M15: the daily EMA 200 alone -> 10 of 19 trades, +9.4R.
RSI divergence and a London/NY session filter did not help and are not used.

DXY alignment (Dec 2026, research/daily_method.py, gold only): trade gold against the dollar's
trend - SELL only when DXY closes above its 20-day EMA, BUY only when it is below. 1H swing,
2 years: EMA200 D + DXY -> 84 trades, avg +0.65R, DD 5R, positive in both years;
EMA200 D + DXY + ADX>20 -> 48 trades, 62% win, avg +0.97R, DD 3R. Trades against the dollar
averaged -0.16R. Robust for DXY EMA 20/50/100.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

ADX_MIN = 20.0
DXY_SYMBOL = "DX-Y.NYB"
DXY_EMA = 20


def load_dxy():
    """Daily US dollar index from Yahoo, or None if it can't be fetched (the filter then stays off)."""
    from . import data
    try:
        df = data._fetch_yahoo(DXY_SYMBOL, "1d", None, 3)
        return data.drop_unclosed(df, "1d") if len(df) > DXY_EMA else None
    except Exception as e:  # noqa: BLE001
        print(f"[dxy] unavailable: {e}")
        return None


def adx(df: pd.DataFrame, n: int = 14) -> pd.Series:
    h, l, c = df["high"], df["low"], df["close"]
    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    ndm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr_ = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / atr_
    ndi = 100 * ndm.ewm(alpha=1 / n, adjust=False).mean() / atr_
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


class Filters:
    """Looks up filter values as known at a timestamp (only closed bars)."""

    def __init__(self, d1: pd.DataFrame, h1: pd.DataFrame, dxy: pd.DataFrame | None = None):
        ema = d1["close"].ewm(span=200, adjust=False).mean()
        gap = d1["close"] - ema
        gap.index = gap.index + pd.Timedelta("1D")   # a daily bar is known once it closes
        self._gap = gap
        self._ema = ema.copy(); self._ema.index = self._ema.index + pd.Timedelta("1D")
        ax = adx(h1)
        ax.index = ax.index + pd.Timedelta("1h")
        self._adx = ax
        self._dxy = None
        if dxy is not None and len(dxy):
            dc = dxy["close"]
            dg = dc - dc.ewm(span=DXY_EMA, adjust=False).mean()
            dg.index = dg.index.normalize() + pd.Timedelta("1D")   # known after the daily close
            if dg.index.tz is None:
                dg.index = dg.index.tz_localize("UTC")
            self._dxy = dg
            self._dxy_close = dc.copy(); self._dxy_close.index = dg.index

    def at(self, ts: pd.Timestamp, side: str) -> dict:
        sd = 1 if side in ("BUY", "bull") else -1
        g = self._gap.asof(ts)
        a = self._adx.asof(ts)
        ema_ok = bool(not np.isnan(g) and g * sd > 0)
        dxy_trend, dxy_ok, dxy_level = None, True, None
        if self._dxy is not None:
            dg = self._dxy.asof(ts)
            if not np.isnan(dg):
                dxy_trend = "up" if dg > 0 else "down"
                dxy_ok = bool(dg * sd < 0)          # gold moves against the dollar
                dxy_level = float(self._dxy_close.asof(ts))
        return {"dxy_trend": dxy_trend, "dxy_ok": dxy_ok, "dxy_level": dxy_level,
                "swing_ok": bool(ema_ok and dxy_ok),
                "aplus": bool(ema_ok and dxy_ok and not np.isnan(a) and a > ADX_MIN),"ema200_d": ema_ok, "ema200_d_level": None if np.isnan(g) else float(self._ema.asof(ts)),
                "adx": None if np.isnan(a) else float(a),
                "adx_ok": bool(not np.isnan(a) and a > ADX_MIN)}
