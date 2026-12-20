"""Pure signal and paper-test calculations. Index = UTC candle END time."""
from dataclasses import dataclass
import numpy as np
import pandas as pd

FIVE=pd.Timedelta(minutes=5)
COLS=["Open","High","Low","Close","Volume","QuoteVolume","TakerBuyQuote"]
SETUPS={"Pullback":"눌림목 재개","Breakout":"수축 돌파","Continuation":"추세 지속","Cross39":"EMA3/9 교차"}

@dataclass(frozen=True)
class Config:
    box: int=12
    contraction: float=.90
    min_vol: float=1.30
    min_taker: float=.53
    use_flow: bool=True
    max_extension_atr: float=.65
    max_ema_distance: float=2.0
    min_stop_atr: float=.45
    max_stop_atr: float=2.5
    max_stop_pct: float=1.2
    min_impulse_atr: float=1.0
    rr: float=2.0
    fee_bps: float=5.
    slip_bps: float=3.
    max_hold: int=24


def clean(raw,asof=None):
    x=raw.copy()
    if x.empty: return pd.DataFrame(columns=COLS,index=pd.DatetimeIndex([],tz="UTC"))
    x.index=pd.to_datetime(x.index,utc=True,errors="coerce")
    x=x.loc[x.index.notna()].sort_index()
    x=x[~x.index.duplicated(keep="last")]
    for col in COLS:
        if col not in x: x[col]=np.nan
        x[col]=pd.to_numeric(x[col],errors="coerce")
    x=x.loc[(x.index==x.index.floor("5min"))]
    if asof is not None: x=x.loc[x.index<=pd.Timestamp(asof).tz_convert("UTC")]
    ok=np.isfinite(x[COLS[:5]]).all(axis=1)&(x[COLS[:4]]>0).all(axis=1)&(x.Volume>=0)
    ok &= (x.High>=x[["Open","Low","Close"]].max(axis=1))&(x.Low<=x[["Open","High","Close"]].min(axis=1))
    x=x.loc[ok,COLS]
    if x.empty:return x
    invalid=(x.QuoteVolume<0)|(x.TakerBuyQuote<0)|(x.TakerBuyQuote>x.QuoteVolume)
    x.loc[invalid,"TakerBuyQuote"]=np.nan
    x.loc[x.QuoteVolume<0,"QuoteVolume"]=np.nan
    return x.reindex(pd.date_range(x.index.min(),x.index.max(),freq="5min",tz="UTC"))


def aggregate15(d):
    g=d.resample("15min",closed="right",label="right")
    out=g.agg({"Open":"first","High":"max","Low":"min","Close":"last"})
    for c in COLS[4:]:out[c]=g[c].sum(min_count=3)
    valid=g.Close.count()==3
    out.loc[~valid,:]=np.nan
    return out[out.index<=d.index[-1]] if len(d) else out.iloc[0:0]


def indicators(d):
    x=d.copy()
    c=x.Close
    for n in [3,9,21,50]:
        x[f"EMA{n}"]=c.ewm(span=n,adjust=False,min_periods=n).mean()
    tr=pd.concat([x.High-x.Low,(x.High-c.shift()).abs(),(x.Low-c.shift()).abs()],axis=1).max(axis=1)
    x["ATR"]=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    delta=c.diff()
    up=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    dn=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    x["RSI"]=(100-100/(1+up/dn.replace(0,np.nan))).mask((dn==0)&(up>0),100).mask((dn==0)&(up==0),50)
    x["VolRatio"]=x.Volume/x.Volume.shift().rolling(20,min_periods=20).mean().replace(0,np.nan)
    x["TakerRatio"]=x.TakerBuyQuote/x.QuoteVolume.replace(0,np.nan)
    x["DeltaQuote"]=2*x.TakerBuyQuote-x.QuoteVolume
    x["CVD"]=x.DeltaQuote.cumsum()
    x["Delta12"]=x.DeltaQuote.rolling(12,min_periods=12).sum()
    x["Valid50"]=c.notna().rolling(50,min_periods=50).sum()==50
    return x


def make_plan(row,side,cfg):
    entry=float(row.Close)
    stop=float(row.StopLong if side==1 else row.StopShort)
    atr=float(row.ATR)
    dist=side*(entry-stop)
    if not np.isfinite([entry,stop,atr,dist]).all() or entry<=0 or stop<=0 or atr<=0 or dist<=0:return None
    if not cfg.min_stop_atr<=dist/atr<=cfg.max_stop_atr or 100*dist/entry>cfg.max_stop_pct:return None
    target=entry+side*cfg.rr*dist
    if target<=0:return None
    return {"entry":entry,"stop":stop,"target":target,"distance_pct":100*dist/entry,"distance_atr":dist/atr}


