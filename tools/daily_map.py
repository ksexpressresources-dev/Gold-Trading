"""Build the gold daily map: one page for a daily trader, in GMT+8 (Malaysia time).

The page shows today's 15m candles on a 24-hour timeline (06:00 -> 06:00 MYT) with the Asia,
London and New York sessions shaded, the London open (16:00) and New York open (21:00) marked,
the key zones, the bias from the tested filters (daily EMA 200 + DXY) and a plan per session.

Levels: previous trading day high/low/close, classic floor pivots, week open, last week's high/low,
today's range so far, 15m EMA 50/200, and unmitigated 1H order blocks and fair value gaps from the
SMC engine. Nearby levels are merged into zones.

  python tools/daily_map.py --out map.html [--news "text"] [--note "text"]
Not financial advice.
"""
from __future__ import annotations

import argparse
import html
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
TEMPLATE = ROOT / "tools" / "daily_map_template.html"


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


SESSIONS = (("Asia", "07:00", "15:00"), ("London kill zone", "15:00", "18:00"), ("London lunch", "18:00", "20:00"),
            ("NY kill zone", "20:00", "23:00"), ("Late NY", "23:00", "06:00"))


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


def extra_sections(bundle_path: str, x: pd.DataFrame, prev, tz: str) -> str:
    e = html.escape
    out = []
    b = load_bundle(bundle_path)
    t = lambda s: pd.Timestamp(s).tz_convert(tz).strftime("%d %b %H:%M")
    money = lambda v: "" if v is None else f"{v:,.2f}"
    if b:
        # active signals
        rows = []
        for s in b.get("setups", []):
            rows.append(f"<tr><td>H1 swing</td><td class=\"{'s' if s['side'] == 'SELL' else 'b'}\">{s['side']} {e(s['grade'])}</td><td>{e(s['status'])}</td>"
                        f"<td>{s['entry']:,.2f}</td><td>{s['sl']:,.2f}</td><td>{s['tp1']:,.2f} / {s['tp2']:,.2f}</td>"
                        f"<td>{'A+' if s.get('aplus_filter') else 'Passes' if s.get('filter_ok') else 'Fails'}</td></tr>")
        for s in b.get("s_signals", []):
            lv = (f"<td>{s['entry']:,.2f}</td><td>{s['sl']:,.2f}</td><td>{s['tp_half']:,.2f} / {s['tp']:,.2f}</td>" if s.get("entry")
                  else f"<td colspan=\"3\">zone {s['zone_bottom']:,.2f} – {s['zone_top']:,.2f}: {e(s['action'])}</td>")
            rows.append(f"<tr><td>M15 scalp</td><td class=\"{'s' if s['side'] == 'SELL' else 'b'}\">{s['side']} {e(s['grade'])}</td><td>{e(s['state'])}</td>{lv}"
                        f"<td>{'Recommended' if s.get('reco') else 'Not recommended'}</td></tr>")
        out.append("<h2>Live signals</h2>" + (
            "<div class=\"scroll\"><table><thead><tr><th>Model</th><th>Side</th><th>State</th><th>Entry</th><th>SL</th><th>TP1 / TP2</th><th>Filter</th></tr></thead><tbody>"
            + "".join(rows) + "</tbody></table></div>" if rows else "<p class=\"note\">No active H1 setup or M15 signal right now. Wait.</p>")
            + f"<p class=\"note\">From the Gold Radar scan at {t(b['t_summary'][0]['generated'])} MYT. Signals marked Fails / Not recommended go against the daily EMA200 + DXY filter.</p>")
        # track record
        log = b.get("t_log", [])
        done = [r for r in log if r["status"] in ("SUCCESS", "FAIL")]
        def line(name, rs):
            s_ = sum(r["status"] == "SUCCESS" for r in rs)
            n = len(rs)
            pct = f"{100 * s_ / n:.0f}%" if n else "–"
            w = 100 * s_ / n if n else 0
            return (f"<tr><td class=\"name\">{name}</td><td>{n}</td><td>{s_}</td><td>{n - s_}</td>"
                    f"<td><div class=\"bar\"><i style=\"width:{w:.0f}%\"></i></div> <b>{pct}</b></td></tr>")
        tr = [line("M15 scalp, filter passed", [r for r in done if r["model"] == "M15" and r["filter_ok"]]),
              line("M15 scalp, against the filter", [r for r in done if r["model"] == "M15" and not r["filter_ok"]]),
              line("H1 swing, filter passed", [r for r in done if r["model"] == "H1" and r["filter_ok"]]),
              line("H1 swing, against the filter", [r for r in done if r["model"] == "H1" and not r["filter_ok"]])]
        ne = sum(r["status"] == "NOT EXECUTED" for r in log)
        recent = "".join(
            f"<tr><td>{t(r['time'])}</td><td>{r['model']}</td><td class=\"{'s' if r['side'] == 'SELL' else 'b'}\">{r['side']}{' ✓' if r['filter_ok'] else ''}</td>"
            f"<td>{money(r['entry'])}</td><td>{e(r['status'])}</td><td>{r['best_pips']:.0f}</td></tr>"
            for r in log[:10])
        out.append("<h2>Track record, last 15 days</h2>"
                   "<table><thead><tr><th>Model</th><th>Entries</th><th>Success</th><th>Fail</th><th>Rate</th></tr></thead><tbody>"
                   + "".join(tr) + "</tbody></table>"
                   f"<p class=\"note\">Success = +{b['t_summary'][0].get('success_pips', 100)} pips (${b['t_summary'][0].get('success_pips', 100) / 10:.0f}) in the trade's favour before the SL. "
                   f"{ne} H1 setups never reached their entry (not executed). The tracking replays the current models, so these are small samples, not a promise.</p>"
                   "<h2>Latest signals</h2><div class=\"scroll\"><table><thead><tr><th>Time (MYT)</th><th>Model</th><th>Side</th><th>Entry</th><th>Result</th><th>Best pips</th></tr></thead><tbody>"
                   + recent + "</tbody></table></div>")
    # yesterday by session
    P = x[x["tday"] == prev]
    rows = []
    for name, a, bb in SESSIONS:
        s = P.between_time(a, bb, inclusive="left") if a < bb else pd.concat([P.between_time(a, "23:59"), P.between_time("00:00", bb, inclusive="left")])
        if len(s):
            rows.append(f"<tr><td class=\"name\">{name}</td><td>{s['high'].max():,.1f}</td><td>{s['low'].min():,.1f}</td>"
                        f"<td>{s['high'].max() - s['low'].min():,.1f}</td><td>{s['close'].iloc[-1] - s['open'].iloc[0]:+,.1f}</td></tr>")
    if rows:
        out.append(f"<h2>Yesterday by session ({pd.Timestamp(prev).strftime('%a %d %b')})</h2>"
                   "<table><thead><tr><th>Session</th><th>High</th><th>Low</th><th>Range</th><th>Move</th></tr></thead><tbody>"
                   + "".join(rows) + "</tbody></table>")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--news", default="I found no confirmed major US release for today; check your calendar before 21:30.")
    ap.add_argument("--note", default="", help="extra warning, e.g. a holiday")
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
    ema_d = fs["ema200_d_level"]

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
    inside = [z for z in zones if z["kind"] == "now"]

    # ---- plan
    sell, buy = side == "SELL", side == "BUY"
    entry = above if sell else below
    tgt = below if sell else above
    best = max(entry[:3], key=lambda z: (z["n"], -abs((z["lo"] + z["hi"]) / 2 - price))) if entry else None
    first = entry[0] if entry else None
    inval = None
    if side and entry:
        inval = best["hi"] if sell else best["lo"]     # beyond the strongest zone the plan is wrong

    now_min = int((last_t - t0).total_seconds() // 60)
    path = []
    if side and first and len(tgt) >= 1:
        mid = lambda z: round((z["lo"] + z["hi"]) / 2, 2)
        t1 = tgt[0]
        t2 = tgt[1] if len(tgt) > 1 else tgt[0]
        seq = [(660, mid(first)), (780, mid(t1)), (900, mid(best)), (1000, mid(t2))]
        path = [[now_min, round(price, 2)]] + [[m, p] for m, p in seq if m > now_min]
        if len(path) < 2:
            path = []

    # ---- page text
    e = html.escape
    day_s = pd.Timestamp(today).strftime("%A %d %b %Y")
    if sell:
        head = f"Sell rallies into {zone_txt(first)}: the trend and the dollar are against gold" if first else "Sell only today, but no resistance zone is close"
    elif buy:
        head = f"Buy dips into {zone_txt(first)}: the trend and the dollar favour gold" if first else "Buy only today, but no support zone is close"
    else:
        lo_ = below[0]["hi"] if below else price - atr_h
        hi_ = above[0]["lo"] if above else price + atr_h
        head = f"No clear side: the filters disagree, so trade only the {f(lo_)} – {f(hi_)} edges or stand aside"
    bias = "SELL only" if sell else "BUY only" if buy else "No trade side"
    bias_why = ("daily EMA200 below + DXY up" if sell else "daily EMA200 above + DXY down" if buy
                else "daily EMA200 and DXY disagree")
    rng = f"{f(T['low'].min())} – {f(T['high'].max())}" if len(T) else "not open yet"
    # holes in the data feed (gold trades almost 24h on weekdays, so a gap over 45 min is missing data)
    gaps = [f"{a.strftime('%H:%M')}–{(b - pd.Timedelta('15min')).strftime('%H:%M')}"
            for a, b in zip(T.index[:-1] + pd.Timedelta("15min"), T.index[1:]) if b - a >= pd.Timedelta("45min")]
    gap_txt = (f" The data feed has no candles for {', '.join(gaps)} MYT today, so that part of the chart is empty"
               " (the levels are not affected)." if gaps else "")
    used = (T["high"].max() - T["low"].min()) / atr_d * 100 if len(T) else 0

    def zl(zs):
        return " or ".join(f"<b>{zone_txt(z)}</b>" for z in zs[:2]) if zs else "the next zone"

    tgt_txt = " → ".join(f"<b>{zone_txt(z)}</b>" for z in tgt[:3]) or "the next zone"
    word = "sell" if sell else "buy"
    rej = "rejection or CHoCH down" if sell else "rejection or CHoCH up"
    if side:
        lon = (f"<h3><span class=\"{'s' if sell else 'b'}\">Plan A: {word} the pullback</span></h3><ul>"
               f"<li>Wait for price to reach {zl(entry)}.</li>"
               f"<li>Enter after a 15m {rej}. SL beyond the zone + buffer.</li>"
               f"<li>Targets: {tgt_txt}.</li></ul>"
               f"<p><b>Plan B:</b> London sweeps the Asia {'low' if sell else 'high'} and closes back inside: don't {word} into it, wait for the next pullback.</p>")
        ny = (f"<h3><span class=\"{'s' if sell else 'b'}\">Best {word} of the day if price is at {zone_txt(best)}</span></h3><ul>"
              "<li>21:00 New York open, 21:30 US data window, 22:30 US stock open: expect a spike.</li>"
              f"<li>{zone_txt(best)} has the most confluence ({e(', '.join(best['why'][:4]))}). {word.title()} it after a 15m {rej}.</li>"
              "<li>NY often reverses London: if London already ran to the targets, expect a pullback, not more of the same.</li></ul>")
        inv = (f"<h3>{word.title()} idea is off {'above' if sell else 'below'} {f(inval)}</h3>"
               f"<p>An H1 close {'above' if sell else 'below'} <b>{f(inval)}</b> breaks the plan. Stand aside.</p>")
    else:
        lon = ("<h3>Range edges only</h3><ul><li>The trend filter and the dollar disagree, so there is no tested side today.</li>"
               f"<li>Only fade the edges after a sweep: sell near {zl(above)}, buy near {zl(below)}, small size.</li></ul>")
        ny = "<h3>Wait for the move to pick a side</h3><ul><li>21:00 New York open, 21:30 US data, 22:30 US stocks.</li><li>A 15m close beyond a zone, then a retest, is the safer entry.</li></ul>"
        inv = "<h3>No setup until a side is clear</h3><p>Skipping a day is a valid trade.</p>"

    rows = []
    for z in sorted(above, key=lambda z: -z["lo"]):
        rows.append(f"<tr class=\"r\"><td class=\"p\">{zone_txt(z)}</td><td>{'Sell zone' if sell else 'Resistance / target' if buy else 'Resistance'}</td><td>{e(', '.join(z['why']))}</td></tr>")
    rows.append(f"<tr class=\"now\"><td class=\"p\">{price:,.2f}</td><td>Now</td><td>{e(', '.join(inside[0]['why'])) if inside else 'Between zones'}</td></tr>")
    for z in below:
        rows.append(f"<tr class=\"su\"><td class=\"p\">{zone_txt(z)}</td><td>{'Target' if sell else 'Buy zone' if buy else 'Support'}</td><td>{e(', '.join(z['why']))}</td></tr>")

    trend_txt = (f"Daily close {f(d1['close'].iloc[-1])} vs daily EMA 200 {f(ema_d)}: "
                 f"<span class=\"{'b' if fb['ema200_d'] else 's'}\">{'bullish' if fb['ema200_d'] else 'bearish'}</span>. "
                 f"15m EMA 50/200: {f(e50)} / {f(e200)} ({'up' if e50 > e200 else 'down'}).")
    dxy_txt = (f"DXY {fs['dxy_level']:.2f}, {'above' if fs['dxy_trend'] == 'up' else 'below'} its 20-day EMA: "
               f"{'a strong dollar, so gold sells pass the filter' if fs['dxy_trend'] == 'up' else 'a weak dollar, so gold buys pass the filter'}. "
               f"ADX {fs['adx']:.0f}: {'trending, A+ possible' if fs['adx'] > 20 else 'weak, no A+ setups yet'}."
               if fs["dxy_level"] else "DXY data unavailable today.")
    so_far = (f"Opened {f(T['open'].iloc[0])}, range so far {rng} ({used:.0f}% of the ~${atr_d:.0f} daily average). "
              f"Previous day: high {f(pdh)}, low {f(pdl)}, close {f(pdc)}." if len(T) else
              f"Market not open yet. Previous day: high {f(pdh)}, low {f(pdl)}, close {f(pdc)}.")
    warn = f'<div class="card warn"><h3>Note</h3><p>{e(args.note)} {e(args.news)}</p></div>' if args.note else f'<div class="card warn"><h3>News</h3><p>{e(args.news)}</p></div>'

    body = f"""<p class="sub" style="margin:0">Gold · XAUUSD · {day_s} · all times GMT+8 (Malaysia)</p>
<h1>{e(head)}</h1>
<div class="kpis">
 <div class="kpi gold"><b>{price:,.2f}</b><span>price at {last_t.strftime('%H:%M')} MYT (spot estimate)</span></div>
 <div class="kpi {'sell' if sell else ''}"><b{' style="color:var(--up)"' if buy else ''}>{bias}</b><span>{bias_why}</span></div>
 <div class="kpi"><b>{rng}</b><span>today's range so far</span></div>
 <div class="kpi"><b>16:00 · 21:00</b><span>London open · New York open</span></div>
</div>
<div class="chart"><svg id="map" role="img" aria-label="Today's gold chart with sessions and zones"></svg></div>
<p class="note">{args.tf}-minute candles from {e(src)}, so levels can differ from your broker by a few dollars. Check the exact price on OANDA/XM. Candles stop at {last_t.strftime('%H:%M')}; the dotted line is the plan, not a forecast.{gap_txt}</p>
<h2>Bias for today</h2>
<div class="grid">
 <div class="card"><h3>Trend (lagging)</h3><p>{trend_txt}</p></div>
 <div class="card"><h3>Dollar (lagging)</h3><p>{e(dxy_txt)}</p></div>
 <div class="card"><h3>Today so far (leading)</h3><p>{e(so_far)}</p></div>
 {warn}
</div>
<h2>Session plan</h2>
<div class="grid">
 <div class="card asia"><span class="t">07:00 – 15:00 · Asia</span><h3>Mark the range, few trades</h3><p>The Asian high and low are the liquidity London usually hunts first. Range so far: <b>{rng}</b>.</p></div>
 <div class="card lon"><span class="t">15:00 – 18:00 · London kill zone · open 16:00</span>{lon}</div>
 <div class="card"><span class="t">18:00 – 20:00 · London lunch</span><h3>Manage, don't chase</h3><p>Move SL to breakeven at TP1. No new entries in the quiet hours.</p></div>
 <div class="card ny"><span class="t">20:00 – 23:00 · NY kill zone · open 21:00</span>{ny}</div>
 <div class="card"><span class="t">After 00:00 · London close</span><h3>Done for the day</h3><p>No new trades into the daily close at 06:00. Close or protect anything still open.</p></div>
 <div class="card warn"><span class="t">Invalidation</span>{inv}</div>
</div>
<h2>Key levels</h2>
<table><thead><tr><th>Level</th><th>Zone</th><th>Why it matters</th></tr></thead><tbody>
{''.join(rows)}
</tbody></table>
<p class="note">Levels from the Gold Radar SMC engine (1H order blocks and gaps), classic daily pivots from {pd.Timestamp(prev).strftime('%d %b')}, the week open and the daily ATR (~${atr_d:.0f}). Built {now_local.strftime('%d %b %H:%M')} MYT.</p>
{extra_sections(args.bundle, x, prev, TZ)}
<p class="note">Not financial advice. Always use a stop loss and risk management.</p>"""

    TT = (T[["open", "high", "low", "close"]].resample(f"{args.tf}min", origin=t0)
          .agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna())
    cand = [[int((t - t0).total_seconds() // 60), round(r.open, 2), round(r.high, 2), round(r.low, 2), round(r.close, 2)]
            for t, r in TT.iterrows()]
    shown = above + below
    def short(z):   # chart label: the strongest reason, kept short
        w = next((w for w in z["why"] if "order block" in w), None) or next((w for w in z["why"] if "gap" in w), None) or z["why"][0]
        w = w.replace(" 1H order block", " OB").replace(" 1H gap", " gap").replace("previous day", "prev day").replace("15m EMA 50/200", "EMA 50/200")
        return (w[:1].upper() + w[1:])[:16]
    js_z = [[round(z["lo"], 2), round(max(z["hi"], z["lo"] + 1), 2), z["kind"], short(z)] for z in shown]
    vals = [z["lo"] for z in shown] + [z["hi"] for z in shown] + [price] + [c[3] for c in cand] + [c[2] for c in cand]
    lo, hi = min(vals) - 0.15 * atr_h, max(vals) + 0.15 * atr_h
    page = (TEMPLATE.read_text().replace("__BODY__", body).replace("__CANDLES__", json.dumps(cand)).replace("__TF__", str(args.tf))
            .replace("__NOWMIN__", str(max(0, now_min))).replace("__LO__", f"{lo:.2f}").replace("__HI__", f"{hi:.2f}")
            .replace("__ZONES__", json.dumps(js_z)).replace("__PATH__", json.dumps(path)))
    Path(args.out).write_text(page)
    print(json.dumps({"out": args.out, "side": side, "price": round(price, 2), "head": head,
                      "above": [zone_txt(z) for z in above], "below": [zone_txt(z) for z in below]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
