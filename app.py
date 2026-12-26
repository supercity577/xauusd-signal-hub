"""
XAUUSD Precision Signal & Market Area Hub — Unified FastAPI Backend + Web UI
Serves the single-page XAUUSD dashboard at `/` and full REST JSON API at `/api/*`.
Targets all requested timeframes: M1 (1m), M15 (15m), M30 (30m), H1 (1h), H4 (4h), D1 (1d), W1 (1w).
"""

from __future__ import annotations

import datetime
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse

from indicators import analyze_bars, build_pinescript

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data" / "snapshot.json"
STATIC_DIR = BASE_DIR / "static"

SUPPORTED_TFS = ["1m", "15m", "30m", "1h", "4h", "1d", "1w"]
TF_LABELS = {
    "1m": "M1",
    "5m": "M5",
    "15m": "M15",
    "30m": "M30",
    "1h": "H1",
    "4h": "H4",
    "1d": "D1",
    "1w": "W1",
}
TF_ALIASES = {
    "m1": "1m",
    "1m": "1m",
    "m5": "5m",
    "5m": "5m",
    "m15": "15m",
    "15m": "15m",
    "m30": "30m",
    "30m": "30m",
    "h1": "1h",
    "1h": "1h",
    "60m": "1h",
    "h4": "4h",
    "4h": "4h",
    "d1": "1d",
    "1d": "1d",
    "w1": "1w",
    "1w": "1w",
    "1wk": "1w",
}
YAHOO_SPEC = {
    "1m": ("1m", "2d"),
    "5m": ("5m", "5d"),
    "15m": ("15m", "5d"),
    "30m": ("30m", "10d"),
    "1h": ("60m", "1mo"),
    "1d": ("1d", "1y"),
    "1w": ("1wk", "5y"),
}

