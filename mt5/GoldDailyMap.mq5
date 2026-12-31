//+------------------------------------------------------------------+
//| GoldDailyMap.mq5                                                 |
//| Gold Radar daily map drawn on your own MT5 chart, Malaysia time  |
//| (GMT+8): entry zones, targets, invalidation, Asia range, London  |
//| (16:00) and New York (21:00) opens and kill zones, and the bias  |
//| from the tested filters (daily EMA 200 + dollar index trend).    |
//| Uses your broker's prices, so levels match your chart exactly.   |
//| github.com/ksexpressresources-dev/Gold-Trading (tools/daily_map) |
//| Not financial advice. Always use a stop loss.                    |
//+------------------------------------------------------------------+
#property copyright   "Gold Radar"
#property version     "1.02"
#property description "Gold daily map in Malaysia time (GMT+8): zones, targets, Asia range, London / New York sessions."
#property indicator_chart_window
#property indicator_buffers 0
#property indicator_plots   0

input string InpDxySymbol  = "";                 // Dollar index symbol (blank = try DXY, USDX, DX, USDIDX)
input int    InpZones      = 3;                  // Zones on each side
input bool   InpSessions   = true;               // Shade London / New York kill zones
input int    InpRefreshSec = 60;                 // Redraw every N seconds
input color  InpSellFill   = C'95,32,44';        // Sell / resistance zone fill
input color  InpBuyFill    = C'26,84,58';        // Buy / support zone fill
input color  InpTpFill     = C'22,62,92';        // Target zone fill
input color  InpLondonFill = C'24,30,62';        // London kill zone fill
input color  InpNyFill     = C'62,46,22';        // New York kill zone fill
input color  InpTextClr    = clrWhite;           // Text colour
input color  InpGoldClr    = clrGold;            // Session line colour
input int    InpZoom       = 16;                 // Candle width on load (1-32, 0 = leave as is)
input bool   InpChannel    = true;               // Draw the trend channel
input ENUM_TIMEFRAMES InpChTf = PERIOD_M30;      // Trend channel timeframe
input int    InpChBars     = 96;                 // Trend channel length in bars (96 x M30 = 2 days)
input double InpChDev      = 2.0;                // Channel width in standard deviations
input color  InpChClr      = clrDeepSkyBlue;     // Channel colour

#define PFX "GDM_"

struct Zone { double lo; double hi; string why; int n; };

void ZCopy(Zone &d, const Zone &s) { d.lo = s.lo; d.hi = s.hi; d.why = s.why; d.n = s.n; }

void ZAdd(Zone &a[], double lo, double hi, string why)
  {
   int k = ArraySize(a);
   ArrayResize(a, k + 1);
   a[k].lo = MathMin(lo, hi); a[k].hi = MathMax(lo, hi); a[k].why = why; a[k].n = 1;
  }

void ZSort(Zone &a[])
  {
   int n = ArraySize(a);
   for(int i = 1; i < n; i++)
     {
      Zone t; ZCopy(t, a[i]);
      int j = i - 1;
      while(j >= 0 && a[j].lo > t.lo) { ZCopy(a[j + 1], a[j]); j--; }
      ZCopy(a[j + 1], t);
     }
  }

// merge overlapping levels; merge near ones only while the zone stays narrow
int ZMerge(Zone &in[], Zone &out[], double price, double reach, double gap)
  {
   ArrayResize(out, 0);
   for(int i = 0; i < ArraySize(in); i++)
     {
      if(MathAbs((in[i].lo + in[i].hi) / 2 - price) > reach) continue;
      int k = ArraySize(out);
      if(k > 0)
        {
         double w = MathMax(out[k - 1].hi, in[i].hi) - out[k - 1].lo;
         bool narrow = w <= MathMax(MathMax(in[i].hi - in[i].lo, out[k - 1].hi - out[k - 1].lo), 2 * gap);
         if(in[i].lo <= out[k - 1].hi || (in[i].lo <= out[k - 1].hi + gap && narrow))
           {
            out[k - 1].hi = MathMax(out[k - 1].hi, in[i].hi);
            out[k - 1].lo = MathMin(out[k - 1].lo, in[i].lo);
            out[k - 1].why = out[k - 1].why + ", " + in[i].why;
            out[k - 1].n++;
            continue;
           }
        }
      ArrayResize(out, k + 1);
      ZCopy(out[k], in[i]);
     }
   return ArraySize(out);
  }

