# MarketPilot v8.1 — Public dashboard, consolidated free-first Indian market research

MarketPilot is a self-hosted FastAPI + browser dashboard for NSE/BSE stock research. It is designed for manual decisions and paper tracking only. It does not place orders.

## Included in v8.1

- Public dashboard with no username/password prompt (as selected by the owner), admin-token-protected CSV imports and SQLite backup/restore, and safer response headers.
- Paginated discovery and fundamental-radar scans so imported stock universes can be processed in manageable batches rather than silently scanning only the first page.

- Manual ticker lookup and technical research across intraday (where public intraday candles are returned), short, medium and long horizons.
- Expanded curated NSE coverage plus a curated BSE list; direct Yahoo Finance ticker lookup is also supported.
- Expandable security universe: admin-token-protected CSV import for NSE/BSE symbol masters, with strict ticker/exchange validation, SQLite persistence, imported-universe counts and a downloadable CSV template. Imported tickers flow into the stock scanner, technical discovery and fundamental radar.
- Annual financial trend endpoint for available revenue, net income and operating cash flow series, with clearly labelled first-vs-last comparisons and period limitations.
- Automatic-on-demand discovery scan ranking a curated universe by historical technical alignment, 3/6-month momentum and volume context. Results are research candidates, not multibagger predictions.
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

- Market prices, history and company information are fetched through Yahoo Finance (`yfinance`). Availability, coverage, timing and completeness are not guaranteed. This is not an exchange-certified feed and should not be labelled live.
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
