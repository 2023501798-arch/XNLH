"""Real entrypoints in private source trees; no host dotenv/data/network."""
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def private_tree(tmp_path):
    files = subprocess.check_output(['git', '-C', str(ROOT), 'ls-files', 'quant', 'contracts'], text=True)
    for name in files.splitlines():
        source = ROOT / name
        # Pure contract data is part of the imported source payload, not host state.
        if source.suffix == '.py' or (name.startswith('contracts/') and source.suffix == '.json'):
            target = tmp_path / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    legacy = tmp_path / 'quant/data'
    legacy.mkdir(exist_ok=True)
    for file in ('hyperliquid_1h.db', 'alpha_os.db'):
        with sqlite3.connect(legacy / file) as conn:
            conn.execute('CREATE TABLE sentinel(marker TEXT)')
            conn.execute("INSERT INTO sentinel VALUES ('legacy_B')")
    return tmp_path


CHILD = r'''
import os,sys,socket,sqlite3,hashlib,contextlib,io
from pathlib import Path
from urllib.parse import unquote,urlparse
from types import SimpleNamespace
base=Path(sys.argv[1]).resolve(); mode=sys.argv[2]; selected=base/'selected'
sys.path[:0]=[str(base),str(base/'quant')]
import dotenv
real_load_dotenv=dotenv.load_dotenv
def private_dotenv(path,*a,**k):
    permitted=base/'dashboard.env' if mode=='dotenv_extra' else base/'quant/.env.dashboard'
    if mode.startswith('dotenv_') and Path(path).resolve()==permitted:
        return real_load_dotenv(path,*a,**k)
    return False
dotenv.load_dotenv=private_dotenv
dotenv.find_dotenv=lambda *a,**k:''
def blocked(*a,**k): raise AssertionError('network forbidden')
socket.socket.connect=blocked; socket.create_connection=blocked; socket.getaddrinfo=blocked
original=sqlite3.connect;opened=[]
def connect(path,*a,**k):
    text=str(path)
    if text!=':memory:':
        file=unquote(urlparse(text).path) if text.startswith('file:') else text
        target=Path(file).resolve();assert target.is_relative_to(base),str(target)
        opened.append(str(target))
    return original(path,*a,**k)
sqlite3.connect=connect
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
if mode in ('missing','zero','corrupt','valid','unconfigured','dotenv_extra','dotenv_dashboard'):
    from quant.universe import config as uc
    from quant.trading.pool_bridge import _universe_db_path
    from quant.dashboard import app as da
    legacy=base/'quant/data/hyperliquid_1h.db';before=digest(legacy)
    expected=legacy if mode=='unconfigured' else selected/'hyperliquid_1h.db'
    if not mode.startswith('dotenv_'):
        assert Path(uc._STOCK_PERP_DB_PATH)==expected,uc._STOCK_PERP_DB_PATH
    assert Path(da.STOCK_PERP_DB)==expected,da.STOCK_PERP_DB
    assert Path(uc._DB_PATH)==Path(_universe_db_path())==Path(da.UNIVERSE_DB)==base/'quant/universe/universe.db'
    existed=expected.exists();opened.clear()
    query=da.query_db(da.STOCK_PERP_DB,'SELECT marker FROM sentinel')
    if mode=='unconfigured':assert query==[{'marker':'legacy_B'}],query
    else:
        da.subprocess.run=lambda *a,**k:SimpleNamespace(stdout='')
        import base64
        response=da.app.test_client().get('/api/pool',headers={'Authorization':'Basic '+base64.b64encode(b'probe:probe').decode()})
        assert response.status_code==200,response.get_data(as_text=True)
        stock=response.get_json()['stock_perp']
        if mode=='valid':assert stock['symbols']==1 and stock.get('valid',True) is True,stock
        else:assert stock.get('valid') is False and stock.get('error'),stock
        assert str(legacy) not in opened,opened
    assert digest(legacy)==before and expected.exists()==existed
elif mode=='watcher':
    from quant.hl.feed_watch import FeedWatcher
    import quant.hl.feed_watch as module
    legacy=base/'quant/data/alpha_os.db';before=digest(legacy)
    w=FeedWatcher();assert Path(w.db_path)==selected/'alpha_os.db',w.db_path
    assert not Path(w.db_path).exists()
    assert w.check_candles_freshness(['CRWV'])['is_fresh'] is False
    module._resolve_host_cached=lambda host:'8.8.8.8'
    module.requests.post=lambda *a,**k:SimpleNamespace(status_code=200,json=lambda:[])
    assert w.fetch_candles('CRWV')==[] and not Path(w.db_path).exists()
    bar={'ts':'2026-10-01 00:00:00','symbol':'CRWV','open':1,'high':2,'low':1,'close':2,'volume':1}
    w.fetch_candles=lambda *a,**k:[bar]
    assert w.sync_candles_to_db(['CRWV'])==1
    with original(w.db_path) as conn:assert conn.execute('SELECT COUNT(*) FROM ohlcv_1h').fetchone()[0]==1
    assert digest(legacy)==before
    other=base/'another';os.environ['XNLH_DATA_DIR']=str(other)
    assert Path(FeedWatcher().db_path)==other/'alpha_os.db'
    assert Path(FeedWatcher(db_path=selected/'override.db').db_path)==selected/'override.db'
    for bad in ('','  ','bad\x00path'):
        try:FeedWatcher(db_path=bad)
        except (ValueError,TypeError):pass
        else:raise AssertionError('invalid explicit path silently accepted')
    for method in (w.check_candles_freshness,w.sync_candles_to_db):
        try:method(['CRWV'],target_db='')
        except (ValueError,TypeError):pass
        else:raise AssertionError('empty target override silently accepted')
elif mode=='watcher_errors':
    from quant.hl.feed_watch import FeedWatcher
    selected.mkdir()
    for name,body in [('zero.db',b''),('bad.db',b'invalid sqlite'*100)]:
        path=selected/name;path.write_bytes(body);before=digest(path)
        result=FeedWatcher(db_path=path).check_candles_freshness(['CRWV'])
        assert result['is_fresh'] is False and result.get('error'),result
        assert digest(path)==before
    import quant.hl.feed_watch as module
    missing=selected/'race.db';real_exists=module.os.path.exists
    module.os.path.exists=lambda path:True if str(path)==str(missing) else real_exists(path)
    result=FeedWatcher(db_path=missing).check_candles_freshness(['CRWV'])
    assert result['is_fresh'] is False and not missing.is_file(),result
elif mode=='auditor':
    from quant.hl.signal_auditor import SignalAuditor
    legacy=base/'quant/data/alpha_os.db';before=digest(legacy)
    a=SignalAuditor();assert Path(a.db_path)==selected/'alpha_os.db',a.db_path
    assert Path(a.audit_db_path)==selected/'signal_audit.db' and Path(a.audit_db_path).is_file()
    assert a.load_candles('CRWV').empty and not Path(a.db_path).exists()
    input=selected/'custom.db'
    with original(input) as conn:
        conn.execute('CREATE TABLE ohlcv_1h(ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
        conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-10-01 00:00:00','CRWV',1,2,1,2,1)")
    input_before=digest(input)
    a2=SignalAuditor(db_path=input);assert Path(a2.audit_db_path)==selected/'signal_audit.db'
    assert len(a2.load_candles('CRWV'))==1 and digest(input)==input_before
    a3=SignalAuditor(audit_db_path=selected/'another-audit.db');assert Path(a3.db_path)==selected/'alpha_os.db'
    assert digest(legacy)==before and not (base/'quant/data/signal_audit.db').exists()
    for name in ('db_path','audit_db_path'):
        for bad in ('',' ','bad\x00path'):
            try:SignalAuditor(**{name:bad})
            except (ValueError,TypeError):pass
            else:raise AssertionError('invalid explicit path silently accepted')
    linked=selected/'alias.db';os.link(input,linked)
    for output in (input,linked):
        try:SignalAuditor(db_path=input,audit_db_path=output)
        except ValueError:pass
        else:raise AssertionError('audit output aliases input')
    assert digest(input)==input_before
elif mode=='legacy_tools':
    from quant.hl.feed_watch import FeedWatcher
    from quant.hl.signal_auditor import SignalAuditor
    assert Path(FeedWatcher().db_path)==base/'quant/data/alpha_os.db'
    a=SignalAuditor();assert Path(a.db_path)==base/'quant/data/alpha_os.db'
    assert Path(a.audit_db_path)==base/'quant/data/signal_audit.db'
elif mode=='cli':
    from quant.hl import feed_watch,signal_auditor
    sys.argv=['feed_watch','--check','--symbols','CRWV'];buf=io.StringIO()
    with contextlib.redirect_stdout(buf):feed_watch.main()
    assert str(selected/'alpha_os.db') in buf.getvalue(),buf.getvalue()
    explicit=base/'override.db';sys.argv=['feed_watch','--check','--db',str(explicit)];buf=io.StringIO()
    with contextlib.redirect_stdout(buf):feed_watch.main()
    assert str(explicit) in buf.getvalue() and not explicit.exists()
    sys.argv=['signal_auditor','--symbols','','--db',str(explicit)]
    with contextlib.redirect_stdout(io.StringIO()):signal_auditor.main()
    assert (selected/'signal_audit.db').exists() and not explicit.exists()
else:raise AssertionError(mode)
'''


