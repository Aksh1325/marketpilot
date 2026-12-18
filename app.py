from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
import yfinance as yf
import pandas as pd
import time

BASE = Path(__file__).parent
app = FastAPI(title="MarketPilot API", version="2.0")
app.mount('/static', StaticFiles(directory=BASE), name='static')

SYMBOLS = {
    'RELIANCE': 'RELIANCE.NS', 'TCS': 'TCS.NS', 'HDFCBANK': 'HDFCBANK.NS',
    'INFY': 'INFY.NS', 'ICICIBANK': 'ICICIBANK.NS', 'SBIN': 'SBIN.NS',
    'ITC': 'ITC.NS', 'BHARTIARTL': 'BHARTIARTL.NS', 'LT': 'LT.NS',
    'TATAMOTORS': 'TMPV.NS', 'NIFTY': '^NSEI', 'BANKNIFTY': '^NSEBANK', 'SENSEX': '^BSESN'
}
CACHE = {}
CACHE_SECONDS = 60

def fetch_history(symbol: str, period='6mo', interval='1d'):
    if symbol not in SYMBOLS:
        raise HTTPException(404, 'Symbol not in the current watchlist')
    key=(symbol,period,interval)
    now=time.time()
    if key in CACHE and now-CACHE[key][0] < CACHE_SECONDS:
        return CACHE[key][1].copy()
    try:
        df=yf.download(SYMBOLS[symbol], period=period, interval=interval, progress=False, auto_adjust=True, threads=False)
        if df is None or df.empty:
            raise ValueError('No market data returned by the public data source')
        if isinstance(df.columns, pd.MultiIndex):
            df.columns=df.columns.get_level_values(0)
        df=df.dropna()
        CACHE[key]=(now,df)
        return df.copy()
    except Exception as e:
        raise HTTPException(502, f'Market data unavailable: {str(e)[:160]}')

def calc_indicators(df):
    close=df['Close'].astype(float)
    delta=close.diff()
    gain=delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss=(-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs=gain/loss.replace(0, float('nan'))
    rsi=100-(100/(1+rs))
    ema20=close.ewm(span=20, adjust=False).mean()
    ema50=close.ewm(span=50, adjust=False).mean()
    macd=close.ewm(span=12, adjust=False).mean()-close.ewm(span=26, adjust=False).mean()
    signal=macd.ewm(span=9, adjust=False).mean()
    last=float(close.iloc[-1]); prev=float(close.iloc[-2]) if len(close)>1 else last
    r=float(rsi.iloc[-1]) if pd.notna(rsi.iloc[-1]) else None
    e20=float(ema20.iloc[-1]); e50=float(ema50.iloc[-1])
    m=float(macd.iloc[-1]); ms=float(signal.iloc[-1])
    score=50
    score += 15 if last>e20 else -10
    score += 10 if e20>e50 else -10
    score += 10 if m>ms else -10
    score += 5 if r is not None and 50<r<70 else (-5 if r is not None and r<40 else 0)
    score=max(0,min(100,score))
    verdict='WAIT'
    if score>=75: verdict='BULLISH SETUP'
    elif score<=30: verdict='BEARISH SETUP'
    return {'last':last,'previous':prev,'change_pct':((last/prev)-1)*100 if prev else 0,'rsi14':r,'ema20':e20,'ema50':e50,'macd':m,'macd_signal':ms,'score':score,'verdict':verdict}

@app.get('/')
def home(): return FileResponse(BASE/'index.html')

@app.get('/api/health')
def health():
    return {'status':'ok','app':'MarketPilot','market_data':'Yahoo Finance via yfinance; availability and delay not guaranteed','zerodha':'not connected','options_chain':'not available in this free-data build'}

@app.get('/api/symbols')
def symbols(): return {'symbols':list(SYMBOLS.keys())}

@app.get('/api/quote/{symbol}')
def quote(symbol: str):
    s=symbol.upper(); df=fetch_history(s, period='5d', interval='1d')
    ind=calc_indicators(fetch_history(s, period='6mo', interval='1d'))
    last=df.iloc[-1]
    stamp=df.index[-1]
    return {'symbol':s,'provider_symbol':SYMBOLS[s],'price':ind['last'],'change_pct':ind['change_pct'],'currency':'INR','bar_timestamp':str(stamp),'provider':'Yahoo Finance (via yfinance)','data_note':'May be delayed; not an exchange-certified real-time feed','indicators':ind}

@app.get('/api/analysis/{symbol}')
def analysis(symbol: str, timeframe: str='swing'):
    period='1y' if timeframe in ('positional','longterm') else '6mo'
    df=fetch_history(symbol.upper(), period=period, interval='1d')
    ind=calc_indicators(df)
    closes=df['Close'].astype(float).tail(90)
    chart=[{'date':str(i.date()),'close':round(float(v),2)} for i,v in closes.items()]
    return {'symbol':symbol.upper(),'timeframe':timeframe,'indicators':ind,'chart':chart,'verdict':ind['verdict'],'disclaimer':'Rule-based educational indicator summary, not a recommendation. Not validated for live trading.'}

@app.get('/api/options/status')
def options_status():
    return {'available':False,'reason':'The free public-data adapter does not provide a verified NSE/BSE live options chain, option OI stream, or reliable Greeks. Do not use it for same-day options decisions.'}
