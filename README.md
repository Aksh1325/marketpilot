# MarketPilot v10.1 — Focused scanner, Zerodha candles & corporate-action watch

MarketPilot is a self-hosted FastAPI + browser dashboard for NSE/BSE stock research. It is designed for manual decisions and paper tracking only. It does not place orders.

## Included in v9.0 (all previous v8.x features retained)

- Public dashboard with no username/password prompt (as selected by the owner), admin-token-protected CSV imports and SQLite backup/restore, and safer response headers.
- Compact stock opportunity scanner and fundamental radar. The duplicate Automatic opportunity discovery page section has been removed to reduce clutter.

- Manual ticker lookup and technical research across intraday (where public intraday candles are returned), short, medium and long horizons.
- Expanded curated NSE coverage plus a curated BSE list; direct Yahoo Finance ticker lookup is also supported.
- Expandable security universe: admin-token-protected CSV import for NSE/BSE symbol masters, with strict ticker/exchange validation, SQLite persistence, imported-universe counts and a downloadable CSV template. Imported tickers flow into the stock scanner, technical discovery and fundamental radar.
- Annual financial trend endpoint for available revenue, net income and operating cash flow series, with clearly labelled first-vs-last comparisons and period limitations.
- Stock research, scanner and optional multibagger/fundamental screening remain available without a duplicated discovery panel.
- Company headline search through Google News RSS, with links to the publisher/source.
- Sector strength dashboard with equal-weight 3/6-month constituent return averages; explicitly not an official sector index.
- Company comparison laboratory with curated same-sector peer groups and available valuation, profitability, growth and leverage metrics. Peer medians are calculated only from available returned values.
- Detailed quarterly fundamentals snapshot: available revenue, net income, operating income, operating cash flow, capex, debt, cash, equity, current ratio and provider valuation metrics. Missing fields remain blank.
- Fundamental quality radar with transparent points for available quarterly growth, ROE, debt/equity and cash flow, plus explicit risk flags and data-coverage percentage. This is a research filter, not a multibagger prediction.
- Detailed fundamental data endpoint and per-symbol daily-bar age diagnostics.
- Optional browser notifications for fundamental research candidates while the dashboard is open and notification permission is granted.
- Secured scheduled technical-momentum monitor endpoint, persistent alert history and a GitHub Actions weekday workflow (requires one-time secret configuration).
- SMA crossover historical backtest with next-bar execution, adjustable moving-average periods, a configurable per-side fee assumption, buy-and-hold comparison, CAGR and drawdown.
- Local portfolio tracker with quantity, average cost, best-effort latest public price and unrealised P/L.
- Existing paper trade journal and position-size calculator.
- Drag-and-drop rearrangement of supported dashboard sections; the layout is saved in the current browser using localStorage.
- Options desk intentionally disabled until a verified authorised data feed is configured.

## Data and limitations — read before use

- Default public prices, history and company information are fetched through Yahoo Finance (`yfinance`). Optional Zerodha Kite Connect candles and quotes are used only when valid server credentials are configured. Availability, coverage, timing and completeness are not guaranteed.
- Public 15-minute/intraday history may be unavailable, restricted or delayed. If it is unavailable, the app should show an error/no signal rather than substitute daily prices.
- The default lists are curated liquid-stock lists, not a complete exchange universe. After importing an official security-master CSV, the discovery and fundamental radars can scan the full imported list in batches using Previous/Next controls. Data-provider coverage is not guaranteed for every listed ticker. Fundamental fields are best-effort Yahoo Finance values, not audited filings; quarter-over-quarter/year-over-year comparisons are shown only when enough source periods exist. Promoter ownership/pledging is not reliably available and is not fabricated. Verify audited financials, exchange filings, governance, peer valuation and corporate announcements independently.
- Fundamental scores are simple transparent screening points, not probabilities, forecasts or buy/sell ratings. Coverage percentage indicates how many fields were populated, not data quality assurance.
- Browser alerts from the interactive fundamental radar require the dashboard to be open. The optional scheduled GitHub Actions monitor runs once on weekdays after the regular NSE session, subject to GitHub scheduling/usage limits and Render availability. It screens only the configured small ticker list, uses daily historical data, and is not 24/7 or real-time. The GitHub workflow needs `MARKETPILOT_URL` and `MARKETPILOT_MONITOR_TOKEN` repository secrets; the same token must be set as a Render environment variable. Generate a token locally with `openssl rand -hex 32`; never paste it into chat or commit it to Git. Optionally set `MONITOR_SYMBOLS` on Render to a comma-separated list of tickers (maximum 25).
- Headlines use Google News RSS search. Headlines may be incomplete, duplicated or unrelated; open and verify the original source and company/exchange filing.
- Backtests are illustrative. They use daily close data, apply the position on the next bar to reduce look-ahead bias, and deduct a simple configurable fee assumption. They do not fully model brokerage, taxes, bid/ask spread, slippage, liquidity, corporate actions, survivorship bias or order execution. Past performance is not predictive.
- Portfolio and paper-trade records are stored in a local SQLite database on the server. A free Render instance may restart or have ephemeral filesystem storage; for durable records use a persistent disk or regular backups. The dashboard is intentionally public and does not require a username or password. Anyone who knows or discovers the website URL can view the dashboard and interact with public portfolio and paper-trading features. Keep personal or confidential information out of it. CSV imports and database backup/restore still require the admin token; scheduled monitoring still requires its separate monitor token.
- No broker credentials are required. No order execution is implemented. Do not add API secrets to the frontend or commit them to Git.
- The app does not provide financial advice. All analysis is informational and may be wrong or stale.