@pytest.mark.parametrize('mode', ['missing','zero','corrupt','valid','unconfigured',
                                  'watcher','watcher_errors','auditor','legacy_tools','cli','dotenv_extra','dotenv_dashboard'])
def test_real_nonbacktest_boundaries(private_tree, mode):
    base = private_tree
    chosen = base / 'selected/hyperliquid_1h.db'
    if mode in ('zero','corrupt','valid'):
        chosen.parent.mkdir()
    if mode == 'zero':
        chosen.touch()
    elif mode == 'corrupt':
        chosen.write_bytes(b'not a sqlite database' * 100)
    elif mode == 'valid':
        with sqlite3.connect(chosen) as conn:
            conn.execute('CREATE TABLE sentinel(marker TEXT)')
            conn.execute("INSERT INTO sentinel VALUES ('selected_A')")
            conn.execute('CREATE TABLE ohlcv_1h(ts TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL)')
            conn.execute("INSERT INTO ohlcv_1h VALUES ('2026-10-01 00:00:00','XYZ-CRWV',1,2,1,2,1)")
    env = {'PATH':os.environ['PATH'], 'HOME':str(base), 'PYTHONDONTWRITEBYTECODE':'1',
           'PYTHON_DOTENV_DISABLED':'1', 'DASHBOARD_USER':'probe', 'DASHBOARD_PASS':'probe'}
    if mode.startswith('dotenv_'):
        env['PYTHON_DOTENV_DISABLED'] = '0'
        file = base / 'dashboard.env' if mode=='dotenv_extra' else base/'quant/.env.dashboard'
        file.write_text('XNLH_DATA_DIR='+str(base/'selected')+'\n')
        if mode=='dotenv_extra':
            env['DASHBOARD_ENV_FILE'] = str(file)
    if mode not in ('unconfigured','legacy_tools','dotenv_extra','dotenv_dashboard'):
        env['XNLH_DATA_DIR'] = str(base / 'selected')
    result = subprocess.run([sys.executable, '-', str(base), mode], input=CHILD,
                            cwd=base, env=env, text=True, capture_output=True, timeout=40)
    assert result.returncode == 0, result.stdout + result.stderr
