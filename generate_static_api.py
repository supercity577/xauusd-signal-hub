"""
Generate static CORS-enabled JSON API files inside docs/api/ so GitHub Pages
serves live, auto-updating HTTPS REST-like JSON endpoints without needing a
separate backend server. Also updates docs/api/pinescript.txt.
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path

from app import SUPPORTED_TFS, TF_LABELS, _analyze_tf, _get_spot_price, _is_gold_market_open
from indicators import build_pinescript

BASE_DIR = Path(__file__).resolve().parent
API_DIR = BASE_DIR / "docs" / "api"


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))


def main() -> None:
    spot_price, spot_src, spot_updated = _get_spot_price()
    market_open, market_msg = _is_gold_market_open()
    generated_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    health = {
        "status": "ok",
        "service": "XAUUSD Precision Signal & Market Area API (GitHub Pages Live Feed)",
        "version": "1.3.0",
        "pair": "XAUUSD",
        "supported_timeframes": SUPPORTED_TFS,
        "supported_labels": [TF_LABELS[t] for t in SUPPORTED_TFS],
        "spot_price": spot_price,
        "spot_source": spot_src,
        "spot_updated_utc": spot_updated,
        "generated_at_utc": generated_at,
        "market_open": market_open,
        "market_status": market_msg,
    }
    write_json(API_DIR / "health.json", health)

    price_payload = {
        "pair": "XAUUSD",
        "price": spot_price,
        "currency": "USD",
        "source": spot_src,
        "updated_utc": spot_updated,
        "generated_at_utc": generated_at,
        "market_open": market_open,
        "market_status": market_msg,
    }
    write_json(API_DIR / "price.json", price_payload)

    weights = {"1m": 0.5, "15m": 1.0, "30m": 1.2, "1h": 1.6, "4h": 2.0, "1d": 2.2, "1w": 2.5}
    weighted_sum = 0.0
    total_w = 0.0
    rows = []
    meta_ref = None

    for tf in SUPPORTED_TFS:
        a = _analyze_tf(tf)
        ma = a["market_areas"]
        ts = a["trade_setup"]
        meta_ref = a["meta"]
        meta_ref["generated_at_utc"] = generated_at

        # Signal endpoint
        sig_payload = {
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
            "trade_setup": ts,
            "market_areas": ma,
            "factors": a["factors"],
            "stats": a["stats"],
            "history": a["history"][:15],
            "meta": meta_ref,
        }
        write_json(API_DIR / "signal" / f"{tf}.json", sig_payload)

        # Zones endpoint
        zones_payload = {
            "pair": a["pair"],
            "timeframe": a["timeframe"],
            "tf_label": a["tf_label"],
            "price": a["price"],
            "market_areas": ma,
            "support_resistance": a["levels"],
            "meta": meta_ref,
        }
        write_json(API_DIR / "zones" / f"{tf}.json", zones_payload)

        # Candles endpoint (last 200 bars)
        limit = 200
        bars = a["bars"]
        start = max(0, len(bars) - limit)
        candles_payload = {
            "pair": a["pair"],
            "timeframe": a["timeframe"],
            "tf_label": a["tf_label"],
            "count": len(bars) - start,
            "price": a["price"],
            "action": a["action"],
            "score": a["score"],
            "trade_setup": ts,
            "market_areas": ma,
            "levels": a["levels"],
            "bars": bars[start:],
            "overlays": {k: v[start:] for k, v in a["overlays"].items()},
            "markers": [{**m, "i": m["i"] - start} for m in a["markers"] if m["i"] >= start],
            "meta": meta_ref,
        }
        write_json(API_DIR / "candles" / f"{tf}.json", candles_payload)

        w = weights.get(tf, 1.0)
        weighted_sum += a["score"] * w
        total_w += w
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

    mtf_payload = {
        "pair": "XAUUSD",
        "price": spot_price,
        "overall_bias": overall_bias,
        "overall_score": overall_score,
        "timeframes": rows,
        "meta": meta_ref,
    }
    write_json(API_DIR / "multi-tf.json", mtf_payload)

    # Pine Script v5
    (API_DIR / "pinescript.txt").write_text(build_pinescript(), encoding="utf-8")
    write_json(API_DIR / "pinescript.json", {"language": "pine-script-v5", "pair": "XAUUSD", "code": build_pinescript()})

    print(f"Generated static JSON API in {API_DIR} (spot=${spot_price}, overall={overall_bias} {overall_score})")


if __name__ == "__main__":
    main()