## Security and database recovery

Set these Render environment variables before using the public dashboard:

- `MARKETPILOT_ADMIN_TOKEN` (required for security-master import and database backup/restore).
- `MARKETPILOT_MONITOR_TOKEN` (required for scheduled monitoring).
- `MARKETPILOT_DB_PATH` (optional; point to a persistent disk mount such as `/var/data/marketpilot.db` if you have one).

Generate independent admin and monitor secrets locally with `openssl rand -hex 32`. Do not commit these tokens to GitHub. The dashboard itself has no login prompt; administrative endpoints remain token-protected.

Database backup: call `GET /api/admin/backup` with the `X-MarketPilot-Admin` header; it downloads a SQLite snapshot. Restore: POST the backup bytes to `/api/admin/restore` with the same header. Keep backups private because they contain portfolio and paper-trade records.

## GitHub scheduled monitor workflow

The repository includes `.github/workflows/marketpilot-monitor.yml`, scheduled for weekdays at 3:50 PM IST (subject to GitHub scheduling delays). Configure these repository Actions secrets:

- `MARKETPILOT_URL`: base URL of the deployed Render service, e.g. `https://your-service.onrender.com`.
- `MARKETPILOT_MONITOR_TOKEN`: same random token configured as the Render `MARKETPILOT_MONITOR_TOKEN` environment variable.

The workflow can also be run manually from GitHub Actions. It does not place trades. Free Render services may sleep, causing the scheduled request to fail or wake slowly; GitHub schedule execution is not guaranteed to run exactly on time.

## Deploy to Render

1. Extract this ZIP and push the folder contents to your private GitHub repository.
2. In Render, create/update the service from `render.yaml` (or use the existing web service and deploy the updated repository).
3. Build command: `pip install -r requirements.txt`
4. Start command: `uvicorn app:app --host 0.0.0.0 --port $PORT`
5. Health check: `/api/health`

The SQLite database file is created automatically. Set the Render environment variables above before exposing the dashboard. For durable records across deploys/restarts, configure a persistent disk and set the database path to that disk; Render persistent disks are not included in the free tier. If remaining on free hosting, schedule private backups and understand that local database persistence is not guaranteed.

## Main API endpoints

- `GET /api/health` (public health status)
- `GET /api/admin/backup` and `POST /api/admin/restore` (admin-token protected)
- `GET /api/universe?exchange=NSE|BSE`; `GET /api/universe/template.csv`; `POST /api/universe/import` (requires `MARKETPILOT_ADMIN_TOKEN` environment variable and `X-MarketPilot-Admin` header)
- `GET /api/fundamentals/trends/{symbol}`
- `GET /api/symbols`
- `GET /api/search/{query}?exchange=NSE|BSE`
- `GET /api/analysis/{symbol}?horizon=intraday|short|medium|long`
- `GET /api/sectors?exchange=NSE|BSE`
- `GET /api/peer-compare/{symbol}?limit=8`
- `GET /api/fundamentals/{symbol}`
- `GET /api/fundamentals/deep/{symbol}`
- `GET /api/radar/fundamental?exchange=NSE|BSE&limit=12`
- `GET /api/data-status/{symbol}`
- `GET /api/alerts`
- `POST /api/monitor/run` (secured by `X-MarketPilot-Token`)
- `GET /api/screener?exchange=NSE|BSE`
- `GET /api/discover?exchange=NSE|BSE&limit=45&offset=0`
- `GET /api/news/{symbol}`
- `GET /api/backtest/{symbol}?fast=20&slow=50&period=5y&fee_bps=10`
- `GET|POST /api/portfolio`; `DELETE /api/portfolio/{symbol}`
- `GET|POST /api/paper-trades`; `POST /api/paper-trades/{id}/close`
- `GET /api/options/status`

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

Then open http://127.0.0.1:8000.


## Expanding the universe safely

