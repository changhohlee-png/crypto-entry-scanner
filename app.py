import hashlib
from datetime import datetime,timezone
import numpy as np
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from engine import Config,SETUPS,COLS,clean,signals,make_plan,quote_risk,paper_test
from binance_api import APIError,server_time,universe,klines,spread,futures_context

st.set_page_config(page_title="Crypto Entry Scanner",page_icon="📈",layout="wide",initial_sidebar_state="collapsed")
st.markdown("""<style>
.block-container{max-width:1450px;padding:1rem clamp(.6rem,2.5vw,2rem) 2rem}
h1{font-size:clamp(1.55rem,3vw,2.3rem)!important}
[data-testid="stMetric"]{border:1px solid #64748b55;border-radius:11px;padding:.65rem .75rem}
[data-testid="stMetricValue"]{font-size:clamp(1.1rem,2.8vw,1.7rem)!important}
.stButton button,.stDownloadButton button{min-height:44px;border-radius:9px}
</style>""",unsafe_allow_html=True)

@st.cache_data(ttl=120,max_entries=4,show_spinner=False)
def listing(m): return universe(m)
@st.cache_data(ttl=15,max_entries=4,show_spinner=False)
def clock(m):return server_time(m)
@st.cache_data(ttl=30,max_entries=192,show_spinner=False)
def history(m,s,asof,bars):return klines(m,s,asof,bars)
@st.cache_data(ttl=15,max_entries=64,show_spinner=False)
def books(m,s):return spread(m,s)
@st.cache_data(ttl=60,max_entries=64,show_spinner=False)
def context(s):return futures_context(s)

def fmt(v,n=3):
    try:return f"{float(v):,.{n}f}" if np.isfinite(float(v)) else "—"
    except (ValueError,TypeError):return "—"
def kst(v):
    return pd.Timestamp(v).tz_convert("Asia/Seoul").strftime("%m-%d %H:%M KST") if pd.notna(v) else "—"
def export(df,name,label="CSV 다운로드"):
    st.download_button(label,df.to_csv(index=False).encode("utf-8-sig"),name,"text/csv",use_container_width=True)
def demo():
    # Explicit synthetic price series. Not a market forecast.
    rng=np.random.default_rng(51); n=1500
    r=rng.normal(.00012,.0019,n)+np.sin(np.arange(n)/49)*.00025
    c=100*np.exp(np.cumsum(r)); o=np.r_[c[0],c[:-1]]
    hi=np.maximum(o,c)*(1+rng.uniform(.0002,.0015,n))
    lo=np.minimum(o,c)*(1-rng.uniform(.0002,.0015,n))
    v=rng.lognormal(8.3,.5,n); q=v*c
    buy=q*np.clip(.5+r*22+rng.normal(0,.06,n),.1,.9)
    idx=pd.date_range("2025-01-01",periods=n,freq="5min",tz="UTC")
    return clean(pd.DataFrame(dict(Open=o,High=hi,Low=lo,Close=c,Volume=v,QuoteVolume=q,TakerBuyQuote=buy),index=idx))
def load_csv(file):
    # End is the UTC candle END time, NOT opening timestamp.
    raw=pd.read_csv(file)
    if "End" not in raw or not set(COLS[:5]).issubset(raw):raise ValueError("End, Open, High, Low, Close, Volume 열 필요")
    raw.index=pd.to_datetime(raw.pop("End"),utc=True,errors="raise")
    if len(raw)>100_000:raise ValueError("CSV 최대 100,000행")
    return clean(raw,pd.Timestamp.now(tz="UTC"))

