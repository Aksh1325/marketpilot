from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pathlib import Path
from datetime import datetime, timezone
import sqlite3, time, math, re, os, hmac, csv, io, hashlib, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf
try:
    from kiteconnect import KiteConnect
except Exception:
    KiteConnect = None

BASE = Path(__file__).parent
DB = Path(os.getenv('MARKETPILOT_DB_PATH', str(BASE / 'marketpilot.db')))
DB.parent.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='MarketPilot', version='10.1.0', docs_url=None, redoc_url=None, openapi_url=None)

WATCHLIST = {
 'RELIANCE':'RELIANCE.NS','TCS':'TCS.NS','HDFCBANK':'HDFCBANK.NS','INFY':'INFY.NS',
 'ICICIBANK':'ICICIBANK.NS','SBIN':'SBIN.NS','ITC':'ITC.NS','BHARTIARTL':'BHARTIARTL.NS',
 'LT':'LT.NS','AXISBANK':'AXISBANK.NS','KOTAKBANK':'KOTAKBANK.NS','BAJFINANCE':'BAJFINANCE.NS',
 'MARUTI':'MARUTI.NS','SUNPHARMA':'SUNPHARMA.NS','TATAMOTORS':'TMPV.NS','TATASTEEL':'TATASTEEL.NS',
 'ADANIENT':'ADANIENT.NS','WIPRO':'WIPRO.NS','HINDUNILVR':'HINDUNILVR.NS','ASIANPAINT':'ASIANPAINT.NS',
 'NIFTY':'^NSEI','BANKNIFTY':'^NSEBANK','SENSEX':'^BSESN',
 'POWERGRID':'POWERGRID.NS','NTPC':'NTPC.NS','ONGC':'ONGC.NS','COALINDIA':'COALINDIA.NS','TATAPOWER':'TATAPOWER.NS',
 'BEL':'BEL.NS','HAL':'HAL.NS','IRFC':'IRFC.NS','PFC':'PFC.NS','RECLTD':'RECLTD.NS','TRENT':'TRENT.NS',
 'TITAN':'TITAN.NS','ULTRACEMCO':'ULTRACEMCO.NS','GRASIM':'GRASIM.NS','JSWSTEEL':'JSWSTEEL.NS','HINDALCO':'HINDALCO.NS',
 'TECHM':'TECHM.NS','HCLTECH':'HCLTECH.NS','LTIM':'LTIM.NS','MPHASIS':'MPHASIS.NS','PERSISTENT':'PERSISTENT.NS',
 'DRREDDY':'DRREDDY.NS','CIPLA':'CIPLA.NS','DIVISLAB':'DIVISLAB.NS','APOLLOHOSP':'APOLLOHOSP.NS',
 'EICHERMOT':'EICHERMOT.NS','HEROMOTOCO':'HEROMOTOCO.NS','TVSMOTOR':'TVSMOTOR.NS','BAJAJ_AUTO':'BAJAJ-AUTO.NS',
 'INDUSINDBK':'INDUSINDBK.NS','FEDERALBNK':'FEDERALBNK.NS','IDFCFIRSTB':'IDFCFIRSTB.NS','BANDHANBNK':'BANDHANBNK.NS',
 'DLF':'DLF.NS','GODREJPROP':'GODREJPROP.NS','LODHA':'LODHA.NS','ADANIPORTS':'ADANIPORTS.NS',
 'DMART':'DMART.NS','PIDILITIND':'PIDILITIND.NS','HAVELLS':'HAVELLS.NS','VOLTAS':'VOLTAS.NS','DABUR':'DABUR.NS',
 'MARICO':'MARICO.NS','BRITANNIA':'BRITANNIA.NS','NESTLEIND':'NESTLEIND.NS','TATACONSUM':'TATACONSUM.NS',
 'ZYDUSLIFE':'ZYDUSLIFE.NS','TORNTPHARM':'TORNTPHARM.NS','POLYCAB':'POLYCAB.NS','ABB':'ABB.NS'
}
BSE_WATCHLIST = {
 'RELIANCE':'500325.BO','TCS':'532540.BO','HDFCBANK':'500180.BO','INFY':'500209.BO',
 'ICICIBANK':'532174.BO','SBIN':'500112.BO','ITC':'500875.BO','BHARTIARTL':'532454.BO',
 'LT':'500510.BO','AXISBANK':'532215.BO','KOTAKBANK':'500247.BO','BAJFINANCE':'500034.BO',
 'MARUTI':'532500.BO','SUNPHARMA':'524715.BO','TATASTEEL':'500470.BO','WIPRO':'507685.BO',
 'HINDUNILVR':'500696.BO','ASIANPAINT':'500820.BO'
}
CACHE = {}
CACHE_TTL = 90
KITE_INSTRUMENT_CACHE = {}
KITE_QUOTE_CACHE = {}


def init_db():
    with sqlite3.connect(DB) as c:
        c.execute('''CREATE TABLE IF NOT EXISTS portfolio (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, quantity REAL NOT NULL,
            avg_price REAL NOT NULL, added TEXT NOT NULL, UNIQUE(symbol))''')
        c.execute('''CREATE TABLE IF NOT EXISTS monitor_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, alert_type TEXT NOT NULL,
            title TEXT NOT NULL, detail TEXT NOT NULL, bar_date TEXT NOT NULL, created TEXT NOT NULL,
            UNIQUE(symbol, alert_type, bar_date))''')
        c.execute('''CREATE TABLE IF NOT EXISTS securities (
            symbol TEXT NOT NULL, provider_symbol TEXT NOT NULL, exchange TEXT NOT NULL,
            sector TEXT, industry TEXT, company TEXT, source TEXT NOT NULL DEFAULT 'user_import',
            updated TEXT NOT NULL, PRIMARY KEY(symbol, exchange))''')
        c.execute('''CREATE TABLE IF NOT EXISTS research_watchlist (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL UNIQUE, thesis TEXT NOT NULL DEFAULT '',
            added TEXT NOT NULL, review_date TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, side TEXT NOT NULL,
            horizon TEXT NOT NULL, entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL,
            quantity INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN', created TEXT NOT NULL,
            exit_price REAL, closed TEXT)''')
        c.execute('''CREATE TABLE IF NOT EXISTS verdict_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, provider_symbol TEXT NOT NULL,
            horizon TEXT NOT NULL, verdict TEXT NOT NULL, score REAL, price REAL NOT NULL,
            bar_timestamp TEXT NOT NULL, recorded_at TEXT NOT NULL,
            UNIQUE(symbol, horizon, bar_timestamp))''')
init_db()


@app.middleware('http')
async def public_dashboard_headers(request: Request, call_next):
    # The owner explicitly selected a public, no-login dashboard.
    # Sensitive maintenance operations remain protected by their own admin/monitor tokens.
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Cache-Control'] = 'no-store'
    return response


def get_universe(exchange: str):
    ex=exchange.upper()
    base=WATCHLIST if ex=='NSE' else BSE_WATCHLIST if ex=='BSE' else None
    if base is None: raise HTTPException(400,'exchange must be NSE or BSE')
    merged=dict(base)
    try:
        with sqlite3.connect(DB) as c:
            for sym,ps in c.execute('SELECT symbol, provider_symbol FROM securities WHERE exchange=? ORDER BY symbol',(ex,)).fetchall():
                merged.setdefault(sym,ps)
    except Exception: pass
    return list(merged.items())


def resolve_symbol(raw: str):
    s = re.sub(r'\s+', '', raw.upper())
    if not s or len(s) > 30 or not re.fullmatch(r'[A-Z0-9^._-]+', s):
        raise HTTPException(400, 'Enter a valid ticker, e.g. RELIANCE, RELIANCE.NS or TCS.BO')
    if s in WATCHLIST: return s, WATCHLIST[s]
    try:
        with sqlite3.connect(DB) as c:
            row=c.execute("SELECT provider_symbol FROM securities WHERE symbol=? AND exchange='NSE' LIMIT 1",(s,)).fetchone()
            if row: return s,row[0]
    except Exception: pass
    if s.endswith('.NS') or s.endswith('.BO') or s.startswith('^'): return s, s
    return s, s + '.NS'


def history(symbol, period='1y', interval='1d'):
    key=(symbol,period,interval); now=time.time()
    if key in CACHE and now-CACHE[key][0] < CACHE_TTL: return CACHE[key][1].copy()
    try:
        df=yf.download(symbol, period=period, interval=interval, auto_adjust=True, progress=False, threads=False)
        if df is None or df.empty: raise ValueError('Yahoo Finance returned no candles for this symbol/timeframe.')
        if isinstance(df.columns, pd.MultiIndex): df.columns=df.columns.get_level_values(0)
        df=df.dropna(subset=['Close'])
        if len(df)<2: raise ValueError('Not enough price history to calculate indicators.')
        CACHE[key]=(now,df)
        return df.copy()
    except Exception as e:
        raise HTTPException(502, f'Free market data unavailable for {symbol}: {str(e)[:180]}')


def safe_num(v):
    try:
        if v is None or pd.isna(v): return None
        f=float(v)
        return round(f, 4) if math.isfinite(f) else None
    except Exception: return None


def indicators(df):
    close=df['Close'].astype(float); high=df['High'].astype(float); low=df['Low'].astype(float)
    vol=df['Volume'].astype(float) if 'Volume' in df else pd.Series(index=df.index,dtype=float)
    delta=close.diff(); gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean(); loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
    rs=gain/loss.replace(0,float('nan')); rsi=100-(100/(1+rs))
    ema20=close.ewm(span=20,adjust=False).mean(); ema50=close.ewm(span=50,adjust=False).mean(); ema200=close.ewm(span=200,adjust=False).mean()
    macd=close.ewm(span=12,adjust=False).mean()-close.ewm(span=26,adjust=False).mean(); sig=macd.ewm(span=9,adjust=False).mean()
    tr=pd.concat([high-low,(high-close.shift()).abs(),(low-close.shift()).abs()],axis=1).max(axis=1); atr=tr.rolling(14).mean()
    avgvol=vol.rolling(20).mean() if len(vol) else pd.Series(index=close.index,dtype=float)
    last=safe_num(close.iloc[-1]); prev=safe_num(close.iloc[-2]); r=safe_num(rsi.iloc[-1]); e20=safe_num(ema20.iloc[-1]); e50=safe_num(ema50.iloc[-1]); e200=safe_num(ema200.iloc[-1]); m=safe_num(macd.iloc[-1]); ms=safe_num(sig.iloc[-1]); a=safe_num(atr.iloc[-1])
    score=50
    score += 15 if last and e20 and last>e20 else -10
    score += 10 if e20 and e50 and e20>e50 else -10
    score += 10 if m is not None and ms is not None and m>ms else -10
    score += 5 if r is not None and 50<=r<=68 else (-8 if r is not None and r<40 else (-5 if r and r>75 else 0))
    score=max(0,min(100,score))
    trend='Bullish' if score>=65 else ('Bearish' if score<=35 else 'Mixed')
    return {'last':last,'previous':prev,'change_pct':safe_num((last/prev-1)*100) if last and prev else None,
      'rsi14':r,'ema20':e20,'ema50':e50,'ema200':e200,'macd':m,'macd_signal':ms,'atr14':a,'volume':safe_num(vol.iloc[-1]) if len(vol) else None,
      'avg_volume20':safe_num(avgvol.iloc[-1]) if len(avgvol) else None,'score':score,'trend':trend}


def price_levels(ind, horizon):
    p=ind['last']; atr=ind['atr14'] or p*.025
    mult={'intraday':1.0,'short':1.8,'medium':2.8,'long':4.0}.get(horizon,1.8)
    if not p: return None
    stop=max(0,p-atr*mult); risk=p-stop
    return {'reference_price':p,'entry_low':round(p*.995,2),'entry_high':round(p*1.005,2),'invalidation':round(stop,2),
      'target_1':round(p+risk*1.5,2),'target_2':round(p+risk*2.5,2),'target_3':round(p+risk*3.5,2),
      'method':'ATR-based scenario levels, not guaranteed targets'}



def _pct_return(series, bars):
    try:
        if len(series) <= bars: return None
        a=float(series.iloc[-1]); b=float(series.iloc[-(bars+1)])
        return safe_num((a/b-1)*100) if b else None
    except Exception: return None

