"""Build the gold daily map: one page for a daily trader, in GMT+8 (Malaysia time).

One clear M30 chart (last three days up to 06:00 MYT tomorrow) with today's entry zones, targets,
invalidation, the Asian range box, the London (16:00) and New York (21:00) opens and kill zones,
then a short plan: bias from the tested filters (daily EMA 200 + DXY), London, NY, targets, news and
the 15-day track record. An "OANDA price now" box on the page shifts every level to the trader's feed.

Levels: previous trading day high/low/close, classic floor pivots, week open, last week's high/low,
today's range so far, 15m EMA 50/200, and unmitigated 1H order blocks and fair value gaps from the
SMC engine. Nearby levels are merged into zones.

  python tools/daily_map.py --out map.html [--news "text"] [--note "text"]
Not financial advice.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from smc import data, engine, indicators  # noqa: E402

TZ = "Asia/Kuala_Lumpur"
DAY_START_H = 6            # a gold trading day runs 06:00 -> 06:00 MYT
TEMPLATE = ROOT / "tools" / "daily_map_template.html"   # one-page M30 map; DATA is filled in below


def f(x: float) -> str:
    return f"{x:,.0f}"


def zone_txt(z) -> str:
    return f"{f(z['lo'])} – {f(z['hi'])}" if z["hi"] - z["lo"] >= 1 else f(z["lo"])


def build_zones(points, bands, price, reach, merge):
    """points: [(price, label)], bands: [(lo, hi, label)] -> merged zones near price."""
    items = [(p - 1, p + 1, lab, False) for p, lab in points] + [(lo, hi, lab, True) for lo, hi, lab in bands]
    items = [i for i in items if abs((i[0] + i[1]) / 2 - price) <= reach]
    items.sort(key=lambda i: i[0])
    zones = []
    for lo, hi, lab, ob in items:
        width_ok = zones and max(zones[-1]["hi"], hi) - zones[-1]["lo"] <= max(hi - lo, zones[-1]["hi"] - zones[-1]["lo"], 2 * merge)
        if zones and (lo <= zones[-1]["hi"] or (lo <= zones[-1]["hi"] + merge and width_ok)):
            z = zones[-1]
            z["hi"] = max(z["hi"], hi)
            z["lo"] = min(z["lo"], lo)
            z["why"].append(lab)
            z["ob"] = z["ob"] or ob
        else:
            zones.append({"lo": lo, "hi": hi, "why": [lab], "ob": ob})
    for z in zones:
        z["n"] = len(z["why"]) + (1 if z["ob"] else 0)     # confluence count
        z["kind"] = "r" if z["lo"] > price else "s" if z["hi"] < price else "now"
    return zones


def load_bundle(path: str) -> dict | None:
    """Radar bundle (signals + tracking); rebuilt with radar.py when missing or older than an hour."""
    p = Path(path)
    fresh = p.exists() and pd.Timestamp.now(tz="UTC") - pd.Timestamp(json.loads(p.read_text())["t_summary"][0]["generated"]) < pd.Timedelta("1h")
    if not fresh:
        subprocess.run([sys.executable, str(ROOT / "radar.py"), "--asset", "XAU"], cwd=ROOT, capture_output=True, text=True)
    try:
        return json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--news", default="I found no confirmed major US release for today; check your calendar before 21:30.")
    ap.add_argument("--note", default="", help="extra warning, e.g. a holiday")
    ap.add_argument("--price", type=float, default=None,
                    help="latest price to use when the candle feed is behind (same feed terms as the candles)")
    ap.add_argument("--tf", type=int, default=30, choices=(15, 30, 60), help="candle size in minutes")
    ap.add_argument("--bundle", default=str(ROOT / "reports" / "bundle.json"),
                    help="radar bundle with signals and tracking (refreshed if older than 1 hour)")
    args = ap.parse_args()

    m15 = data.fetch("XAU/USD", "15m")
    h1 = data.drop_unclosed(data.fetch("XAU/USD", "1h"), "1h")
    d1 = data.drop_unclosed(data.fetch("XAU/USD", "1d"), "1d")
    dxy = indicators.load_dxy()
    src = data.source()
    now_utc = pd.Timestamp.now(tz="UTC")
    x = m15.copy()
    x.index = x.index.tz_convert(TZ)
    price = float(x["close"].iloc[-1])
    last_t = x.index[-1]
    feed_end = last_t
    if args.price:                       # candle feed paused: use the latest quote for price and zones
        price, last_t = args.price, now_utc.tz_convert(TZ)
    x = x[(x.index - x.index.normalize()) % pd.Timedelta("15min") == pd.Timedelta(0)]   # candles only
    x["tday"] = (x.index - pd.Timedelta(hours=DAY_START_H)).date

    now_local = now_utc.tz_convert(TZ)
    today = (now_local - pd.Timedelta(hours=DAY_START_H)).date()
    t0 = pd.Timestamp(today, tz=TZ) + pd.Timedelta(hours=DAY_START_H)
    days = sorted(set(x["tday"]))
    prev = max(d for d in days if d < today)
    P = x[x["tday"] == prev]
    T = x[x["tday"] == today]
    pdh, pdl, pdc = P["high"].max(), P["low"].min(), P["close"].iloc[-1]
    pp = (pdh + pdl + pdc) / 3
    r1, s1, r2, s2 = 2 * pp - pdl, 2 * pp - pdh, pp + (pdh - pdl), pp - (pdh - pdl)
    monday = pd.Timestamp(today) - pd.Timedelta(days=pd.Timestamp(today).weekday())
    wk = x[pd.to_datetime(x["tday"]) >= monday]
    lw = x[(pd.to_datetime(x["tday"]) >= monday - pd.Timedelta(days=7)) & (pd.to_datetime(x["tday"]) < monday)]
    week_open = float(wk["open"].iloc[0]) if len(wk) else None
    atr_d = float(engine.atr(d1)[-1])
    atr_h = float(engine.atr(h1)[-1])
    e50 = float(m15["close"].ewm(span=50, adjust=False).mean().iloc[-1])
    e200 = float(m15["close"].ewm(span=200, adjust=False).mean().iloc[-1])

    filt = indicators.Filters(d1, h1, dxy)
    fb, fs = filt.at(now_utc, "BUY"), filt.at(now_utc, "SELL")
    side = "SELL" if fs["swing_ok"] and not fb["swing_ok"] else "BUY" if fb["swing_ok"] and not fs["swing_ok"] else None

    # ---- levels -> zones
    pts = [(pdh, "previous day high"), (pdl, "previous day low"), (pdc, "previous close"), (pp, "daily pivot"),
           (r1, "R1"), (r2, "R2"), (s1, "S1"), (s2, "S2"), ((e50 + e200) / 2, "15m EMA 50/200")]
    if week_open:
        pts.append((week_open, "week open"))
    if len(lw):
        pts += [(lw["high"].max(), "last week high"), (lw["low"].min(), "last week low")]
    if len(T) >= 4:
        pts += [(T["high"].max(), "today's high"), (T["low"].min(), "today's low")]
    for r in range(int((price - atr_d) // 50) * 50, int(price + atr_d) + 50, 50):
        pts.append((float(r), f"round {r:,}"))
    st = engine.run(h1, engine.Config(), engine.trend_series(d1, engine.Config()))
    bands = [(o.bottom, o.top, f"{'bullish' if o.side == 'bull' else 'bearish'} 1H order block") for o in st.obs if not o.mitigated]
    bands += [(g.bottom, g.top, f"{'bullish' if g.side == 'bull' else 'bearish'} 1H gap") for g in st.fvgs if not g.filled]
    # a very wide OB/gap would swallow every level inside it: keep only its edge nearest to price
    wide = [z for z in bands if z[1] - z[0] > 2 * atr_h]
    bands = [z for z in bands if z[1] - z[0] <= 2 * atr_h]
    for lo_, hi_, lab in wide:
        pts.append((hi_ if hi_ < price else lo_ if lo_ > price else price, f"edge of a wide {lab.replace('1H ', '1H ')} ({f(lo_)}–{f(hi_)})"))
    zones = build_zones(pts, bands, price, 1.1 * atr_d, max(3.0, 0.25 * atr_h))
    above = sorted([z for z in zones if z["kind"] == "r"], key=lambda z: z["lo"])[:4]
    below = sorted([z for z in zones if z["kind"] == "s"], key=lambda z: -z["hi"])[:4]

    # ---- plan
    sell, buy = side == "SELL", side == "BUY"
    entry = above if sell else below
    best = max(entry[:3], key=lambda z: (z["n"], -abs((z["lo"] + z["hi"]) / 2 - price))) if entry else None
    inval = None
    if side and entry:
        # beyond the furthest entry zone on the map the plan is wrong (never inside the zones we trade)
        inval = max(z["hi"] for z in entry[:3]) if sell else min(z["lo"] for z in entry[:3])

    # ---- data for the page (the page draws and writes everything, so an OANDA offset can shift it all)
    day_s = pd.Timestamp(today).strftime("%a %d %b %Y")
    gaps = [f"{a.strftime('%H:%M')}–{(b - pd.Timedelta('15min')).strftime('%H:%M')}"
            for a, b in zip(T.index[:-1] + pd.Timedelta("15min"), T.index[1:]) if b - a >= pd.Timedelta("45min")]
    recent = [d for d in days if d <= today][-3:]
    R = x[x["tday"].isin(recent)]
    m30 = (R[["open", "high", "low", "close"]].resample(f"{args.tf}min")
           .agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna())
    candles = [[int(t.timestamp()), round(r.open, 2), round(r.high, 2), round(r.low, 2), round(r.close, 2)] for t, r in m30.iterrows()]
    asia = T.between_time("07:00", "14:59")
    sell, buy = side == "SELL", side == "BUY"
    zs = []
    ent, tg = (above, below) if sell else (below, above) if buy else (above, below)
    for k, z in enumerate(ent[:3]):
        zs.append({"lo": round(z["lo"], 2), "hi": round(max(z["hi"], z["lo"] + 1), 2),
                   "role": "sell" if sell else "buy" if buy else "res", "name": f"{'SELL' if sell else 'BUY' if buy else 'R'} {k + 1}",
                   "why": ", ".join(z["why"]), "best": bool(side and z is best)})
    for k, z in enumerate(tg[:3]):
        zs.append({"lo": round(z["lo"], 2), "hi": round(max(z["hi"], z["lo"] + 1), 2),
                   "role": "tp" if side else "sup", "name": f"TP{k + 1}" if side else f"S {k + 1}",
                   "why": ", ".join(z["why"]), "best": False})
    track = {}
    b = load_bundle(args.bundle)
    if b:
        done = [r for r in b.get("t_log", []) if r["status"] in ("SUCCESS", "FAIL")]
        for m in ("M15", "H1"):
            rs = [r for r in done if r["model"] == m and r["filter_ok"]]
            track[m] = [sum(r["status"] == "SUCCESS" for r in rs), len(rs)]
    D = {
        "day": day_s, "price": round(price, 2), "time": last_t.strftime("%H:%M"), "src": src, "tf": args.tf,
        "side": side, "why": ("daily EMA200 below + DXY up" if sell else "daily EMA200 above + DXY down" if buy
                              else "daily EMA200 and DXY disagree"),
        "dxy": round(fs["dxy_level"], 2) if fs["dxy_level"] else None, "adx": round(fs["adx"] or 0),
        "candles": candles, "t0": int(t0.timestamp()), "t1": int((t0 + pd.Timedelta("1D")).timestamp()),
        "asia": [round(asia["low"].min(), 2), round(asia["high"].max(), 2), len(asia) >= 4] if len(asia) else None,
        "zones": zs, "inval": round(inval, 2) if inval else None,
        "prev": [round(pdh, 2), round(pdl, 2), round(pdc, 2)], "atr": round(atr_d),
        "news": args.news, "note": args.note, "gaps": gaps, "track": track,
        "feed_end": feed_end.strftime("%H:%M") if args.price else None,
        "built": now_local.strftime("%d %b %H:%M"),
    }
    page = TEMPLATE.read_text().replace("__DATA__", json.dumps(D, ensure_ascii=False).replace("</", "<\\/"))
    Path(args.out).write_text(page)
    print(json.dumps({"out": args.out, "side": side, "price": round(price, 2),
                      "zones": [(z["name"], z["lo"], z["hi"], z["best"]) for z in zs], "inval": D["inval"],
                      "asia": D["asia"], "candles": len(candles)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