st.title("Crypto Entry Scanner")
st.caption("Binance Spot / USDT Perpetual · 15m Trend / 5m Entry · 읽기 전용 연구 모델")
with st.sidebar:
    st.header("전략 파라미터")
    box=st.slider("돌파 박스 (5분봉 개수)",6,24,12,2)
    contraction=st.slider("후반/전반 조정폭 최대 비율",.4,1.,.9,.05)
    vol=st.slider("최소 거래량 배수",1.,3.,1.3,.1)
    use_flow=st.checkbox("Taker 체결 방향 필터",True)
    taker=st.slider("최소 방향 일치 Taker 비중 (%)",50,70,53,1)
    impulse=st.slider("15분봉 선행 6봉 움직임 최소 ATR",0.,4.,1.,.25)
    extension=st.slider("피벗 돌파/추격 최대 ATR",.2,1.5,.65,.05)
    ema_distance=st.slider("EMA21 최대 이격 ATR",.5,4.,2.,.25)
    min_atr=st.slider("손절 최소 ATR",.1,1.,.45,.05)
    max_atr=st.slider("손절 최대 ATR",1.,4.,2.5,.25)
    stop_pct=st.slider("손절 최대 가격변동 (%)",.2,5.,1.2,.1)
    rr=st.slider("목표 R (비용 전)",1.,4.,2.,.25)
    fee=st.number_input("편도 수수료 가정 (bps)",0.,100.,5.,.5)
    slip=st.number_input("편도 슬리피지 가정 (bps)",0.,100.,3.,.5)
    hold=st.slider("최대 보유 5분봉 수",6,96,24,6)
    max_spread=st.slider("최대 현재 스프레드 (bps)",1.,30.,5.,1.)
    st.caption("기본값은 예시 검증용 가설입니다. 실제 계정 수수료/슬리피지와 다를 수 있습니다.")
    if st.button("캐시 초기화",use_container_width=True):
        st.cache_data.clear();st.session_state.pop("scan",None);st.rerun()
cfg=Config(box=box,contraction=contraction,min_vol=vol,min_taker=taker/100,use_flow=use_flow,
           max_extension_atr=extension,max_ema_distance=ema_distance,min_stop_atr=min_atr,max_stop_atr=max_atr,
           max_stop_pct=stop_pct,min_impulse_atr=impulse,rr=rr,fee_bps=fee,slip_bps=slip,max_hold=hold)
market=st.radio("시장",["Perp","Spot"],format_func=lambda m:"USDT 무기한 선물" if m=="Perp" else "USDT 현물",horizontal=True)
source=st.radio("데이터",["Binance 공개 API","CSV 가져오기","가상 데이터 (테스트)"],horizontal=True)
live=source=="Binance 공개 API"
uploaded=None
if source=="CSV 가져오기":
    st.info("CSV는 과거 분석 전용입니다. End=UTC 5분봉 종료 시각, Open, High, Low, Close, Volume 필수. QuoteVolume, TakerBuyQuote는 선택이며 미제공 시 Taker 필터를 끄세요.")
    uploaded=st.file_uploader("5분봉 CSV",type=["csv"])
    if not uploaded:st.stop()
elif not live:
    st.warning("가상 데이터입니다. 실제 코인 가격이나 거래 신호가 아닙니다.")
page=st.radio("메뉴",["시장 스캔","종목 분석","백테스트","전략 안내"],horizontal=True,label_visibility="collapsed")
if page=="전략 안내":
    st.markdown("""### 전략
**15분봉 Trend Filter**: 확정된 5분봉 3개로 15분봉을 구성. EMA9 > EMA21 > EMA50, EMA21 상승,
종가 EMA21 위이면 Long 방향(Short는 반대). EMA3/9 교차는 해당 15분봉 종료 시에만 별도 실험 신호.

**Pullback**: 직전 3봉에서 EMA21 부근 접촉, 직전 종가 EMA9 반대쪽, 현재 EMA9 및 직전 봉 고가(Short 저가)를 넘는 종가.
**Breakout**: 선행 15분봉 6개 수익 변화가 ATR 기준 이상, 이전 박스 전반 대비 후반 폭 수축,
현재 종가가 이전 박스를 돌파. **Continuation**: 얕은 EMA9 조정, EMA21 위(Short 아래) 유지, 이전 3봉 고가/저가 돌파.
공통: 이전 20봉 평균 거래량 대비 배수, Taker 방향 필터(선택), EMA21 이격, 구조적 손절 거리 제한,
충분한 연속 데이터. 중복 셋업은 각각 검증.

**CVD**: Binance 캔들의 taker-buy quote volume × 2 − 전체 quote volume의 차이를 누적한 값입니다.
로드 범위가 달라지면 절대값 기준도 달라집니다. OI와 펀딩은 현재 참고값이지 방향 확정 근거가 아닙니다.
스프레드 및 현재 호가 이격 검사는 실시간 판단에만 적용하며 역사 데이터 백테스트에는 포함하지 않습니다.

**위험**: 이 앱은 주문·계좌연동·알림을 하지 않습니다. 레버리지 배수를 추천하지 않습니다.
손절 주문 체결 및 실제 손실 한도를 보장할 수 없고, Mark Price와 유지증거금·마진 모드에 따라 실제 청산 조건이 달라집니다.
백테스트는 거래소 실제 호가·펀딩·청산·시가 슬리피지·시장 충격을 정확히 재현하지 않으며 성과 검증용 가설입니다.
""")
    st.markdown("[Binance USDⓈ-M 시장 데이터 공식문서](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data) · [Spot 공식문서](https://developers.binance.com/en/docs/catalog/core-trading-spot-trading/api/rest-api/market)")
    st.stop()

