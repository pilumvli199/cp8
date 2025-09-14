# main.py - Phase 4 Binance Pro Bot (Advanced Features)
import os, asyncio, aiohttp, time
from datetime import datetime
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

# Config
SYMBOLS = [
    "BTCUSDT","ETHUSDT","SOLUSDT","XRPUSDT","AAVEUSDT",
    "TRXUSDT","DOGEUSDT","BNBUSDT","ADAUSDT","LTCUSDT","LINKUSDT"
]
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", 1800))  # 30 mins
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL","gpt-4o-mini")

client = OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None

# Binance endpoints
TICKER_URL = "https://api.binance.com/api/v3/ticker/24hr?symbol={symbol}"
CANDLE_URL = "https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit=50"
OI_URL = "https://fapi.binance.com/fapi/v1/openInterest?symbol={symbol}"
LONGSHORT_URL = "https://fapi.binance.com/futures/data/globalLongShortAccountRatio?symbol={symbol}&period=30m&limit=1"

# Telegram send
async def send_telegram(session, text):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[ERROR] Telegram vars missing")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode":"Markdown"}
    async with session.post(url,json=payload) as resp:
        if resp.status != 200:
            print("[ERROR] Telegram send failed", await resp.text())

# Fetch helpers
async def fetch_json(session,url):
    try:
        async with session.get(url, timeout=15) as r:
            if r.status != 200:
                return None
            return await r.json()
    except:
        return None

async def fetch_data(session,symbol):
    ticker = await fetch_json(session,TICKER_URL.format(symbol=symbol))
    candles_30m = await fetch_json(session,CANDLE_URL.format(symbol=symbol,interval="30m"))
    candles_1h = await fetch_json(session,CANDLE_URL.format(symbol=symbol,interval="1h"))
    candles_4h = await fetch_json(session,CANDLE_URL.format(symbol=symbol,interval="4h"))
    oi = await fetch_json(session,OI_URL.format(symbol=symbol))
    ls = await fetch_json(session,LONGSHORT_URL.format(symbol=symbol))
    d={}
    if ticker:
        d["price"]=float(ticker.get("lastPrice",0))
        d["volume"]=float(ticker.get("volume",0))
    if candles_30m: d["candles_30m"]=[[float(x[1]),float(x[2]),float(x[3]),float(x[4])] for x in candles_30m]
    if candles_1h: d["candles_1h"]=[[float(x[1]),float(x[2]),float(x[3]),float(x[4])] for x in candles_1h]
    if candles_4h: d["candles_4h"]=[[float(x[1]),float(x[2]),float(x[3]),float(x[4])] for x in candles_4h]
    if oi: d["oi"]=float(oi.get("openInterest",0))
    if ls and isinstance(ls,list) and ls:
        ratio=float(ls[0].get("longShortRatio",1))
        d["long_short_ratio"]=ratio
    return d

# OpenAI analysis
async def analyze_openai(market_map):
    if not client: return None
    try:
        lines=[]
        for s,d in market_map.items():
            if not d: continue
            lines.append(f"{s}: Price={d.get('price')} Vol={d.get('volume')} OI={d.get('oi')} L/S={d.get('long_short_ratio','NA')}")
            for tf in ["candles_30m","candles_1h","candles_4h"]:
                if d.get(tf):
                    c=d[tf][-10:]
                    ctext=[f"[{o},{h},{l},{c}]" for o,h,l,c in c]
                    lines.append(f"{s} {tf}: " + ", ".join(ctext))
        prompt="You are a crypto analyst. For each symbol, analyze the candles (30m,1h,4h), OI and long/short ratio. Identify patterns (triangle, double top/bottom, H&S), give candlestick signals and final BUY/SELL/NEUTRAL bias. Highlight strong signals if trend repeats."
        prompt+="\n"+"\n".join(lines)
        resp=await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[{"role":"user","content":prompt}],
                max_tokens=800,temperature=0.2
            )
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        print("[ERROR] OpenAI",e)
        return None

# Risk alerts
def detect_risk(d):
    alerts=[]
    if d.get("volume") and d.get("volume")>0:
        if d.get("volume")>1.2*d.get("volume"): # placeholder
            alerts.append("⚠️ Volume spike >20%")
    # check OI jump? requires prev snapshot tracking
    return alerts

# Main loop
async def task_loop():
    async with aiohttp.ClientSession() as session:
        await send_telegram(session,"*Bot online — Phase 4 Binance Pro*")
        last_bias={} # track strong signals
        while True:
            market_map={}
            for s in SYMBOLS:
                market_map[s]=await fetch_data(session,s)
            analysis=await analyze_openai(market_map)
            header=[f"*{s}*: {d.get('price')} (Vol={d.get('volume')}, OI={d.get('oi')}, L/S={d.get('long_short_ratio','NA')})" for s,d in market_map.items() if d]
            msg=f"*Snapshot (UTC {datetime.utcnow().strftime('%H:%M')})*\n" + "\n".join(header)
            if analysis: msg+="\n\n🧠 Analysis:\n"+analysis[:1500]
            await send_telegram(session,msg)
            await asyncio.sleep(POLL_INTERVAL)

def main():
    print("[INFO] Starting Phase 4 bot...")
    asyncio.run(task_loop())

if __name__=="__main__":
    main()