def professional_decision(df, ind, horizon, fund=None, market=None):
    """Conservative evidence framework. Scores are research scores, never probabilities."""
    fund = fund or {}
    close=df['Close'].astype(float)
    volume=df['Volume'].astype(float) if 'Volume' in df else pd.Series(index=df.index,dtype=float)
    ret20=_pct_return(close,20); ret60=_pct_return(close,60); ret120=_pct_return(close,120)
    high20=safe_num(close.tail(20).max())
    drawdown20=safe_num((ind['last']/high20-1)*100) if high20 and ind.get('last') else None
    atr_pct=safe_num(ind['atr14']/ind['last']*100) if ind.get('atr14') and ind.get('last') else None
    extension=safe_num((ind['last']/ind['ema20']-1)*100) if ind.get('last') and ind.get('ema20') else None
    vol_ratio=None
    if len(volume)>=20 and safe_num(volume.tail(20).mean()) not in (None,0):
        vol_ratio=safe_num(volume.iloc[-1]/volume.tail(20).mean())

    # Technical score / 45. A single indicator cannot produce a buy decision.
    tech=0; te=[]; tr=[]
    if ind.get('last') is not None and ind.get('ema20') is not None:
        if ind['last']>ind['ema20']: tech+=7; te.append('Close above EMA20')
        else: tr.append('Close below EMA20')
    if ind.get('ema20') is not None and ind.get('ema50') is not None:
        if ind['ema20']>ind['ema50']: tech+=7; te.append('EMA20 above EMA50')
        else: tr.append('EMA20 below EMA50')
    if ind.get('last') is not None and ind.get('ema200') is not None:
        if ind['last']>ind['ema200']: tech+=7; te.append('Price above EMA200')
        else: tr.append('Price below EMA200')
    if ind.get('macd') is not None and ind.get('macd_signal') is not None:
        if ind['macd']>ind['macd_signal']: tech+=6; te.append('MACD above signal')
        else: tr.append('MACD below signal')
    rsi=ind.get('rsi14')
    if rsi is not None:
        if 50<=rsi<=68: tech+=6; te.append(f'RSI in constructive range ({rsi:.1f})')
        elif 42<=rsi<50: tech+=3; te.append(f'RSI recovering ({rsi:.1f})')
        elif rsi>75: tr.append(f'RSI overbought ({rsi:.1f})')
        elif rsi<40: tr.append(f'Weak RSI ({rsi:.1f})')
    if ret20 is not None and ret20>0: tech+=4; te.append(f'20-session return positive ({ret20:.1f}%)')
    elif ret20 is not None: tr.append(f'20-session return negative ({ret20:.1f}%)')
    if ret60 is not None and ret60>0: tech+=4; te.append(f'60-session return positive ({ret60:.1f}%)')
    elif ret60 is not None: tr.append(f'60-session return negative ({ret60:.1f}%)')
    if vol_ratio is not None and vol_ratio>=1.2 and ret20 is not None and ret20>0:
        tech+=4; te.append(f'Volume confirms strength ({vol_ratio:.2f}x 20-day average)')
    tech=min(45,tech)

    # Fundamental quality/growth score / 30; normalize over available fields only.
    fchecks=[]; fe=[]; fr=[]
    roe=fund.get('returnOnEquity'); rg=fund.get('revenueGrowth'); eg=fund.get('earningsGrowth')
    de=fund.get('debtToEquity'); pm=fund.get('profitMargins'); fcf=fund.get('freeCashflow')
    if isinstance(roe,(int,float)):
        fchecks.append(1 if roe>=0.15 else (0.5 if roe>=0.08 else 0))
        (fe if roe>=0.15 else fr).append(f'ROE {roe*100:.1f}%')
    if isinstance(rg,(int,float)):
        fchecks.append(1 if rg>=0.10 else (0.5 if rg>0 else 0))
        (fe if rg>0 else fr).append(f'Revenue growth {rg*100:.1f}%')
    if isinstance(eg,(int,float)):
        fchecks.append(1 if eg>=0.10 else (0.5 if eg>0 else 0))
        (fe if eg>0 else fr).append(f'Earnings growth {eg*100:.1f}%')
    if isinstance(de,(int,float)):
        fchecks.append(1 if de<=80 else (0.5 if de<=150 else 0))
        (fe if de<=80 else fr).append(f'Debt/equity {de:.1f}')
    if isinstance(pm,(int,float)):
        fchecks.append(1 if pm>=0.12 else (0.5 if pm>0 else 0))
        (fe if pm>0 else fr).append(f'Profit margin {pm*100:.1f}%')
    if isinstance(fcf,(int,float)):
        fchecks.append(1 if fcf>0 else 0)
        (fe if fcf>0 else fr).append('Reported free cash flow positive' if fcf>0 else 'Reported free cash flow negative')
    fund_coverage=len(fchecks); fund_score=round(30*sum(fchecks)/fund_coverage,1) if fund_coverage else None

    # Valuation score / 10. Deliberately conservative and explicitly not peer-adjusted.
    pe=fund.get('trailingPE'); pb=fund.get('priceToBook'); val_score=None; ve=[]; vr=[]; vals=[]
    if isinstance(pe,(int,float)) and pe>0:
        vals.append(1 if pe<=20 else (0.7 if pe<=30 else (0.4 if pe<=45 else 0.1)))
        (ve if pe<=30 else vr).append(f'Trailing P/E {pe:.1f}x; requires sector/peer context')
    if isinstance(pb,(int,float)) and pb>0:
        vals.append(1 if pb<=3 else (0.7 if pb<=5 else (0.4 if pb<=8 else 0.1)))
        (ve if pb<=5 else vr).append(f'Price/book {pb:.1f}x; sector context matters')
    if vals: val_score=round(10*sum(vals)/len(vals),1)

    # Risk score / 15 (higher = more favourable / lower measured risk).
    risk=15; re=[]; rr=[]
    if atr_pct is not None:
        if atr_pct>5: risk-=7; rr.append(f'High ATR volatility ({atr_pct:.1f}% of price)')
        elif atr_pct>3: risk-=4; rr.append(f'Elevated ATR volatility ({atr_pct:.1f}%)')
        else: re.append(f'ATR volatility {atr_pct:.1f}%')
    if extension is not None:
        if extension>10: risk-=5; rr.append(f'Price stretched {extension:.1f}% above EMA20')
        elif extension>6: risk-=2; rr.append(f'Price extended {extension:.1f}% above EMA20')
        elif extension < -8: risk-=3; rr.append(f'Price materially below EMA20 ({extension:.1f}%)')
        else: re.append('Price not materially extended from EMA20')
    if drawdown20 is not None and drawdown20<-12:
        risk-=3; rr.append(f'Deep 20-session drawdown ({drawdown20:.1f}% from high)')
    elif drawdown20 is not None: re.append(f'20-session drawdown {drawdown20:.1f}% from high')
    risk=max(0,risk)

    # Benchmark regime is a context filter, not a forecast.
    market_state='Unavailable'; market_return=None
    if market is not None:
        market_state=market.get('state','Unavailable'); market_return=market.get('return_60d_pct')
        if market_state=='Bearish': risk=max(0,risk-3); rr.append('NIFTY benchmark trend is below its EMA50')
        elif market_state=='Bullish': re.append('NIFTY benchmark trend is above its EMA50')

    # Daily candle age is not a real-time quote. Calendar age is conservative around holidays.
    latest=pd.Timestamp(df.index[-1]); now=datetime.now(ZoneInfo('Asia/Kolkata'))
    if latest.tzinfo is not None: latest=latest.tz_convert('Asia/Kolkata').tz_localize(None)
    bar_age_days=max(0,(now.date()-latest.date()).days)
    stale_limit=14 if horizon=='long' else 5
    fresh_limit=8 if horizon=='long' else 3
    data_freshness='Recent historical bar' if bar_age_days<=fresh_limit else ('Possibly stale' if bar_age_days<=stale_limit else 'Stale')
    data_verified_realtime=False

    # Horizon-specific weighting. Unknown components are not silently treated as positive.
    if horizon=='intraday':
        composite=round((tech/45)*100)
        required_fund=0
    elif horizon=='short':
        available=[(tech/45*45,45)]
        if fund_score is not None: available.append((fund_score,30))
        if val_score is not None: available.append((val_score,10))
        available.append((risk/15*15,15))
        composite=round(sum(a for a,b in available)/sum(b for a,b in available)*100)
        required_fund=0
    else:
        available=[(tech/45*35,35),(risk/15*15,15)]
        if fund_score is not None: available.append((fund_score/30*35,35))
        if val_score is not None: available.append((val_score/10*15,15))
        composite=round(sum(a for a,b in available)/sum(b for a,b in available)*100)
        required_fund=3

    reasons=te+fe+ve+re+tr+fr+vr+rr
    blockers=[]
    if horizon=='intraday': blockers.append('Intraday BUY is disabled: this provider is not verified exchange real-time data.')
    if bar_age_days>stale_limit: blockers.append('Latest price bar is stale for this analysis horizon; no trade decision can be issued.')
    if horizon in ('medium','long') and fund_coverage<required_fund:
        blockers.append(f'Only {fund_coverage} fundamental fields are available; at least {required_fund} are required for a medium/long-term BUY verdict.')
    if extension is not None and extension>10: blockers.append('Price is materially extended; chasing here is blocked.')
    if rsi is not None and rsi>75: blockers.append('Overbought momentum; wait for cooling/confirmation.')
    if market_state=='Bearish': blockers.append('Broad-market trend is bearish; new entries require stronger confirmation.')

    if bar_age_days>stale_limit:
        verdict='NO TRADE — STALE DATA'; action='Do not enter using this report'
    elif horizon=='intraday':
        verdict='NO LIVE TRADE — DATA NOT VERIFIED'; action='Use a verified live feed before any intraday decision'
    elif (tech<=12 and (fund_score is None or fund_score<12)) or (tech<=10):
        verdict='AVOID — WEAK / DETERIORATING SETUP'; action='Do not initiate; wait for the trend and evidence to improve'
    elif blockers:
        verdict='WAIT — ENTRY CONDITIONS NOT MET'; action='Do not chase. Wait for the listed blockers to clear'
    elif composite>=82 and tech>=32 and risk>=11 and (horizon in ('intraday','short') or (fund_score is not None and fund_score>=20)) and (val_score is None or val_score>=4):
        verdict='BUY NOW — CONDITIONAL SETUP'; action='Only consider a staged entry near the stated zone with a defined invalidation'
    elif extension is not None and extension>5:
        verdict='WAIT FOR PULLBACK'; action='Avoid chasing; wait for price to return toward support/EMA20 and stabilise'
    elif composite>=60:
        verdict='WAIT FOR CONFIRMATION'; action='Wait for stronger price/volume confirmation before entry'
    else:
        verdict='AVOID — RISK/REWARD NOT ATTRACTIVE'; action='Stand aside until the setup materially improves'

    # Next-session risk is a risk screen, not a direction prediction.
    risk_points=0
    if atr_pct is not None and atr_pct>4: risk_points+=2
    elif atr_pct is not None and atr_pct>2.5: risk_points+=1
    if extension is not None and extension>7: risk_points+=2
    if rsi is not None and rsi>72: risk_points+=1
    if market_state=='Bearish': risk_points+=1
    if drawdown20 is not None and drawdown20<-10: risk_points+=1
    next_risk='HIGH' if risk_points>=4 else ('ELEVATED' if risk_points>=2 else 'MODERATE / LOWER MEASURED RISK')
    if bar_age_days>3: next_risk='UNKNOWN — PRICE DATA MAY BE STALE'
    return {
      'verdict':verdict,'action':action,'composite_score':composite,'score_is_probability':False,
      'components':{'technical':{'score':round(tech/45*100),'weight':45 if horizon in ('intraday','short') else 35,'evidence':te,'risks':tr},
        'fundamental':{'score':round(fund_score/30*100) if fund_score is not None else None,'weight':30 if horizon=='short' else 35,'coverage_fields':fund_coverage,'evidence':fe,'risks':fr},
        'valuation':{'score':round(val_score/10*100) if val_score is not None else None,'weight':10 if horizon=='short' else 15,'peer_adjusted':False,'evidence':ve,'risks':vr},
        'risk':{'score':round(risk/15*100),'evidence':re,'risks':rr}},
      'market_regime':market_state,'market_return_60d_pct':market_return,
      'next_session_risk':next_risk,'next_session_risk_note':'Risk screen based on volatility, price extension, momentum and benchmark trend. It does not predict whether tomorrow will be up or down. Earnings dates, corporate actions and all after-hours news are not comprehensively verified by this free-data build.',
      'bar_unit':('15-minute bars' if horizon=='intraday' else ('weekly bars' if horizon=='long' else 'daily sessions')),
      'metrics':{'return_20_bars_pct':ret20,'return_60_bars_pct':ret60,'return_120_bars_pct':ret120,'drawdown_20_bars_pct':drawdown20,'atr_pct':atr_pct,'extension_above_ema20_pct':extension,'volume_ratio_20d':vol_ratio,'bar_age_calendar_days':bar_age_days,'data_freshness':data_freshness,'exchange_realtime_verified':data_verified_realtime},
      'blockers':blockers,'reasons':reasons,'methodology':'Multi-factor screening model: technical trend/momentum, available company quality/growth, basic valuation context, volatility/extension risk and broad-market regime. Weights and thresholds are heuristic and must be calibrated through out-of-sample backtests before performance claims. Missing data is not treated as positive.'
    }

