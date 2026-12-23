"""Find the most reliable well-known method for gold, separately for H1 intraday and M15 scalping.

Every method = one LEADING trigger (tells us early that a turn may come) + one LAGGING
confirmation (tells us the trend agrees). All are textbook tools:

  leading:  RSI(14) pullback, Stochastic(14,3) cross, Bollinger(20,2) band re-entry,
            daily pivot point S1/PP/R1 rejection, Fibonacci 50-61.8% pullback of the last swing,
            SMC order block (our current model, H1 only)
  lagging:  EMA 200 side, EMA 50/200 stack, MACD(12,26,9) histogram, ADX(14) > 20 with +DI/-DI,
            Supertrend(10,3), daily EMA 200 + DXY (current gold filter)

Exits are fixed in advance: SL beyond the last 5 bars' extreme + 0.25 ATR (or 1.5 ATR, whichever is
wider), TP at 1.5R / 2R / 3R, time exit after 48 H1 or 32 M15 bars. Entry at the next bar's open,
0.4 points of cost per trade, one trade at a time, stop wins if both are hit in one bar.

Walk-forward: each method's exit (RR) and session are chosen on the FIRST half only; the method is
then ranked by how it did in the SECOND half. A method is "reliable" only if both halves are positive.
Data: Yahoo GC=F (2 years of 1H, 60 days of 15m), DX-Y.NYB. Run: python research/method_hunt.py
"""
from __future__ import annotations

import itertools
import json
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from smc import data, engine  # noqa: E402
from smc.indicators import adx as adx_fn  # noqa: E402

COST = 0.4
CACHE = Path(os.environ.get("RESEARCH_CACHE", ROOT / "reports" / "method_hunt.pkl"))
OUT = ROOT / "research" / "method_hunt.json"


def load():
    if CACHE.exists():
        return pickle.loads(CACHE.read_bytes())
    y = data._fetch_yahoo
    d = {"h1": data.drop_unclosed(y("GC=F", "1h", None, 3), "1h"),
         "m15": data.drop_unclosed(y("GC=F", "15m", None, 3), "15m"),
         "d1": data.drop_unclosed(y("GC=F", "1d", None, 3), "1d"),
         "dxy": y("DX-Y.NYB", "1d", None, 3)}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps(d))
    return d


# ---------------------------------------------------------------- indicators
def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def stoch(df, n=14, k=3, dd=3):
    lo, hi = df["low"].rolling(n).min(), df["high"].rolling(n).max()
    kk = (100 * (df["close"] - lo) / (hi - lo).replace(0, np.nan)).rolling(k).mean()
    return kk, kk.rolling(dd).mean()


def atr_s(df, n=14):
    return pd.Series(engine.atr(df, n), index=df.index)


def supertrend(df, n=10, m=3.0):
    a = atr_s(df, n).to_numpy()
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    mid = (h + l) / 2
    up, dn = mid - m * a, mid + m * a
    fu, fd = up.copy(), dn.copy()
    d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = max(up[i], fu[i - 1]) if c[i - 1] > fu[i - 1] else up[i]
        fd[i] = min(dn[i], fd[i - 1]) if c[i - 1] < fd[i - 1] else dn[i]
        d[i] = 1 if c[i] > fd[i - 1] else -1 if c[i] < fu[i - 1] else d[i - 1]
    return pd.Series(d, index=df.index)


def daily_known(series, idx):
    """Daily value known at each intraday bar (from the last fully closed day)."""
    s = series.copy()
    s.index = s.index.normalize() + pd.Timedelta("1D")
    if s.index.tz is None:
        s.index = s.index.tz_localize("UTC")
    return s.reindex(s.index.union(idx)).ffill().reindex(idx)


def pivots(df):
    """Classic daily floor pivots from the previous UTC day, per intraday bar."""
    day = df.index.normalize()
    g = df.groupby(day).agg(H=("high", "max"), L=("low", "min"), C=("close", "last")).shift(1)
    pp = (g["H"] + g["L"] + g["C"]) / 3
    r1, s1 = 2 * pp - g["L"], 2 * pp - g["H"]
    f = lambda x: x.reindex(day).to_numpy()
    return f(pp), f(r1), f(s1)


