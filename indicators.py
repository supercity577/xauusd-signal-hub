"""
XAUUSD Confluence Indicator & Signal Engine
Computes EMA (9/21/50/200), RSI (14), MACD (12,26,9), ATR (14),
SuperTrend (10, 3.0), Bollinger Bands (20, 2.0), Swing S/R & Order Blocks,
multi-factor Confluence Score (-100 to +100), Exact Entry / SL / TP1-3 levels,
and transparent historical signal backtest metrics.
"""

from __future__ import annotations
import math
from typing import Any, Dict, List, Optional, Tuple


def _ema(values: List[float], period: int) -> List[Optional[float]]:
    n = len(values)
    out: List[Optional[float]] = [None] * n
    if n < period:
        return out
    sma = sum(values[:period]) / period
    out[period - 1] = sma
    k = 2.0 / (period + 1)
    prev = sma
    for i in range(period, n):
        prev = (values[i] - prev) * k + prev
        out[i] = prev
    return out


def _sma(values: List[float], period: int) -> List[Optional[float]]:
    n = len(values)
    out: List[Optional[float]] = [None] * n
    if n < period:
        return out
    window = sum(values[:period])
    out[period - 1] = window / period
    for i in range(period, n):
        window += values[i] - values[i - period]
        out[i] = window / period
    return out


def _rsi(closes: List[float], period: int = 14) -> List[Optional[float]]:
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    gains = [0.0] * n
    losses = [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        if diff >= 0:
            gains[i] = diff
        else:
            losses[i] = -diff
    avg_gain = sum(gains[1 : period + 1]) / period
    avg_loss = sum(losses[1 : period + 1]) / period
    if avg_loss == 0:
        out[period] = 100.0
    else:
        out[period] = 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))
    for i in range(period + 1, n):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        if avg_loss == 0:
            out[i] = 100.0
        else:
            rs = avg_gain / avg_loss
            out[i] = 100.0 - (100.0 / (1.0 + rs))
    return out


def _atr(bars: List[Dict[str, Any]], period: int = 14) -> List[Optional[float]]:
    n = len(bars)
    out: List[Optional[float]] = [None] * n
    if n <= period:
        return out
    tr = [0.0] * n
    tr[0] = bars[0]["h"] - bars[0]["l"]
    for i in range(1, n):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        tr[i] = max(h - l, abs(h - pc), abs(l - pc))
    val = sum(tr[1 : period + 1]) / period
    out[period] = val
    for i in range(period + 1, n):
        val = (val * (period - 1) + tr[i]) / period
        out[i] = val
    return out