def get_market_regime():
    try:
        mdf=history('^NSEI','6mo','1d')
        c=mdf['Close'].astype(float); e50=c.ewm(span=50,adjust=False).mean()
        state='Bullish' if c.iloc[-1]>e50.iloc[-1] else 'Bearish'
        return {'state':state,'return_60d_pct':_pct_return(c,60)}
    except Exception:
        return None

def fundamentals(symbol):
    try:
        info=yf.Ticker(symbol).get_info()
        keys=['longName','sector','industry','marketCap','trailingPE','forwardPE','priceToBook','returnOnEquity','returnOnAssets','debtToEquity','profitMargins','operatingMargins','revenueGrowth','earningsGrowth','dividendYield','freeCashflow','totalRevenue','totalDebt','currentPrice','website','currency']
        out={k:info.get(k) for k in keys if info.get(k) is not None}
        for k,v in list(out.items()):
            if isinstance(v,(int,float)): out[k]=safe_num(v)
        return out
    except Exception: return {}


def _statement_value(frame, aliases):
    if frame is None or getattr(frame, 'empty', True): return None
    for alias in aliases:
        for idx in frame.index:
            if str(idx).lower().replace(' ','') == alias.lower().replace(' ',''):
                try:
                    vals=frame.loc[idx].dropna()
                    if len(vals): return safe_num(vals.iloc[0])
                except Exception: pass
    return None


def deep_fundamentals(symbol):
    """Best-effort statement extraction. Missing fields remain null; never inferred."""
    t=yf.Ticker(symbol)
    info={}
    try: info=t.get_info() or {}
    except Exception: pass
    try: inc=t.quarterly_income_stmt
    except Exception: inc=None
    try: bal=t.quarterly_balance_sheet
    except Exception: bal=None
    try: cf=t.quarterly_cashflow
    except Exception: cf=None
    revenue=_statement_value(inc,['Total Revenue','Operating Revenue'])
    net_income=_statement_value(inc,['Net Income','Net Income Common Stockholders'])
    op_income=_statement_value(inc,['Operating Income'])
    operating_cf=_statement_value(cf,['Operating Cash Flow','Cash Flow From Continuing Operating Activities'])
    capex=_statement_value(cf,['Capital Expenditure','Capital Expenditures'])
    total_debt=_statement_value(bal,['Total Debt','Long Term Debt And Capital Lease Obligation'])
    cash=_statement_value(bal,['Cash And Cash Equivalents','Cash Cash Equivalents And Short Term Investments'])
    equity=_statement_value(bal,['Stockholders Equity','Total Equity Gross Minority Interest'])
    current_assets=_statement_value(bal,['Current Assets'])
    current_liab=_statement_value(bal,['Current Liabilities'])
    # Quarterly growth compares latest reported quarter with prior-year quarter only if both exist.
    def yoy(frame, aliases):
        if frame is None or getattr(frame,'empty',True): return None
        for a in aliases:
            for idx in frame.index:
                if str(idx).lower().replace(' ','')==a.lower().replace(' ',''):
                    vals=frame.loc[idx].dropna()
                    if len(vals)>=5 and vals.iloc[4] not in (0,None):
                        return safe_num((float(vals.iloc[0])/float(vals.iloc[4])-1)*100)
        return None
    rev_yoy=yoy(inc,['Total Revenue','Operating Revenue'])
    ni_yoy=yoy(inc,['Net Income','Net Income Common Stockholders'])
    metrics={
      'company':info.get('longName') or info.get('shortName'), 'sector':info.get('sector'), 'industry':info.get('industry'),
      'market_cap':safe_num(info.get('marketCap')), 'trailing_pe':safe_num(info.get('trailingPE')),
      'forward_pe':safe_num(info.get('forwardPE')), 'price_to_book':safe_num(info.get('priceToBook')),
      'roe_pct':safe_num(info.get('returnOnEquity')*100) if isinstance(info.get('returnOnEquity'),(int,float)) else None,
      'roa_pct':safe_num(info.get('returnOnAssets')*100) if isinstance(info.get('returnOnAssets'),(int,float)) else None,
      'debt_to_equity':safe_num(info.get('debtToEquity')), 'profit_margin_pct':safe_num(info.get('profitMargins')*100) if isinstance(info.get('profitMargins'),(int,float)) else None,
      'revenue_growth_yoy_pct':rev_yoy, 'net_income_growth_yoy_pct':ni_yoy,
      'latest_quarter_revenue':revenue, 'latest_quarter_net_income':net_income,
      'latest_quarter_operating_income':op_income, 'operating_cash_flow':operating_cf,
      'capital_expenditure':capex, 'total_debt':total_debt, 'cash_and_equivalents':cash,
      'shareholders_equity':equity, 'current_assets':current_assets, 'current_liabilities':current_liab,
      'current_ratio':safe_num(current_assets/current_liab) if current_assets is not None and current_liab not in (None,0) else None,
      'free_cash_flow_reported':safe_num(info.get('freeCashflow')),
      'promoter_holding_pct':None, 'promoter_pledge_pct':None,
    }
    # Evidence-based flags are screening prompts, not investment conclusions.
    flags=[]
    if metrics['revenue_growth_yoy_pct'] is not None and metrics['revenue_growth_yoy_pct']<0: flags.append('Latest comparable quarterly revenue declined year over year')
    if metrics['net_income_growth_yoy_pct'] is not None and metrics['net_income_growth_yoy_pct']<0: flags.append('Latest comparable quarterly net income declined year over year')
    if metrics['debt_to_equity'] is not None and metrics['debt_to_equity']>150: flags.append('Debt/equity above 150% (provider definition may vary)')
    if metrics['operating_cash_flow'] is not None and metrics['operating_cash_flow']<0: flags.append('Latest reported operating cash flow is negative')
    if metrics['roe_pct'] is not None and metrics['roe_pct']<8: flags.append('ROE below 8%')
    if metrics['trailing_pe'] is not None and metrics['trailing_pe']>60: flags.append('High trailing P/E; valuation needs peer comparison')
    present=sum(v is not None for v in metrics.values())
    total=sum(1 for k in metrics if k not in ('company','sector','industry','promoter_holding_pct','promoter_pledge_pct'))
    return {'symbol':symbol,'provider':'Yahoo Finance via yfinance','data_status':'Best-effort public fundamentals; fields may be stale, incomplete or unavailable. Not exchange filings.',
      'retrieved_at_utc':datetime.now(timezone.utc).isoformat(),'coverage_pct':round(present/max(total,1)*100,1),
      'metrics':metrics,'research_flags':flags,
      'missing_data_note':'Promoter holding/pledging and some statement fields are not supplied reliably by this adapter; null means unavailable, not zero.'}


def build_analysis(symbol, provider_symbol, horizon):
    config={
      'intraday':('5d','15m','Intraday (15-minute candles; availability may be restricted)'),
      'short':('3mo','1d','Short term (roughly 1–4 weeks)'),
      'medium':('1y','1d','Medium term (roughly 1–6 months)'),
      'long':('5y','1wk','Long term (roughly 1–3 years)')}
    period,interval,label=config[horizon]
    df=history(provider_symbol,period,interval); ind=indicators(df); score=ind['score']; fund=fundamentals(provider_symbol) if horizon in ('medium','long','short') else {}
    market=get_market_regime() if horizon!='intraday' else None
    decision=professional_decision(df,ind,horizon,fund,market)
    verdict=decision['verdict']
    reasons=decision['reasons']
    chart=[]
    for ix,row in df.tail(180).iterrows():
        chart.append({'date':str(ix),'close':safe_num(row['Close']),'volume':safe_num(row['Volume']) if 'Volume' in row else None})
    latest=df.index[-1]
    return {'symbol':symbol,'provider_symbol':provider_symbol,'horizon':horizon,'horizon_label':label,'currency':'INR','price':ind['last'],
      'bar_timestamp':str(latest),'interval':interval,'provider':'Yahoo Finance via yfinance','data_status':'PUBLIC DATA — DELAY/AVAILABILITY NOT GUARANTEED',
      'indicators':ind,'verdict':verdict,'decision':decision,'score_explanation':'Legacy technical alignment score; not a probability. See the multi-factor decision panel for the entry verdict.',
      'reasons':reasons,'levels':price_levels(ind,horizon),'fundamentals':fund,'chart':chart,
      'fundamental_note':'Yahoo Finance company information may be incomplete or stale. Verify filings and valuation independently.'}


@app.get('/')
def home(): return FileResponse(BASE/'index.html')

def _kite_client():
    api_key=os.getenv('KITE_API_KEY','').strip(); access_token=os.getenv('KITE_ACCESS_TOKEN','').strip()
    if KiteConnect is None: raise HTTPException(503,'Zerodha connector package is not installed on this build.')
    if not api_key or not access_token: raise HTTPException(503,'Zerodha is not connected. Add KITE_API_KEY and a current KITE_ACCESS_TOKEN in the server environment. Kite Connect live and historical data require the paid Connect subscription.')
    kite=KiteConnect(api_key=api_key); kite.set_access_token(access_token); return kite

def _kite_instrument(kite, symbol):
    raw=symbol.upper().strip(); exchange='BSE' if raw.endswith('.BO') else 'NSE'
    ticker=raw.replace('.NS','').replace('.BO','')
    cache=KITE_INSTRUMENT_CACHE.get(exchange)
    if not cache or time.time()-cache[0]>21600:
        try: rows=kite.instruments(exchange)
        except Exception as e: raise HTTPException(502,'Could not load Zerodha instrument master: '+str(e)[:150])
        cache=(time.time(),{r.get('tradingsymbol'):r.get('instrument_token') for r in rows if r.get('exchange') == exchange and r.get('instrument_type') == 'EQ'})
        KITE_INSTRUMENT_CACHE[exchange]=cache
    token=cache[1].get(ticker)
    if not token: raise HTTPException(404,f'{ticker} was not found in Zerodha {exchange} equity instruments.')
    return exchange,ticker,token

@app.get('/api/kite/status')
def kite_status():
    ready=bool(os.getenv('KITE_API_KEY') and os.getenv('KITE_ACCESS_TOKEN') and KiteConnect)
    return {'connected':ready,'provider':'Zerodha Kite Connect','data_status':'Credentials configured; token may still expire daily.' if ready else 'Not connected','note':'Kite Connect Personal (free) does not include live or historical market data.'}

@app.get('/api/kite/candles/{symbol}')
def kite_candles(symbol: str, interval: str='5minute', days: int=5):
    allowed={'minute','3minute','5minute','10minute','15minute','30minute','60minute','day'}
    if interval not in allowed: raise HTTPException(400,'Unsupported candle interval.')
    days=max(1,min(int(days),180 if interval=='day' else 30))
    kite=_kite_client(); exchange,ticker,token=_kite_instrument(kite,symbol)
    end=datetime.now(ZoneInfo('Asia/Kolkata')); start=end-pd.Timedelta(days=days)
    try: rows=kite.historical_data(token,start,end,interval,continuous=False,oi=False)
    except Exception as e: raise HTTPException(502,'Zerodha historical candle request failed: '+str(e)[:180])
    candles=[]
    for r in rows:
        dt=r.get('date'); candles.append({'time':dt.isoformat() if hasattr(dt,'isoformat') else str(dt),'open':safe_num(r.get('open')),'high':safe_num(r.get('high')),'low':safe_num(r.get('low')),'close':safe_num(r.get('close')),'volume':safe_num(r.get('volume'))})
    try:
        q=kite.ltp([f'{exchange}:{ticker}']); quote=q.get(f'{exchange}:{ticker}',{}); ltp=safe_num(quote.get('last_price'))
    except Exception: ltp=None
    return {'symbol':ticker,'exchange':exchange,'interval':interval,'candles':candles,'ltp':ltp,'provider':'Zerodha Kite Connect','data_status':'Zerodha historical OHLC candles; latest quote is polled separately.','timestamp':datetime.now(ZoneInfo('Asia/Kolkata')).isoformat()}