# ---------------------------------------------------------------- signals
def build(df, d):
    c, h, l, o = df["close"], df["high"], df["low"], df["open"]
    X = {}
    # lagging (trend direction: +1 / -1 / 0)
    e200, e50 = ema(c, 200), ema(c, 50)
    macd = ema(c, 12) - ema(c, 26)
    hist = macd - ema(macd, 9)
    hh, ll = h.diff(), -l.diff()
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    at = tr.ewm(alpha=1 / 14, adjust=False).mean()
    pdi = 100 * pd.Series(np.where((hh > ll) & (hh > 0), hh, 0.0), index=df.index).ewm(alpha=1 / 14, adjust=False).mean() / at
    ndi = 100 * pd.Series(np.where((ll > hh) & (ll > 0), ll, 0.0), index=df.index).ewm(alpha=1 / 14, adjust=False).mean() / at
    ax = adx_fn(df)
    d_gap = daily_known(d["d1"]["close"] - ema(d["d1"]["close"], 200), df.index)
    x_gap = daily_known(d["dxy"]["close"] - ema(d["dxy"]["close"], 20), df.index)
    sgn = lambda s: np.sign(s.fillna(0)).to_numpy()
    X["lag"] = {
        "EMA200": sgn(c - e200),
        "EMA50/200": np.where((c > e50) & (e50 > e200), 1, np.where((c < e50) & (e50 < e200), -1, 0)),
        "MACD": sgn(hist),
        "ADX+DI": np.where(ax > 20, sgn(pdi - ndi), 0),
        "Supertrend": supertrend(df).to_numpy(),
        "DailyEMA200+DXY": np.where(sgn(d_gap) == -sgn(x_gap), sgn(d_gap), 0),
        "none": np.ones(len(df)) * 9,   # 9 = both sides allowed
    }
    # leading (+1 buy trigger, -1 sell trigger, on the bar's close)
    r = rsi(c)
    k, ks = stoch(df)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    bu, bl = mid + 2 * sd, mid - 2 * sd
    pp, r1, s1 = pivots(df)
    cn, hn, ln, on = c.to_numpy(), h.to_numpy(), l.to_numpy(), o.to_numpy()
    piv_buy = ((ln <= s1) & (cn > s1)) | ((ln <= pp) & (cn > pp) & (on > pp))
    piv_sell = ((hn >= r1) & (cn < r1)) | ((hn >= pp) & (cn < pp) & (on < pp))
    T = {
        "RSI pullback": np.where((r.shift() < 40) & (r >= 40), 1, np.where((r.shift() > 60) & (r <= 60), -1, 0)),
        "Stochastic cross": np.where((k.shift() < ks.shift()) & (k > ks) & (k.shift() < 25), 1,
                                     np.where((k.shift() > ks.shift()) & (k < ks) & (k.shift() > 75), -1, 0)),
        "Bollinger re-entry": np.where((c.shift() < bl.shift()) & (c > bl), 1, np.where((c.shift() > bu.shift()) & (c < bu), -1, 0)),
        "Pivot S/R rejection": np.where(piv_buy, 1, np.where(piv_sell, -1, 0)),
        "Fibonacci 50-61.8%": fib_trigger(df),
    }
    X["lead"] = T
    X["atr"] = at.to_numpy()
    return X


def fib_trigger(df, n=5):
    """Price retraces 50-61.8% of the last confirmed swing leg and closes back in the leg's direction."""
    h, l, c, o = (df[k].to_numpy() for k in ("high", "low", "close", "open"))
    out = np.zeros(len(c))
    last_hi = last_lo = None
    for t in range(2 * n, len(c)):
        p = t - n
        if h[p] == h[p - n:t + 1].max():
            last_hi = (p, h[p])
        if l[p] == l[p - n:t + 1].min():
            last_lo = (p, l[p])
        if not last_hi or not last_lo:
            continue
        (ih, ph), (il, pl) = last_hi, last_lo
        rng = ph - pl
        if rng <= 0:
            continue
        if il < ih:   # up leg -> buy the pullback
            z_hi, z_lo = ph - 0.5 * rng, ph - 0.618 * rng
            if l[t] <= z_hi and l[t] >= z_lo - 0.1 * rng and c[t] > o[t] and c[t] > z_hi - 0.05 * rng:
                out[t] = 1
        else:         # down leg -> sell the pullback
            z_lo, z_hi = pl + 0.5 * rng, pl + 0.618 * rng
            if h[t] >= z_lo and h[t] <= z_hi + 0.1 * rng and c[t] < o[t] and c[t] < z_lo + 0.05 * rng:
                out[t] = -1
    return out


def simulate(df, sig, atr, rr, hold, session=None):
    h, l, c, o = (df[k].to_numpy() for k in ("high", "low", "close", "open"))
    hr = df.index.hour
    n, t, rows = len(c), 0, []
    while t < n - 2:
        sd = sig[t]
        if sd == 0 or np.isnan(atr[t]) or (session and not (session[0] <= hr[t] < session[1])):
            t += 1
            continue
        e = o[t + 1]
        ext = l[max(0, t - 4):t + 1].min() if sd > 0 else h[max(0, t - 4):t + 1].max()
        sl = ext - sd * 0.25 * atr[t]
        if (e - sl) * sd < 1.5 * atr[t]:
            sl = e - sd * 1.5 * atr[t]
        risk = (e - sl) * sd
        tp = e + sd * rr * risk
        res, k = None, t + 1
        for k in range(t + 1, min(n, t + 1 + hold)):
            if (sd > 0 and l[k] <= sl) or (sd < 0 and h[k] >= sl):
                res = -1.0; break
            if (sd > 0 and h[k] >= tp) or (sd < 0 and l[k] <= tp):
                res = rr; break
        if res is None:
            res = (c[k] - e) * sd / risk
        rows.append((df.index[t], res - COST / risk))
        t = k + 1
    return rows


