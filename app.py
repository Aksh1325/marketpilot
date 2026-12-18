from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from pathlib import Path
from datetime import datetime, timezone
import sqlite3, time, math, re
import pandas as pd
import yfinance as yf

BASE = Path(__file__).parent
DB = BASE / 'marketpilot.db'
app = FastAPI(title='MarketPilot', version='3.0.0')
app.mount('/static', StaticFiles(directory=BASE), name='static')

WATCHLIST = {
 'RELIANCE':'RELIANCE.NS','TCS':'TCS.NS','HDFCBANK':'HDFCBANK.NS','INFY':'INFY.NS',
 'ICICIBANK':'ICICIBANK.NS','SBIN':'SBIN.NS','ITC':'ITC.NS','BHARTIARTL':'BHARTIARTL.NS',
 'LT':'LT.NS','AXISBANK':'AXISBANK.NS','KOTAKBANK':'KOTAKBANK.NS','BAJFINANCE':'BAJFINANCE.NS',
 'MARUTI':'MARUTI.NS','SUNPHARMA':'SUNPHARMA.NS','TATAMOTORS':'TMPV.NS','TATASTEEL':'TATASTEEL.NS',
 'ADANIENT':'ADANIENT.NS','WIPRO':'WIPRO.NS','HINDUNILVR':'HINDUNILVR.NS','ASIANPAINT':'ASIANPAINT.NS',
 'NIFTY':'^NSEI','BANKNIFTY':'^NSEBANK','SENSEX':'^BSESN'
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
        c.execute('''CREATE TABLE IF NOT EXISTS paper_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT, symbol TEXT NOT NULL, side TEXT NOT NULL,
            horizon TEXT NOT NULL, entry REAL NOT NULL, stop REAL NOT NULL, target REAL NOT NULL,
            quantity INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'OPEN', created TEXT NOT NULL,
            exit_price REAL, closed TEXT)''')
init_db()


def resolve_symbol(raw: str):
    s = re.sub(r'\s+', '', raw.upper())
    if not s or len(s) > 30 or not re.fullmatch(r'[A-Z0-9^._-]+', s):
        raise HTTPException(400, 'Enter a valid ticker, e.g. RELIANCE, RELIANCE.NS or TCS.BO')
    if s in WATCHLIST: return s, WATCHLIST[s]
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
    return {'status':'ok','app':'MarketPilot','version':'3.0.0','data_provider':'Yahoo Finance via yfinance','data_realtime':'not guaranteed','zerodha':'not connected','order_execution':'disabled','options_chain':'not available from this free adapter'}

@app.get('/api/symbols')
def symbols(): return {'symbols':[{'symbol':k,'provider_symbol':v,'exchange':'NSE' if v.endswith('.NS') else 'INDEX'} for k,v in WATCHLIST.items()] + [{'symbol':k,'provider_symbol':v,'exchange':'BSE'} for k,v in BSE_WATCHLIST.items()]}

@app.get('/api/search/{query}')
def search(query: str, exchange: str='NSE'):
    q=query.strip().upper()
    chosen = BSE_WATCHLIST if exchange.upper()=='BSE' else WATCHLIST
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
    names=list(WATCHLIST.items()) if exchange.upper()=='NSE' else list(BSE_WATCHLIST.items()) if exchange.upper()=='BSE' else []
    if not names: raise HTTPException(400,'exchange must be NSE or BSE')
    out=[]
    for s,ps in names:
        try:
            df=history(ps,'6mo','1d'); ind=indicators(df)
            out.append({'symbol':s,'provider_symbol':ps,'price':ind['last'],'change_pct':ind['change_pct'],'score':ind['score'],'trend':ind['trend'],'rsi14':ind['rsi14']})
        except Exception: continue
    return {'exchange':exchange.upper(),'provider':'Yahoo Finance via yfinance','data_status':'Public/delayed not guaranteed','results':sorted(out,key=lambda x:x['score'],reverse=True)}

@app.get('/api/options/status')
def options_status():
    return {'available':False,'reason':'No verified live NSE/BSE option chain, OI stream, bid/ask depth or dependable IV/Greeks feed is available in this free build. Options signals are intentionally disabled rather than fabricated.'}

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