def data_for(symbol,bars=960):
    if live:
        now=clock(market)
        # Determine latest closed candle from exchange clock; API history cache scoped to boundary.
        cutoff=now//300000*300000
        d=history(market,symbol,cutoff,bars)
        return d,pd.to_datetime(cutoff,unit="ms",utc=True),now
    d=load_csv(uploaded) if uploaded is not None else demo()
    if d.empty:raise ValueError("유효한 봉 없음")
    return d,d.index[-1],None

def kinds(z,side):
    sfx="Long" if side==1 else "Short"
    return [name for name in SETUPS if bool(z[f"{name}_{sfx}"])]
def gate(z,d,cutoff,book):
    if not live:return "과거/가상 데이터"
    if d.index[-1]!=cutoff or not np.isfinite(z.Close):return "데이터 지연 또는 누락"
    if not book:return "호가 미확인"
    if book["spread_bps"]>max_spread:return "스프레드 초과"
    if not np.isfinite(z.ATR) or abs(book["mid"]-z.Close)>cfg.max_extension_atr*z.ATR:return "종가 대비 호가 이격"
    return "후보 확인"

if page=="시장 스캔":
    if not live:
        st.info("시장 전체 스캔은 API 모드에서 사용합니다. CSV/가상 데이터는 종목 분석·백테스트에 이용하세요.");st.stop()
    st.subheader("USDT 시장 진입 후보")
    try:
        u=listing(market)
    except Exception as e:
        st.error(str(e));st.stop()
    min_turn=st.number_input("24시간 거래대금 최소 (백만 USDT)",0.,10000.,20.,5.)
    n=st.select_slider("거래대금 상위 조회 수",options=[5,10,15,20,30],value=10)
    allowed=u[u.volume24>=min_turn*1e6].head(n).symbol.tolist()
    choose=st.multiselect("검색 종목",u.symbol.tolist(),default=allowed)
    if len(choose)>30:
        st.warning("무료 서버와 API 제한을 고려해 최대 30개씩 조회합니다.");choose=choose[:30]
    key=str((market,cfg,choose,max_spread))
    if st.button("후보 스캔",type="primary",use_container_width=True):
        rows=[];p=st.progress(0);err=None
        for i,symbol in enumerate(choose):
            try:
                d,cutoff,_=data_for(symbol)
                x,t=signals(d,cfg);z=x.iloc[-1]
                l=kinds(z,1);sh=kinds(z,-1) if market=="Perp" else []
                book=None
                if l or sh:book=books(market,symbol)
                status=gate(z,d,cutoff,book) if l or sh else ("데이터 지연" if d.index[-1]!=cutoff else "관망")
                row={"종목":symbol,"15m 방향":{1:"LONG",-1:"SHORT",0:"중립"}[z.Trend],
                     "LONG 후보":"/".join(SETUPS[v] for v in l),"SHORT 후보":"/".join(SETUPS[v] for v in sh),
                     "임박":"LONG" if z.WatchLong else "SHORT" if z.WatchShort and market=="Perp" else "",
                     "검사 상태":status,"가격":z.Close,"거래량 배수":z.VolRatio,"Taker 매수(%)":z.TakerRatio*100,
                     "스프레드(bps)":book["spread_bps"] if book else np.nan,"봉 종료(KST)":kst(d.index[-1])}
                if (l or sh) and book:
                    plan=make_plan(z,1 if l else -1,cfg)
                    if plan:row.update({"참고 손절":plan["stop"],"손절 거리(%)":plan["distance_pct"],"참고 목표":plan["target"]})
                rows.append(row)
            except Exception as e:
                rows.append({"종목":symbol,"검사 상태":str(e)})
                if any(f"HTTP {c}" in str(e) for c in [403,451,418,429]):err=str(e);break
            p.progress((i+1)/max(len(choose),1),text=f"{i+1}/{len(choose)} · {symbol}")
        p.empty();st.session_state.scan=(key,pd.DataFrame(rows),datetime.now(timezone.utc),err)
    result=st.session_state.get("scan")
    if result and result[0]==key:
        _,frame,stamp,err=result
        st.caption(f"스캔 종료 {kst(stamp)} · 스냅샷이므로 실시간 유효성을 보장하지 않습니다.")
        if err:st.warning(f"호출 중단: {err}")
        if not frame.empty:
            if "LONG 후보" in frame:
                candidates=frame["LONG 후보"].fillna("").ne("")|frame["SHORT 후보"].fillna("").ne("")
                a,b,c=st.columns(3)
                a.metric("검색 완료",len(frame));b.metric("셋업 후보",int(candidates.sum()));c.metric("호가 검사 통과",int((frame["검사 상태"]=="후보 확인").sum()))
                if st.checkbox("후보만 보기",False):frame=frame.loc[candidates]
            st.dataframe(frame,hide_index=True,use_container_width=True)
            export(frame,"crypto_entry_scan.csv")
    st.caption("후보가 나타나더라도 자동 주문되지 않습니다. 호가 확인은 후보 종목만 진행합니다.")
    st.stop()