double EmaLast(const double &c[], int len, int count)
  {
   if(count <= 0) return 0;
   double k = 2.0 / (len + 1), e = c[0];
   for(int i = 1; i < count; i++) e = c[i] * k + e * (1 - k);
   return e;
  }

double AtrOf(const MqlRates &r[], int count, int len)
  {
   if(count < len + 1) return 0;
   double s = 0;
   for(int i = count - len; i < count; i++)
      s += MathMax(r[i].high, r[i - 1].close) - MathMin(r[i].low, r[i - 1].close);
   return s / len;
  }

// seconds to add to server time to get Malaysia time (GMT+8)
long MytShift()
  {
   long off = (long)(TimeTradeServer() - TimeGMT());
   off = (long)MathRound(off / 1800.0) * 1800;
   return 8 * 3600 - off;
  }

string P0(double p) { return DoubleToString(p, 0); }
string ZT(const Zone &z) { return (z.hi - z.lo >= 1.0) ? P0(z.lo) + " – " + P0(z.hi) : P0(z.lo); }

void Rect(string name, datetime t1, double p1, datetime t2, double p2, color clr, bool fill, int style = STYLE_SOLID, int width = 1)
  {
   ObjectCreate(0, PFX + name, OBJ_RECTANGLE, 0, t1, p1, t2, p2);
   ObjectSetInteger(0, PFX + name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, PFX + name, OBJPROP_FILL, fill);
   ObjectSetInteger(0, PFX + name, OBJPROP_BACK, true);
   ObjectSetInteger(0, PFX + name, OBJPROP_STYLE, style);
   ObjectSetInteger(0, PFX + name, OBJPROP_WIDTH, width);
   ObjectSetInteger(0, PFX + name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_HIDDEN, true);
  }

void Text(string name, datetime t, double p, string txt, color clr, int size = 9, int anchor = ANCHOR_LEFT)
  {
   ObjectCreate(0, PFX + name, OBJ_TEXT, 0, t, p);
   ObjectSetString(0, PFX + name, OBJPROP_TEXT, txt);
   ObjectSetString(0, PFX + name, OBJPROP_FONT, "Arial Bold");
   ObjectSetInteger(0, PFX + name, OBJPROP_FONTSIZE, size);
   ObjectSetInteger(0, PFX + name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, PFX + name, OBJPROP_ANCHOR, anchor);
   ObjectSetInteger(0, PFX + name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_HIDDEN, true);
  }

void HLine(string name, datetime t1, datetime t2, double p, color clr, int style)
  {
   ObjectCreate(0, PFX + name, OBJ_TREND, 0, t1, p, t2, p);
   ObjectSetInteger(0, PFX + name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, PFX + name, OBJPROP_STYLE, style);
   ObjectSetInteger(0, PFX + name, OBJPROP_RAY_RIGHT, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_HIDDEN, true);
  }

void Ray(string name, datetime t1, double p1, datetime t2, double p2, color clr, int style, int width)
  {
   ObjectCreate(0, PFX + name, OBJ_TREND, 0, t1, p1, t2, p2);
   ObjectSetInteger(0, PFX + name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, PFX + name, OBJPROP_STYLE, style);
   ObjectSetInteger(0, PFX + name, OBJPROP_WIDTH, width);
   ObjectSetInteger(0, PFX + name, OBJPROP_RAY_RIGHT, true);
   ObjectSetInteger(0, PFX + name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_HIDDEN, true);
  }