app = FastAPI(
    title="XAUUSD Precision Signal & Zone API",
    description=(
        "Real-time XAUUSD (Gold) Buy/Sell Entry, SL/TP1-3, Bullish/Bearish Area (Demand/Supply & "
        "Order Blocks), and Multi-Timeframe Confluence API covering M1, M15, M30, H1, H4, D1, and W1."
    ),
    version="1.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Simple in-memory cache so we don't spam upstream providers
_cache: Dict[str, Any] = {
    "spot": None,
    "spot_ts": 0.0,
    "bars": {},
    "bars_ts": {},
    "snapshot": None,
}
SPOT_TTL = 20.0
BARS_TTL = 60.0


def _load_snapshot() -> Dict[str, Any]:
    if _cache["snapshot"] is None and DATA_FILE.exists():
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            _cache["snapshot"] = json.load(f)
    return _cache["snapshot"] or {"spot": {"price": 3636.99}, "basis_offset": 0.0, "candles": {}}


def _http_json(url: str, timeout: int = 6) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _is_gold_market_open() -> Tuple[bool, str]:
    """Spot XAUUSD trades Sun 22:00 UTC -> Fri 22:00 UTC (approx)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    wd = now.weekday()  # Mon=0 .. Sun=6
    hr = now.hour
    if wd == 5:
        return False, "Weekend Closed (Reopens Sunday 22:00 UTC / Monday 03:00 PKT)"
    if wd == 4 and hr >= 22:
        return False, "Weekend Closed (Reopens Sunday 22:00 UTC / Monday 03:00 PKT)"
    if wd == 6 and hr < 22:
        return False, "Weekend Closed (Reopens Sunday 22:00 UTC / Monday 03:00 PKT)"
    return True, "Market Open (Live Session)"


def _normalize_tf(tf: str) -> str:
    key = tf.strip().lower()
    if key not in TF_ALIASES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported timeframe '{tf}'. Use one of: M1, M15, M30, H1, H4, D1, W1 (or 1m, 15m, 30m, 1h, 4h, 1d, 1w).",
        )
    return TF_ALIASES[key]


def _get_spot_price() -> Tuple[float, str, str]:
    now = time.time()
    if _cache["spot"] is not None and (now - _cache["spot_ts"]) < SPOT_TTL:
        return _cache["spot"]

    try:
        data = _http_json("https://api.gold-api.com/price/XAU", timeout=5)
        price = float(data["price"])
        updated = str(data.get("updatedAt") or datetime.datetime.now(datetime.timezone.utc).isoformat())
        res = (round(price, 2), "gold-api.com (live spot)", updated)
        _cache["spot"] = res
        _cache["spot_ts"] = now
        return res
    except Exception:
        snap = _load_snapshot()
        price = float(snap.get("spot", {}).get("price", 3636.99))
        updated = str(snap.get("fetched_at") or datetime.datetime.now(datetime.timezone.utc).isoformat())
        return (round(price, 2), "snapshot fallback", updated)


def _resample_4h(h1_bars: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[int, Dict[str, Any]] = {}
    for b in h1_bars:
        k = (int(b["t"]) // 14400) * 14400
        if k not in buckets:
            buckets[k] = {"t": k, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b.get("v", 0)}
        else:
            buckets[k]["h"] = max(buckets[k]["h"], b["h"])
            buckets[k]["l"] = min(buckets[k]["l"], b["l"])
            buckets[k]["c"] = b["c"]
            buckets[k]["v"] += b.get("v", 0)
    return [buckets[k] for k in sorted(buckets.keys())]


def _get_bars(tf: str) -> Tuple[List[Dict[str, Any]], str]:
    now = time.time()
    cached = _cache["bars"].get(tf)
    cached_ts = _cache["bars_ts"].get(tf, 0.0)
    if cached and (now - cached_ts) < BARS_TTL:
        return cached, "yahoo-finance GC=F (live cached)"

    try:
        if tf == "4h":
            h1, src = _get_bars("1h")
            bars = _resample_4h(h1)
            _cache["bars"]["4h"] = bars
            _cache["bars_ts"]["4h"] = now
            return bars, f"{src} -> 4h resampled"

        interval, rng = YAHOO_SPEC[tf]
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval={interval}&range={rng}"
        d = _http_json(url, timeout=7)
        res = d["chart"]["result"][0]
        ts = res.get("timestamp", [])
        q = res["indicators"]["quote"][0]
        bars: List[Dict[str, Any]] = []
        for i in range(len(ts)):
            o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
            v = q["volume"][i] if q.get("volume") and q["volume"][i] is not None else 0
            if o is None or h is None or l is None or c is None:
                continue
            bars.append(
                {"t": int(ts[i]), "o": round(float(o), 2), "h": round(float(h), 2), "l": round(float(l), 2), "c": round(float(c), 2), "v": int(v)}
            )
        if len(bars) >= 35:
            _cache["bars"][tf] = bars
            _cache["bars_ts"][tf] = now
            return bars, "yahoo-finance GC=F (live)"
    except Exception:
        pass

    snap = _load_snapshot()
    fb = snap.get("candles", {}).get(tf, [])
    if not fb:
        raise HTTPException(status_code=503, detail=f"No candle data available for {tf}")
    return fb, "bundled snapshot (fallback)"


def _analyze_tf(tf: str) -> Dict[str, Any]:
    spot_price, spot_src, spot_updated = _get_spot_price()
    bars, bar_src = _get_bars(tf)
    # Offset futures OHLC so latest close matches spot XAUUSD
    last_fut_close = bars[-1]["c"]
    basis_offset = round(spot_price - last_fut_close, 2) if abs(spot_price - last_fut_close) < 80 else 0.0
    result = analyze_bars(bars, timeframe=tf, basis_offset=basis_offset)
    market_open, market_msg = _is_gold_market_open()
    result["tf_label"] = TF_LABELS.get(tf, tf.upper())
    result["meta"] = {
        "spot_price": spot_price,
        "spot_source": spot_src,
        "spot_updated_utc": spot_updated,
        "candles_source": bar_src,
        "basis_offset": basis_offset,
        "market_open": market_open,
        "market_status": market_msg,
        "disclaimer": "Educational & analytical tool only. No indicator guarantees exact profitable entries in Forex/XAUUSD.",
    }
    return result


@app.get("/", include_in_schema=False)
def serve_index():
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        return PlainTextResponse("Frontend static/index.html not found.", status_code=404)
    return FileResponse(index_path)


@app.get("/api/health")
def health():
    market_open, market_msg = _is_gold_market_open()
    spot_price, spot_src, spot_updated = _get_spot_price()
    return {
        "status": "ok",
        "service": "XAUUSD Precision Signal & Market Area API",
        "version": "1.2.0",
        "pair": "XAUUSD",
        "supported_timeframes": SUPPORTED_TFS,
        "supported_labels": [TF_LABELS[t] for t in SUPPORTED_TFS],
        "spot_price": spot_price,
        "spot_source": spot_src,
        "spot_updated_utc": spot_updated,
        "market_open": market_open,
        "market_status": market_msg,
    }


@app.get("/api/price")
def get_price():
    spot_price, spot_src, spot_updated = _get_spot_price()
    market_open, market_msg = _is_gold_market_open()
    return {
        "pair": "XAUUSD",
        "price": spot_price,
        "currency": "USD",
        "source": spot_src,
        "updated_utc": spot_updated,
        "market_open": market_open,
        "market_status": market_msg,
    }


@app.get("/api/signal")
def get_signal(tf: str = Query("15m", description="M1, M15, M30, H1, H4, D1, W1 (or 1m..1w)")):
    norm = _normalize_tf(tf)
    a = _analyze_tf(norm)
    return {
        "pair": a["pair"],
        "timeframe": a["timeframe"],
        "tf_label": a["tf_label"],
        "price": a["price"],
        "change_abs": a["change_abs"],
        "change_pct": a["change_pct"],
        "action": a["action"],
        "score": a["score"],
        "confidence": a["confidence"],
        "atr": a["atr"],
        "rsi": a["rsi"],
        "supertrend_bias": a["supertrend_bias"],
        "trade_setup": a["trade_setup"],
        "market_areas": a["market_areas"],
        "factors": a["factors"],
        "stats": a["stats"],
        "history": a["history"][:15],
        "meta": a["meta"],
    }


@app.get("/api/zones")
def get_zones(tf: str = Query("1h", description="M1, M15, M30, H1, H4, D1, W1 (or 1m..1w)")):
    norm = _normalize_tf(tf)
    a = _analyze_tf(norm)
    return {
        "pair": a["pair"],
        "timeframe": a["timeframe"],
        "tf_label": a["tf_label"],
        "price": a["price"],
        "market_areas": a["market_areas"],
        "support_resistance": a["levels"],
        "meta": a["meta"],
    }


@app.get("/api/candles")
def get_candles(
    tf: str = Query("15m", description="M1, M15, M30, H1, H4, D1, W1"),
    limit: int = Query(180, ge=40, le=500),
):
    norm = _normalize_tf(tf)
    a = _analyze_tf(norm)
    bars = a["bars"]
    start = max(0, len(bars) - limit)
    trimmed_bars = bars[start:]
    trimmed_overlays = {k: v[start:] for k, v in a["overlays"].items()}
    trimmed_markers = [
        {**m, "i": m["i"] - start}
        for m in a["markers"]
        if m["i"] >= start
    ]
    return {
        "pair": a["pair"],
        "timeframe": a["timeframe"],
        "tf_label": a["tf_label"],
        "count": len(trimmed_bars),
        "price": a["price"],
        "action": a["action"],
        "score": a["score"],
        "trade_setup": a["trade_setup"],
        "market_areas": a["market_areas"],
        "levels": a["levels"],
        "bars": trimmed_bars,
        "overlays": trimmed_overlays,
        "markers": trimmed_markers,
        "meta": a["meta"],
    }


@app.get("/api/multi-tf")
def get_multi_tf():
    """Return Buy/Sell signal & Bullish/Bearish Area across ALL 7 target timeframes."""
    rows = []
    weights = {"1m": 0.5, "15m": 1.0, "30m": 1.2, "1h": 1.6, "4h": 2.0, "1d": 2.2, "1w": 2.5}
    weighted_sum = 0.0
    total_w = 0.0
    meta_ref = None
    spot_ref = None

    for tf in SUPPORTED_TFS:
        a = _analyze_tf(tf)
        ma = a["market_areas"]
        ts = a["trade_setup"]
        w = weights.get(tf, 1.0)
        weighted_sum += a["score"] * w
        total_w += w
        meta_ref = a["meta"]
        spot_ref = a["price"]
        rows.append(
            {
                "tf": tf,
                "label": TF_LABELS[tf],
                "price": a["price"],
                "action": a["action"],
                "score": a["score"],
                "confidence": a["confidence"],
                "rsi": a["rsi"],
                "supertrend_bias": a["supertrend_bias"],
                "structure": ma["structure"],
                "current_zone": ma["current_zone"],
                "current_zone_label": ma["current_zone_label"],
                "position_pct": ma["position_pct"],
                "bullish_area": [ma["bullish_area"]["range_low"], ma["bullish_area"]["range_high"]],
                "bearish_area": [ma["bearish_area"]["range_low"], ma["bearish_area"]["range_high"]],
                "equilibrium": ma["equilibrium"],
                "entry": ts["entry"],
                "stop_loss": ts["stop_loss"],
                "tp1": ts["tp1"],
                "tp2": ts["tp2"],
            }
        )

    overall_score = round(weighted_sum / total_w) if total_w > 0 else 0
    if overall_score >= 30:
        overall_bias = "STRONG BUY"
    elif overall_score >= 12:
        overall_bias = "BUY"
    elif overall_score <= -30:
        overall_bias = "STRONG SELL"
    elif overall_score <= -12:
        overall_bias = "SELL"
    else:
        overall_bias = "NEUTRAL / MIXED"

    return {
        "pair": "XAUUSD",
        "price": spot_ref,
        "overall_bias": overall_bias,
        "overall_score": overall_score,
        "timeframes": rows,
        "meta": meta_ref,
    }


@app.get("/api/pinescript")
def get_pinescript(format: str = Query("json", pattern="^(json|text)$")):
    code = build_pinescript()
    if format == "text":
        return PlainTextResponse(code)
    return JSONResponse({"language": "pine-script-v5", "pair": "XAUUSD", "code": code})


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)