def st(rows):
    r = np.array([x for _, x in rows])
    if not len(r):
        return {"n": 0, "win": 0.0, "R": 0.0, "avg": 0.0, "dd": 0.0}
    eq = np.cumsum(r)
    dd = float((np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max())
    return {"n": int(len(r)), "win": round(float((r > 0).mean() * 100), 1), "R": round(float(r.sum()), 1),
            "avg": round(float(r.mean()), 3), "dd": round(dd, 1)}


def smc_rows(d, use_filter):
    """Our current H1 model, for comparison (filter = daily EMA200 + DXY)."""
    from smc.indicators import Filters
    h1, cfg = d["h1"], engine.Config()
    s = engine.run(h1, cfg, engine.trend_series(d["d1"], cfg))
    f = Filters(d["d1"], h1, d["dxy"])
    out = []
    for x in s.setups:
        if x.status in ("WIN", "LOSS"):
            t = h1.index[x.created]
            if not use_filter or f.at(t + pd.Timedelta("1h"), x.side)["swing_ok"]:
                out.append((t, x.result_r))
    return out


def hunt(name, df, d, hold, sessions, min_n):
    X = build(df, d)
    split = df.index[len(df) // 2]
    weeks = (df.index[-1] - df.index[0]).days / 7
    results = []
    for (tn, trig), (ln_, lag) in itertools.product(X["lead"].items(), X["lag"].items()):
        sig = np.where(lag == 9, trig, np.where(trig == lag, trig, 0))
        best = None
        for rr, ses in itertools.product((1.5, 2.0, 3.0), sessions):
            rows = simulate(df, sig, X["atr"], rr, hold, ses)
            a = st([x for x in rows if x[0] < split])
            if a["n"] >= min_n and (best is None or a["avg"] > best[0]["avg"]):
                best = (a, rr, ses, rows)
        if best is None:
            continue
        a, rr, ses, rows = best
        b = st([x for x in rows if x[0] >= split])
        results.append({"lead": tn, "lag": ln_, "rr": rr, "session": ses, "first": a, "second": b,
                        "all": st(rows), "per_week": round(st(rows)["n"] / weeks, 2),
                        "both_positive": a["R"] > 0 and b["R"] > 0})
    results.sort(key=lambda z: (z["both_positive"], z["second"]["avg"]), reverse=True)
    print(f"\n=== {name}: {df.index[0].date()} -> {df.index[-1].date()}, split {split.date()}, {weeks:.0f} weeks ===")
    print(f"  methods tested: {len(results)}, positive in both halves: {sum(r['both_positive'] for r in results)}")
    for r in results[:12]:
        print(f"  {'OK ' if r['both_positive'] else '   '}{r['lead']:20s} + {r['lag']:16s} rr={r['rr']} ses={r['session']} "
              f"| 1st n={r['first']['n']:3d} avg={r['first']['avg']:+.2f} | 2nd n={r['second']['n']:3d} "
              f"win={r['second']['win']:.0f}% avg={r['second']['avg']:+.2f} R={r['second']['R']:+.1f} | "
              f"all {r['per_week']}/wk R={r['all']['R']:+.1f} DD={r['all']['dd']}")
    return results, split


def main():
    d = load()
    out = {}
    res, split = hunt("H1 intraday", d["h1"], d, 48, [None, (7, 17), (12, 20)], 25)
    smc_all, smc_f = smc_rows(d, False), smc_rows(d, True)
    for nm, rows in (("SMC order block (current)", smc_all), ("SMC order block + DailyEMA200+DXY (current)", smc_f)):
        a, b = st([x for x in rows if x[0] < split]), st([x for x in rows if x[0] >= split])
        print(f"  ref {nm:44s} | 1st n={a['n']} avg={a['avg']:+.2f} | 2nd n={b['n']} win={b['win']:.0f}% avg={b['avg']:+.2f} R={b['R']:+.1f}")
        res.append({"lead": nm, "lag": "-", "first": a, "second": b, "all": st(rows), "both_positive": a["R"] > 0 and b["R"] > 0, "reference": True})
    out["h1"] = res
    res15, _ = hunt("M15 scalping", d["m15"], d, 32, [None, (7, 17), (12, 17)], 15)
    out["m15"] = res15
    OUT.write_text(json.dumps(out, indent=1, default=str))
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