// linear-regression trend channel: midline + / - dev standard deviations of the closes around it
bool Channel(double &slope_h, double &upNow, double &midNow, double &loNow, string &dir)
  {
   MqlRates r[];
   int n = CopyRates(_Symbol, InpChTf, 1, InpChBars, r);     // closed bars, oldest first
   if(n < 20) return false;
   double sx = 0, sy = 0, sxx = 0, sxy = 0;
   for(int i = 0; i < n; i++) { sx += i; sy += r[i].close; sxx += (double)i * i; sxy += i * r[i].close; }
   double b = (n * sxy - sx * sy) / (n * sxx - sx * sx), a = (sy - b * sx) / n, ss = 0;
   for(int i = 0; i < n; i++) { double e = r[i].close - (a + b * i); ss += e * e; }
   double sd = MathSqrt(ss / n), w = InpChDev * sd;
   double m0 = a, m1 = a + b * (n - 1);
   Ray("ch_mid", r[0].time, m0, r[n - 1].time, m1, InpChClr, STYLE_DOT, 1);
   Ray("ch_up", r[0].time, m0 + w, r[n - 1].time, m1 + w, InpChClr, STYLE_SOLID, 2);
   Ray("ch_lo", r[0].time, m0 - w, r[n - 1].time, m1 - w, InpChClr, STYLE_SOLID, 2);
   // value at the current bar (one bar past the last closed one)
   midNow = a + b * n; upNow = midNow + w; loNow = midNow - w;
   slope_h = b * 3600.0 / PeriodSeconds(InpChTf);
   double flat = 0.05 * sd;                                   // under ~5% of the width per bar = sideways
   dir = b > flat ? "UP" : b < -flat ? "DOWN" : "SIDEWAYS";
   return true;
  }

void VLine(string name, datetime t, color clr)
  {
   ObjectCreate(0, PFX + name, OBJ_VLINE, 0, t, 0);
   ObjectSetInteger(0, PFX + name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, PFX + name, OBJPROP_STYLE, STYLE_DOT);
   ObjectSetInteger(0, PFX + name, OBJPROP_BACK, true);
   ObjectSetInteger(0, PFX + name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, PFX + name, OBJPROP_HIDDEN, true);
  }

void Line(int row, string txt, color clr)
  {
   string name = PFX + "panel" + IntegerToString(row);
   ObjectCreate(0, name, OBJ_LABEL, 0, 0, 0);
   ObjectSetInteger(0, name, OBJPROP_CORNER, CORNER_LEFT_UPPER);
   ObjectSetInteger(0, name, OBJPROP_XDISTANCE, 12);
   ObjectSetInteger(0, name, OBJPROP_YDISTANCE, 24 + row * 17);
   ObjectSetString(0, name, OBJPROP_TEXT, txt);
   ObjectSetString(0, name, OBJPROP_FONT, row == 0 ? "Arial Bold" : "Arial");
   ObjectSetInteger(0, name, OBJPROP_FONTSIZE, row == 0 ? 10 : 9);
   ObjectSetInteger(0, name, OBJPROP_COLOR, clr);
   ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
   ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
  }

bool DxyGap(double &gap, string &used)
  {
   string syms[] = {"", "DXY", "USDX", "DX", "USDIDX", "DOLLARINDEX", "DXY.cash", "USDIndex"};
   syms[0] = InpDxySymbol;
   for(int i = 0; i < ArraySize(syms); i++)
     {
      if(syms[i] == "" || !SymbolSelect(syms[i], true)) continue;
      double c[];
      int n = CopyClose(syms[i], PERIOD_D1, 1, 120, c);
      if(n > 30) { gap = c[n - 1] - EmaLast(c, 20, n); used = syms[i]; return true; }
     }
   return false;
  }

