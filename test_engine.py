import unittest
import numpy as np
import pandas as pd
from engine import *
from binance_api import parse_klines

def fixture(n=900):
    r=np.random.default_rng(7)
    c=100*np.exp(np.cumsum(r.normal(.0002,.002,n)))
    o=np.r_[c[0],c[:-1]]
    v=r.uniform(700,2000,n);q=v*c
    return clean(pd.DataFrame(dict(Open=o,High=np.maximum(o,c)*1.001,Low=np.minimum(o,c)*.999,
            Close=c,Volume=v,QuoteVolume=q,TakerBuyQuote=q*.55),index=pd.date_range("2025-01-01 00:05",periods=n,freq="5min",tz="UTC")))

class EngineTests(unittest.TestCase):
    def test_closed_api_bars(self):
        def row(t):return [t,"100","102","99","101","5",t+299999,"500",10,"3","300","0"]
        x=parse_klines([row(0),row(300000),row(600000)],600000)
        self.assertEqual(len(x),2)
        self.assertEqual(x.index[-1],pd.Timestamp("1970-01-01 00:10:00",tz="UTC"))
        self.assertEqual(x.TakerBuyQuote.iloc[-1],300)

    def test_15m_bar_complete(self):
        d=fixture(8)
        t=aggregate15(d)
        self.assertEqual(len(t),2)
        self.assertEqual(t.Close.iloc[0],d.Close.iloc[2])
        self.assertEqual(t.Volume.iloc[0],d.Volume.iloc[:3].sum())

    def test_missing_not_filled(self):
        d=fixture(12)
        d=clean(d.drop(d.index[1]))
        self.assertTrue(pd.isna(d.Close.iloc[1]))
        self.assertTrue(pd.isna(aggregate15(d).Close.iloc[0]))

    def test_no_future_data(self):
        d=fixture()
        x,_=signals(d)
        smaller,_=signals(d.iloc[:-2])
        cols=["Trend","Impulse","CrossEvent","PivotHigh","PivotLow","Breakout_Long","Pullback_Short","Continuation_Long","Cross39_Short","StopLong"]
        pd.testing.assert_frame_equal(x.loc[smaller.index,cols],smaller[cols])
        self.assertTrue((x.T15Time.dropna()<=x.T15Time.dropna().index).all())

    def test_cross_only_on_close(self):
        x,_=signals(fixture())
        cross=x[x.CrossEvent!=0]
        self.assertTrue((cross.index==cross.index.floor("15min")).all())
        self.assertTrue((cross.index==cross.T15Time).all())

    def test_taker_missing(self):
        d=fixture();d["TakerBuyQuote"]=np.nan
        x,_=signals(d,Config(use_flow=True))
        self.assertFalse(x[[f"{k}_{side}" for k in SETUPS for side in ["Long","Short"]]].any().any())

    def test_fee_risk(self):
        loss,reward,e=quote_risk(100,99,102,1,5,3)
        self.assertGreater(loss,1)
        self.assertLess(reward,2)
        self.assertGreater(e,100)
        a,b,_=quote_risk(100,101,98,-1,5,3)
        self.assertGreater(a,1)
        self.assertLess(b,2)

    def test_backtest_next_open_and_stop_priority(self):
        x,_=signals(fixture())
        x["Pullback_Long"]=False;i=300
        x.loc[x.index[i],["Close","ATR","StopLong","Pullback_Long"]]=[100.,1.,99.,True]
        x.loc[x.index[i+1],["Open","High","Low","Close"]]=[100.2,104.,98.,101.]
        t,stats=paper_test(x,"Pullback",1,Config(fee_bps=0,slip_bps=0,max_stop_pct=3.,max_stop_atr=4.))
        self.assertEqual(len(t),1)
        self.assertAlmostEqual(t.진입.iloc[0],100.2)
        self.assertEqual(t.사유.iloc[0],"손절")
        self.assertEqual(t.진입.iloc[0],x.Open.iloc[i+1])
        self.assertAlmostEqual(t.R.iloc[0],-1.)

    def test_short_gap_stop(self):
        x,_=signals(fixture());x["Pullback_Short"]=False;i=300
        x.loc[x.index[i],["Close","ATR","StopShort","Pullback_Short"]]=[100.,1.,101.,True]
        x.loc[x.index[i+1],["Open","High","Low","Close"]]=[100.,100.5,99.5,100.]
        x.loc[x.index[i+2],["Open","High","Low","Close"]]=[103.,104.,102.,103.]
        t,_=paper_test(x,"Pullback",-1,Config(fee_bps=0,slip_bps=0,max_stop_pct=3.))
        self.assertEqual(t.사유.iloc[0],"갭 손절")
        self.assertEqual(t.청산.iloc[0],103)
        self.assertEqual(t.R.iloc[0],-3.)

    def test_missing_trade_excluded(self):
        x,_=signals(fixture());x["Breakout_Long"]=False;i=300
        x.loc[x.index[i],["Close","ATR","StopLong","Breakout_Long"]]=[100.,1.,99.,True]
        x.loc[x.index[i+1],["Open","High","Low","Close"]]=[100.,100.5,99.5,100.]
        x.loc[x.index[i+2],["Open","High","Low","Close"]]=np.nan
        t,stats=paper_test(x,"Breakout",1,Config(fee_bps=0,slip_bps=0))
        self.assertTrue(t.empty);self.assertEqual(stats["데이터 누락 제외"],1)

if __name__=="__main__":unittest.main(verbosity=2)