def _macd(
    closes: List[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> Tuple[List[Optional[float]], List[Optional[float]], List[Optional[float]]]:
    n = len(closes)
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    macd_line: List[Optional[float]] = [None] * n
    valid_vals: List[float] = []
    valid_idx: List[int] = []
    for i in range(n):
        if ema_fast[i] is not None and ema_slow[i] is not None:
            v = ema_fast[i] - ema_slow[i]
            macd_line[i] = v
            valid_vals.append(v)
            valid_idx.append(i)
    sig_compact = _ema(valid_vals, signal)
    signal_line: List[Optional[float]] = [None] * n
    hist: List[Optional[float]] = [None] * n
    for idx_pos, bar_i in enumerate(valid_idx):
        sv = sig_compact[idx_pos]
        if sv is not None:
            signal_line[bar_i] = sv
            hist[bar_i] = macd_line[bar_i] - sv
    return macd_line, signal_line, hist


def _bollinger(
    closes: List[float], period: int = 20, mult: float = 2.0
) -> Tuple[List[Optional[float]], List[Optional[float]], List[Optional[float]]]:
    n = len(closes)
    mid = _sma(closes, period)
    upper: List[Optional[float]] = [None] * n
    lower: List[Optional[float]] = [None] * n
    for i in range(period - 1, n):
        m = mid[i]
        if m is None:
            continue
        var = sum((closes[j] - m) ** 2 for j in range(i - period + 1, i + 1)) / period
        sd = math.sqrt(var)
        upper[i] = m + mult * sd
        lower[i] = m - mult * sd
    return upper, mid, lower


def _supertrend(
    bars: List[Dict[str, Any]], period: int = 10, mult: float = 3.0
) -> Tuple[List[Optional[float]], List[int]]:
    n = len(bars)
    atr_vals = _atr(bars, period)
    st: List[Optional[float]] = [None] * n
    direction: List[int] = [0] * n
    upper_band: List[Optional[float]] = [None] * n
    lower_band: List[Optional[float]] = [None] * n

    for i in range(n):
        a = atr_vals[i]
        if a is None:
            continue
        hl2 = (bars[i]["h"] + bars[i]["l"]) / 2.0
        basic_u = hl2 + mult * a
        basic_l = hl2 - mult * a

        if upper_band[i - 1] is None if i > 0 else True:
            upper_band[i] = basic_u
            lower_band[i] = basic_l
            direction[i] = 1 if bars[i]["c"] >= hl2 else -1
            st[i] = lower_band[i] if direction[i] == 1 else upper_band[i]
            continue

        pc = bars[i - 1]["c"]
        pu = upper_band[i - 1]
        pl = lower_band[i - 1]
        upper_band[i] = basic_u if (basic_u < pu or pc > pu) else pu
        lower_band[i] = basic_l if (basic_l > pl or pc < pl) else pl

        prev_dir = direction[i - 1]
        if prev_dir == 1:
            if bars[i]["c"] < lower_band[i]:
                direction[i] = -1
                st[i] = upper_band[i]
            else:
                direction[i] = 1
                st[i] = lower_band[i]
        else:
            if bars[i]["c"] > upper_band[i]:
                direction[i] = 1
                st[i] = lower_band[i]
            else:
                direction[i] = -1
                st[i] = upper_band[i]
    return st, direction


def _find_sr_zones(
    bars: List[Dict[str, Any]], left: int = 3, right: int = 3, current_price: float = 0.0
) -> Dict[str, List[Dict[str, Any]]]:
    """Identify clustered Swing Support & Resistance zones (proxy Order Blocks)."""
    n = len(bars)
    if n < left + right + 5:
        return {"supports": [], "resistances": []}

    raw_highs: List[Tuple[float, int]] = []
    raw_lows: List[Tuple[float, int]] = []
    start = max(left, n - 180)
    for i in range(start, n - right):
        hi = bars[i]["h"]
        lo = bars[i]["l"]
        if all(hi >= bars[j]["h"] for j in range(i - left, i + right + 1) if j != i):
            raw_highs.append((hi, i))
        if all(lo <= bars[j]["l"] for j in range(i - left, i + right + 1) if j != i):
            raw_lows.append((lo, i))

    price_ref = current_price or bars[-1]["c"]
    tol = max(price_ref * 0.0018, 2.5)  # ~$6.5 clustering band on Gold

    def cluster(points: List[Tuple[float, int]], kind: str) -> List[Dict[str, Any]]:
        sorted_pts = sorted(points, key=lambda x: x[0])
        groups: List[List[Tuple[float, int]]] = []
        for pt in sorted_pts:
            if not groups or abs(pt[0] - groups[-1][-1][0]) > tol:
                groups.append([pt])
            else:
                groups[-1].append(pt)
        zones = []
        for g in groups:
            prices = [p[0] for p in g]
            avg = sum(prices) / len(prices)
            zones.append(
                {
                    "type": kind,
                    "price": round(avg, 2),
                    "low": round(min(prices) - tol * 0.25, 2),
                    "high": round(max(prices) + tol * 0.25, 2),
                    "touches": len(g),
                    "strength": "STRONG" if len(g) >= 3 else ("MODERATE" if len(g) == 2 else "FRESH"),
                    "distance": round(avg - price_ref, 2),
                }
            )
        return zones

    all_levels = cluster(raw_lows, "SUPPORT") + cluster(raw_highs, "RESISTANCE")
    supports = sorted(
        [z for z in all_levels if z["price"] <= price_ref],
        key=lambda x: abs(price_ref - x["price"]),
    )[:4]
    resistances = sorted(
        [z for z in all_levels if z["price"] > price_ref],
        key=lambda x: abs(x["price"] - price_ref),
    )[:4]
    for s in supports:
        s["type"] = "SUPPORT"
    for r in resistances:
        r["type"] = "RESISTANCE"
    return {"supports": supports, "resistances": resistances}


def _find_market_areas(
    bars: List[Dict[str, Any]],
    levels: Dict[str, List[Dict[str, Any]]],
    atr_val: float,
    current_price: float,
) -> Dict[str, Any]:
    """
    Identify institutional Bullish Area (Demand / Discount zone),
    Equilibrium (Fair Value), and Bearish Area (Supply / Premium zone),
    plus Bullish/Bearish Order Blocks and key Structure Flip (BOS/CHoCH) levels.
    """
    lookback = min(len(bars), 120)
    win = bars[-lookback:]
    range_high = max(b["h"] for b in win)
    range_low = min(b["l"] for b in win)
    span = max(range_high - range_low, atr_val * 2.0, 1.0)

    # Fibonacci dealing range boundaries
    bullish_top = range_low + span * 0.382
    equilibrium_mid = range_low + span * 0.50
    bearish_bottom = range_low + span * 0.618

    position_pct = max(0.0, min(100.0, ((current_price - range_low) / span) * 100.0))

    if position_pct <= 38.2:
        current_zone = "BULLISH_AREA"
        current_zone_label = "BULLISH AREA (Demand / Discount)"
    elif position_pct >= 61.8:
        current_zone = "BEARISH_AREA"
        current_zone_label = "BEARISH AREA (Supply / Premium)"
    else:
        current_zone = "EQUILIBRIUM"
        current_zone_label = "EQUILIBRIUM (Neutral / Fair Value)"

    # Detect most recent Bullish Order Block (last bearish candle before strong impulsive up move)
    bull_ob = None
    bear_ob = None
    scan_start = max(1, len(bars) - 90)
    for i in range(len(bars) - 3, scan_start, -1):
        b = bars[i]
        nxt_hi = max(bars[i + 1]["h"], bars[i + 2]["h"])
        nxt_lo = min(bars[i + 1]["l"], bars[i + 2]["l"])
        body = abs(b["c"] - b["o"])
        if bull_ob is None and b["c"] < b["o"] and (nxt_hi - b["h"]) >= atr_val * 1.15 and b["h"] <= current_price + atr_val * 0.8:
            bull_ob = {
                "type": "BULLISH_OB",
                "low": round(b["l"], 2),
                "high": round(max(b["o"], b["l"] + body), 2),
                "mid": round((b["l"] + max(b["o"], b["l"] + body)) / 2.0, 2),
                "t": b["t"],
                "note": "Institutional Demand / Bullish Order Block",
            }
        if bear_ob is None and b["c"] > b["o"] and (b["l"] - nxt_lo) >= atr_val * 1.15 and b["l"] >= current_price - atr_val * 0.8:
            bear_ob = {
                "type": "BEARISH_OB",
                "low": round(min(b["o"], b["h"] - body), 2),
                "high": round(b["h"], 2),
                "mid": round((b["h"] + min(b["o"], b["h"] - body)) / 2.0, 2),
                "t": b["t"],
                "note": "Institutional Supply / Bearish Order Block",
            }
        if bull_ob and bear_ob:
            break

    # Fallbacks anchored to strongest S/R or Fib zones when no fresh OB is in range
    if bull_ob is None:
        if levels["supports"]:
            s0 = levels["supports"][0]
            bull_ob = {
                "type": "BULLISH_DEMAND",
                "low": round(s0["low"], 2),
                "high": round(s0["high"], 2),
                "mid": round(s0["price"], 2),
                "t": win[0]["t"],
                "note": f"Key Support / Demand Cluster ({s0['touches']} touches)",
            }
        else:
            bull_ob = {
                "type": "BULLISH_DISCOUNT",
                "low": round(range_low, 2),
                "high": round(bullish_top, 2),
                "mid": round((range_low + bullish_top) / 2.0, 2),
                "t": win[0]["t"],
                "note": "Fib 0%–38.2% Discount Demand Zone",
            }

    if bear_ob is None:
        if levels["resistances"]:
            r0 = levels["resistances"][0]
            bear_ob = {
                "type": "BEARISH_SUPPLY",
                "low": round(r0["low"], 2),
                "high": round(r0["high"], 2),
                "mid": round(r0["price"], 2),
                "t": win[0]["t"],
                "note": f"Key Resistance / Supply Cluster ({r0['touches']} touches)",
            }
        else:
            bear_ob = {
                "type": "BEARISH_PREMIUM",
                "low": round(bearish_bottom, 2),
                "high": round(range_high, 2),
                "mid": round((bearish_bottom + range_high) / 2.0, 2),
                "t": win[0]["t"],
                "note": "Fib 61.8%–100% Premium Supply Zone",
            }

    # Market structure trend (HH/HL vs LH/LL using halves of window)
    half = max(5, lookback // 2)
    prev_hi = max(b["h"] for b in win[:half])
    prev_lo = min(b["l"] for b in win[:half])
    curr_hi = max(b["h"] for b in win[half:])
    curr_lo = min(b["l"] for b in win[half:])

    if curr_hi > prev_hi and curr_lo >= prev_lo:
        structure = "BULLISH (HH / HL)"
    elif curr_lo < prev_lo and curr_hi <= prev_hi:
        structure = "BEARISH (LH / LL)"
    elif curr_hi > prev_hi and curr_lo < prev_lo:
        structure = "EXPANSION (Volatile)"
    else:
        structure = "RANGING (Consolidation)"

    return {
        "range_high": round(range_high, 2),
        "range_low": round(range_low, 2),
        "equilibrium": round(equilibrium_mid, 2),
        "position_pct": round(position_pct, 1),
        "current_zone": current_zone,
        "current_zone_label": current_zone_label,
        "structure": structure,
        "bullish_area": {
            "label": "Bullish Area (Demand / Discount)",
            "range_low": round(range_low, 2),
            "range_high": round(bullish_top, 2),
            "order_block": bull_ob,
            "bos_break_level": round(range_high, 2),
        },
        "bearish_area": {
            "label": "Bearish Area (Supply / Premium)",
            "range_low": round(bearish_bottom, 2),
            "range_high": round(range_high, 2),
            "order_block": bear_ob,
            "bos_break_level": round(range_low, 2),
        },
        "equilibrium_area": {
            "label": "Equilibrium (Neutral Zone)",
            "range_low": round(bullish_top, 2),
            "range_high": round(bearish_bottom, 2),
            "mid": round(equilibrium_mid, 2),
        },
        "flip_level": round(equilibrium_mid, 2),
    }


def _r2(v: Optional[float]) -> Optional[float]:
    return None if v is None else round(v, 2)


def _score_bar(
    i: int,
    bars: List[Dict[str, Any]],
    ema9: List[Optional[float]],
    ema21: List[Optional[float]],
    ema50: List[Optional[float]],
    ema200: List[Optional[float]],
    rsi14: List[Optional[float]],
    macd_l: List[Optional[float]],
    macd_s: List[Optional[float]],
    macd_h: List[Optional[float]],
    st_dir: List[int],
    bb_u: List[Optional[float]],
    bb_l: List[Optional[float]],
) -> Tuple[int, List[Dict[str, Any]]]:
    """Compute weighted Confluence Score (-100..+100) and breakdown for bar i."""
    c = bars[i]["c"]
    factors: List[Dict[str, Any]] = []
    score = 0

    # 1. EMA 9 / 21 Short-Term Momentum (+-20)
    e9, e21 = ema9[i], ema21[i]
    if e9 is not None and e21 is not None:
        pe9, pe21 = ema9[i - 1], ema21[i - 1]
        fresh_bull = pe9 is not None and pe21 is not None and pe9 <= pe21 and e9 > e21
        fresh_bear = pe9 is not None and pe21 is not None and pe9 >= pe21 and e9 < e21
        if fresh_bull:
            pts, bias, note = 20, "BUY", "Fresh bullish EMA 9/21 crossover"
        elif fresh_bear:
            pts, bias, note = -20, "SELL", "Fresh bearish EMA 9/21 crossover"
        elif e9 > e21 and c > e9:
            pts, bias, note = 16, "BUY", "Price riding above EMA 9 > EMA 21"
        elif e9 > e21:
            pts, bias, note = 8, "BUY", "EMA 9 above EMA 21 (pullback)"
        elif e9 < e21 and c < e9:
            pts, bias, note = -16, "SELL", "Price below EMA 9 < EMA 21"
        else:
            pts, bias, note = -8, "SELL", "EMA 9 below EMA 21 (retest)"
        score += pts
        factors.append(
            {"name": "EMA 9 / 21", "value": f"{e9:.2f} / {e21:.2f}", "bias": bias, "weight": pts, "note": note}
        )

    # 2. EMA 50 / 200 Macro Trend (+-20)
    e50, e200 = ema50[i], ema200[i]
    if e50 is not None:
        if e200 is not None:
            if e50 > e200 and c > e50:
                pts, bias, note = 20, "BUY", "Golden alignment (Price > EMA 50 > EMA 200)"
            elif e50 > e200:
                pts, bias, note = 10, "BUY", "Macro uptrend (EMA 50 > EMA 200)"
            elif e50 < e200 and c < e50:
                pts, bias, note = -20, "SELL", "Death alignment (Price < EMA 50 < EMA 200)"
            else:
                pts, bias, note = -10, "SELL", "Macro downtrend (EMA 50 < EMA 200)"
            val_str = f"{e50:.2f} / {e200:.2f}"
        else:
            pts = 12 if c > e50 else -12
            bias = "BUY" if pts > 0 else "SELL"
            note = "Above EMA 50 baseline" if pts > 0 else "Below EMA 50 baseline"
            val_str = f"{e50:.2f} / N/A"
        score += pts
        factors.append(
            {"name": "EMA 50 / 200", "value": val_str, "bias": bias, "weight": pts, "note": note}
        )

    # 3. SuperTrend (10, 3.0) (+-20)
    sd = st_dir[i]
    if sd != 0:
        flipped = i > 0 and st_dir[i - 1] != 0 and st_dir[i - 1] != sd
        if sd == 1:
            pts, bias = (20 if flipped else 16), "BUY"
            note = "Fresh SuperTrend BUY flip" if flipped else "SuperTrend bullish trail active"
        else:
            pts, bias = (-20 if flipped else -16), "SELL"
            note = "Fresh SuperTrend SELL flip" if flipped else "SuperTrend bearish trail active"
        score += pts
        factors.append(
            {"name": "SuperTrend (10,3)", "value": "BULLISH" if sd == 1 else "BEARISH", "bias": bias, "weight": pts, "note": note}
        )

    # 4. RSI (14) Momentum (+-15)
    rv = rsi14[i]
    if rv is not None:
        if rv <= 30:
            pts, bias, note = 14, "BUY", "Oversold bounce zone (RSI ≤ 30)"
        elif rv >= 70:
            pts, bias, note = -14, "SELL", "Overbought rejection zone (RSI ≥ 70)"
        elif 52 <= rv < 68:
            pts, bias, note = 11, "BUY", "Healthy bullish momentum (52–68)"
        elif 32 < rv <= 48:
            pts, bias, note = -11, "SELL", "Healthy bearish momentum (32–48)"
        else:
            pts, bias, note = 0, "NEUTRAL", "Neutral equilibrium zone (48–52)"
        score += pts
        factors.append(
            {"name": "RSI (14)", "value": f"{rv:.1f}", "bias": bias, "weight": pts, "note": note}
        )

    # 5. MACD (12,26,9) (+-15)
    ml, ms, mh = macd_l[i], macd_s[i], macd_h[i]
    if ml is not None and ms is not None and mh is not None:
        pmh = macd_h[i - 1] if i > 0 else mh
        rising = pmh is not None and mh > pmh
        if mh > 0 and rising:
            pts, bias, note = 15, "BUY", "MACD bullish & histogram expanding"
        elif mh > 0:
            pts, bias, note = 7, "BUY", "MACD bullish (momentum easing)"
        elif mh < 0 and not rising:
            pts, bias, note = -15, "SELL", "MACD bearish & histogram expanding"
        else:
            pts, bias, note = -7, "SELL", "MACD bearish (momentum easing)"
        score += pts
        factors.append(
            {"name": "MACD (12,26,9)", "value": f"{mh:+.2f}", "bias": bias, "weight": pts, "note": note}
        )

    # 6. Bollinger Band Position (+-10)
    bu, bl = bb_u[i], bb_l[i]
    if bu is not None and bl is not None and bu > bl:
        pct_b = (c - bl) / (bu - bl)
        if pct_b <= 0.12:
            pts, bias, note = 10, "BUY", "Touching lower BB value zone"
        elif pct_b >= 0.88:
            pts, bias, note = -10, "SELL", "Touching upper BB extension zone"
        elif pct_b > 0.55:
            pts, bias, note = 5, "BUY", "Upper half of BB channel"
        elif pct_b < 0.45:
            pts, bias, note = -5, "SELL", "Lower half of BB channel"
        else:
            pts, bias, note = 0, "NEUTRAL", "Mid-band consolidation"
        score += pts
        factors.append(
            {"name": "Bollinger (20,2)", "value": f"{pct_b * 100:.0f}%B", "bias": bias, "weight": pts, "note": note}
        )

    score = max(-100, min(100, int(round(score))))
    return score, factors


def _build_trade_setup(
    direction: str,
    entry: float,
    atr_val: float,
    bars: List[Dict[str, Any]],
    levels: Dict[str, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    """Build exact Entry, Entry Zone, Stop Loss, and TP1/TP2/TP3 levels."""
    atr_eff = max(atr_val, entry * 0.0008, 1.8)
    recent_window = bars[-16:]
    swing_low = min(b["l"] for b in recent_window)
    swing_high = max(b["h"] for b in recent_window)

    is_buy = direction in ("BUY", "STRONG BUY")
    is_sell = direction in ("SELL", "STRONG SELL")

    if is_buy or (not is_sell):
        # For BUY (or projected BUY setup when waiting)
        sl_atr = entry - 1.5 * atr_eff
        sl_swing = swing_low - 0.35 * atr_eff
        # Anchor SL cleanly within 1.2x - 2.6x ATR
        sl = min(sl_atr, max(sl_swing, entry - 2.6 * atr_eff))
        risk = max(entry - sl, atr_eff * 1.1)
        sl = entry - risk
        tp1 = entry + risk * 1.5
        tp2 = entry + risk * 2.5
        tp3 = entry + risk * 4.0
        # Snap gently near strong resistance if close to TP2
        ez_low = entry - atr_eff * 0.20
        ez_high = entry + atr_eff * 0.12
        setup_dir = "BUY"
    else:
        sl_atr = entry + 1.5 * atr_eff
        sl_swing = swing_high + 0.35 * atr_eff
        sl = max(sl_atr, min(sl_swing, entry + 2.6 * atr_eff))
        risk = max(sl - entry, atr_eff * 1.1)
        sl = entry + risk
        tp1 = entry - risk * 1.5
        tp2 = entry - risk * 2.5
        tp3 = entry - risk * 4.0
        ez_low = entry - atr_eff * 0.12
        ez_high = entry + atr_eff * 0.20
        setup_dir = "SELL"

    # On XAUUSD, 1 pip = $0.10 price move ($1.00 = 10 pips)
    sl_pips = round(risk * 10.0, 1)
    tp1_pips = round(abs(tp1 - entry) * 10.0, 1)
    tp2_pips = round(abs(tp2 - entry) * 10.0, 1)
    tp3_pips = round(abs(tp3 - entry) * 10.0, 1)

    return {
        "setup_direction": setup_dir,
        "is_active_signal": is_buy or is_sell,
        "entry": round(entry, 2),
        "entry_zone": [round(ez_low, 2), round(ez_high, 2)],
        "stop_loss": round(sl, 2),
        "tp1": round(tp1, 2),
        "tp2": round(tp2, 2),
        "tp3": round(tp3, 2),
        "risk_usd_per_oz": round(risk, 2),
        "sl_pips": sl_pips,
        "tp1_pips": tp1_pips,
        "tp2_pips": tp2_pips,
        "tp3_pips": tp3_pips,
        "rr_tp1": 1.5,
        "rr_tp2": 2.5,
        "rr_tp3": 4.0,
        "usd_per_001_lot_risk": round(risk * 1.0, 2),   # 0.01 lot = 1 oz
        "usd_per_010_lot_risk": round(risk * 10.0, 2),  # 0.10 lot = 10 oz
        "usd_per_100_lot_risk": round(risk * 100.0, 2), # 1.00 lot = 100 oz
    }


def analyze_bars(
    bars: List[Dict[str, Any]],
    timeframe: str = "15m",
    basis_offset: float = 0.0,
) -> Dict[str, Any]:
    """
    Run full technical analysis on OHLC bars, applying basis_offset so
    all prices align with live spot XAUUSD.
    """
    if not bars or len(bars) < 35:
        raise ValueError(f"Insufficient bars for timeframe {timeframe}: {len(bars) if bars else 0}")

    adj_bars = [
        {
            "t": b["t"],
            "o": round(b["o"] + basis_offset, 2),
            "h": round(b["h"] + basis_offset, 2),
            "l": round(b["l"] + basis_offset, 2),
            "c": round(b["c"] + basis_offset, 2),
            "v": b.get("v", 0),
        }
        for b in bars
    ]

    closes = [b["c"] for b in adj_bars]
    ema9 = _ema(closes, 9)
    ema21 = _ema(closes, 21)
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200)
    rsi14 = _rsi(closes, 14)
    atr14 = _atr(adj_bars, 14)
    macd_l, macd_s, macd_h = _macd(closes, 12, 26, 9)
    bb_u, bb_m, bb_l = _bollinger(closes, 20, 2.0)
    st_val, st_dir = _supertrend(adj_bars, 10, 3.0)

    n = len(adj_bars)
    last_i = n - 1
    current_price = adj_bars[last_i]["c"]
    prev_close = adj_bars[last_i - 1]["c"] if last_i > 0 else current_price
    current_atr = atr14[last_i] or (current_price * 0.002)

    levels = _find_sr_zones(adj_bars, left=3, right=3, current_price=current_price)
    market_areas = _find_market_areas(adj_bars, levels, current_atr, current_price)

    # Current bar confluence
    score, factors = _score_bar(
        last_i, adj_bars, ema9, ema21, ema50, ema200, rsi14, macd_l, macd_s, macd_h, st_dir, bb_u, bb_l
    )

    if score >= 35:
        action = "STRONG BUY"
    elif score >= 18:
        action = "BUY"
    elif score <= -35:
        action = "STRONG SELL"
    elif score <= -18:
        action = "SELL"
    else:
        action = "WAIT"

    confidence = min(95, max(32, int(round(abs(score) * 0.85 + 22))))
    if action == "WAIT":
        confidence = max(30, 52 - abs(score))

    trade_setup = _build_trade_setup(action, current_price, current_atr, adj_bars, levels)

    # Historical Signal Generation & Transparent Backtest
    markers: List[Dict[str, Any]] = []
    history: List[Dict[str, Any]] = []
    prev_signal = 0
    cooldown = 0
    start_idx = max(35, n - 260)

    for i in range(start_idx, n):
        if cooldown > 0:
            cooldown -= 1
            continue
        sc, _ = _score_bar(
            i, adj_bars, ema9, ema21, ema50, ema200, rsi14, macd_l, macd_s, macd_h, st_dir, bb_u, bb_l
        )
        sig = 1 if sc >= 28 else (-1 if sc <= -28 else 0)
        if sig != 0 and sig != prev_signal:
            bar_entry = adj_bars[i]["c"]
            bar_atr = atr14[i] or (bar_entry * 0.002)
            risk = max(bar_atr * 1.5, bar_entry * 0.001, 1.8)
            sl = bar_entry - risk if sig == 1 else bar_entry + risk
            tp1 = bar_entry + risk * 1.5 if sig == 1 else bar_entry - risk * 1.5
            tp2 = bar_entry + risk * 2.5 if sig == 1 else bar_entry - risk * 2.5

            # Forward evaluate outcome on subsequent candles
            status = "OPEN"
            r_result = 0.0
            exit_price = None
            hit_tp1 = False
            for j in range(i + 1, n):
                bh, bl = adj_bars[j]["h"], adj_bars[j]["l"]
                if sig == 1:
                    if bl <= sl:
                        if hit_tp1:
                            status, r_result, exit_price = "TP1 HIT", 1.5, round(tp1, 2)
                        else:
                            status, r_result, exit_price = "SL HIT", -1.0, round(sl, 2)
                        break
                    if bh >= tp2:
                        status, r_result, exit_price = "TP2 HIT", 2.5, round(tp2, 2)
                        break
                    if bh >= tp1:
                        hit_tp1 = True
                else:
                    if bh >= sl:
                        if hit_tp1:
                            status, r_result, exit_price = "TP1 HIT", 1.5, round(tp1, 2)
                        else:
                            status, r_result, exit_price = "SL HIT", -1.0, round(sl, 2)
                        break
                    if bl <= tp2:
                        status, r_result, exit_price = "TP2 HIT", 2.5, round(tp2, 2)
                        break
                    if bl <= tp1:
                        hit_tp1 = True
            if status == "OPEN" and hit_tp1:
                status, r_result, exit_price = "TP1 HIT (RUN)", 1.5, round(tp1, 2)

            label = "BUY" if sig == 1 else "SELL"
            markers.append(
                {
                    "i": i,
                    "t": adj_bars[i]["t"],
                    "type": label,
                    "price": round(bar_entry, 2),
                    "score": sc,
                    "status": status,
                }
            )
            history.append(
                {
                    "t": adj_bars[i]["t"],
                    "type": label,
                    "score": sc,
                    "entry": round(bar_entry, 2),
                    "sl": round(sl, 2),
                    "tp1": round(tp1, 2),
                    "tp2": round(tp2, 2),
                    "status": status,
                    "exit": exit_price,
                    "r_multiple": r_result,
                }
            )
            prev_signal = sig
            cooldown = 4

    closed = [h for h in history if h["status"] in ("TP1 HIT", "TP2 HIT", "TP1 HIT (RUN)", "SL HIT")]
    wins = [h for h in closed if h["r_multiple"] > 0]
    losses = [h for h in closed if h["r_multiple"] < 0]
    gross_win = sum(h["r_multiple"] for h in wins)
    gross_loss = abs(sum(h["r_multiple"] for h in losses))
    win_rate = round((len(wins) / len(closed)) * 100.0, 1) if closed else 0.0
    profit_factor = round(gross_win / gross_loss, 2) if gross_loss > 0 else (round(gross_win, 2) if gross_win > 0 else 0.0)
    total_r = round(sum(h["r_multiple"] for h in closed), 2)

    stats = {
        "total_signals": len(history),
        "closed_signals": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "open_signals": len(history) - len(closed),
        "win_rate_pct": win_rate,
        "profit_factor": profit_factor,
        "net_r_multiple": total_r,
    }

    # Day change over last 24 bars (approx) or vs previous candle
    lookback_24 = max(0, n - 25)
    change_abs = round(current_price - adj_bars[lookback_24]["c"], 2)
    change_pct = round((change_abs / adj_bars[lookback_24]["c"]) * 100.0, 2) if adj_bars[lookback_24]["c"] else 0.0

    overlays = {
        "ema9": [_r2(x) for x in ema9],
        "ema21": [_r2(x) for x in ema21],
        "ema50": [_r2(x) for x in ema50],
        "ema200": [_r2(x) for x in ema200],
        "supertrend": [_r2(x) for x in st_val],
        "supertrend_dir": st_dir,
        "bb_upper": [_r2(x) for x in bb_u],
        "bb_mid": [_r2(x) for x in bb_m],
        "bb_lower": [_r2(x) for x in bb_l],
        "rsi14": [None if x is None else round(x, 1) for x in rsi14],
        "atr14": [_r2(x) for x in atr14],
        "macd": [None if x is None else round(x, 3) for x in macd_l],
        "macd_signal": [None if x is None else round(x, 3) for x in macd_s],
        "macd_hist": [None if x is None else round(x, 3) for x in macd_h],
    }

    return {
        "pair": "XAUUSD",
        "timeframe": timeframe,
        "price": round(current_price, 2),
        "prev_close": round(prev_close, 2),
        "change_abs": change_abs,
        "change_pct": change_pct,
        "last_candle_ts": adj_bars[last_i]["t"],
        "action": action,
        "score": score,
        "confidence": confidence,
        "atr": round(current_atr, 2),
        "rsi": None if rsi14[last_i] is None else round(rsi14[last_i], 1),
        "supertrend_bias": "BULLISH" if st_dir[last_i] == 1 else "BEARISH",
        "trade_setup": trade_setup,
        "factors": factors,
        "levels": levels,
        "market_areas": market_areas,
        "stats": stats,
        "history": list(reversed(history[-30:])),
        "bars": adj_bars,
        "overlays": overlays,
        "markers": markers,
    }


def build_pinescript() -> str:
    """Return TradingView Pine Script v5 mirroring the XAUUSD Confluence Engine."""
    return '''//@version=5
indicator("XAUUSD Precision Confluence Signal [API Match]", overlay=true, max_labels_count=200)

// === Inputs ===
emaFastLen   = input.int(9,   "EMA Fast")
emaSlowLen   = input.int(21,  "EMA Slow")
emaTrendLen  = input.int(50,  "EMA Trend")
emaMacroLen  = input.int(200, "EMA Macro")
rsiLen       = input.int(14,  "RSI Length")
atrLen       = input.int(14,  "ATR Length")
stFactor     = input.float(3.0, "SuperTrend Factor")
stAtrLen     = input.int(10,  "SuperTrend ATR Period")
slMult       = input.float(1.5, "SL ATR Multiplier")

// === Indicators ===
ema9   = ta.ema(close, emaFastLen)
ema21  = ta.ema(close, emaSlowLen)
ema50  = ta.ema(close, emaTrendLen)
ema200 = ta.ema(close, emaMacroLen)
rsi    = ta.rsi(close, rsiLen)
atr    = ta.atr(atrLen)
[macdLine, sigLine, macdHist] = ta.macd(close, 12, 26, 9)
[stVal, stDir] = ta.supertrend(stFactor, stAtrLen)
[bbMid, bbUpper, bbLower] = ta.bb(close, 20, 2.0)

// === Confluence Score (-100 to +100) ===
score = 0
score += (ema9 > ema21 and close > ema9) ? 16 : (ema9 > ema21 ? 8 : (ema9 < ema21 and close < ema9 ? -16 : -8))
score += (ema50 > ema200 and close > ema50) ? 20 : (ema50 > ema200 ? 10 : (ema50 < ema200 and close < ema50 ? -20 : -10))
score += stDir < 0 ? 16 : -16
score += rsi <= 30 ? 14 : rsi >= 70 ? -14 : (rsi >= 52 and rsi < 68 ? 11 : (rsi <= 48 and rsi > 32 ? -11 : 0))
score += (macdHist > 0 and macdHist > macdHist[1]) ? 15 : (macdHist > 0 ? 7 : (macdHist < 0 and macdHist < macdHist[1] ? -15 : -7))

var int lastSig = 0
buySignal  = score >= 28 and lastSig != 1
sellSignal = score <= -28 and lastSig != -1

if buySignal
    lastSig := 1
    sl = close - atr * slMult
    tp1 = close + atr * slMult * 1.5
    tp2 = close + atr * slMult * 2.5
    label.new(bar_index, low - atr * 0.4, "BUY\\nE: " + str.tostring(close, "#.##") + "\\nSL: " + str.tostring(sl, "#.##") + "\\nTP1: " + str.tostring(tp1, "#.##") + "\\nTP2: " + str.tostring(tp2, "#.##"),
      color=color.new(#10b981, 0), textcolor=color.white, style=label.style_label_up, size=size.small)

if sellSignal
    lastSig := -1
    sl = close + atr * slMult
    tp1 = close - atr * slMult * 1.5
    tp2 = close - atr * slMult * 2.5
    label.new(bar_index, high + atr * 0.4, "SELL\\nE: " + str.tostring(close, "#.##") + "\\nSL: " + str.tostring(sl, "#.##") + "\\nTP1: " + str.tostring(tp1, "#.##") + "\\nTP2: " + str.tostring(tp2, "#.##"),
      color=color.new(#ef4444, 0), textcolor=color.white, style=label.style_label_down, size=size.small)

// === Plots ===
plot(ema9,   "EMA 9",   color=color.new(#f59e0b, 15), linewidth=1)
plot(ema21,  "EMA 21",  color=color.new(#38bdf8, 15), linewidth=1)
plot(ema50,  "EMA 50",  color=color.new(#a855f7, 25), linewidth=2)
plot(ema200, "EMA 200", color=color.new(#94a3b8, 35), linewidth=2)
plot(stVal,  "SuperTrend", color=stDir < 0 ? color.new(#10b981, 0) : color.new(#ef4444, 0), linewidth=2)

alertcondition(buySignal,  title="XAUUSD BUY Entry",  message="XAUUSD BUY Signal @ {{close}}")
alertcondition(sellSignal, title="XAUUSD SELL Entry", message="XAUUSD SELL Signal @ {{close}}")
'''
