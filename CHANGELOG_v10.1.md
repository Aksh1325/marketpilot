# MarketPilot v10.1 change log

- Removed the duplicate Automatic opportunity discovery dashboard panel and its navigation link/automatic scan. The compact stock scanner remains.
- Added a dedicated candlestick chart for the selected stock with 1m, 3m, 5m, 15m, 30m, 1h and daily intervals.
- Added optional server-side Zerodha Kite Connect historical candles and current quote polling. Current quote is polled approximately every 3 seconds with a small server-side cache.
- Added OHLC pattern recognition for Doji, Hammer-like, Shooting Star-like, Bullish/Bearish Engulfing, Piercing Line, Dark Cloud Cover, Bullish/Bearish Harami, possible Morning/Evening Star, Three White Soldiers, Three Black Crows and Spinning Top.
- Added a corporate-action news watch for OFS, rights issue, split, bonus, buyback, dividend and merger/demerger headlines, with new-item notifications while the dashboard is open.
- Clearly labels news leads as unverified and requires official NSE/BSE filing confirmation.
- Added `KITE_API_KEY` and `KITE_ACCESS_TOKEN` as optional Render environment variables. No broker credentials are embedded in frontend files.
- No order placement, auto trading, or daily Kite token renewal has been added.

## Data limitations

Kite Connect Personal (free) does not provide live or historical market data. The paid Connect tier is listed at ₹500/month per API key. The current implementation uses REST quote polling rather than tick-by-tick WebSocket streaming. Kite access tokens expire daily and must be refreshed by the owner.
