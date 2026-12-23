"""Which additions make the gold SMC system best for a daily trader?

Walk-forward on ~2 years of 1H gold (Yahoo GC=F): every threshold is chosen on year 1 and
judged on year 2; an idea passes only if it beats the baseline in BOTH years.

Tested on the H1 swing model (sweep -> BOS -> OB, limit at 50% OB, TP1 2R/BE/TP2):
  A. baseline (no filter) and the current filter (daily EMA200 side + 1H ADX>20)
  B. daily ATR exhaustion: skip setups once the day's range already used k x daily ATR
  C. DXY / US10Y alignment: sell gold only when the dollar / yields trend up (and vice versa)
  D. OTE entry: limit at the 70.5% retracement of the impulse leg instead of 50% of the OB
New model for more trades per day:
  E. previous-day high/low sweep: price takes PDH (PDL), closes back inside -> fade it
Costs: 0.4 price points per trade.  Run: python research/daily_method.py
"""
from __future__ import annotations

import copy
import itertools
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from smc import data, engine  # noqa: E402
from smc.indicators import Filters  # noqa: E402

COST = 0.4
CACHE = Path(os.environ.get("RESEARCH_CACHE", ROOT / "reports" / "daily_method.pkl"))


def load():
    if CACHE.exists():
        return pickle.loads(CACHE.read_bytes())
    d = {
        "h1": data.drop_unclosed(data.fetch("GC=F", "1h"), "1h"),
        "d1": data.drop_unclosed(data.fetch("GC=F", "1d"), "1d"),
        "dxy": data._fetch_yahoo("DX-Y.NYB", "1d", None, 3),
        "tnx": data._fetch_yahoo("^TNX", "1d", None, 3),
    }
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_bytes(pickle.dumps(d))
    return d