if live:
    try:
        u=listing(market)
        options=u.symbol.tolist()
        symbol=st.selectbox("종목",options,index=options.index("BTCUSDT") if "BTCUSDT" in options else 0)
    except Exception as e:
        st.warning(f"종목 목록 접근 불가: {e}")
        symbol=st.text_input("상장된 USDT 종목을 직접 입력",value="BTCUSDT").strip().upper()
        if not symbol.isalnum() or len(symbol)>30:st.stop()
else:symbol="CSV" if uploaded is not None else "SYNTHETIC"

if page=="백테스트":
    source_key=hashlib.sha256(uploaded.getvalue()).hexdigest() if uploaded is not None else source
    st.subheader("전략별 독립 백테스트")
    days=st.select_slider("과거 일수 (API 모드)",options=[3,7,14,30],value=7)
    st.caption("확정 봉만 사용합니다. 처음 150개 이상 5분봉은 15분 EMA 준비 기간으로 사용됩니다.")
    if st.button("백테스트 실행",type="primary",use_container_width=True):
        try:
            with st.spinner("봉 다운로드 및 테스트 중"):
                d,_,_=data_for(symbol,bars=days*288+180)
                x,t=signals(d,cfg)
                if live:
                    # 180 warmup bars precede requested sample; exclude signals during warmup.
                    test=x.iloc[180:].copy()
                else:test=x
                all_trades=[];summary=[]
                for name in SETUPS:
                    for side in ([1,-1] if market=="Perp" else [1]):
                        trades,stats=paper_test(test,name,side,cfg)
                        r=trades.get("R",pd.Series(dtype=float))
                        equity=pd.Series(np.r_[0,r.cumsum()])
                        gross_loss=-r[r<0].sum()
                        summary.append({"전략":SETUPS[name],"방향":"LONG" if side==1 else "SHORT","거래":len(r),
                                        "승률(%)":100*(r>0).mean() if len(r) else np.nan,"평균 R":r.mean(),
                                        "합계 R":r.sum() if len(r) else np.nan,"최대 누적 R 낙폭":(equity-equity.cummax()).min() if len(r) else np.nan,
                                        "Profit Factor":r[r>0].sum()/gross_loss if gross_loss>0 else np.nan,**stats})
                        if len(trades):all_trades.append(trades)
                tab=pd.DataFrame(summary); details=pd.concat(all_trades,ignore_index=True) if all_trades else pd.DataFrame()
                st.session_state.bt=(str((symbol,market,cfg,days,source_key)),tab,details,test.index.min(),test.index.max())
        except Exception as e:st.error(str(e))
    result=st.session_state.get("bt")
    if result and result[0]==str((symbol,market,cfg,days,source_key)):
        _,tab,details,first,last=result
        st.caption(f"검증기간 {kst(first)} ~ {kst(last)} · 독립 종목/전략, 순차 비중복 거래")
        st.dataframe(tab,hide_index=True,use_container_width=True);export(tab,"crypto_backtest_summary.csv")
        if not details.empty:
            group=st.selectbox("거래내역 전략",details.셋업.unique())
            sub=details[details.셋업==group].sort_values("신호 UTC")
            direction=st.selectbox("방향",sub.방향.unique())
            sub=sub[sub.방향==direction]
            st.line_chart(pd.DataFrame({"누적 R":np.r_[0,sub.R.cumsum()]}))
            st.dataframe(sub,hide_index=True,use_container_width=True)
            export(details,"crypto_backtest_trades.csv","전체 거래 내역 CSV")
    st.caption("신호 다음 봉 시가 진입(불리한 슬리피지), 신호봉 포함 최근 4봉 구조적 손절, 목표 R, 최대 보유기간. 같은 봉에서 손절·목표 모두 도달 시 손절 우선. 펀딩·실시간 스프레드·청산·호가 깊이 미반영. 누락봉 중 거래는 결과에서 제외되어 편향 가능성이 있습니다.")
    st.stop()