@app.get('/api/kite/quote/{symbol}')
def kite_quote(symbol: str):
    kite=_kite_client(); exchange,ticker,token=_kite_instrument(kite,symbol); cache_key=f'{exchange}:{ticker}'; now=time.time()
    cached=KITE_QUOTE_CACHE.get(cache_key)
    if cached and now-cached[0]<2.5: return cached[1]
    try:
        q=kite.ltp([cache_key]); item=q.get(cache_key,{})
        if not item or item.get('last_price') is None: raise ValueError('No last traded price returned.')
        result={'symbol':ticker,'exchange':exchange,'ltp':safe_num(item.get('last_price')),'timestamp':datetime.now(ZoneInfo('Asia/Kolkata')).isoformat(),'provider':'Zerodha Kite Connect','data_status':'Current broker quote; browser refreshes approximately every 3 seconds.'}
        KITE_QUOTE_CACHE[cache_key]=(now,result); return result
    except Exception as e: raise HTTPException(502,'Zerodha quote request failed: '+str(e)[:160])

@app.get('/api/corporate-actions/{symbol}')
def corporate_action_news(symbol: str):
    s,ps=resolve_symbol(symbol)
    terms='OFS OR "offer for sale" OR "rights issue" OR "stock split" OR "bonus issue" OR buyback OR dividend OR demerger'
    query=urllib.parse.quote(f'"{s}" ({terms}) India stock')
    url=f'https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en'
    items=[]
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'MarketPilot research dashboard/1.0'})
        with urllib.request.urlopen(req,timeout=8) as response: raw=response.read(1_000_000)
        root=ET.fromstring(raw)
        for item in root.findall('.//item')[:20]:
            title=item.findtext('title') or ''; low=title.lower()
            cats=[('OFS','ofs' in low or 'offer for sale' in low),('Rights issue','rights issue' in low),('Stock split','split' in low),('Bonus issue','bonus' in low),('Buyback','buyback' in low),('Dividend','dividend' in low),('Demerger / merger','demerg' in low or 'merger' in low)]
            category=next((n for n,ok in cats if ok),'Corporate announcement')
            link=item.findtext('link') or ''; pub=item.findtext('pubDate') or ''; source=item.findtext('source') or 'Google News RSS'
            items.append({'id':hashlib.sha1((title+'|'+link+'|'+pub).encode('utf-8')).hexdigest()[:20],'category':category,'title':title,'link':link,'published':pub,'source':source,'verification':'UNVERIFIED_NEWS_LEAD'})
        return {'symbol':s,'provider':'Google News RSS','items':items,'status':f'{len(items)} news leads found' if items else 'No matching news leads','warning':'These are news discovery leads, not confirmed corporate actions. Verify every event against official NSE/BSE company announcements before relying on dates, ratios or prices.'}
    except Exception as e:
        return {'symbol':s,'provider':'Google News RSS','items':[],'status':'News feed unavailable','warning':str(e)[:140]}

@app.get('/api/health')
def health():
    return {'status':'ok','app':'MarketPilot','version':'10.1.0','data_provider':'Yahoo Finance via yfinance','data_realtime':'not guaranteed','dashboard_auth':'disabled (public access by owner choice)','database':'SQLite at configured path','zerodha':'configured' if os.getenv('KITE_API_KEY') and os.getenv('KITE_ACCESS_TOKEN') else 'not connected','order_execution':'disabled','options_chain':'not available from this free adapter'}

@app.get('/api/data-status/{symbol}')
def data_status(symbol: str):
    s,ps=resolve_symbol(symbol)
    try:
        df=history(ps,'1mo','1d')
        bar=df.index[-1]
        bar_dt=pd.Timestamp(bar)
        if bar_dt.tzinfo is not None: bar_dt=bar_dt.tz_convert('Asia/Kolkata').tz_localize(None)
        now_ist=datetime.now(ZoneInfo('Asia/Kolkata'))
        bar_date=bar_dt.date()
        age_days=(now_ist.date()-bar_date).days
        label='recent daily historical bar' if age_days<=4 else 'possibly stale daily historical bar'
        return {'symbol':s,'provider_symbol':ps,'provider':'Yahoo Finance via yfinance',
          'bar_timestamp':str(bar),'bar_date':bar_date.isoformat(),'calendar_days_old':age_days,
          'checked_at':datetime.now(timezone.utc).isoformat(),'classification':label,
          'intraday_realtime_verified':False,'exchange_certified':False,
          'note':'A recent daily candle is not proof of live or real-time market data. Trading holidays and provider delays can affect this simple age check.'}
    except HTTPException as e:
        return {'symbol':s,'provider_symbol':ps,'classification':'data unavailable','error':e.detail,
          'intraday_realtime_verified':False,'exchange_certified':False}

@app.get('/api/symbols')
def symbols():
    return {'symbols':[{'symbol':k,'provider_symbol':v,'exchange':'NSE'} for k,v in get_universe('NSE')] + [{'symbol':k,'provider_symbol':v,'exchange':'BSE'} for k,v in get_universe('BSE')]}

@app.get('/api/search/{query}')
def search(query: str, exchange: str='NSE'):
    q=query.strip().upper()
    chosen = dict(get_universe(exchange))
    if not q: raise HTTPException(400,'Enter a stock symbol')
    hits=[{'symbol':k,'provider_symbol':v,'exchange':'BSE' if v.endswith('.BO') else ('INDEX' if v.startswith('^') else 'NSE')} for k,v in chosen.items() if q in k or q in v]
    # Also support direct NSE/BSE tickers not in curated list.
    if not hits:
        if exchange.upper()=='BSE' and not q.endswith(('.BO','.NS')):
            base,ps=q,q+'.BO'
        else:
            base,ps=resolve_symbol(q)
        hits=[{'symbol':base,'provider_symbol':ps,'exchange':'BSE' if ps.endswith('.BO') else 'NSE'}]
    return {'results':hits[:20]}

@app.get('/api/quote/{symbol}')
def quote(symbol: str):
    s,ps=resolve_symbol(symbol); df=history(ps,'1mo','1d'); ind=indicators(df)
    return {'symbol':s,'provider_symbol':ps,'price':ind['last'],'change_pct':ind['change_pct'],'currency':'INR','bar_timestamp':str(df.index[-1]),'provider':'Yahoo Finance via yfinance','data_status':'Public data; delay and availability not guaranteed','indicators':ind}

@app.get('/api/analysis/{symbol}')
def analysis(symbol: str, horizon: str='short'):
    if horizon not in ('intraday','short','medium','long'): raise HTTPException(400,'horizon must be intraday, short, medium or long')
    s,ps=resolve_symbol(symbol)
    return build_analysis(s,ps,horizon)

class VerdictLogItem(BaseModel):
    symbol: str = Field(min_length=1, max_length=40)
    provider_symbol: str = Field(min_length=1, max_length=50)
    horizon: str
    verdict: str = Field(min_length=1, max_length=100)
    score: float | None = None
    price: float = Field(gt=0)
    bar_timestamp: str = Field(min_length=8, max_length=50)


@app.post('/api/verdict-history')
def record_verdict(item: VerdictLogItem):
    if item.horizon not in ('intraday','short','medium','long'):
        raise HTTPException(400, 'Invalid horizon')
    now=datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB) as c:
        c.execute('''INSERT INTO verdict_history(symbol,provider_symbol,horizon,verdict,score,price,bar_timestamp,recorded_at)
          VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol,horizon,bar_timestamp) DO UPDATE SET
          verdict=excluded.verdict,score=excluded.score,price=excluded.price,recorded_at=excluded.recorded_at''',
          (item.symbol.upper(),item.provider_symbol,item.horizon,item.verdict,item.score,item.price,item.bar_timestamp,now))
    return {'saved':True,'note':'One record per symbol, horizon and source bar; repeated refreshes update rather than duplicate it.'}