1. Obtain the official/current NSE or BSE equity security-master file from the exchange and prepare a CSV with `symbol,provider_symbol,exchange,sector,industry,company` columns.
2. For Yahoo Finance mapping, NSE tickers must end in `.NS` and BSE tickers must end in `.BO`. Verify mappings before importing; the app validates format but cannot certify that a mapping is correct.
3. Set a strong random `MARKETPILOT_ADMIN_TOKEN` in Render environment variables. Do not commit it or paste it into chat.
4. Use the dashboard's Expand stock universe panel, select the CSV, enter the token and import. The token is sent only in the request header and is not stored in browser local storage.
5. Imported symbols are included in scanner/discovery/fundamental radar, subject to free-provider coverage, rate limits and data availability. Keep CSV imports reasonably sized; maximum 10,000 rows and 5 MB.

This import feature is not an exchange feed and does not download security masters automatically. It is a user-supplied symbol directory. Annual trend data is best-effort provider data, not audited filings.


## Dashboard layout editor (v8.2)

Click **Customize layout** to reveal section controls. Use the up/down arrows to reorder sections on desktop or mobile, or drag the ⠿ handle on desktop. The layout is saved in the current browser's local storage. Select **Reset layout** to restore the default order. Layout preferences are browser/device-specific and are not synced between devices.

## v8.3 — Multi-factor entry verdict

The stock research report now includes a conservative decision panel answering whether the current evidence supports a conditional entry, waiting for a pullback/confirmation, or avoiding the setup. It combines:

- Technical trend and momentum: price vs EMA20/50/200, MACD, RSI, recent returns and volume confirmation.
- Fundamentals where available: ROE, revenue/earnings growth, leverage, margins and reported free cash flow.
- Basic valuation context: trailing P/E and price/book. These are deliberately labelled not peer-adjusted; sector context is required.
- Risk controls: ATR as a share of price, extension from EMA20, recent drawdown and NIFTY trend regime.
- Data-quality gates: stale data blocks entry decisions; unverified free data blocks intraday BUY signals; insufficient fundamental coverage blocks medium/long-term BUY verdicts.

The next-session risk label is a risk screen, not a forecast. It cannot guarantee that a stock will not fall tomorrow. Earnings dates, corporate actions and all after-hours news are not comprehensively verified in this free-data build. Scores are heuristic research scores, not probabilities or demonstrated win rates. Thresholds must be validated with out-of-sample and walk-forward backtests before any performance claim. No automated order execution is enabled.


## v9.0 — Full research workstation expansion

The v9.0 release adds the following modules to the existing dashboard:

- **Market Pulse & Breadth:** sampled advances/declines, breadth percentage, NIFTY regime and best/worst sampled names. This is based on available daily candles and is not official full-market breadth.
- **Corporate Events & Overnight Risk:** best-effort Yahoo Finance earnings/calendar dates. Calendar coverage is partial; an empty response does not mean there are no upcoming results, board meetings or corporate actions. Verify NSE/BSE filings.
- **Institutional & Ownership Watch:** an explicit coverage panel. FII/DII flows, bulk/block activity, promoter holding and pledging are not populated unless a reliable source is connected. MarketPilot deliberately does not invent this information.
- **Research Copilot:** guided, rule-based answers to common buy-now, risk, fundamentals and valuation questions, grounded in retrieved data. It is not a generative AI model, does not browse all news and is not a personalised adviser.
- **Full Research Brief:** combines the selected horizon analysis, available fundamentals, headlines, calendar events, decision blockers and a diligence checklist.
- **Strategy Validation Lab:** exploratory chronological 70/30 in-sample/out-of-sample split, approximate trade episodes, win rate, average trade, profit factor, return and drawdown. This is not rigorous walk-forward validation and does not establish a future win probability.
- **Personal Research Watchlist:** save a ticker and investment thesis in SQLite, then revisit it for research. Records are server-side and public dashboard users can view or change them.
- **Portfolio Risk & Concentration:** position weights, largest holding and top-three concentration. This is not a full correlation, covariance or portfolio VaR model.
- **Quick navigation:** workspace links and all new sections participate in the existing rearrangeable dashboard layout.

### New v9.0 endpoints

- `GET /api/market-pulse?exchange=NSE|BSE&sample=24`
- `GET /api/events/{symbol}`
- `GET /api/portfolio/analytics`
- `GET /api/research-brief/{symbol}?horizon=medium`
- `GET /api/assistant/{symbol}?question=...&horizon=medium`
- `GET /api/backtest/validation/{symbol}?fast=20&slow=50&period=5y&fee_bps=15`
- `GET|POST /api/watchlist`; `DELETE /api/watchlist/{symbol}`

### Important interpretation rules

