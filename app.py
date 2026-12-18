from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import JSONResponse
import base64
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pathlib import Path
from datetime import datetime, timezone
import sqlite3, time, math, re, os, hmac, csv, io, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
import pandas as pd
import yfinance as yf

BASE = Path(__file__).parent
DB = Path(os.getenv('MARKETPILOT_DB_PATH', str(BASE / 'marketpilot.db')))
DB.parent.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='MarketPilot', version='8.0.0', docs_url=None, redoc_url=None, openapi_url=None)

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
        c.execute('''CREATE TABLE IF NOT EXISTS paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, side TEXT NOT NULL,
            horizon TEXT NOT NULL, entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL,
            quantity INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN', created TEXT NOT NULL,
            exit_price REAL, closed TEXT)''')
init_db()


@app.middleware('http')
async def protect_private_dashboard(request: Request, call_next):
    # Health checks and the scheduled monitor have their own narrow authentication paths.
    path = request.url.path
    if path not in ('/api/health', '/api/monitor/run'):
        expected = os.getenv('MARKETPILOT_ACCESS_PASSWORD', '')
        # Fail closed on Render if the owner has not configured dashboard access.
        if not expected and (os.getenv('RENDER') or os.getenv('RENDER_EXTERNAL_URL')):
            return JSONResponse({'detail': 'Dashboard access is not configured. Set MARKETPILOT_ACCESS_PASSWORD in Render environment variables.'}, status_code=503)
        if expected:
            auth = request.headers.get('authorization', '')
            supplied_user, supplied_pass = '', ''
            try:
                scheme, encoded = auth.split(' ', 1)
                if scheme.lower() == 'basic':
                    decoded = base64.b64decode(encoded, validate=True).decode('utf-8')
                    supplied_user, supplied_pass = decoded.split(':', 1)
            except Exception:
                pass
            username = os.getenv('MARKETPILOT_ACCESS_USERNAME', 'marketpilot')
            user_ok = hmac.compare_digest(supplied_user, username)
            pass_ok = hmac.compare_digest(supplied_pass, expected)
            if not (user_ok and pass_ok):
                return JSONResponse({'detail': 'Authentication required'}, status_code=401, headers={'WWW-Authenticate': 'Basic realm=MarketPilot'})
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
    df=history(provider_symbol,period,interval); ind=indicators(df); score=ind['score']; fund=fundamentals(provider_symbol) if horizon in ('medium','long') else {}
    verdict='WAIT'
    if score>=70: verdict='BULLISH SETUP'
    elif score<=30: verdict='BEARISH / AVOID'
    # Fundamentals are reported separately and never fabricate unavailable ratios.
    reasons=[]
    reasons.append('Price is above EMA20' if ind['last'] and ind['ema20'] and ind['last']>ind['ema20'] else 'Price is below EMA20')
    reasons.append('EMA20 is above EMA50' if ind['ema20'] and ind['ema50'] and ind['ema20']>ind['ema50'] else 'EMA20 is below EMA50')
    reasons.append('MACD is above its signal' if ind['macd'] is not None and ind['macd_signal'] is not None and ind['macd']>ind['macd_signal'] else 'MACD is below its signal')
    if ind['rsi14'] is not None: reasons.append(f"RSI(14) is {ind['rsi14']:.1f}")
    chart=[]
    for ix,row in df.tail(180).iterrows():
        chart.append({'date':str(ix),'close':safe_num(row['Close']),'volume':safe_num(row['Volume']) if 'Volume' in row else None})
    latest=df.index[-1]
    return {'symbol':symbol,'provider_symbol':provider_symbol,'horizon':horizon,'horizon_label':label,'currency':'INR','price':ind['last'],
      'bar_timestamp':str(latest),'interval':interval,'provider':'Yahoo Finance via yfinance','data_status':'PUBLIC DATA — DELAY/AVAILABILITY NOT GUARANTEED',
      'indicators':ind,'verdict':verdict,'score_explanation':'Rule-based technical alignment score; not a probability or proven win rate.',
      'reasons':reasons,'levels':price_levels(ind,horizon),'fundamentals':fund,'chart':chart,
      'fundamental_note':'Yahoo Finance company information may be incomplete or stale. Verify filings and valuation independently.'}


@app.get('/')
def home(): return FileResponse(BASE/'index.html')

@app.get('/api/health')
def health():
    return {'status':'ok','app':'MarketPilot','version':'8.0.0','data_provider':'Yahoo Finance via yfinance','data_realtime':'not guaranteed','dashboard_auth':'configured' if os.getenv('MARKETPILOT_ACCESS_PASSWORD') else 'not configured (local development only)','database':'SQLite at configured path','zerodha':'not connected','order_execution':'disabled','options_chain':'not available from this free adapter'}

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