def signals(d,cfg=Config()):
    x=indicators(d)
    t=indicators(aggregate15(d))
    t["Trend"]=np.select([t.Valid50&(t.Close>t.EMA21)&(t.EMA9>t.EMA21)&(t.EMA21>t.EMA50)&(t.EMA21>t.EMA21.shift(3)),
                         t.Valid50&(t.Close<t.EMA21)&(t.EMA9<t.EMA21)&(t.EMA21<t.EMA50)&(t.EMA21<t.EMA21.shift(3))],[1,-1],default=0)
    t["Impulse"]=(t.Close-t.Close.shift(6))/t.ATR.replace(0,np.nan)
    gap=t.EMA3-t.EMA9
    t["Cross"]=np.select([t.Valid50&(gap>0)&(gap.shift()<=0),t.Valid50&(gap<0)&(gap.shift()>=0)],[1,-1],default=0)
    # Backward as-of only. 15m signals become visible at their closing instant.
    t["T15Time"]=t.index
    a=t[["Trend","Impulse","Cross","EMA3","EMA9","EMA21","EMA50","T15Time"]].rename(columns={c:c+"15" for c in ["EMA3","EMA9","EMA21","EMA50"]})
    x=x.join(a.reindex(x.index,method="ffill",tolerance=pd.Timedelta(minutes=10)))
    x["CrossEvent"]=x.Cross.where(x.index==x.T15Time,0)
    x["Trend"]=x.Trend.fillna(0).astype(int)
    x["PivotHigh"]=x.High.shift().rolling(cfg.box).max()
    x["PivotLow"]=x.Low.shift().rolling(cfg.box).min()
    k=cfg.box//2
    old=x.High.shift(k+1).rolling(cfg.box-k).max()-x.Low.shift(k+1).rolling(cfg.box-k).min()
    new=x.High.shift().rolling(k).max()-x.Low.shift().rolling(k).min()
    x["Contraction"]=(old>0)&(new<=cfg.contraction*old)
    x["StopLong"]=x.Low.rolling(4).min()-.1*x.ATR
    x["StopShort"]=x.High.rolling(4).max()+.1*x.ATR
    x["VolumeOK"]=x.VolRatio>=cfg.min_vol
    x["FlowLong"]=x.TakerRatio>=cfg.min_taker if cfg.use_flow else True
    x["FlowShort"]=x.TakerRatio<=1-cfg.min_taker if cfg.use_flow else True
    x["RiskLong"]=((x.Close-x.StopLong)/x.ATR).between(cfg.min_stop_atr,cfg.max_stop_atr)&((x.Close-x.StopLong)/x.Close*100<=cfg.max_stop_pct)&(x.StopLong>0)
    x["RiskShort"]=((x.StopShort-x.Close)/x.ATR).between(cfg.min_stop_atr,cfg.max_stop_atr)&((x.StopShort-x.Close)/x.Close*100<=cfg.max_stop_pct)&((x.Close-cfg.rr*(x.StopShort-x.Close))>0)
    x["NearHigh"]=(x.PivotHigh-x.Close).between(0,cfg.max_extension_atr*x.ATR)
    x["NearLow"]=(x.Close-x.PivotLow).between(0,cfg.max_extension_atr*x.ATR)
    x["LongChase"]=(x.Close-x.EMA21)>cfg.max_ema_distance*x.ATR
    x["ShortChase"]=(x.EMA21-x.Close)>cfg.max_ema_distance*x.ATR
    for side,sfx in [(1,"Long"),(-1,"Short")]:
        long=side==1
        aligned=x.Trend==side
        impulse=side*x.Impulse>=cfg.min_impulse_atr
        flow=x[f"Flow{sfx}"]
        common=x.Valid50&x.VolumeOK&flow&x[f"Risk{sfx}"]&~x[f"{sfx}Chase"]
        bull=side*(x.Close-x.Open)>0
        # Pullback: previous 3 closes/lows overlap EMA21; current close reclaims EMA9 and previous candle extreme.
        touch=(x.Low-x.EMA21).shift().rolling(3).min()<=.2*x.ATR if long else (x.EMA21-x.High).shift().rolling(3).min()<=.2*x.ATR
        prior_beyond=side*(x.Close.shift()-x.EMA9.shift())<=0
        reclaims=(side*(x.Close-x.EMA9)>0)&(side*(x.Close-(x.High.shift() if long else x.Low.shift()))>0)
        pivot=x.PivotHigh if long else x.PivotLow
        ext=side*(x.Close-pivot)
        breaks=(ext>0)&(ext<=cfg.max_extension_atr*x.ATR)&(side*(x.Close.shift()-pivot)<=0)
        # Continuation: shallow EMA9 touch, prior 3-bar extreme break, no EMA21 close breach, strong trend.
        shallow=(x.Low-x.EMA9).shift().rolling(3).min()<=.15*x.ATR if long else (x.EMA9-x.High).shift().rolling(3).min()<=.15*x.ATR
        holds=(side*(x.Close-x.EMA21)).shift().rolling(3).min()>0
        micro=x.High.shift().rolling(3).max() if long else x.Low.shift().rolling(3).min()
        micro_break=(side*(x.Close-micro)>0)&(side*(x.Close-micro)<=cfg.max_extension_atr*x.ATR)
        x[f"Watch{sfx}"]=aligned & impulse & x.Contraction & x["NearHigh" if long else "NearLow"]
        x[f"Pullback_{sfx}"]=common&aligned&touch&prior_beyond&reclaims&bull
        x[f"Breakout_{sfx}"]=common&aligned&impulse&x.Contraction&breaks&bull
        x[f"Continuation_{sfx}"]=common&aligned&impulse&shallow&holds&micro_break&bull&~touch
        x[f"Cross39_{sfx}"]=common&(x.CrossEvent==side)&bull
    return x,t


