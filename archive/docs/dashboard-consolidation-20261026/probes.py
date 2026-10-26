"""Offline reproduction of dashboard display boundaries, not a strategy backtest."""
from pathlib import Path
from unittest.mock import patch
import sys, os, sqlite3, tempfile, json, base64, subprocess, runpy, socket
from datetime import datetime, timezone, timedelta
ROOT=Path(__file__).resolve().parents[1]
OUT=Path(__file__).resolve().parent
for d in [ROOT,ROOT/'quant',ROOT/'quant/tests']:
    sys.path.insert(0,str(d))
os.environ['PYTHON_DOTENV_DISABLED']='1'
os.environ['DASHBOARD_USER']='fixture'
os.environ['DASHBOARD_PASS']='fixture-pass'
for key in list(os.environ):
    if key.startswith(('HL_','BINANCE_','OKX_','TELEGRAM_','TG_')):os.environ.pop(key,None)
def forbidden(*a,**k):raise AssertionError('No live network')
results={}
with tempfile.TemporaryDirectory(dir=OUT) as directory:
    os.environ['XNLH_DATA_DIR']=directory
    import dashboard.app as dash
    dash._price_thread_started=True
    with patch.object(socket.socket,'connect',forbidden),patch.object(dash,'_ensure_price_thread',lambda:None):
        root=Path(directory)
        dash.DB_TRADING=str(root/'trading.db');dash.DB_ALPHA=str(root/'alpha.db')
        now=datetime.now(timezone.utc)
        ts=now.strftime('%Y-%m-%d %H:%M:%S')
        old=(now-timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')
        with sqlite3.connect(dash.DB_TRADING) as c:
            c.executescript('CREATE TABLE equity(ts,equity); CREATE TABLE position_snapshots(ts,symbol,size,entry_price,mark_price); CREATE TABLE shadow_state(key,value); CREATE TABLE pool_symbols(symbol,config); CREATE TABLE signals(ts,symbol,direction,score,confidence,reason,alpha_name,status);')
            c.execute('INSERT INTO equity VALUES (?,1000)',(ts,))
            c.execute('INSERT INTO position_snapshots VALUES (?,?,1,100,110)',(ts,'CRWV'))
            c.execute('INSERT INTO pool_symbols VALUES (?,?)',('CRWV',json.dumps({'weight':1})))
            c.execute('INSERT INTO shadow_state VALUES (?,?)',('base_capital','1000'))
            c.execute('INSERT INTO signals VALUES (?,?,?,?,?,?,?,?)',('invalid-time','CRWV','LONG',0,.8,'known-record','dual_mode_1h','EXECUTED'))
        with sqlite3.connect(dash.DB_ALPHA) as c:
            c.execute('CREATE TABLE ohlcv_1h(ts,symbol,close)')
            c.execute('INSERT INTO ohlcv_1h VALUES (?,?,80)',(old,'CRWV'))
        dash._POOL_CACHE.update(ts=0,rows=None)
        dash._CACHE_STORE.clear()
        dash.PRICE_CACHE={'data':{},'last_updated':0}
        client=dash.app.test_client()
        client.environ_base['HTTP_AUTHORIZATION']='Basic '+base64.b64encode(b'fixture:fixture-pass').decode()
        response=client.get('/api/position_monitor')
        pm=response.json
        assert response.status_code==200 and pm['valid'] is True
        assert pm['prices']['CRWV']['stale'] is True and pm['equity']==970 and pm['ledger_equity']==1000
        results['stale_quote_revalues_fresh_ledger']={'status_code':response.status_code,'valid':pm['valid'],'quote':pm['prices']['CRWV'],'ledger_equity':pm['ledger_equity'],'display_equity':pm['equity']}
        response=client.get('/api/signals')
        assert response.status_code==200 and response.json==[]
        results['invalid_signal_time_is_empty_success']={'status_code':response.status_code,'rows':response.json,'source_records':1}
        with sqlite3.connect(dash.DB_TRADING) as c:
            c.execute('DROP TABLE shadow_state')
            c.execute('DELETE FROM position_snapshots')
            c.execute('INSERT INTO position_snapshots VALUES (?,?,0,0,0)',(ts,'__FLAT__'))
        dash._CACHE_STORE.clear()
        response=client.get('/api/position_monitor')
        assert response.status_code==200 and response.json['valid'] is True and response.json['base_capital']==0
        results['missing_baseline_is_zero_success']={'status_code':response.status_code,'valid':response.json['valid'],'equity':response.json['equity'],'base_capital':response.json['base_capital'],'total_pnl':response.json['total_pnl']}
        results['stale_quote_payload_for_browser']=pm
(OUT/'probes.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in results.items() if k!='stale_quote_payload_for_browser'},ensure_ascii=False,indent=2))