auto=st.toggle("30초마다 화면 자동 새로고침",False,disabled=not live)
st.caption("자동 갱신은 현재 브라우저 세션만 실행합니다. 백그라운드 알림이나 WebSocket 스트리밍은 아닙니다.")

@st.fragment(run_every="30s" if auto and live else None)
def detail():
    if st.button("현재 가격 다시 조회",use_container_width=True):
        # TTL caches still respected.
        pass
    try:
        d,cutoff,_=data_for(symbol)
        x,t=signals(d,cfg);z=x.iloc[-1]
    except Exception as e:
        st.error(f"데이터 조회 실패: {e}");return
    if len(x)<150:st.warning("충분한 15분 추세 데이터가 없습니다.")
    l=kinds(z,1);sh=kinds(z,-1) if market=="Perp" else []
    book=None
    if live:
        try:book=books(market,symbol)
        except Exception as e:st.warning(f"호가 확인 불가: {e}")
    status=gate(z,d,cutoff,book)
    st.subheader(f"{symbol} · {kst(d.index[-1])}")
    a,b,c,e=st.columns(4)
    a.metric("확정 종가",fmt(z.Close,5));b.metric("15분 방향",{1:"LONG",-1:"SHORT",0:"중립"}[z.Trend])
    c.metric("5분 거래량 배수",fmt(z.VolRatio,2));e.metric("Taker 매수",fmt(z.TakerRatio*100,1)+"%")
    if live and status!="후보 확인":st.warning(status+" — 현재 진입 후보 검증을 보류합니다.")
    tags=[]
    for v in l:tags.append("LONG · "+SETUPS[v])
    for v in sh:tags.append("SHORT · "+SETUPS[v])
    if tags:
        st.success(("확정봉 셋업 후보: " if live and status=="후보 확인" else "참고 셋업: ")+" / ".join(tags))
    else:st.info("현재 봉에서 완성된 셋업 없음"+(" · 피벗 임박" if z.WatchLong or (market=="Perp" and z.WatchShort) else ""))
    st.caption("15분 EMA3/9 교차는 별도 실험 전략이며 15분봉 종료시점에만 발생합니다.")
    tf=st.radio("차트 시간대",["5m","15m"],horizontal=True)
    p=(x if tf=="5m" else t).tail(150).copy()
    idx=p.index.tz_convert("Asia/Seoul").tz_localize(None)
    fig=make_subplots(rows=3,cols=1,shared_xaxes=True,row_heights=[.67,.17,.16],vertical_spacing=.035)
    fig.add_trace(go.Candlestick(x=idx,open=p.Open,high=p.High,low=p.Low,close=p.Close,name="가격",increasing_line_color="#22c55e",decreasing_line_color="#ef4444"),row=1,col=1)
    for name,color in [("EMA9","#eab308"),("EMA21","#38bdf8"),("EMA50","#a78bfa")]:
        fig.add_trace(go.Scatter(x=idx,y=p[name],name=name,line=dict(color=color,width=1.5)),row=1,col=1)
    if tf=="5m":
        for name,color in [("PivotHigh","#94a3b8"),("PivotLow","#94a3b8")]:
            fig.add_trace(go.Scatter(x=idx,y=p[name],name=name,line=dict(color=color,dash="dot",width=1)),row=1,col=1)
        for side,sfx,col,marker in [(1,"Long","#22c55e","triangle-up"),(-1,"Short","#ef4444","triangle-down")]:
            if side==-1 and market=="Spot":continue
            mask=p[[f"{name}_{sfx}" for name in SETUPS]].any(axis=1)
            fig.add_trace(go.Scatter(x=idx[mask],y=p.loc[mask,"Low" if side==1 else "High"],mode="markers",marker=dict(size=10,symbol=marker,color=col),name=sfx+" setup"),row=1,col=1)
    fig.add_trace(go.Bar(x=idx,y=p.Volume,name="거래량",marker_color="#64748b"),row=2,col=1)
    fig.add_trace(go.Scatter(x=idx,y=p.CVD,name="CVD (quote)",line=dict(color="#14b8a6")),row=3,col=1)
    fig.update_layout(height=620,xaxis_rangeslider_visible=False,margin=dict(l=8,r=8,t=40,b=5),legend=dict(orientation="h",y=1.08))
    fig.update_xaxes(title_text="KST · 봉 종료",row=3,col=1)
    st.plotly_chart(fig,use_container_width=True)
    st.markdown("#### 시장 미세구조")
    a,b,c,e=st.columns(4)
    a.metric("ATR 5m",fmt(z.ATR,5));b.metric("RSI 5m",fmt(z.RSI,1));c.metric("최근 12봉 CVD 변화",fmt(z.Delta12,0));e.metric("Spread",fmt(book["spread_bps"],2)+" bps" if book else "—")
    if market=="Perp" and live:
        ctx,errors=context(symbol)
        a,b,c,e=st.columns(4)
        a.metric("Mark Price",fmt(ctx.get("mark"),5))
        b.metric("Funding Rate",fmt(ctx.get("funding",np.nan)*100,4)+"%")
        c.metric("OI (기초자산 수량)",fmt(ctx.get("oi"),2))
        e.metric("OI 30분 변화",fmt(ctx.get("oi30_pct"),2)+"%")
        st.caption(f"다음 펀딩 예정: {kst(ctx.get('next_funding'))} · OI 표본 시각: {kst(ctx.get('oi_hist_time'))}. 가격/수급과 함께 해석할 참고값.")
        for err in errors:st.caption(err)
    st.markdown("#### 진입 위험 계산기 (참고 모델)")
    choose_side=st.radio("방향",["LONG","SHORT"] if market=="Perp" else ["LONG"],horizontal=True,index=1 if sh and not l and market=="Perp" else 0)
    side=1 if choose_side=="LONG" else -1
    plan=make_plan(z,side,cfg)
    if plan:
        a,b,c=st.columns(3);a.metric("기준 종가",fmt(plan["entry"],5));b.metric("구조 손절",fmt(plan["stop"],5));c.metric("목표 (비용 전)",fmt(plan["target"],5))
        st.caption(f"손절 거리 {plan['distance_pct']:.3f}% · {plan['distance_atr']:.2f} ATR. 현재 셋업과 별개인 모델 참고값입니다.")
        unit_loss,unit_gain,e=quote_risk(plan["entry"],plan["stop"],plan["target"],side,fee,slip)
        st.metric("비용 반영 손익비",f"{unit_gain/unit_loss:.2f} R" if unit_loss>0 else "—")
        budget=st.number_input("직접 정한 이번 거래 최대 예상 손실 (USDT)",min_value=0.,value=0.,step=1.)
        equity=st.number_input("사용 가능한 총 자금 (USDT, 선택)",min_value=0.,value=0.,step=100.)
        if budget>0 and unit_loss>0:
            units=budget/unit_loss
            notional=units*e
            if market=="Spot" and equity>0:
                # Cash purchase cap including entry fee.
                units=min(units,equity/(e*(1+fee/10000)));notional=units*e
            a,b,c=st.columns(3);a.metric("이론상 수량 상한",fmt(units,6));b.metric("이론상 명목액",fmt(notional,2));c.metric("명목액 / 총자금",fmt(notional/equity,2)+"x" if equity>0 else "—")
            if equity>0 and budget>=equity:st.error("손실 한도가 총자금 이상입니다. 입력값을 재검토하세요.")
            st.caption("계산은 예상 손절 체결·수수료·슬리피지 가정에 기반합니다. 청산, 급변동, 최소 주문 단위, 증거금 한도, 다른 포지션 노출은 반영하지 않았습니다.")
    else:st.warning("구조적 손절 거리/최소 ATR/최대 손절폭 조건 미충족 — 수량 계산 보류.")
    export(x.reset_index(names="End"),"crypto_5m_indicators.csv","5분봉 분석 CSV")
detail()
