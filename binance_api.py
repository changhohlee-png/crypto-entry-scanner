"""Read-only public Binance REST. No credentials, no orders."""
import json
from urllib.request import Request,urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError,URLError
import time
import numpy as np
import pandas as pd
from engine import clean, COLS

BASE={"Perp":"https://fapi.binance.com","Spot":"https://data-api.binance.vision"}
PREFIX={"Perp":"/fapi/v1","Spot":"/api/v3"}
MS=300_000

class APIError(RuntimeError):pass

def get(market,path,params=None):
    url=BASE[market]+path
    if params:url+="?"+urlencode(params)
    try:
        req=Request(url,headers={"Accept":"application/json","User-Agent":"CryptoEntryScanner/1.0"})
        with urlopen(req,timeout=10) as response:
            result=json.load(response)
    except HTTPError as e:
        if e.code in (403,451): raise APIError(f"HTTP {e.code}: API 접근 불가 (호스팅 지역/거래소 제한). 우회하지 않습니다. CSV 모드를 이용하세요.") from e
        if e.code in (418,429):raise APIError(f"HTTP {e.code}: 요청 제한. 스캔을 중단하고 잠시 기다리세요.") from e
        raise APIError(f"Binance HTTP {e.code}") from e
    except (URLError,TimeoutError,OSError,ValueError) as e:
        raise APIError(f"네트워크/API 오류: {type(e).__name__}") from e
    if isinstance(result,dict) and isinstance(result.get("code"),int) and result["code"]<0:
        raise APIError(f"Binance 오류 {result['code']}: {result.get('msg','')}")
    return result

def server_time(market):
    return int(get(market,PREFIX[market]+"/time")["serverTime"])

def universe(market):
    info=get(market,PREFIX[market]+"/exchangeInfo")
    allowed={s["symbol"] for s in info["symbols"]
             if s.get("status")=="TRADING" and s.get("quoteAsset")=="USDT"
             and (s.get("contractType")=="PERPETUAL" and s.get("marginAsset")=="USDT" if market=="Perp" else s.get("isSpotTradingAllowed",True))}
    tickers=get(market,PREFIX[market]+"/ticker/24hr")
    out=[]
    for t in tickers:
        if t.get("symbol") not in allowed:continue
        try:
            volume,change,last=float(t["quoteVolume"]),float(t["priceChangePercent"]),float(t["lastPrice"])
            if not np.isfinite([volume,change,last]).all() or last<=0 or volume<0:continue
            out.append({"symbol":t["symbol"],"volume24":volume,"change24":change,"last":last})
        except (ValueError,KeyError,TypeError):continue
    if not out:raise APIError("거래 가능한 USDT 종목 목록 없음")
    return pd.DataFrame(out).sort_values("volume24",ascending=False).reset_index(drop=True)

def parse_klines(rows,asof_ms):
    valid=[]
    for r in rows:
        try:
            start,end=int(r[0]),int(r[6])+1
            if start%MS or end-start!=MS or end>asof_ms:continue
            valid.append([end,*[float(r[i]) for i in [1,2,3,4,5,7,10]]])
        except (IndexError,ValueError,TypeError):continue
    x=pd.DataFrame(valid,columns=["End"]+COLS)
    x.index=pd.to_datetime(x.pop("End"),unit="ms",utc=True)
    return clean(x,pd.to_datetime(asof_ms,unit="ms",utc=True))

def klines(market,symbol,asof_ms,bars=960):
    """Backward pagination bounded to requested count; server time fixed across pages."""
    end=asof_ms-1;rows=[]
    while len(rows)<bars:
        n=min(1000,bars-len(rows))
        part=get(market,PREFIX[market]+"/klines",{"symbol":symbol,"interval":"5m","limit":n,"endTime":end})
        if not isinstance(part,list) or not part:break
        rows=part+rows
        previous=int(part[0][0])-1
        if previous>=end or len(part)<n:break
        end=previous
        if len(rows)<bars:time.sleep(.15)
    d=parse_klines(rows,asof_ms)
    if d.empty:raise APIError("확정 5분봉 없음")
    return d

def spread(market,symbol):
    b=get(market,PREFIX[market]+"/ticker/bookTicker",{"symbol":symbol})
    bid,ask=float(b["bidPrice"]),float(b["askPrice"])
    if not (np.isfinite([bid,ask]).all() and 0<bid<=ask):raise APIError("유효한 호가 없음")
    mid=(bid+ask)/2
    return {"bid":bid,"ask":ask,"mid":mid,"spread_bps":10000*(ask-bid)/mid}

def futures_context(symbol):
    out={}; errors=[]
    try:
        p=get("Perp","/fapi/v1/premiumIndex",{"symbol":symbol})
        out.update(mark=float(p["markPrice"]),index=float(p["indexPrice"]),funding=float(p["lastFundingRate"]),
                   next_funding=pd.to_datetime(int(p["nextFundingTime"]),unit="ms",utc=True))
    except (APIError,KeyError,ValueError,TypeError) as e:errors.append("Mark/Funding 조회 실패: "+str(e))
    try:
        p=get("Perp","/fapi/v1/openInterest",{"symbol":symbol})
        out.update(oi=float(p["openInterest"]),oi_time=pd.to_datetime(int(p["time"]),unit="ms",utc=True))
        hist=get("Perp","/futures/data/openInterestHist",{"symbol":symbol,"period":"5m","limit":13})
        frame=pd.DataFrame(hist)
        frame["timestamp"]=pd.to_datetime(frame.timestamp,unit="ms",utc=True)
        frame["sumOpenInterest"]=pd.to_numeric(frame.sumOpenInterest,errors="coerce")
        frame=frame.sort_values("timestamp").dropna()
        if len(frame)>=7 and frame.sumOpenInterest.iloc[-7]>0 and frame.timestamp.iloc[-1]-frame.timestamp.iloc[-7]==pd.Timedelta(minutes=30):
            out["oi30_pct"]=100*(frame.sumOpenInterest.iloc[-1]/frame.sumOpenInterest.iloc[-7]-1)
            out["oi_hist_time"]=frame.timestamp.iloc[-1]
    except (APIError,KeyError,ValueError,TypeError,AttributeError) as e:errors.append("OI 조회 실패: "+str(e))
    return out,errors
