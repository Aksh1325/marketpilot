# MarketPilot v3 — Free Indian Stock Research Platform

## Features
- Gold/charcoal responsive browser dashboard.
- Search supported NSE/BSE tickers. Enter Yahoo Finance symbols directly (`SYMBOL.NS` / `SYMBOL.BO`) for symbols outside the curated list.
- NSE watchlist scanner, NIFTY/BANKNIFTY/SENSEX quotes where available.
- Multi-horizon analysis: intraday (15m, provider availability permitting), short-term (1–4 weeks), medium-term (1–6 months), long-term (weekly history).
- Technical indicators: RSI, EMA20/50/200, MACD, ATR and a transparent rule-based alignment score.
- ATR-based scenario levels (entry zone, invalidation and targets) with explicit caveat.
- Company fundamentals where Yahoo Finance returns them.
- SQLite paper-trade journal and position sizing.
- No broker connection, no API secrets, no order execution.

## Data limitations — read before use
This is a free public-data build using Yahoo Finance through `yfinance`. It is not an exchange-certified feed. Prices, intraday bars and company fundamentals may be delayed, stale, incomplete, rate-limited or unavailable. Intraday bars may be unavailable for some Indian symbols. The free adapter does not provide a verified NSE/BSE live option chain, OI stream, bid/ask depth or dependable options Greeks; options signals are deliberately disabled. Do not use this app as the sole basis for investment decisions.

The technical score is a simple indicator-alignment heuristic, not a probability, forecast, or validated trading edge. ATR-based levels are scenarios, not guaranteed targets. Financial ratios can be stale or absent; check company filings and exchange disclosures.

## Deploy to the existing Render service
1. Download and extract this ZIP.
2. In your existing **private GitHub repository**, replace the old project files with the contents of this folder. Keep `app.py`, `index.html`, `requirements.txt`, and `render.yaml` in the repository root. Do not upload the ZIP itself.
3. Commit the changes to the branch connected to your existing Render service.
4. Render should automatically start a new deploy. If not, open the service in Render and choose **Manual Deploy → Deploy latest commit**.
5. Wait until the deploy status is **Live**.
6. Test `https://YOUR-RENDER-URL/api/health` and then open the root website.

## Local run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```
Open http://127.0.0.1:8000

## Important hosting note
The Render free web service may sleep when idle. Its local filesystem may be ephemeral; the SQLite paper journal can be reset when the instance restarts or redeploys. This is a prototype-grade persistence choice, not a durable trading journal. Add authentication before sharing the site publicly. Do not expose it with sensitive personal or broker data.