@app.get('/api/verdict-history')
def get_verdict_history(symbol: str | None = None, limit: int = 10):
    limit=max(1,min(limit,30))
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row
        if symbol:
            rows=c.execute('SELECT * FROM verdict_history WHERE symbol=? ORDER BY id DESC LIMIT ?', (symbol.upper(),limit)).fetchall()
        else:
            rows=c.execute('SELECT * FROM verdict_history ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
    grouped={}
    for r in rows:
        ps=r['provider_symbol']
        if ps not in grouped:
            try: grouped[ps]=history(ps,'3mo','1d')
            except Exception: grouped[ps]=None
    out=[]
    for r in rows:
        item=dict(r); df=grouped.get(r['provider_symbol']); outcomes={}
        if df is not None and not df.empty:
            signal_day=str(r['bar_timestamp'])[:10]
            future=[]
            for ix,row in df.iterrows():
                if str(ix)[:10] > signal_day:
                    px=safe_num(row.get('Close'))
                    if px is not None: future.append(px)
            for n in (1,5,20):
                outcomes[f'{n}d']=safe_num((future[n-1]/r['price']-1)*100) if len(future)>=n else None
        else:
            outcomes={'1d':None,'5d':None,'20d':None}
        item['forward_returns_pct']=outcomes
        item['outcome_status']='Matured' if outcomes.get('5d') is not None else 'Pending follow-up'
        out.append(item)
    matured=[x for x in out if x['verdict'].startswith('BUY') and x['forward_returns_pct'].get('5d') is not None]
    wins=sum(1 for x in matured if x['forward_returns_pct']['5d']>0)
    return {'records':out,'buy_5d_sample':len(matured),'buy_5d_positive_pct':safe_num(wins/len(matured)*100) if matured else None,
      'note':'Observed forward close-to-close returns from recorded signal bars; not risk-adjusted, not a predictive probability, and sample sizes may be small. Only matured observations are counted.'}


@app.get('/api/fundamentals/{symbol}')
def get_fundamentals(symbol: str):
    s,ps=resolve_symbol(symbol); f=fundamentals(ps)
    if not f: raise HTTPException(502,'Fundamental data unavailable for this symbol from the free provider.')
    return {'symbol':s,'provider_symbol':ps,'provider':'Yahoo Finance via yfinance','data_status':'May be incomplete or stale','fundamentals':f}

@app.get('/api/screener')
def screener(exchange: str='NSE'):
    names=get_universe(exchange)
    if not names: raise HTTPException(400,'exchange must be NSE or BSE')
    out=[]
    for s,ps in names:
        try:
            df=history(ps,'6mo','1d'); ind=indicators(df)
            out.append({'symbol':s,'provider_symbol':ps,'price':ind['last'],'change_pct':ind['change_pct'],'score':ind['score'],'trend':ind['trend'],'rsi14':ind['rsi14']})
        except Exception: continue
    return {'exchange':exchange.upper(),'provider':'Yahoo Finance via yfinance','data_status':'Public/delayed not guaranteed','results':sorted(out,key=lambda x:x['score'],reverse=True)}

@app.get('/api/fundamentals/deep/{symbol}')
def deep_fundamentals_endpoint(symbol: str):
    s,ps=resolve_symbol(symbol)
    try: return deep_fundamentals(s if ps==s else ps)
    except Exception as e: raise HTTPException(502,f'Fundamental statements unavailable: {str(e)[:160]}')

@app.get('/api/radar/fundamental')
def fundamental_radar(exchange: str='NSE', limit: int=12, offset: int=0):
    names=get_universe(exchange)
    if not names: raise HTTPException(400,'exchange must be NSE or BSE')
    rows=[]
    for sym,ps in names[max(0,offset):max(0,offset)+max(1,min(limit,30))]:
        try:
            f=deep_fundamentals(ps); m=f['metrics']; points=0; evidence=[]; risks=list(f['research_flags'])
            if m['revenue_growth_yoy_pct'] is not None:
                if m['revenue_growth_yoy_pct']>10: points+=2; evidence.append('Quarterly revenue growth >10% YoY')
                elif m['revenue_growth_yoy_pct']>0: points+=1; evidence.append('Quarterly revenue growth positive YoY')
            if m['net_income_growth_yoy_pct'] is not None:
                if m['net_income_growth_yoy_pct']>10: points+=2; evidence.append('Quarterly net income growth >10% YoY')
                elif m['net_income_growth_yoy_pct']>0: points+=1; evidence.append('Quarterly net income growth positive YoY')
            if m['roe_pct'] is not None and m['roe_pct']>=15: points+=1; evidence.append('ROE at least 15%')
            if m['debt_to_equity'] is not None and m['debt_to_equity']<50: points+=1; evidence.append('Debt/equity below 50%')
            if m['operating_cash_flow'] is not None and m['operating_cash_flow']>0: points+=1; evidence.append('Latest operating cash flow positive')
            if m['current_ratio'] is not None and m['current_ratio']<1: risks.append('Current ratio below 1')
            rows.append({'symbol':sym,'company':m['company'],'research_score':points,'max_score':7,'coverage_pct':f['coverage_pct'],
              'classification':'Research candidate' if points>=4 and f['coverage_pct']>=30 else 'Insufficient evidence / monitor',
              'evidence':evidence,'risk_flags':risks,'metrics':m,'data_status':f['data_status']})
        except Exception as e: rows.append({'symbol':sym,'classification':'Data unavailable','error':str(e)[:120]})
    rows.sort(key=lambda x:x.get('research_score',-1),reverse=True)
    return {'exchange':exchange.upper(),'universe_scanned':len(rows),'total_universe':len(names),'offset':max(0,offset),'next_offset':(max(0,offset)+len(rows) if max(0,offset)+len(rows)<len(names) else None),'provider':'Yahoo Finance via yfinance',
      'method':'Transparent points for available growth, profitability, leverage and cash-flow fields. Not a multibagger prediction or buy rating.',
      'results':rows}

@app.get('/api/multibagger-scout')
def multibagger_scout(exchange: str='NSE', limit: int=8, offset: int=0):
    """Long-horizon candidate screen. It ranks evidence; it does not predict returns."""
    names=get_universe(exchange)
    if not names: raise HTTPException(400,'exchange must be NSE or BSE')
    batch=names[max(0,offset):max(0,offset)+max(1,min(limit,15))]
    rows=[]
    for sym,ps in batch:
        try:
            f=deep_fundamentals(ps); m=f.get('metrics') or {}; flags=list(f.get('research_flags') or []); evidence=[]; risks=[]; score=0; max_score=10
            try:
                t=yf.Ticker(ps)
                inc=t.income_stmt
                cf=t.cashflow
            except Exception:
                inc=None; cf=None
            def annual_series(frame, aliases):
                if frame is None or getattr(frame,'empty',True): return []
                for alias in aliases:
                    for idx in frame.index:
                        if str(idx).lower().replace(' ','')==alias.lower().replace(' ',''):
                            vals=[]
                            for col,val in frame.loc[idx].items():
                                v=safe_num(val)
                                if v is not None: vals.append({'period':str(col)[:10],'value':v})
                            return vals[:5]
                return []
            rev=annual_series(inc,['Total Revenue','Operating Revenue'])
            profit=annual_series(inc,['Net Income','Net Income Common Stockholders'])
            ocf=annual_series(cf,['Operating Cash Flow','Cash Flow From Continuing Operating Activities'])
            def cagr(series):
                if len(series)<3: return None
                latest=series[0]['value']; oldest=series[-1]['value']; years=len(series)-1
                if latest is None or oldest is None or latest<=0 or oldest<=0: return None
                return safe_num(((latest/oldest)**(1/years)-1)*100)
            rev_cagr=cagr(rev); profit_cagr=cagr(profit)
            if rev_cagr is not None:
                if rev_cagr>=15: score+=2; evidence.append('Annual revenue CAGR >=15%')
                elif rev_cagr>=8: score+=1; evidence.append('Annual revenue CAGR positive')
                else: risks.append('Annual revenue growth below preferred range')
            else: risks.append('Insufficient multi-year revenue history')
            if profit_cagr is not None:
                if profit_cagr>=15: score+=2; evidence.append('Annual net-profit CAGR >=15%')
                elif profit_cagr>=8: score+=1; evidence.append('Annual net-profit CAGR positive')
                else: risks.append('Annual profit growth weak or negative')
            else: risks.append('Insufficient multi-year profit history')
            roe=m.get('roe_pct')
            if roe is not None:
                if roe>=18: score+=2; evidence.append('ROE >=18%')
                elif roe>=12: score+=1; evidence.append('ROE >=12%')
                else: risks.append('Low return on equity')
            else: risks.append('ROE unavailable')
            sector=(m.get('sector') or '').lower()
            is_financial=any(x in sector for x in ['financial','bank','insurance'])
            de=m.get('debt_to_equity')
            if is_financial:
                evidence.append('Financial-sector leverage judged separately; D/E gate not applied')
                score+=1
            elif de is not None:
                if de<=50: score+=2; evidence.append('Debt/equity <=50% (provider scale)')
                elif de<=100: score+=1; evidence.append('Debt/equity moderate; verify definition')
                else: risks.append('High debt/equity')
            else: risks.append('Debt/equity unavailable')
            if ocf:
                positive=sum(1 for x in ocf if x['value']>0)
                if positive>=4: score+=2; evidence.append(f'Positive operating cash flow in {positive}/{len(ocf)} reported years')
                elif positive>=2: score+=1; evidence.append(f'Positive operating cash flow in {positive}/{len(ocf)} reported years')
                else: risks.append('Weak historical operating cash flow')
            else: risks.append('Multi-year operating cash flow unavailable')
            pe=m.get('trailing_pe')
            if pe is not None and pe>60: risks.append('High trailing P/E; valuation may price in strong growth')
            if m.get('promoter_pledge_pct') is None: risks.append('Promoter pledge data unavailable; verify exchange filings')
            if m.get('promoter_holding_pct') is None: risks.append('Promoter holding trend unavailable; verify exchange filings')
            risks.extend(flags)
            coverage=sum(v is not None for v in [rev_cagr,profit_cagr,roe,de,ocf[0]['value'] if ocf else None])/5*100
            if coverage<60: classification='Insufficient evidence'
            elif score>=7 and not any('High debt' in r or 'Weak historical' in r for r in risks): classification='Potential compounder candidate'
            elif score>=4: classification='Watchlist candidate'
            else: classification='Weak evidence / avoid shortlist'
            rows.append({'symbol':sym,'provider_symbol':ps,'company':m.get('company') or sym,'sector':m.get('sector'),
              'classification':classification,'research_score':score,'max_score':max_score,'coverage_pct':round(coverage,1),
              'revenue_cagr_pct':rev_cagr,'profit_cagr_pct':profit_cagr,'roe_pct':roe,'debt_to_equity':de,
              'evidence':evidence,'risk_flags':list(dict.fromkeys(risks)),'annual_revenue':rev,'annual_profit':profit,'annual_ocf':ocf,
              'provider':f.get('provider'),'retrieved_at_utc':f.get('retrieved_at_utc'),'data_status':f.get('data_status')})
        except Exception as e:
            rows.append({'symbol':sym,'provider_symbol':ps,'classification':'Data unavailable','research_score':0,'max_score':10,'coverage_pct':0,'error':str(e)[:140]})
    rows.sort(key=lambda x:(x.get('research_score',-1),x.get('coverage_pct',0)),reverse=True)
    return {'exchange':exchange.upper(),'offset':max(0,offset),'universe_scanned':len(rows),'total_universe':len(names),
      'next_offset':(max(0,offset)+len(rows) if max(0,offset)+len(rows)<len(names) else None),'results':rows,
      'provider':'Yahoo Finance via yfinance; best-effort public data','data_status':'Not exchange-certified; fields can be stale, incomplete or missing.',
      'method':'Long-horizon evidence screen using annual revenue/profit CAGR, ROE, leverage and operating cash flow. It is not an AI prediction, multibagger guarantee, valuation opinion or BUY signal. Verify annual reports, exchange filings, promoter disclosures, competitive position and valuation before investing.'}


@app.post('/api/monitor/run')
def run_scheduled_monitor(x_marketpilot_token: str = Header(default='', alias='X-MarketPilot-Token')):
    """Called by a scheduled GitHub Action. Requires a server-side shared secret."""
    expected=os.getenv('MARKETPILOT_MONITOR_TOKEN','')
    if not expected:
        raise HTTPException(503,'Scheduled monitoring is not configured. Set MARKETPILOT_MONITOR_TOKEN on the server.')
    if not hmac.compare_digest(x_marketpilot_token,expected):
        raise HTTPException(401,'Invalid monitor token')
    raw=os.getenv('MONITOR_SYMBOLS','RELIANCE,TCS,HDFCBANK,INFY,ICICIBANK,SBIN,ITC,BHARTIARTL,LT,BAJFINANCE')
    symbols=[x.strip().upper() for x in raw.split(',') if x.strip()][:25]
    created=[]; checked=[]; failed=[]
    for sym in symbols:
        try:
            name,ps=resolve_symbol(sym); df=history(ps,'6mo','1d'); ind=indicators(df); close=df['Close'].astype(float)
            ret_3m=safe_num((close.iloc[-1]/close.iloc[-64]-1)*100) if len(close)>64 else None
            vol_ratio=None
            if 'Volume' in df and len(df)>25:
                avg=df['Volume'].tail(20).mean(); vol_ratio=safe_num(df['Volume'].iloc[-1]/avg) if avg and avg>0 else None
            bar_date=str(pd.Timestamp(df.index[-1]).date())
            checked.append(name)
            if ind['score']>=70 and ret_3m is not None and ret_3m>=8:
                detail=f"Technical momentum screen: score {ind['score']}/100; 3-month return {ret_3m}%; RSI {ind['rsi14']}; volume ratio {vol_ratio}. Historical public data only; verify fundamentals, filings and risks."
                with sqlite3.connect(DB) as c:
                    cur=c.execute("""INSERT OR IGNORE INTO monitor_alerts(symbol,alert_type,title,detail,bar_date,created)
                      VALUES(?,?,?,?,?,?)""",(name,'technical_momentum','Momentum research candidate',detail,bar_date,datetime.now(timezone.utc).isoformat()))
                    if cur.rowcount: created.append(name)
        except Exception as e: failed.append({'symbol':sym,'error':str(e)[:120]})
    return {'status':'completed','checked':checked,'new_alerts':created,'failures':failed,
      'created_at_utc':datetime.now(timezone.utc).isoformat(),
      'note':'Daily historical momentum alerts only. This is not continuous monitoring, live data, a multibagger forecast or a buy/sell recommendation.'}

@app.get('/api/alerts')
def get_monitor_alerts(limit: int=50):
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row
        rows=c.execute('SELECT * FROM monitor_alerts ORDER BY id DESC LIMIT ?',(max(1,min(limit,200)),)).fetchall()
    return {'alerts':[dict(r) for r in rows], 'note':'Historical-data research alerts. Confirm current data and source evidence before acting.'}

@app.get('/api/universe')
def universe_status(exchange: str='NSE'):
    rows=get_universe(exchange)
    imported=[]
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row
        imported=[dict(r) for r in c.execute('SELECT symbol,provider_symbol,exchange,sector,industry,company,source,updated FROM securities WHERE exchange=? ORDER BY symbol',(exchange.upper(),)).fetchall()]
    return {'exchange':exchange.upper(),'total_symbols':len(rows),'curated_symbols':len(WATCHLIST if exchange.upper()=='NSE' else BSE_WATCHLIST),'imported_symbols':len(imported),'imported':imported,
      'import_policy':'CSV import requires MARKETPILOT_ADMIN_TOKEN and X-MarketPilot-Admin header. NSE rows must use .NS; BSE rows must use .BO.'}

@app.get('/api/universe/template.csv')
def universe_template():
    from fastapi.responses import Response
    content='symbol,provider_symbol,exchange,sector,industry,company\nRELIANCE,RELIANCE.NS,NSE,Energy,Oil Gas,Reliance Industries\nTCS,532540.BO,BSE,Information Technology,IT Services,Tata Consultancy Services\n'
    return Response(content,media_type='text/csv',headers={'Content-Disposition':'attachment; filename=marketpilot_universe_template.csv'})

@app.post('/api/universe/import')
async def import_universe(request: Request, x_marketpilot_admin: str=Header(default='',alias='X-MarketPilot-Admin')):
    expected=os.getenv('MARKETPILOT_ADMIN_TOKEN','')
    if not expected: raise HTTPException(503,'CSV import is disabled. Set MARKETPILOT_ADMIN_TOKEN in server environment first.')
    if not hmac.compare_digest(x_marketpilot_admin,expected): raise HTTPException(401,'Invalid admin token')
    raw=await request.body()
    if len(raw)>5_000_000: raise HTTPException(413,'CSV exceeds 5 MB limit')
    try:
        decoded=raw.decode('utf-8-sig')
        reader=csv.DictReader(io.StringIO(decoded))
        required={'symbol','provider_symbol','exchange'}
        if not reader.fieldnames or not required.issubset({x.strip().lower() for x in reader.fieldnames}):
            raise ValueError('CSV must contain symbol, provider_symbol and exchange columns')
        normalized=[x.strip().lower() for x in reader.fieldnames]
        rows=[]
        for n,row in enumerate(reader, start=2):
            d={normalized[i]:(v or '').strip() for i,v in enumerate(row.values()) if i<len(normalized)}
            sym=d.get('symbol','').upper(); ps=d.get('provider_symbol','').upper(); ex=d.get('exchange','').upper()
            if not sym and not ps: continue
            if not re.fullmatch(r'[A-Z0-9&._-]{1,30}',sym): raise ValueError(f'Invalid symbol on CSV row {n}')
            if ex not in ('NSE','BSE'): raise ValueError(f'Exchange must be NSE or BSE on row {n}')
            suffix='.NS' if ex=='NSE' else '.BO'
            if not re.fullmatch(r'[A-Z0-9^._-]{1,40}',ps) or not ps.endswith(suffix): raise ValueError(f'provider_symbol must end with {suffix} on row {n}')
            rows.append((sym,ps,ex,d.get('sector') or None,d.get('industry') or None,d.get('company') or None,'user_import',datetime.now(timezone.utc).isoformat()))
            if len(rows)>10000: raise ValueError('CSV may contain at most 10,000 rows')
        if not rows: raise ValueError('CSV contains no valid security rows')
        with sqlite3.connect(DB) as c:
            c.executemany('INSERT INTO securities(symbol,provider_symbol,exchange,sector,industry,company,source,updated) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(symbol,exchange) DO UPDATE SET provider_symbol=excluded.provider_symbol,sector=excluded.sector,industry=excluded.industry,company=excluded.company,source=excluded.source,updated=excluded.updated',rows)
        return {'status':'ok','rows_imported':len(rows),'nse_total':len(get_universe('NSE')),'bse_total':len(get_universe('BSE')),'note':'Imported symbols are now included in supported scanners. Yahoo Finance coverage for each ticker is not guaranteed.'}
    except HTTPException: raise
    except Exception as e: raise HTTPException(400,f'CSV import failed: {str(e)[:180]}')

@app.get('/api/fundamentals/trends/{symbol}')
def fundamental_trends(symbol: str):
    s,ps=resolve_symbol(symbol); t=yf.Ticker(ps)
    try: inc=t.income_stmt
    except Exception: inc=None
    try: cf=t.cashflow
    except Exception: cf=None
    def series(frame, aliases):
        if frame is None or getattr(frame,'empty',True): return []
        for alias in aliases:
            for idx in frame.index:
                if str(idx).lower().replace(' ','')==alias.lower().replace(' ',''):
                    out=[]
                    for col,val in frame.loc[idx].items():
                        v=safe_num(val)
                        if v is not None: out.append({'period':str(col)[:10],'value':v})
                    return out[:5]
        return []
    rev=series(inc,['Total Revenue','Operating Revenue'])
    ni=series(inc,['Net Income','Net Income Common Stockholders'])
    ocf=series(cf,['Operating Cash Flow','Cash Flow From Continuing Operating Activities'])
    def growth(a):
        if len(a)<2 or not a[-1]['value']: return None
        return safe_num((a[0]['value']/a[-1]['value']-1)*100)
    return {'symbol':s,'provider_symbol':ps,'provider':'Yahoo Finance via yfinance','retrieved_at_utc':datetime.now(timezone.utc).isoformat(),
      'annual_revenue':rev,'annual_net_income':ni,'annual_operating_cash_flow':ocf,
      'revenue_growth_first_vs_last_pct':growth(rev),'net_income_growth_first_vs_last_pct':growth(ni),
      'data_status':'Best-effort annual statement history; periods/availability vary and are not verified exchange filings.',
      'note':'Series are returned in provider order. Growth compares first and last returned annual observations; it is not a CAGR unless the periods are exactly annual and complete.'}

@app.get('/api/admin/backup')
def download_database_backup(x_marketpilot_admin: str = Header(default='', alias='X-MarketPilot-Admin')):
    expected=os.getenv('MARKETPILOT_ADMIN_TOKEN','')
    if not expected:
        raise HTTPException(503,'Set MARKETPILOT_ADMIN_TOKEN before using database backup.')
    if not hmac.compare_digest(x_marketpilot_admin,expected):
        raise HTTPException(401,'Invalid admin token')
    from fastapi.responses import FileResponse
    backup=BASE / 'marketpilot-backup.sqlite3'
    if backup.exists(): backup.unlink()
    with sqlite3.connect(DB) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    return FileResponse(str(backup), media_type='application/vnd.sqlite3', filename='marketpilot-backup.sqlite3')


@app.post('/api/admin/restore')
async def restore_database_backup(request: Request, x_marketpilot_admin: str = Header(default='', alias='X-MarketPilot-Admin')):
    expected=os.getenv('MARKETPILOT_ADMIN_TOKEN','')
    if not expected:
        raise HTTPException(503,'Set MARKETPILOT_ADMIN_TOKEN before using database restore.')
    if not hmac.compare_digest(x_marketpilot_admin,expected):
        raise HTTPException(401,'Invalid admin token')
    raw=await request.body()
    if len(raw)>50_000_000:
        raise HTTPException(413,'Database backup exceeds 50 MB limit')
    temp=DB.with_suffix('.restore.tmp')
    try:
        temp.write_bytes(raw)
        with sqlite3.connect(temp) as check:
            ok=check.execute('PRAGMA integrity_check').fetchone()[0]
            tables={r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'portfolio','monitor_alerts','securities','paper_trades'}
        if ok!='ok' or not required.issubset(tables):
            raise ValueError('Backup is not a valid MarketPilot database or is missing required tables')
        # Atomic replacement prevents partially-written database files.
        os.replace(temp,DB)
        return {'status':'restored','message':'Database restored. Restart the service if active requests report a database lock.'}
    except HTTPException:
        raise
    except Exception as e:
        try: temp.unlink(missing_ok=True)
        except Exception: pass
        raise HTTPException(400,f'Database restore failed: {str(e)[:160]}')


@app.get('/api/options/status')
def options_status():
    return {'available':False,'reason':'No verified live NSE/BSE option chain, OI stream, bid/ask depth or dependable IV/Greeks feed is available in this free build. Options signals are intentionally disabled rather than fabricated.'}

# --- Research tools added in v4: transparent discovery, news, backtesting and portfolio ---
@app.get('/api/discover')
def discover(exchange: str='NSE', limit: int=35, offset: int=0):
    """Ranks a curated liquid-stock universe for further research; not a multibagger prediction."""
    names=get_universe(exchange)
    if not names: raise HTTPException(400,'exchange must be NSE or BSE')
    rows=[]
    for sym, ps in names[max(0,offset):max(0,offset)+max(1,min(limit,60))]:
        try:
            df=history(ps,'1y','1d'); ind=indicators(df); close=df['Close'].astype(float)
            ret_3m=safe_num((close.iloc[-1]/close.iloc[-64]-1)*100) if len(close)>64 else None
            ret_6m=safe_num((close.iloc[-1]/close.iloc[-126]-1)*100) if len(close)>126 else None
            hi=safe_num(close.tail(252).max()); lo=safe_num(close.tail(252).min())
            vol_ratio=None
            if 'Volume' in df and len(df)>25:
                av=df['Volume'].tail(20).mean(); vol_ratio=safe_num(df['Volume'].iloc[-1]/av) if av and av>0 else None
            reasons=[]
            if ind['last'] and ind['ema50'] and ind['last']>ind['ema50']: reasons.append('Price above EMA50')
            if ind['ema20'] and ind['ema50'] and ind['ema20']>ind['ema50']: reasons.append('EMA20 above EMA50')
            if ret_6m is not None and ret_6m>15: reasons.append('Positive six-month momentum')
            if vol_ratio is not None and vol_ratio>1.5: reasons.append('Volume above 20-day average')
            if ind['rsi14'] is not None and ind['rsi14']>75: reasons.append('Elevated RSI; chase risk')
            rows.append({'symbol':sym,'provider_symbol':ps,'price':ind['last'],'score':ind['score'],'trend':ind['trend'],
              'return_3m_pct':ret_3m,'return_6m_pct':ret_6m,'volume_ratio':vol_ratio,'range_52w_low':lo,'range_52w_high':hi,
              'rsi14':ind['rsi14'],'reasons':reasons,'bar_timestamp':str(df.index[-1]),
              'classification':'Research candidate' if ind['score']>=60 and ret_6m is not None and ret_6m>0 else 'Monitor'})
        except Exception as e:
            rows.append({'symbol':sym,'provider_symbol':ps,'classification':'Data unavailable','error':str(e)[:100]})
    rows.sort(key=lambda x:x.get('score',-1),reverse=True)
    return {'exchange':exchange.upper(),'universe_scanned':len(rows),'total_universe':len(names),'offset':max(0,offset),'next_offset':(max(0,offset)+len(rows) if max(0,offset)+len(rows)<len(names) else None),'provider':'Yahoo Finance via yfinance',
      'data_status':'Historical public data; may be delayed, stale or incomplete','method':'Technical/momentum screening only. Not a prediction of multibagger returns.', 'results':rows}



# Curated peer groups are explicit and editable; companies are grouped by broad business sector.
SECTOR_GROUPS = {
 'Banking & Financials':['HDFCBANK','ICICIBANK','SBIN','AXISBANK','KOTAKBANK','BAJFINANCE','INDUSINDBK','FEDERALBNK','IDFCFIRSTB','BANDHANBNK','PFC','RECLTD','IRFC'],
 'Information Technology':['TCS','INFY','WIPRO','HCLTECH','TECHM','LTIM','MPHASIS','PERSISTENT'],
 'Pharma & Healthcare':['SUNPHARMA','DRREDDY','CIPLA','DIVISLAB','APOLLOHOSP','ZYDUSLIFE','TORNTPHARM'],
 'Automobiles':['MARUTI','TMPV','EICHERMOT','HEROMOTOCO','TVSMOTOR','BAJAJ-AUTO'],
 'Energy & Utilities':['RELIANCE','NTPC','POWERGRID','ONGC','COALINDIA','TATAPOWER'],
 'Metals & Mining':['TATASTEEL','JSWSTEEL','HINDALCO','ADANIENT'],
 'Consumer & Retail':['ITC','HINDUNILVR','ASIANPAINT','TITAN','TRENT','DMART','DABUR','MARICO','BRITANNIA','NESTLEIND','TATACONSUM','PIDILITIND'],
 'Industrials & Infrastructure':['LT','BEL','HAL','ABB','POLYCAB','HAVELLS','VOLTAS','ULTRACEMCO','GRASIM','ADANIPORTS','DLF','GODREJPROP','LODHA']
}

@app.get('/api/sectors')
def sector_performance(exchange: str='NSE'):
    """Broad sector momentum based on equal-weight average of available constituent returns."""
    if exchange.upper() not in ('NSE','BSE'): raise HTTPException(400,'exchange must be NSE or BSE')
    rows=[]
    for sector, symbols_in_sector in SECTOR_GROUPS.items():
        returns=[]; members=[]; errors=0
        for sym in symbols_in_sector:
            if exchange.upper()=='BSE':
                ps=BSE_WATCHLIST.get(sym)
                if not ps: continue
            else:
                ps=WATCHLIST.get(sym)
                if not ps:
                    # Explicit known Yahoo ticker for selected aliases
                    ps={'TMPV':'TMPV.NS','BAJAJ-AUTO':'BAJAJ-AUTO.NS'}.get(sym)
                if not ps: continue
            try:
                df=history(ps,'6mo','1d'); c=df['Close'].astype(float)
                r3=safe_num((c.iloc[-1]/c.iloc[-64]-1)*100) if len(c)>64 else None
                r6=safe_num((c.iloc[-1]/c.iloc[-126]-1)*100) if len(c)>126 else None
                if r3 is not None and r6 is not None:
                    returns.append((r3,r6)); members.append(sym)
            except Exception: errors+=1
        rows.append({'sector':sector,'constituents_available':len(members),'constituents_expected':len(symbols_in_sector),
          'return_3m_pct':safe_num(sum(x[0] for x in returns)/len(returns)) if returns else None,
          'return_6m_pct':safe_num(sum(x[1] for x in returns)/len(returns)) if returns else None,
          'members':members,'unavailable_count':errors})
    rows.sort(key=lambda x: (x['return_3m_pct'] is not None, x['return_3m_pct'] or -999), reverse=True)
    return {'exchange':exchange.upper(),'method':'Equal-weight average of available constituent 3M/6M price returns; not an official index or total-return sector benchmark.',
      'provider':'Yahoo Finance via yfinance','data_status':'Historical public data; coverage varies','sectors':rows}

@app.get('/api/peer-compare/{symbol}')
def peer_compare(symbol: str, limit: int=8):
    """Compare available public metrics with curated same-sector peers; no synthetic peer data."""
    s,ps=resolve_symbol(symbol)
    try: target=deep_fundamentals(ps)
    except Exception as e: raise HTTPException(502,f'Fundamentals unavailable: {str(e)[:120]}')
    m=target['metrics']; sector=m.get('sector')
    curated_sector=next((name for name,syms in SECTOR_GROUPS.items() if s in syms or ps.replace('.NS','').replace('.BO','') in syms),None)
    peer_symbols=SECTOR_GROUPS.get(curated_sector,[])
    rows=[{'symbol':s,'company':m.get('company'),'is_target':True,'metrics':{k:m.get(k) for k in ('market_cap','trailing_pe','price_to_book','roe_pct','revenue_growth_yoy_pct','net_income_growth_yoy_pct','debt_to_equity','profit_margin_pct')},'coverage_pct':target.get('coverage_pct')}]
    for peer in peer_symbols:
        if peer==s: continue
        peer_ps=WATCHLIST.get(peer)
        if not peer_ps: continue
        try:
            pf=deep_fundamentals(peer_ps); pm=pf['metrics']
            rows.append({'symbol':peer,'company':pm.get('company'),'is_target':False,'metrics':{k:pm.get(k) for k in ('market_cap','trailing_pe','price_to_book','roe_pct','revenue_growth_yoy_pct','net_income_growth_yoy_pct','debt_to_equity','profit_margin_pct')},'coverage_pct':pf.get('coverage_pct')})
        except Exception: continue
        if len(rows)>=max(2,min(limit,10)): break
    fields=('trailing_pe','price_to_book','roe_pct','revenue_growth_yoy_pct','net_income_growth_yoy_pct','debt_to_equity','profit_margin_pct')
    medians={}
    for field in fields:
        vals=sorted(float(r['metrics'][field]) for r in rows if r['metrics'].get(field) is not None)
        if vals:
            n=len(vals); medians[field]=safe_num(vals[n//2] if n%2 else (vals[n//2-1]+vals[n//2])/2)
        else: medians[field]=None
    return {'symbol':s,'provider_symbol':ps,'provider':'Yahoo Finance via yfinance','provider_sector':sector,'curated_peer_group':curated_sector,
      'data_status':'Best-effort public company data; peer membership is curated and fields may be missing or stale.',
      'method':'Peer medians are calculated only from non-missing values returned in this response. Different accounting periods/definitions may reduce comparability.',
      'peer_medians':medians,'results':rows}


@app.get('/api/news/{symbol}')
def company_news(symbol: str):
    s,ps=resolve_symbol(symbol)
    # Public Google News RSS search feed; availability and coverage are not guaranteed.
    query=urllib.parse.quote(f'"{s}" stock India company')
    url=f'https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en'
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'MarketPilot research dashboard/1.0'})
        with urllib.request.urlopen(req,timeout=8) as response: raw=response.read(1_000_000)
        root=ET.fromstring(raw); items=[]
        for item in root.findall('.//item')[:12]:
            items.append({'title':item.findtext('title'),'link':item.findtext('link'),'published':item.findtext('pubDate'),
                          'source':item.findtext('source')})
        return {'symbol':s,'provider':'Google News RSS','data_status':'Headlines are third-party links; verify original company/exchange announcement.', 'items':items}
    except Exception as e:
        return {'symbol':s,'provider':'Google News RSS','data_status':'News feed unavailable','items':[],'error':str(e)[:120]}

@app.get('/api/backtest/{symbol}')
def backtest(symbol: str, fast: int=20, slow: int=50, period: str='5y', fee_bps: float=10):
    if fast<2 or slow<=fast or slow>250: raise HTTPException(400,'Use fast >= 2 and slow > fast (max 250).')
    if fee_bps<0 or fee_bps>200: raise HTTPException(400,'fee_bps must be between 0 and 200.')
    s,ps=resolve_symbol(symbol); df=history(ps,period,'1d'); close=df['Close'].astype(float).dropna()
    if len(close)<slow+5: raise HTTPException(422,'Not enough daily history for these moving-average windows.')
    f=close.rolling(fast).mean(); sl=close.rolling(slow).mean()
    # Signal at close, position applied to next bar to avoid look-ahead.
    signal=(f>sl).astype(int).shift(1).fillna(0)
    daily=close.pct_change().fillna(0); turnover=signal.diff().abs().fillna(signal).clip(upper=1)
    cost=fee_bps/10000
    strat=signal*daily-turnover*cost
    equity=(1+strat).cumprod(); bh=(1+daily).cumprod()
    peak=equity.cummax(); dd=equity/peak-1
    total=(equity.iloc[-1]-1)*100; bhret=(bh.iloc[-1]-1)*100
    years=max((close.index[-1]-close.index[0]).days/365.25,0.1)
    cagr=(equity.iloc[-1]**(1/years)-1)*100 if equity.iloc[-1]>0 else -100
    trades=int((turnover>0).sum()); vol=strat.std(); sharpe=(strat.mean()/vol*math.sqrt(252)) if vol and vol>0 else None
    return {'symbol':s,'provider_symbol':ps,'strategy':f'SMA {fast}/{slow} crossover','period':period,'bars':len(close),
      'start':str(close.index[0]),'end':str(close.index[-1]),'strategy_return_pct':safe_num(total),
      'buy_hold_return_pct':safe_num(bhret),'cagr_pct':safe_num(cagr),'max_drawdown_pct':safe_num(dd.min()*100),
      'sharpe_approx':safe_num(sharpe),'signal_changes':trades,'fee_per_side_bps':fee_bps,
      'data_status':'Historical daily public data; not exchange-certified. Approximate costs; excludes taxes, spread, slippage and corporate-action edge cases.',
      'warning':'Illustrative backtest, not a forecast. Survivorship bias and data quality limitations apply.'}


@app.get('/api/market-pulse')
def market_pulse(exchange: str='NSE', sample: int=24):
    """Benchmark regime plus sampled constituent breadth; all values from available daily candles."""
    if exchange.upper() not in ('NSE','BSE'): raise HTTPException(400,'exchange must be NSE or BSE')
    names=get_universe(exchange.upper())[:max(5,min(sample,60))]
    advances=declines=unchanged=0; rows=[]; unavailable=0
    for sym,ps in names:
        try:
            df=history(ps,'3mo','1d'); c=df['Close'].astype(float)
            if len(c)<2: unavailable+=1; continue
            pct=safe_num((c.iloc[-1]/c.iloc[-2]-1)*100)
            if pct is None: unavailable+=1; continue
            advances += pct>0; declines += pct<0; unchanged += pct==0
            rows.append({'symbol':sym,'change_pct':pct})
        except Exception: unavailable+=1
    regime=get_market_regime()
    total=len(rows)
    return {'exchange':exchange.upper(),'sampled':len(names),'available':total,'unavailable':unavailable,
      'advances':advances,'declines':declines,'unchanged':unchanged,
      'advance_decline_ratio':safe_num(advances/declines) if declines else (None if not advances else 'infinite'),
      'breadth_pct':safe_num(advances/total*100) if total else None,
      'benchmark':regime,'leaders':sorted(rows,key=lambda x:x['change_pct'],reverse=True)[:5],
      'laggards':sorted(rows,key=lambda x:x['change_pct'])[:5],
      'data_status':'Sampled constituent breadth from public daily historical candles; not full exchange breadth or live market internals.'}

@app.get('/api/events/{symbol}')
def company_events(symbol: str):
    s,ps=resolve_symbol(symbol); events=[]; notes=[]
    try:
        cal=yf.Ticker(ps).calendar
        if isinstance(cal,pd.DataFrame):
            for col in cal.columns:
                for idx,val in cal[col].items():
                    if pd.notna(val): events.append({'event':str(idx),'date':str(val),'source':'Yahoo Finance calendar'})
        elif isinstance(cal,dict):
            for k,v in cal.items():
                vals=v if isinstance(v,(list,tuple,pd.Series)) else [v]
                for val in vals:
                    if val is not None: events.append({'event':str(k),'date':str(val),'source':'Yahoo Finance calendar'})
    except Exception as e: notes.append('Provider calendar unavailable: '+str(e)[:100])
    try:
        t=yf.Ticker(ps)
        dates=t.get_earnings_dates(limit=8)
        if dates is not None and not dates.empty:
            for idx,row in dates.iterrows():
                events.append({'event':'Earnings date (provider estimate/report)','date':str(idx),'source':'Yahoo Finance earnings calendar'})
    except Exception: pass
    # Deduplicate exact event/date pairs
    seen=set(); clean=[]
    for e in events:
        k=(e['event'],e['date'])
        if k not in seen: seen.add(k); clean.append(e)
    return {'symbol':s,'events':clean[:20],'coverage':'Partial provider calendar only. Exchange filings and corporate actions must be checked separately.',
      'status':'Events found' if clean else 'No verified event dates returned','notes':notes,
      'warning':'An empty calendar does not mean there are no upcoming results, board meetings, dividends or corporate actions.'}

@app.get('/api/portfolio/analytics')
def portfolio_analytics():
    data=get_portfolio(); positions=data.get('positions',[]); invested=data.get('invested_cost',0) or 0
    valid=[x for x in positions if x.get('market_value') is not None]
    total=sum(x['market_value'] for x in valid)
    allocation=[]
    for x in valid:
        allocation.append({'symbol':x['symbol'],'market_value':x['market_value'],
          'weight_pct':safe_num(x['market_value']/total*100) if total else None,
          'cost_weight_pct':safe_num(x['quantity']*x['avg_price']/invested*100) if invested else None})
    allocation.sort(key=lambda x:x['weight_pct'] or 0,reverse=True)
    largest=allocation[0] if allocation else None
    return {'positions_count':len(positions),'priced_positions':len(valid),'invested_cost':invested,'market_value':safe_num(total),
      'largest_position':largest,'top_three_weight_pct':safe_num(sum(x['weight_pct'] or 0 for x in allocation[:3])),
      'concentration_flag':'HIGH' if largest and largest['weight_pct']>35 else ('MODERATE' if largest and largest['weight_pct']>20 else 'LOW / NOT ASSESSED'),
      'allocation':allocation,'data_status':data.get('data_status'),
      'method':'Position concentration only. No covariance-based portfolio volatility is claimed; holdings may have correlated risks.'}

@app.get('/api/research-brief/{symbol}')
def research_brief(symbol: str, horizon: str='medium'):
    if horizon not in ('intraday','short','medium','long'): raise HTTPException(400,'Invalid horizon')
    s,ps=resolve_symbol(symbol)
    a=build_analysis(s,ps,horizon)
    try: deep=deep_fundamentals(ps)
    except Exception: deep={'metrics':{},'risk_flags':['Detailed financial statements unavailable'],'coverage_pct':0}
    try: news=company_news(s)
    except Exception: news={'items':[],'data_status':'Unavailable'}
    try: events=company_events(s)
    except Exception: events={'events':[],'status':'Unavailable','warning':'Check official filings'}
    try: annual=fundamental_trends(s)
    except Exception: annual={'annual_revenue':[],'annual_net_income':[],'annual_operating_cash_flow':[],'data_status':'Unavailable'}
    d=a.get('decision') or {}; fm=deep.get('metrics') or {}; red_flags=list(deep.get('research_flags') or [])
    if fm.get('debt_to_equity') is not None and fm.get('debt_to_equity')>100: red_flags.append('Red-team challenge: elevated leverage may amplify a downturn')
    if fm.get('operating_cash_flow') is not None and fm.get('operating_cash_flow')<0: red_flags.append('Red-team challenge: reported profit may not be converting into operating cash')
    if fm.get('trailing_pe') is not None and fm.get('trailing_pe')>60: red_flags.append('Red-team challenge: valuation may already discount aggressive growth')
    if fm.get('promoter_pledge_pct') is None: red_flags.append('Red-team challenge: promoter pledge status is not verified by this data provider')
    return {'symbol':s,'provider_symbol':ps,'horizon':horizon,'analysis':a,'financials':deep,'annual_trends':annual,
      'news':news,'events':events,'research_conclusion':{'verdict':d.get('verdict'),'action':d.get('action'),
      'score':d.get('composite_score'),'score_is_probability':False,'blockers':d.get('blockers',[]),
      'key_reasons':d.get('reasons',[])[:8]},
      'research_committee':{'business_quality':'Review multi-year revenue, profit, ROE and cash conversion; missing values remain unscored.',
        'financial_forensics':'Check debt, cash flow, working capital and earnings quality using available statements.',
        'valuation':'Review P/E and P/B as context only; peer and intrinsic-value work still requires verified sector data.',
        'technical_timing':'Use the multi-factor entry verdict, trend and volatility levels in the report.',
        'news_and_events':'Review returned headlines and calendar items, then verify material events in exchange filings.',
        'independent_bear_case':red_flags or ['No rule-based red flags detected in available fields; this is not proof that risks are absent.']},
      'research_checklist':['Read the latest 5 annual reports and quarterly results where available','Verify valuation against listed peers and historical range',
        'Check promoter holding, pledging, related-party disclosures and auditor remarks in official filings',
        'Review debt maturities, cash conversion, customer concentration and capital allocation','Check corporate actions, litigation, regulatory notices and material announcements'],
      'disclosure':'This is a rule-based research orchestration, not a generative AI model. It does not read every filing or verify every claim. No LLM API is configured in this free build. Confirm primary filings and data timestamps before acting.'}

@app.get('/api/assistant/{symbol}')
def research_assistant(symbol: str, question: str='Should I buy now?', horizon: str='medium'):
    """Evidence-grounded guided research response; intentionally not represented as an LLM."""
    q=question.strip()[:240]
    brief=research_brief(symbol,horizon)
    a=brief['analysis']; d=a.get('decision') or {}; ind=a.get('indicators') or {}; f=brief['financials'].get('metrics') or {}
    terms=q.lower(); bullets=[]
    if any(x in terms for x in ['buy','enter','right now','entry']):
        bullets=[d.get('action','No entry conclusion available.'), 'Current verdict: '+str(d.get('verdict','Unavailable')),
          'Data freshness: '+str((d.get('metrics') or {}).get('data_freshness','Unknown')),
          'Next-session risk: '+str(d.get('next_session_risk','Unknown'))]
    elif any(x in terms for x in ['risk','fall','down','tomorrow','overnight']):
        bullets=[d.get('next_session_risk_note','Risk assessment unavailable.'),
          'ATR as % of price: '+str((d.get('metrics') or {}).get('atr_pct','Unavailable')),
          'Price extension vs EMA20: '+str((d.get('metrics') or {}).get('extension_above_ema20_pct','Unavailable')),
          'Upcoming event dates returned: '+str(len(brief.get('events',{}).get('events',[])))]
    elif any(x in terms for x in ['fundamental','business','quality','growth','debt']):
        bullets=['Revenue growth YoY: '+str(f.get('revenue_growth_yoy_pct','Unavailable')),
          'Net income growth YoY: '+str(f.get('net_income_growth_yoy_pct','Unavailable')),
          'ROE: '+str(f.get('roe_pct','Unavailable')),
          'Debt/equity: '+str(f.get('debt_to_equity','Unavailable')),
          'Coverage: '+str(brief['financials'].get('coverage_pct','Unavailable'))+'%']
    elif any(x in terms for x in ['valuation','expensive','cheap','pe']):
        bullets=['Trailing P/E: '+str(f.get('trailing_pe','Unavailable')),
          'Price/book: '+str(f.get('price_to_book','Unavailable')),
          'Peer comparison is available separately; the built-in valuation score is not peer-adjusted.']
    else:
        bullets=['Price: '+str(a.get('price'))+' INR; bar: '+str(a.get('bar_timestamp')),
          'Trend: '+str(ind.get('trend'))+'; RSI14: '+str(ind.get('rsi14')),
          'Verdict: '+str(d.get('verdict')),
          'Read the full research brief, peer comparison and official company filings before deciding.']
    return {'symbol':brief['symbol'],'question':q,'horizon':horizon,'answer':bullets,
      'evidence':{'provider':a.get('provider'),'bar_timestamp':a.get('bar_timestamp'),'data_status':a.get('data_status'),
        'decision_score':d.get('composite_score'),'score_is_probability':False},
      'limitations':'Guided, rule-based research helper, not a generative AI model or personalised financial adviser. It only summarises retrieved data and does not know all market news.'}

@app.get('/api/backtest/validation/{symbol}')
def backtest_validation(symbol: str, fast: int=20, slow: int=50, period: str='5y', fee_bps: float=15):
    if fast<2 or slow<=fast or slow>250: raise HTTPException(400,'Use fast >= 2 and slow > fast (max 250).')
    s,ps=resolve_symbol(symbol); df=history(ps,period,'1d'); close=df['Close'].astype(float).dropna()
    if len(close)<slow+30: raise HTTPException(422,'Not enough history for validation.')
    f=close.rolling(fast).mean(); sl=close.rolling(slow).mean(); pos=(f>sl).astype(int).shift(1).fillna(0)
    ret=close.pct_change().fillna(0); turnover=pos.diff().abs().fillna(pos).clip(upper=1)
    strat=pos*ret-turnover*(fee_bps/10000)
    # Closed position episodes, approximate round-trip returns from strategy daily series.
    changes=pos.diff().fillna(pos); entries=list(pos.index[(changes>0)]); exits=list(pos.index[(changes<0)])
    trades=[]; j=0
    for ent in entries:
        ex=next((x for x in exits if x>ent),None)
        if ex is None: continue
        chunk=strat.loc[ent:ex]
        tr=float((1+chunk).prod()-1); trades.append(tr)
    wins=[x for x in trades if x>0]; losses=[x for x in trades if x<=0]
    gross_win=sum(wins); gross_loss=abs(sum(losses)); pf=safe_num(gross_win/gross_loss) if gross_loss else (None if not gross_win else 'infinite')
    eq=(1+strat).cumprod(); dd=eq/eq.cummax()-1
    cut=max(slow+10,int(len(close)*.7)); train=strat.iloc[:cut]; test=strat.iloc[cut:]
    def stats(x):
        if x.empty:return {'return_pct':None,'max_drawdown_pct':None,'sharpe_approx':None}
        e=(1+x).cumprod(); v=x.std(); return {'return_pct':safe_num((e.iloc[-1]-1)*100),
          'max_drawdown_pct':safe_num((e/e.cummax()-1).min()*100),
          'sharpe_approx':safe_num(x.mean()/v*math.sqrt(252)) if v and v>0 else None}
    return {'symbol':s,'strategy':f'SMA {fast}/{slow}','period':period,'bars':len(close),'trade_episodes':len(trades),
      'win_rate_pct':safe_num(len(wins)/len(trades)*100) if trades else None,
      'average_trade_pct':safe_num(sum(trades)/len(trades)*100) if trades else None,
      'profit_factor':pf,'full_period':stats(strat),'in_sample_70pct':stats(train),'out_of_sample_30pct':stats(test),
      'buy_hold_return_pct':safe_num(((close.iloc[-1]/close.iloc[0])-1)*100),
      'fee_per_side_bps':fee_bps,'data_status':'Historical daily provider data; not exchange-certified.',
      'warning':'Exploratory split, not walk-forward proof. Trade episode return is approximate, open positions are excluded, and taxes, spread, slippage, liquidity, corporate actions and survivorship bias are not fully modelled. Do not infer future win probability.'}

@app.get('/api/watchlist')
def get_research_watchlist():
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row; rows=c.execute('SELECT * FROM research_watchlist ORDER BY added DESC').fetchall()
    return {'items':[dict(x) for x in rows]}

class WatchItem(BaseModel):
    symbol: str
    thesis: str=''
    review_date: str|None=None

@app.post('/api/watchlist')
def add_research_watchlist(item: WatchItem):
    s,_=resolve_symbol(item.symbol)
    with sqlite3.connect(DB) as c:
        c.execute('INSERT INTO research_watchlist(symbol,thesis,added,review_date) VALUES(?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET thesis=excluded.thesis,review_date=excluded.review_date',
          (s,item.thesis[:1000],datetime.now(timezone.utc).isoformat(),item.review_date))
    return {'status':'saved','symbol':s}

@app.delete('/api/watchlist/{symbol}')
def delete_research_watchlist(symbol: str):
    s,_=resolve_symbol(symbol)
    with sqlite3.connect(DB) as c: cur=c.execute('DELETE FROM research_watchlist WHERE symbol=?',(s,))
    if not cur.rowcount: raise HTTPException(404,'Watchlist item not found')
    return {'status':'deleted'}


class PortfolioItem(BaseModel):
    symbol: str
    quantity: float=Field(gt=0)
    avg_price: float=Field(gt=0)

@app.get('/api/portfolio')
def get_portfolio():
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row; rows=c.execute('SELECT * FROM portfolio ORDER BY symbol').fetchall()
    items=[]; invested=0; market=0
    for row in rows:
        d=dict(row); invested+=d['quantity']*d['avg_price']
        try:
            q=quote(d['symbol']); price=q['price']; value=price*d['quantity']; pnl=value-d['quantity']*d['avg_price']; market+=value
            d.update({'last_price':price,'market_value':round(value,2),'pnl':round(pnl,2),'change_pct':safe_num(pnl/(d['quantity']*d['avg_price'])*100)})
        except Exception: d.update({'last_price':None,'market_value':None,'pnl':None,'change_pct':None})
        items.append(d)
    return {'capital_reference':50000,'invested_cost':round(invested,2),'market_value':round(market,2),'unrealized_pnl':round(market-invested,2) if all(x['last_price'] is not None for x in items) else None,'positions':items,
      'data_status':'Prices are public provider values; may be delayed or unavailable.'}

@app.post('/api/portfolio')
def add_portfolio(item: PortfolioItem):
    s,_=resolve_symbol(item.symbol)
    with sqlite3.connect(DB) as c:
        c.execute('INSERT INTO portfolio(symbol,quantity,avg_price,added) VALUES(?,?,?,?) ON CONFLICT(symbol) DO UPDATE SET quantity=excluded.quantity,avg_price=excluded.avg_price,added=excluded.added',
                  (s,item.quantity,item.avg_price,datetime.now(timezone.utc).isoformat()))
    return {'status':'saved','message':'Portfolio holding saved locally.'}

@app.delete('/api/portfolio/{symbol}')
def delete_portfolio(symbol: str):
    s,_=resolve_symbol(symbol)
    with sqlite3.connect(DB) as c: cur=c.execute('DELETE FROM portfolio WHERE symbol=?',(s,))
    if not cur.rowcount: raise HTTPException(404,'Holding not found')
    return {'status':'deleted'}

class PaperTrade(BaseModel):
    symbol: str
    side: str='BUY'
    horizon: str='short'
    entry: float=Field(gt=0)
    stop: float=Field(gt=0)
    target: float=Field(gt=0)
    quantity: int=Field(gt=0)

@app.post('/api/paper-trades')
def add_trade(t: PaperTrade):
    s,_=resolve_symbol(t.symbol)
    if t.side not in ('BUY','SELL'): raise HTTPException(400,'side must be BUY or SELL')
    if t.horizon not in ('intraday','short','medium','long'): raise HTTPException(400,'Invalid horizon')
    if t.side=='BUY' and not (t.stop<t.entry<t.target): raise HTTPException(400,'For BUY: stop < entry < target')
    if t.side=='SELL' and not (t.target<t.entry<t.stop): raise HTTPException(400,'For SELL: target < entry < stop')
    with sqlite3.connect(DB) as c:
        cur=c.execute('INSERT INTO paper_trades(symbol,side,horizon,entry,stop,target,quantity,created) VALUES(?,?,?,?,?,?,?,?)',(s,t.side,t.horizon,t.entry,t.stop,t.target,t.quantity,datetime.now(timezone.utc).isoformat()))
        tid=cur.lastrowid
    return {'status':'saved','id':tid,'message':'Paper trade recorded. No broker order was placed.'}

@app.get('/api/paper-trades')
def list_trades():
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row; rows=c.execute('SELECT * FROM paper_trades ORDER BY id DESC').fetchall()
    return {'trades':[dict(r) for r in rows]}

class CloseTrade(BaseModel):
    exit_price: float=Field(gt=0)

@app.post('/api/paper-trades/{trade_id}/close')
def close_trade(trade_id: int, x: CloseTrade):
    with sqlite3.connect(DB) as c:
        c.row_factory=sqlite3.Row; row=c.execute('SELECT * FROM paper_trades WHERE id=?',(trade_id,)).fetchone()
        if not row: raise HTTPException(404,'Paper trade not found')
        if row['status']!='OPEN': raise HTTPException(400,'Trade is already closed')
        c.execute("UPDATE paper_trades SET status='CLOSED',exit_price=?,closed=? WHERE id=?",(x.exit_price,datetime.now(timezone.utc).isoformat(),trade_id))
    pnl=(x.exit_price-row['entry'])*row['quantity']*(1 if row['side']=='BUY' else -1)
    return {'status':'closed','realized_pnl':round(pnl,2),'message':'Paper trade closed. No broker order was placed.'}

@app.get('/api/paper-trades/summary')
def trade_summary():
    with sqlite3.connect(DB) as c:
        rows=c.execute("SELECT side,entry,exit_price,quantity FROM paper_trades WHERE status='CLOSED'").fetchall()
        opened=c.execute("SELECT COUNT(*) FROM paper_trades WHERE status='OPEN'").fetchone()[0]
    pnl=sum((r[2]-r[1])*r[3]*(1 if r[0]=='BUY' else -1) for r in rows)
    return {'open_trades':opened,'closed_trades':len(rows),'realized_pnl':round(pnl,2),'paper_capital':50000}