def stats(rs):
    r = np.asarray(rs, float)
    if not len(r):
        return dict(n=0, win=0.0, R=0.0, avg=0.0, dd=0.0)
    eq = np.cumsum(r)
    dd = (np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()
    return dict(n=len(r), win=(r > 0).mean() * 100, R=r.sum(), avg=r.mean(), dd=dd)


def line(name, rows, split, weeks):
    a = [r for t, r in rows if t < split]
    b = [r for t, r in rows if t >= split]
    s, sa, sb = stats([r for _, r in rows]), stats(a), stats(b)
    print(f"  {name:44s} n={s['n']:3d} ({s['n'] / weeks:4.2f}/wk) win={s['win']:3.0f}% "
          f"R={s['R']:+6.1f} avg={s['avg']:+.2f} DD={s['dd']:4.1f} | Y1 {sa['R']:+6.1f} ({sa['avg']:+.2f}) "
          f"Y2 {sb['R']:+6.1f} ({sb['avg']:+.2f})")
    return sa, sb


# ---------------------------------------------------------------- H1 swing model and filters
def swing(d):
    h1, d1 = d["h1"], d["d1"]
    cfg = engine.Config()
    st = engine.run(h1, cfg, engine.trend_series(d1, cfg))
    return st, cfg


def known_daily(series, ts):
    """Value of a daily series from the last day fully closed before ts."""
    s = series.copy()
    s.index = s.index.normalize() + pd.Timedelta("1D")
    return s.asof(ts.normalize())


def features(d, st):
    h1 = d["h1"]
    filt = Filters(d["d1"], h1)
    atr_d = pd.Series(engine.atr(d["d1"]), index=d["d1"].index)
    day = h1.index.normalize()
    hi, lo = h1["high"].to_numpy(), h1["low"].to_numpy()
    dxy_up = (d["dxy"]["close"] > d["dxy"]["close"].ewm(span=20, adjust=False).mean())
    tnx_up = (d["tnx"]["close"] > d["tnx"]["close"].ewm(span=20, adjust=False).mean())
    out = {}
    for s in st.setups:
        t = s.created
        ts = h1.index[t] + pd.Timedelta("1h")
        f = filt.at(ts, s.side)
        same = np.where(day == day[t])[0]
        same = same[same <= t]
        rng = hi[same].max() - lo[same].min()
        ad = known_daily(atr_d, ts)
        sd = 1 if s.side == "BUY" else -1
        du, tu = known_daily(dxy_up.astype(float), ts), known_daily(tnx_up.astype(float), ts)
        out[id(s)] = {
            "filter": f["ema200_d"] and f["adx_ok"],
            "exhaust": rng / ad if ad and not np.isnan(ad) else np.nan,
            # gold moves against the dollar and yields: a SELL is aligned when they trend up
            "dxy_ok": (du == 1.0) if sd < 0 else (du == 0.0),
            "tnx_ok": (tu == 1.0) if sd < 0 else (tu == 0.0),
            "time": h1.index[t],
        }
    return out


def ote_variant(d, st, cfg, level=0.705):
    """Re-simulate each setup with its limit at the OTE retracement of the impulse leg."""
    h1 = d["h1"]
    o, h, l, c = (h1[k].to_numpy() for k in ("open", "high", "low", "close"))
    a = engine.atr(h1)
    n = len(h1)
    rows = []
    for s in st.setups:
        t, sd = s.created, (1 if s.side == "BUY" else -1)
        seg = slice(max(0, s.sweep_idx), t + 1)
        if sd > 0:
            lo_, hi_ = l[seg].min(), h[seg].max()
            entry = hi_ - level * (hi_ - lo_)
        else:
            lo_, hi_ = l[seg].min(), h[seg].max()
            entry = lo_ + level * (hi_ - lo_)
        if (entry - s.sl) * sd <= 0.2 * a[t]:
            continue
        x = copy.copy(s)
        x.status, x.fill_idx, x.exit_idx, x.tp1_hit, x.result_r = "PENDING", None, None, False, 0.0
        x.entry = entry
        risk = (entry - s.sl) * sd
        x.tp1 = entry + sd * 2 * risk
        x.tp2 = entry + sd * max(abs(s.tp2 - s.entry) / s.risk, 3.0) * risk
        for k in range(t + 1, n):
            engine._manage(x, k, h[k], l[k], c[k], cfg)
            if x.status not in ("PENDING", "FILLED"):
                break
        if x.status in ("WIN", "LOSS"):
            rows.append((h1.index[t], x.result_r - COST / risk, s))
    return rows


# ---------------------------------------------------------------- previous-day high / low sweep
def pdhl(d, rr=2.0, session=None, bias=None, confirm=False, hold=24):
    h1 = d["h1"]
    o, h, l, c = (h1[k].to_numpy() for k in ("open", "high", "low", "close"))
    a = engine.atr(h1)
    day = h1.index.normalize()
    daily = h1.groupby(day).agg(H=("high", "max"), L=("low", "min"))
    prev = daily.shift(1)
    PDH = prev["H"].reindex(day).to_numpy()
    PDL = prev["L"].reindex(day).to_numpy()
    filt = Filters(d["d1"], h1) if bias else None
    hr = h1.index.hour
    n, rows, used, busy = len(h1), [], set(), -1
    for t in range(1, n - 1):
        if t <= busy or np.isnan(PDH[t]):
            continue
        if session and not (session[0] <= hr[t] < session[1]):
            continue
        for sd, lvl, cond in ((-1, PDH[t], h[t] > PDH[t] and c[t] < PDH[t]),
                              (1, PDL[t], l[t] < PDL[t] and c[t] > PDL[t])):
            if not cond or (day[t], sd) in used:
                continue
            used.add((day[t], sd))
            ts = h1.index[t] + pd.Timedelta("1h")
            if bias:
                f = filt.at(ts, "BUY" if sd > 0 else "SELL")
                if bias == "ema" and not f["ema200_d"]:
                    continue
                if bias == "ema_adx" and not (f["ema200_d"] and f["adx_ok"]):
                    continue
            j = t
            if confirm:  # wait for a close beyond the sweep candle's body (micro break of structure)
                trig = l[t] if sd < 0 else h[t]
                j = next((k for k in range(t + 1, min(n, t + 4)) if (c[k] < trig if sd < 0 else c[k] > trig)), None)
                if j is None:
                    continue
            entry = c[j]
            ext = h[t:j + 1].max() if sd < 0 else l[t:j + 1].min()
            sl = ext + (-sd) * 0.1 * a[t]
            risk = (entry - sl) * sd
            if risk <= 0.2:
                continue
            tp = entry + sd * rr * risk
            res = None
            for k in range(j + 1, min(n, j + 1 + hold)):
                if (sd > 0 and l[k] <= sl) or (sd < 0 and h[k] >= sl):
                    res = -1.0; break
                if (sd > 0 and h[k] >= tp) or (sd < 0 and l[k] <= tp):
                    res = rr; break
            else:
                k = min(n - 1, j + hold)
            if res is None:
                res = (c[k] - entry) * sd / risk
            rows.append((h1.index[t], res - COST / risk))
            busy = k
    return rows


def main():
    d = load()
    h1 = d["h1"]
    split = h1.index[len(h1) // 2]
    weeks = (h1.index[-1] - h1.index[0]).days / 7
    print(f"1H bars {len(h1)}: {h1.index[0].date()} -> {h1.index[-1].date()}  split {split.date()}  ({weeks:.0f} weeks)\n")
    st, cfg = swing(d)
    F = features(d, st)
    done = [s for s in st.setups if s.status in ("WIN", "LOSS")]
    rows = lambda ss: [(F[id(s)]["time"], s.result_r) for s in ss]

    print("A. H1 swing baseline")
    line("all setups", rows(done), split, weeks)
    base = [s for s in done if F[id(s)]["filter"]]
    b_a, b_b = line("current filter (EMA200 D + ADX>20)", rows(base), split, weeks)

    print("\nB. daily ATR exhaustion (on top of the current filter)")
    best_k, best = None, -9
    for k in (0.6, 0.8, 1.0, 1.2):
        kept = [s for s in base if not F[id(s)]["exhaust"] > k]
        y1 = stats([s.result_r for s in kept if F[id(s)]["time"] < split])
        if y1["n"] >= 10 and y1["avg"] > best:
            best, best_k = y1["avg"], k
    for k in (0.6, 0.8, 1.0, 1.2):
        mark = "  <- chosen on year 1" if k == best_k else ""
        line(f"skip if day range > {k} x ATR(D){mark}", rows([s for s in base if not F[id(s)]["exhaust"] > k]), split, weeks)

    print("\nC. DXY / US10Y alignment (on top of the current filter)")
    line("DXY aligned", rows([s for s in base if F[id(s)]["dxy_ok"]]), split, weeks)
    line("US10Y aligned", rows([s for s in base if F[id(s)]["tnx_ok"]]), split, weeks)
    line("DXY and US10Y aligned", rows([s for s in base if F[id(s)]["dxy_ok"] and F[id(s)]["tnx_ok"]]), split, weeks)
    line("DXY or US10Y aligned", rows([s for s in base if F[id(s)]["dxy_ok"] or F[id(s)]["tnx_ok"]]), split, weeks)

    print("\nD. OTE entry (70.5% of the impulse leg) instead of 50% of the OB")
    ote = ote_variant(d, st, cfg)
    line("OTE, all setups", [(t, r) for t, r, s in ote], split, weeks)
    line("OTE + current filter", [(t, r) for t, r, s in ote if F[id(s)]["filter"]], split, weeks)
    for lv in (0.618, 0.79):
        o2 = ote_variant(d, st, cfg, lv)
        line(f"OTE {lv} + current filter", [(t, r) for t, r, s in o2 if F[id(s)]["filter"]], split, weeks)

    print("\nE. previous-day high/low sweep (fade the sweep), chosen on year 1")
    grid = list(itertools.product([1.5, 2.0, 3.0], [None, (7, 17), (12, 17)], [None, "ema", "ema_adx"], [False, True]))
    res = []
    for rr, ses, bias, conf in grid:
        r = pdhl(d, rr, ses, bias, conf)
        y1 = stats([x for t, x in r if t < split])
        res.append((y1["avg"] if y1["n"] >= 15 else -9, (rr, ses, bias, conf), r))
    res.sort(key=lambda z: -z[0])
    for sc, (rr, ses, bias, conf), r in res[:6]:
        line(f"rr={rr} ses={ses} bias={bias} confirm={conf}", r, split, weeks)
    prof = sum(stats([x for _, x in r])["R"] > 0 for _, _, r in res)
    print(f"  settings profitable over 2 years: {prof}/{len(res)}")


if __name__ == "__main__":
    main()
