# AUREUS — Gold & Crypto Signal Intelligence Dashboard

A live **analysis & signal-only** web dashboard built for **Gold (`XAU/USD` Spot, COMEX `GC=F`, Binance `PAXG/USDT`, Bybit `PAXG/USDT` & `XAUT/USDT`)** and extensible to any Binance/Bybit Spot or Futures coin (`BTCUSDT`, `ETHUSDT`, `SOLUSDT`, etc.).

> **Safety:** Read-only public market data and news feeds only. Never connects to your exchange account or executes trades.

## Key Features
- **Live Gold Price Indicator Banner:** Real-time Spot Gold (`XAU/USD` Bid/Ask/Spread from Swissquote), tick-by-tick Binance WebSocket, Bybit live prices, COMEX basis comparison, and S1→R1 Live Position Gauge.
- **Swing & Intraday Modes:** Switch between Multi-Day **Swing** (`4H` + `1D`) and Same-Day **Intraday** (`5m`/`15m` + `1H`) with live **Session VWAP**, **PDH/PDL**, **Asian Range**, and **Trading Session Clock (UTC & PKT)**.
- **Decluttered Pattern & Structure Chart:** Automatically detects and draws **Head & Shoulders / Inverse H&S**, **Double Top/Bottom**, **Wedges**, **Channels**, **`HH/LH/HL/LL`**, **`BOS/CHoCH`**, **Liquidity Sweeps**, and a **Projected Path**.
- **Weekly & Intraday Market Outlook Report:** Dual-scenario (`Bearish` + `Bullish` `CHoCH/BOS`) outlook with Key Market Zones, Copy Report button, and a **Post-TP Lifecycle** roadmap.
- **Forex Factory Calendar & Live Public News:** Live weekly USD & High-Impact economic calendar (in PKT/UTC) plus live news sentiment scoring.
- **Multi-Coin TP / SL Voice & Sound Alerts:** Background price monitor across `GOLD`, `BTCUSDT`, `ETHUSDT`, `SOLUSDT`, and any added coin—with **Web Audio chimes**, **Voice announcements**, **Desktop Popups**, and toast notifications for **TP Almost Hit**, **TP Hit**, **TP Hit Successfully**, and **Stop-Loss Hit**.
- **Custom Entry SL/TP Calculator:** Enter any planned Buy/Sell price, capital, risk %, and leverage for exact SL, TP1–TP3, R:R, position sizing, and safe max leverage.

## Run Locally
```powershell
python server.py
```
Open **http://127.0.0.1:8765**.

## Deploy on Vercel
Configured for **Vercel Python FastAPI** (`app.py`, `requirements.txt`, `vercel.json` pinned to `fra1` on Fluid Compute).
