"""Finite F4 observation: the current default evaluator receives a forming bar."""
from datetime import datetime, timedelta, timezone
import sqlite3
import pandas as pd
from quant.hl import feed_watch
from quant.universe import rolling_engine

def test_actual_feed_and_evaluator_cutoff_boundary(tmp_path,monkeypatch):
    now=datetime(2026,10,27,12,15,tzinfo=timezone.utc)
    hour=now.replace(minute=0)
    candles=[]
    for i in range(96):
        ts=hour-timedelta(hours=95-i)
        candles.append(dict(t=int(ts.timestamp()*1000),o='100',h='103',l='99',c='101',v='100'))
    monkeypatch.setattr(feed_watch.time,'time',lambda:now.timestamp())
    monkeypatch.setattr(feed_watch,'_resolve_host_cached',lambda _:'1.1.1.1')
    class Reply:
        status_code=200
        def json(self):return candles
    monkeypatch.setattr(feed_watch.requests,'post',lambda *a,**k:Reply())
    path=tmp_path/'history.db'
    bars=feed_watch.FeedWatcher(db_path=str(path)).fetch_candles('GME',hours=120)
    assert bars[-1]['ts']=='2026-10-27 12:00:00'
    with sqlite3.connect(path) as c:
        c.execute('CREATE TABLE ohlcv_1h(ts,symbol,open,high,low,close,volume)')
        c.executemany('INSERT INTO ohlcv_1h VALUES (:ts,:symbol,:open,:high,:low,:close,:volume)',bars)
    monkeypatch.setattr(rolling_engine,'_STOCK_PERP_DB_PATH',str(path))
    seen=[]
    real=rolling_engine._generate_signal
    def spy(symbol,code,df):
        seen.append(df['ts'].max())
        return real(symbol,code,df)
    monkeypatch.setattr(rolling_engine,'_generate_signal',spy)
    rolling_engine.evaluate_symbol('GME','GME',eval_date='2026-10-27')
    assert seen[-1]==pd.Timestamp(hour)
    rolling_engine.evaluate_symbol('GME','GME',eval_date='2026-10-27',cutoff_date='2026-10-27')
    assert seen[-1]<pd.Timestamp('2026-10-27',tz='UTC')