def quote_risk(entry,stop,target,side,fee_bps,slip_bps):
    """Unit risk after symmetric adverse slippage and fee at both sides."""
    f=fee_bps/10000; s=slip_bps/10000
    e=entry*(1+side*s)
    sl=stop*(1-side*s)
    tp=target*(1-side*s)
    loss=side*(e-sl)+f*(e+sl)
    reward=side*(tp-e)-f*(e+tp)
    return loss,reward,e


def paper_test(x,setup,side,cfg=Config()):
    """Separate setup+direction, non-overlapping trades. Index candle end."""
    flag=f"{setup}_{'Long' if side==1 else 'Short'}"
    out=[]; rejected=0; missing=0; pending=0
    f=cfg.fee_bps/10000;s=cfg.slip_bps/10000
    i=0
    while i<len(x)-1:
        if not bool(x[flag].iloc[i]):
            i+=1;continue
        row=x.iloc[i]; plan=make_plan(row,side,cfg)
        if plan is None:i+=1;continue
        j=i+1
        raw=x.Open.iloc[j]
        if not np.isfinite(raw):
            missing+=1;i+=1;continue
        real=raw*(1+side*s); stop=plan["stop"]
        dist=side*(real-stop)
        # Skip invalid fill and do not chase a large opening gap.
        if dist<=0 or not cfg.min_stop_atr<=dist/row.ATR<=cfg.max_stop_atr or 100*dist/real>cfg.max_stop_pct or side*(real-plan["entry"])>cfg.max_extension_atr*row.ATR:
            rejected+=1;i+=1;continue
        target=real+side*cfg.rr*dist
        if target<=0:rejected+=1;i+=1;continue
        stop_fill=stop*(1-side*s)
        initial=side*(real-stop_fill)+f*(real+stop_fill)
        exit_idx=None; fill=None; reason=None
        for k in range(j,min(len(x),j+cfg.max_hold)):
            o,h,l,c=x.iloc[k][["Open","High","Low","Close"]]
            if not np.isfinite([o,h,l,c]).all():
                missing+=1;exit_idx=k;reason="missing";break
            if side*(o-stop)<=0:fill=o;reason="갭 손절"
            elif (l<=stop if side==1 else h>=stop):fill=stop;reason="손절"
            elif (h>=target if side==1 else l<=target):fill=target;reason="목표"
            elif k==j+cfg.max_hold-1:fill=c;reason="시간 청산"
            if reason:exit_idx=k;break
        if exit_idx is None:
            pending+=1;break
        if reason!="missing":
            exit_px=fill*(1-side*s)
            pnl=side*(exit_px-real)-f*(real+exit_px)
            out.append({"신호 UTC":x.index[i],"진입 UTC":x.index[j]-FIVE,"청산 봉 종료 UTC":x.index[exit_idx],
                        "방향":"LONG" if side==1 else "SHORT","셋업":SETUPS[setup],"진입":real,"손절":stop,
                        "목표":target,"청산":exit_px,"사유":reason,"수익률(%)":100*pnl/real,"R":pnl/initial})
        i=max(exit_idx,j)
    return pd.DataFrame(out),{"추격/거리 거절":rejected,"데이터 누락 제외":missing,"미청산 제외":pending}