void Build()
  {
   ObjectsDeleteAll(0, PFX);
   long sh = MytShift();
   datetime nowSrv = TimeCurrent();
   datetime nowMyt = (datetime)((long)nowSrv + sh);
   datetime dayMyt = (datetime)(((long)nowMyt - 6 * 3600) / 86400 * 86400 + 6 * 3600);   // 06:00 MYT today
   datetime day0 = (datetime)((long)dayMyt - sh);
   datetime day1 = (datetime)((long)day0 + 86400);

   MqlRates m[];
   int n = CopyRates(_Symbol, PERIOD_M15, day0 - 15 * 86400, nowSrv, m);
   MqlRates h[];
   int nh = CopyRates(_Symbol, PERIOD_H1, 1, 500, h);
   MqlRates d[];
   int nd = CopyRates(_Symbol, PERIOD_D1, 1, 20, d);
   double dc[];
   int ndc = CopyClose(_Symbol, PERIOD_D1, 1, 600, dc);
   if(n < 100 || nh < 100 || nd < 16 || ndc < 210)
     {
      Comment("Gold Daily Map: loading history... (open the M15, H1 and D1 charts once if this stays)");
      return;
     }
   Comment("");
   double price = SymbolInfoDouble(_Symbol, SYMBOL_BID);

   // previous trading day (06:00-06:00 MYT) and today
   double pdh = 0, pdl = 0, pdc = 0;
   for(datetime ds = day0 - 86400; ds > day0 - 8 * 86400 && pdh == 0; ds -= 86400)
      for(int i = 0; i < n; i++)
         if(m[i].time >= ds && m[i].time < ds + 86400)
           {
            if(pdh == 0) { pdh = m[i].high; pdl = m[i].low; }
            pdh = MathMax(pdh, m[i].high); pdl = MathMin(pdl, m[i].low); pdc = m[i].close;
           }
   double th = 0, tl = 0, ah = 0, al = 0; int tn = 0, an = 0;
   for(int i = 0; i < n; i++)
     {
      if(m[i].time < day0) continue;
      if(tn == 0) { th = m[i].high; tl = m[i].low; }
      th = MathMax(th, m[i].high); tl = MathMin(tl, m[i].low); tn++;
      if(m[i].time >= day0 + 3600 && m[i].time < day0 + 9 * 3600)      // Asia 07:00-15:00 MYT
        {
         if(an == 0) { ah = m[i].high; al = m[i].low; }
         ah = MathMax(ah, m[i].high); al = MathMin(al, m[i].low); an++;
        }
     }
   MqlDateTime md; TimeToStruct(dayMyt, md);
   datetime monSrv = (datetime)((long)dayMyt - (long)((md.day_of_week + 6) % 7) * 86400 - sh);
   double wopen = 0, lwh = 0, lwl = 0;
   for(int i = 0; i < n; i++)
     {
      if(wopen == 0 && m[i].time >= monSrv) wopen = m[i].open;
      if(m[i].time >= monSrv - 7 * 86400 && m[i].time < monSrv)
        { if(lwh == 0) { lwh = m[i].high; lwl = m[i].low; } lwh = MathMax(lwh, m[i].high); lwl = MathMin(lwl, m[i].low); }
     }

   // filters
   double ema200d = EmaLast(dc, 200, ndc), gapD = dc[ndc - 1] - ema200d;
   double dxyGap = 0; string dxySym = "";
   bool dxyOk = DxyGap(dxyGap, dxySym);
   bool buyOk = gapD > 0 && (!dxyOk || dxyGap < 0);
   bool sellOk = gapD < 0 && (!dxyOk || dxyGap > 0);
   int side = (sellOk && !buyOk) ? -1 : (buyOk && !sellOk) ? 1 : 0;
   double c15[]; ArrayResize(c15, n);
   for(int i = 0; i < n; i++) c15[i] = m[i].close;
   double e50 = EmaLast(c15, 50, n), e200 = EmaLast(c15, 200, n);
   double atrD = AtrOf(d, nd, 14), atrH = AtrOf(h, nh, 14);

   // levels
   Zone items[];
   double pp = (pdh + pdl + pdc) / 3;
   string pts_n[] = {"prev day high", "prev day low", "prev close", "daily pivot", "R1", "S1", "R2", "S2", "M15 EMA 50/200"};
   double pts_v[9];
   pts_v[0] = pdh; pts_v[1] = pdl; pts_v[2] = pdc; pts_v[3] = pp; pts_v[4] = 2 * pp - pdl; pts_v[5] = 2 * pp - pdh;
   pts_v[6] = pp + (pdh - pdl); pts_v[7] = pp - (pdh - pdl); pts_v[8] = (e50 + e200) / 2;
   for(int i = 0; i < 9; i++) ZAdd(items, pts_v[i] - 1, pts_v[i] + 1, pts_n[i]);
   if(wopen > 0) ZAdd(items, wopen - 1, wopen + 1, "week open");
   if(lwh > 0) { ZAdd(items, lwh - 1, lwh + 1, "last week high"); ZAdd(items, lwl - 1, lwl + 1, "last week low"); }
   if(tn >= 4) { ZAdd(items, th - 1, th + 1, "today's high"); ZAdd(items, tl - 1, tl + 1, "today's low"); }
   for(double r = MathFloor((price - atrD) / 50) * 50; r <= price + atrD; r += 50) ZAdd(items, r - 1, r + 1, "round " + P0(r));
   // H1 fair value gaps (unfilled) and swing highs / lows (untaken liquidity)
   for(int i = 1; i < nh - 1; i++)
     {
      double lo = 0, hi = 0; string lab = "";
      if(h[i + 1].low > h[i - 1].high) { lo = h[i - 1].high; hi = h[i + 1].low; lab = "bullish H1 gap"; }
      if(h[i + 1].high < h[i - 1].low) { lo = h[i + 1].high; hi = h[i - 1].low; lab = "bearish H1 gap"; }
      if(lab == "") continue;
      bool filled = false;
      for(int k = i + 2; k < nh && !filled; k++)
         filled = (lab == "bullish H1 gap") ? h[k].low <= lo : h[k].high >= hi;
      if(filled) continue;
      if(hi - lo > 2 * atrH) { double e = hi < price ? hi : lo; ZAdd(items, e - 1, e + 1, "edge of a wide " + lab); }
      else ZAdd(items, lo, hi, lab);
     }
   for(int i = 3; i < nh - 3; i++)
     {
      bool sh_ = true, sl_ = true;
      for(int k = i - 3; k <= i + 3; k++) { if(h[k].high > h[i].high) sh_ = false; if(h[k].low < h[i].low) sl_ = false; }
      for(int k = i + 4; k < nh && (sh_ || sl_); k++) { if(h[k].high > h[i].high) sh_ = false; if(h[k].low < h[i].low) sl_ = false; }
      if(sh_) ZAdd(items, h[i].high - 1, h[i].high + 1, "H1 swing high (stops above)");
      if(sl_) ZAdd(items, h[i].low - 1, h[i].low + 1, "H1 swing low (stops below)");
     }
   ZSort(items);
   Zone zs[];
   int nz = ZMerge(items, zs, price, 1.1 * atrD, MathMax(3.0, 0.25 * atrH));
   Zone up[], dn[];
   for(int i = 0; i < nz; i++) if(zs[i].lo > price && ArraySize(up) < InpZones) { int k = ArraySize(up); ArrayResize(up, k + 1); ZCopy(up[k], zs[i]); }
   for(int i = nz - 1; i >= 0; i--) if(zs[i].hi < price && ArraySize(dn) < InpZones) { int k = ArraySize(dn); ArrayResize(dn, k + 1); ZCopy(dn[k], zs[i]); }
   int nup = ArraySize(up), ndn = ArraySize(dn);

   // sessions (London kill zone 15:00-18:00, NY 20:00-23:00 MYT) and opens
   for(int k = 2; k >= 0 && InpSessions; k--)
     {
      datetime ds = day0 - k * 86400;
      Rect("lon" + IntegerToString(k), ds + 9 * 3600, price * 0.5, ds + 12 * 3600, price * 1.5, InpLondonFill, true);
      Rect("ny" + IntegerToString(k), ds + 14 * 3600, price * 0.5, ds + 17 * 3600, price * 1.5, InpNyFill, true);
     }
   VLine("lonopen", day0 + 10 * 3600, InpGoldClr);
   VLine("nyopen", day0 + 15 * 3600, InpGoldClr);
   double top = ChartGetDouble(0, CHART_PRICE_MAX), span = top - ChartGetDouble(0, CHART_PRICE_MIN);
   Text("lonopen_t", day0 + 10 * 3600, top, "London 16:00 ", InpGoldClr, 9, ANCHOR_RIGHT_UPPER);       // left of its line
   Text("nyopen_t", day0 + 15 * 3600, top - 0.04 * span, " NY 21:00", InpGoldClr, 9, ANCHOR_LEFT_UPPER); // right, a row lower
   if(an >= 4)
     {
      Rect("asia", day0 + 3600, al, day0 + 9 * 3600, ah, clrSilver, false, STYLE_DASH);
      Text("asia_t", day0 + 3600, ah, "Asia " + P0(al) + " – " + P0(ah), clrSilver, 8, ANCHOR_LEFT_LOWER);
     }

   // zones
   datetime lt = nowSrv + 6 * PeriodSeconds(_Period);       // labels just right of the last candle
   bool sell = side == -1, buy = side == 1;
   int bestI = -1, bestN = -1;
   Zone ent[], tgt[];
   if(sell) { ArrayResize(ent, nup); for(int i = 0; i < nup; i++) ZCopy(ent[i], up[i]); ArrayResize(tgt, ndn); for(int i = 0; i < ndn; i++) ZCopy(tgt[i], dn[i]); }
   else     { ArrayResize(ent, ndn); for(int i = 0; i < ndn; i++) ZCopy(ent[i], dn[i]); ArrayResize(tgt, nup); for(int i = 0; i < nup; i++) ZCopy(tgt[i], up[i]); }
   int ne = ArraySize(ent), nt = ArraySize(tgt);
   for(int i = 0; i < ne; i++) if(ent[i].n > bestN) { bestN = ent[i].n; bestI = i; }
   string word = sell ? "SELL" : buy ? "BUY" : (side == 0 ? "S" : "");
   for(int i = 0; i < ne; i++)
     {
      string nm = side == 0 ? "S " + IntegerToString(i + 1) : word + " " + IntegerToString(i + 1);
      color fill = sell ? InpSellFill : InpBuyFill;
      if(side == 0) fill = InpBuyFill;
      Rect("e" + IntegerToString(i), day0, ent[i].lo, day1, MathMax(ent[i].hi, ent[i].lo + 0.5), fill, true);
      Text("et" + IntegerToString(i), lt, (ent[i].lo + ent[i].hi) / 2, nm + (i == bestI && side != 0 ? " ★ " : "  ") + ZT(ent[i]), InpTextClr);
     }
   for(int i = 0; i < nt; i++)
     {
      string nm = side == 0 ? "R " + IntegerToString(i + 1) : "TP" + IntegerToString(i + 1);
      Rect("t" + IntegerToString(i), day0, tgt[i].lo, day1, MathMax(tgt[i].hi, tgt[i].lo + 0.5), side == 0 ? InpSellFill : InpTpFill, true);
      Text("tt" + IntegerToString(i), lt, (tgt[i].lo + tgt[i].hi) / 2, nm + "  " + ZT(tgt[i]), InpTextClr);
     }
   double inval = 0;
   if(side != 0 && ne > 0)
     {
      inval = sell ? ent[0].hi : ent[0].lo;
      for(int i = 1; i < ne; i++) inval = sell ? MathMax(inval, ent[i].hi) : MathMin(inval, ent[i].lo);
      HLine("inval", day0, day1, inval, InpTextClr, STYLE_DASH);
      Text("inval_t", lt, inval, "Invalid on H1 close " + (sell ? "above " : "below ") + P0(inval), InpTextClr, 8, sell ? ANCHOR_LEFT_LOWER : ANCHOR_LEFT_UPPER);
     }

   // trend channel
   double chSlope = 0, chUp = 0, chMid = 0, chLo = 0; string chDir = "";
   bool ch = InpChannel && Channel(chSlope, chUp, chMid, chLo, chDir);
   string chPos = "";
   if(ch)
     {
      double pos = (chUp - chLo) > 0 ? (price - chLo) / (chUp - chLo) : 0.5;   // 0 = lower line, 1 = upper line
      chPos = pos > 1 ? "above the channel (stretched)" : pos >= 0.75 ? "near the upper line" : pos <= 0 ? "below the channel (stretched)" :
              pos <= 0.25 ? "near the lower line" : "in the middle";
      string hint = (chDir == "DOWN" && sell) ? (pos >= 0.75 ? " → sell zone lines up with the channel top" : " → wait for a rally to the upper line") :
                    (chDir == "UP" && buy) ? (pos <= 0.25 ? " → buy zone lines up with the channel bottom" : " → wait for a dip to the lower line") :
                    (chDir == "UP" && sell) ? " → channel rising against the sell bias: smaller size, quick targets" :
                    (chDir == "DOWN" && buy) ? " → channel falling against the buy bias: smaller size, quick targets" : "";
      chPos = chPos + hint;
     }

   // panel
   string bias = sell ? "SELL only" : buy ? "BUY only" : "No trade side";
   string why = (gapD < 0 ? "daily EMA200 below" : "daily EMA200 above") +
                (dxyOk ? (dxyGap > 0 ? " + " + dxySym + " up" : " + " + dxySym + " down") : " (no dollar index on this broker: EMA200 only)");
   int row = 0;
   ObjectCreate(0, PFX + "bg", OBJ_RECTANGLE_LABEL, 0, 0, 0);
   ObjectSetInteger(0, PFX + "bg", OBJPROP_XDISTANCE, 4); ObjectSetInteger(0, PFX + "bg", OBJPROP_YDISTANCE, 18);
   ObjectSetInteger(0, PFX + "bg", OBJPROP_XSIZE, 560); ObjectSetInteger(0, PFX + "bg", OBJPROP_YSIZE, 17 * 9 + 12);
   ObjectSetInteger(0, PFX + "bg", OBJPROP_BGCOLOR, C'20,14,34'); ObjectSetInteger(0, PFX + "bg", OBJPROP_BORDER_TYPE, BORDER_FLAT);
   ObjectSetInteger(0, PFX + "bg", OBJPROP_COLOR, InpGoldClr); ObjectSetInteger(0, PFX + "bg", OBJPROP_SELECTABLE, false);
   Line(row++, "GOLD DAILY MAP · Malaysia time (GMT+8) · " + TimeToString(nowMyt, TIME_DATE | TIME_MINUTES), InpGoldClr);
   Line(row++, "Bias: " + bias + "  (" + why + ")", sell ? clrTomato : buy ? clrMediumSeaGreen : clrSilver);
   if(side != 0 && ne > 0)
     {
      string z2 = ne > 1 ? " or " + ZT(ent[1]) : "";
      Line(row++, "London 16:00 · " + (sell ? "Sell" : "Buy") + " a pullback into " + ZT(ent[0]) + z2 + " after an M15 rejection", InpTextClr);
      Line(row++, "New York 21:00 · best zone " + ZT(ent[bestI]) + " (" + StringSubstr(ent[bestI].why, 0, 60) + ")", InpTextClr);
      string t = "";
      for(int i = 0; i < nt; i++) t += (i > 0 ? " → " : "") + "TP" + IntegerToString(i + 1) + " " + ZT(tgt[i]);
      Line(row++, "Targets: " + (t == "" ? "none nearby" : t), clrDeepSkyBlue);
      Line(row++, "Plan is wrong on an H1 close " + (sell ? "above " : "below ") + P0(inval) + " · take half at TP1, SL to breakeven", InpTextClr);
     }
   else
      Line(row++, "Filters disagree: no tested side today. Trade only the range edges after a sweep, small size.", InpTextClr);
   if(ch)
      Line(row++, "Trend channel " + StringSubstr(EnumToString(InpChTf), 7) + ": " + chDir + " (" + DoubleToString(chSlope, 1) + " $/h) · upper " + P0(chUp) +
           " mid " + P0(chMid) + " lower " + P0(chLo) + " · price " + chPos, InpChClr);
   Line(row++, "Asia range " + (an >= 4 ? P0(al) + " – " + P0(ah) : "forming") + " · prev day H " + P0(pdh) + " L " + P0(pdl) + " C " + P0(pdc), clrSilver);
   Line(row++, "Not financial advice. Always use a stop loss.", clrSilver);
   ChartRedraw();
  }

int OnInit()
  {
   IndicatorSetString(INDICATOR_SHORTNAME, "Gold Daily Map");
   if(InpZoom > 0)          // 0..5 = 1, 2, 4, 8, 16, 32 px candles
      ChartSetInteger(0, CHART_SCALE, (long)MathMin(5, MathMax(0, MathRound(MathLog(InpZoom) / MathLog(2)))));
   ChartSetInteger(0, CHART_SHIFT, true);
   EventSetTimer(MathMax(10, InpRefreshSec));
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   ObjectsDeleteAll(0, PFX);
   Comment("");
  }

void OnTimer() { Build(); }

int OnCalculate(const int rates_total, const int prev_calculated, const datetime &time[], const double &open[],
                const double &high[], const double &low[], const double &close[], const long &tick_volume[],
                const long &volume[], const int &spread[])
  {
   if(prev_calculated == 0) Build();
   return rates_total;
  }
//+------------------------------------------------------------------+
