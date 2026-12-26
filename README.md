# XAUUSD Precision Signal & Market Area Hub (Single Website + REST API)

A unified **XAUUSD (Gold)** trading indicator web app + FastAPI REST API targeting **ALL 7 requested timeframes**:
**M1 (`1m`), M15 (`15m`), M30 (`30m`), H1 (`1h`), H4 (`4h`), D1 (`1d`), and W1 (`1w`)**.

## Features
- **Exact Buy / Sell / Wait Entry Signals** powered by a 6-factor Confluence Engine (EMA 9/21, EMA 50/200, SuperTrend 10/3, RSI 14, MACD 12/26/9, Bollinger Bands 20/2)
- **Exact Entry Price, Entry Zone, Stop Loss (ATR + Swing), TP1 (1.5R), TP2 (2.5R), TP3 (4.0R)**
- **Bullish Area (Demand / Discount 0%–38.2%) & Bearish Area (Supply / Premium 61.8%–100%)** + **Equilibrium (50%)**, **Order Blocks**, **Structure (HH/HL vs LH/LL)**, and **BOS/CHoCH Flip Levels** on every timeframe (`M1, M15, M30, H1, H4, D1, W1`)
- **Live Data Feed**: Spot XAUUSD from `api.gold-api.com/price/XAU` + OHLC candles from Yahoo Finance `GC=F` (basis-adjusted to spot XAUUSD) with bundled fallback snapshot
- **Transparent Historical Backtest** (win rate, profit factor, net R-multiple on real candles)
- **Lot Size & Risk Calculator** (Balance, Risk %, SL pips → Lot Size, USD Risk & TP profits)
- **Ready-to-use TradingView Pine Script v5** mirroring the exact indicator logic

## API Endpoints
| Endpoint | Description |
| --- | --- |
| `GET /` | Single unified XAUUSD interactive website |
| `GET /api/health` | Service status, live spot price, market open/closed state |
| `GET /api/price` | Live XAUUSD spot price |
| `GET /api/signal?tf=15m` | Exact Buy/Sell signal, Entry, SL, TP1-3, Confluence Score, Bullish/Bearish Area |
| `GET /api/zones?tf=1h` | Bullish Area (Demand), Bearish Area (Supply), Order Blocks & S/R clusters |
| `GET /api/candles?tf=15m&limit=180` | OHLC candles, indicator overlays, Buy/Sell markers & zones |
| `GET /api/multi-tf` | All 7 timeframes (`M1, M15, M30, H1, H4, D1, W1`) combined matrix |
| `GET /api/pinescript` | TradingView Pine Script v5 source |

Timeframe query values accept either `M1, M15, M30, H1, H4, D1, W1` or `1m, 15m, 30m, 1h, 4h, 1d, 1w`.

## Run Locally
```bash
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 8000
```

## Get Your Public `https://` API Link (Free Render Deploy)
1. Upload this folder to a new GitHub repository.
2. Go to [render.com](https://render.com) → **New +** → **Blueprint** (or **Web Service**).
3. Select the GitHub repo (it reads `render.yaml` automatically).
4. Click **Deploy** — you will receive a live public link like:
   - Website: `https://xauusd-signal-hub.onrender.com/`
   - Signal API: `https://xauusd-signal-hub.onrender.com/api/signal?tf=15m`
   - Multi-TF API: `https://xauusd-signal-hub.onrender.com/api/multi-tf`
   - Zones API: `https://xauusd-signal-hub.onrender.com/api/zones?tf=1h`

> **Risk Disclaimer**: Trading Forex and Gold (XAUUSD) involves substantial risk of loss. No technical indicator or API can guarantee 100% winning or exact entries. Always validate setups and apply strict risk management.