1. Scores are heuristic research scores, not probabilities. No system can guarantee that a stock will not fall after entry.
2. Free Yahoo Finance prices are not exchange-certified live quotes. Daily historical candles must not be presented as live intraday prices.
3. Institutional flows, promoter holding/pledging and corporate event coverage are incomplete or unavailable in this free-first build. Blank means unknown, not zero or safe.
4. The research copilot is a deterministic evidence summariser, not an LLM. It does not fabricate answers when a data field is missing.
5. The validation lab is exploratory. It does not remove survivorship bias, look-ahead risk in all possible data fields, regime dependence, realistic fills, taxes, liquidity, spread or market impact. Treat results as research diagnostics only.
6. The public no-login dashboard means anyone with the URL can view and modify watchlists, paper trades and portfolio records. Do not store confidential information. Use a persistent disk and backups for durability.

### v9.0 offline tests

Run:

```bash
python -m py_compile app.py
python tests/test_decision_engine.py
python tests/smoke_test.py
python tests/test_v9_modules.py
```

The v9 module tests use synthetic candles and mocked provider functions to verify API behaviour only. They are not market-data tests and do not demonstrate strategy performance.


## v9.1 interface usability update

- The stock opportunity scanner now has a bounded, internally scrollable results area with sticky table headers. This prevents the scanner from expanding the full page height.
- Searching for a ticker, selecting a scanner result, or selecting an automatic-discovery candidate now loads the stock analysis and scrolls directly to the Stock Research Report. The report is briefly highlighted so the BUY / WAIT / AVOID verdict is easy to locate.
- No deployment is required until the user's planned consolidated upload.


## v9.2 focused decision experience

This update keeps the existing dashboard section count unchanged and makes the selected-stock report the primary workflow:

- The multi-factor BUY / WAIT / AVOID verdict is moved above price and chart details.
- Entry zone, invalidation/stop and first target are surfaced in the compact verdict panel when available.
- Factor scores, blockers and methodology are collapsed under `Why this verdict?`.
- Technical chart and indicator detail is collapsed by default.
- Detailed rationale is collapsed by default; no new dashboard section is added.
- Each non-intraday verdict is recorded once per symbol, horizon and source candle in SQLite. The report shows observed 1-, 5- and 20-session forward close-to-close returns when those sessions have elapsed. The summary labels small or immature samples and does not treat results as a probability or forecast.
- Intraday signals are excluded from the daily-session tracker because the free data adapter does not provide verified intraday execution-quality data.

The signal tracker is an audit log, not proof of predictive skill. Historical outcomes are provider-dependent, exclude real execution costs and may be unavailable if future candles cannot be retrieved. Keep a persistent Render disk configured for durable records.


## Discovery workspace simplification

The duplicate Automatic opportunity discovery section has been removed from the dashboard. The compact stock opportunity scanner remains visible. The underlying discovery API endpoints are retained for backward compatibility but are not automatically run or shown as a second dashboard section.

## v10.1 additions: Zerodha candles and corporate-action watch

- The duplicate Automatic opportunity discovery workspace has been removed. The compact stock opportunity scanner remains.
- A dedicated candlestick chart is available for the selected stock. It detects common OHLC patterns (including Doji, Hammer-like, Shooting Star-like, Bullish/Bearish Engulfing, and possible Morning/Evening Star structures). Pattern detection is descriptive, not a standalone trading instruction.
- Optional Zerodha Kite Connect integration uses `KITE_API_KEY` and `KITE_ACCESS_TOKEN` server environment variables. Do not put credentials in browser code, commit them to GitHub, or share them in chat.
- Zerodha access tokens expire daily. Generate a fresh token through the Kite login flow and update the server environment when it expires. This release does not automate the daily login/token renewal.
- Kite Connect Personal (free) does not include live market data or historical candles. Zerodha's paid Connect plan is currently listed at ₹500/month per API key and includes both. See https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/what-are-the-charges-for-kite-apis
- The chart loads historical candles from Kite and polls the current quote approximately every 3 seconds to update the forming candle. This is near-real-time polling, not a direct tick-by-tick WebSocket feed. The in-progress candle and its pattern can change until candle close.
- Without valid Kite credentials/subscription, the chart explicitly reports unavailable; it does not relabel Yahoo data as Zerodha/live. No order placement is implemented.
- Corporate-action watch polls Google News RSS for OFS, rights issue, split, bonus, buyback, dividend and merger/de-merger headlines. Headlines are unverified leads, not confirmed exchange filings. Confirm event details, record dates, ex-dates, ratios and prices from official NSE/BSE announcements. New headlines are surfaced in the dashboard.
- Render environment variables required for Kite data: `KITE_API_KEY`, `KITE_ACCESS_TOKEN`. Keep both private.
