# MarketPilot v2 — Indian market research bot

A private-use web dashboard with a replaceable data adapter, basic technical calculations, a ₹50,000 risk calculator and paper-trading-first workflow.

## What works in this build
- FastAPI backend and browser dashboard.
- Public Yahoo Finance data through `yfinance` for selected NSE symbols and major indices, when the upstream source is available.
- RSI(14), EMA(20/50), MACD and a transparent rule-based indicator score.
- Clearly labelled provider and bar timestamp; data may be delayed and is not exchange-certified real-time.
- No broker login, API key, password or trading permission is needed.
- Paper-trading / risk-sizing UI only; no order execution.

## Important limitations
- **Zerodha Personal (free) API does not provide live quotes, WebSocket streaming or historical candles.** It can later be used for permitted account/order/position functions after secure OAuth setup. Do not paste API secrets into the browser or ChatGPT.
- The current public-data adapter is not suitable for same-day options trading. It does not provide a verified live NSE options chain, OI stream, bid/ask depth or reliable Greeks. The options screen must remain disabled until a permitted data feed is connected.
- Yahoo Finance/yfinance availability, timestamps and latency are not guaranteed. This is for software testing and research, not trade execution. Respect the upstream provider's terms and exchange data rules.
- The technical score is an educational rule-based calculation, not a probability of profit and not a validated trading strategy.

## Run locally
```bash
cd MarketPilot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
uvicorn app:app --reload
```
Open http://127.0.0.1:8000

## Deploy online
1. Create a private GitHub repository and upload this folder.
2. Create a Render web service from that repository; Render can detect `render.yaml`.
3. Keep the service private or add authentication before sharing its URL. The included starter does not yet implement user authentication.
4. Verify the service at `/api/health` and test quote timestamps during NSE market hours.

Free hosting may sleep when idle and public data may be delayed or unavailable. Do not rely on this build for intraday trading.

## Zerodha later
Create a Kite Connect Personal (free) app only if you want to test supported account/order/portfolio endpoints. Free Personal does not unlock market data. Complete OAuth on the backend and store secrets in the host's secret manager. Never put `api_secret` in frontend JavaScript.
