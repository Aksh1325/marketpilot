# MarketPilot v10.2

- Fixed blank candlestick chart caused by the UI depending exclusively on unavailable Zerodha credentials.
- Removed all Zerodha/Kite Connect integration, dependencies, secrets and Render environment variables.
- Added public Yahoo Finance OHLC candle endpoint and 1m/2m/5m/15m/30m/60m/daily timeframe mapping.
- Added 90-second browser refresh for intraday chart data; daily chart refresh is manual.
- Chart displays provider, candle count, latest bar time and freshness caveat. No synthetic candles are created if the provider fails.
- Preserved candlestick pattern detection and corporate-action news watch.
- Moneycontrol/Tickertape are not scraped because their public endpoints are undocumented and not a stable licensed market-data API.
- No deployment or GitHub push performed.
