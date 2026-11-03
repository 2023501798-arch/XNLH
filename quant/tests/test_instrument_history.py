"""Real catalog -> native candle HTTP -> isolated history/evaluation boundaries."""
import copy
import importlib
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
import sqlite3
from types import SimpleNamespace

import pytest

from quant.tests.test_instrument_catalog import transport, scan, find

AT = '2026-10-29 12:00:00'
HOUR = 3600000


@pytest.fixture
def setup(monkeypatch, tmp_path):
    from quant.hl import instruments as catalog
    from quant.hl import history
    monkeypatch.setattr(catalog.time, 'sleep', lambda _: None)
    client, state = transport(monkeypatch)
    rules = catalog.load_rules()
    for dex in ('xyz', 'para', 'mkts', 'io'):
        rules['reviewed_instruments'][f'hyperliquid/{dex}/{dex}:ACME'] = {
            'asset_class': 'equity', 'market': 'US', 'underlying_id': 'ACME',
            'source': 'private fixture classification'}
    data = scan(catalog, client, at=AT, rules=rules)
    previous_post = client._session.post
    state['candles'] = {}
    def post(url, json, timeout):
        if json['type'] != 'candleSnapshot':
            return previous_post(url, json, timeout)
        state['calls'].append(copy.deepcopy(json))
        raw = state['candles'].get(json['req']['coin'], [])
        if isinstance(raw, Exception):
            raise raw
        if isinstance(raw, int):
            return SimpleNamespace(status_code=raw, text='fixture')
        if state.get('filter_bounds', True):
            raw = [x for x in raw if json['req']['startTime'] <= x['t'] <= json['req']['endTime']]
        return SimpleNamespace(status_code=200, json=lambda: copy.deepcopy(raw))
    monkeypatch.setattr(client._session, 'post', post)
    workspace = history.HistoryWorkspace(tmp_path / 'offline', data)
    return history, client, state, data, workspace


def candles(coin, start, end, price=100.0):
    result = []
    for t in range(start, end, HOUR):
        # Repeatable nonconstant hourly path; this is a boundary fixture, not a return claim.
        hour = (t // HOUR) % 24
        o = price + hour * .02
        close = o + (1.0 if hour == 14 else -.1)
        result.append(dict(s=coin, i='1h', t=t, T=t+HOUR-1,
                           o=str(o), h=str(max(o, close)+.1),
                           l=str(min(o, close)-.1), c=str(close), v='12', n=1))
    return result


def bounds(days=92):
    end = int(datetime.strptime(AT, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp()*1000)
    return end-days*24*HOUR, end


def prepare(setup, dex='para', days=92, price=100):
    history, client, state, data, work = setup
    start, end = bounds(days)
    state['candles'][dex+':ACME'] = candles(dex+':ACME', start, end, price)
    item = find(data, dex)
    result = work.refresh(client, item['key'], as_of=AT, hours=days*24)
    return item, result


def test_four_same_names_use_native_requests_and_separate_storage(setup):
    history, client, state, data, work = setup
    for idx, dex in enumerate(('xyz', 'para', 'mkts', 'io')):
        item, result = prepare(setup, dex, price=100+idx*100)
        assert result['status'] == 'ok'
        frame = work.frame(item['key'], as_of=AT)
        assert len(frame) == 92*24
        assert frame.iloc[0]['open'] == pytest.approx(100+idx*100+.24)
    assert {p['req']['coin'] for p in state['calls'] if p['type']=='candleSnapshot'} == {
        'xyz:ACME','para:ACME','mkts:ACME','io:ACME'}
    assert all(p['req']['endTime'] == bounds()[1]-1 for p in state['calls'] if p['type']=='candleSnapshot')
    assert work.readiness(find(data,'para')['key'], cutoff='2026-10-29', as_of=AT)['ready']


@pytest.mark.parametrize('bad', ['foreign', 'interval', 'forming', 'future', 'unaligned',
                                 'bad_end', 'nan', 'negative_volume', 'bad_range',
                                 'conflicting_duplicate', 'bool_timestamp', 'missing'])
def test_whole_response_validation_is_atomic_and_error_cannot_be_good(setup, bad):
    history, client, state, data, work = setup
    item, _ = prepare(setup)
    before = work.frame(item['key'], as_of=AT).copy()
    raw = copy.deepcopy(state['candles']['para:ACME'])
    c = raw[-1]
    if bad == 'foreign': c['s'] = 'xyz:ACME'
    elif bad == 'interval': c['i'] = '5m'
    elif bad in ('forming', 'future'):
        c['t'] = bounds()[1] + (HOUR if bad=='future' else 0)
        c['T'] = c['t']+HOUR-1
    elif bad == 'unaligned': c['t'] += 1
    elif bad == 'bad_end': c['T'] += 1
    elif bad == 'nan': c['c'] = 'NaN'
    elif bad == 'negative_volume': c['v'] = '-1'
    elif bad == 'bad_range': c['h'] = '1'
    elif bad == 'conflicting_duplicate':
        raw.append(copy.deepcopy(c));raw[-1]['v'] = '99'
    elif bad == 'bool_timestamp': c['t'] = True
    else: del c['s']
    state['candles']['para:ACME'] = raw
    state['filter_bounds'] = False
    result = work.refresh(client,item['key'],as_of=AT,hours=92*24,incremental=False)
    assert result['status'] == 'error'
    assert work.frame(item['key'],as_of=AT).equals(before)
    assert not work.readiness(item['key'],cutoff='2026-10-29',as_of=AT)['ready']


@pytest.mark.parametrize('response', [429, []])
def test_failed_or_empty_response_does_not_reuse_prior_good_readiness(setup,response):
    history, client, state, data, work = setup
    item, _ = prepare(setup)
    state['candles']['para:ACME'] = response
    result = work.refresh(client,item['key'],as_of=AT,hours=92*24)
    assert result['status'] != 'ok' if response==429 else result['received_bars']==0
    ready = work.readiness(item['key'],cutoff='2026-10-29',as_of=AT)
    assert not ready['ready']


def test_identical_duplicates_idempotence_and_gap_repair(setup):
    history, client, state, data, work = setup
    start,end = bounds()
    raw=candles('para:ACME',start,end)
    state['candles']['para:ACME'] = raw[:100]+raw[101:]+[raw[0]]
    key=find(data,'para')['key']
    assert work.refresh(client,key,as_of=AT,hours=92*24)['status']=='ok'
    # Gap must be in the actual 90D evaluation span.
    cutoff='2026-10-29'
    assert not work.readiness(key,cutoff=cutoff,as_of=AT)['ready']
    state['candles']['para:ACME']=raw
    work.refresh(client,key,as_of=AT,hours=92*24)
    work.refresh(client,key,as_of=AT,hours=92*24)
    assert len(work.frame(key,as_of=AT))==len(raw)
    assert work.readiness(key,cutoff=cutoff,as_of=AT)['ready']


def test_short_history_never_invents_90_day_qualification(setup):
    item, result=prepare(setup,days=5)
    ready=setup[4].readiness(item['key'],cutoff='2026-10-29',as_of=AT)
    assert not ready['ready'] and ready['missing_bars']>0
    assert ready['state']=='insufficient_history'


def test_rules_or_generation_change_cannot_borrow_old_series(setup):
    history, client, state, data, work=setup
    item,_=prepare(setup)
    from quant.hl import instruments as catalog
    state['payloads']['para'][0]['universe'][0]['szDecimals']=2
    changed=scan(catalog,client,data,AT)
    other=history.HistoryWorkspace(work.root,changed)
    assert other.frame(item['key'],as_of=AT).empty
    assert not other.readiness(item['key'],cutoff='2026-10-29',as_of=AT)['ready']
    assert len(work.frame(item['key'],as_of=AT))>0


def test_stale_catalog_and_unreviewed_classification_block_assessment(setup):
    history, client, state, data, work=setup
    item,_=prepare(setup)
    with pytest.raises(ValueError,match='stale|current'):
        work.frame(item['key'],as_of='2026-10-30 12:00:00')
    from quant.hl import instruments as catalog
    changed=scan(catalog,client,data,AT,rules=catalog.load_rules())
    other=history.HistoryWorkspace(work.root,changed)
    ready=other.readiness(item['key'],cutoff='2026-10-29',as_of=AT)
    assert not ready['ready'] and ready['state']=='classification_required'


def test_workspace_refuses_live_dirs_links_and_other_databases(setup,tmp_path):
    history,client,state,data,work=setup
    root=__import__('pathlib').Path(__file__).resolve().parents[2]
    for folder in (root/'data'/'m2',root/'quant'/'universe',root):
        with pytest.raises(ValueError):
            history.HistoryWorkspace(folder,data)
    link=tmp_path/'linked';link.symlink_to(work.root,target_is_directory=True)
    with pytest.raises(ValueError):
        history.HistoryWorkspace(link,data)
    bad=tmp_path/'bad';bad.mkdir()
    with sqlite3.connect(bad/'catalog_history.sqlite') as conn:
        conn.execute('CREATE TABLE sentinel(x)')
    with pytest.raises(ValueError):
        history.HistoryWorkspace(bad,data)


def test_real_offline_pipeline_is_private_exact_and_nonpublishing(setup,monkeypatch):
    from quant.universe import catalog_pipeline as pipeline
    from quant.universe import rolling_engine, context_features, quality_scorer
    history,client,state,data,work=setup
    for dex in ('xyz','para','mkts','io'):
        prepare(setup,dex,days=96,price=100)
    # Any legacy loader/host DB usage would fail this actual pipeline.
    def forbidden(*args,**kwargs):
        raise AssertionError('legacy global data route used')
    monkeypatch.setattr(rolling_engine,'_load_1h_data',forbidden)
    monkeypatch.setattr(context_features,'_load_ohlcv',forbidden)
    monkeypatch.setattr(quality_scorer,'_calc_correlation',forbidden)
    from quant.trading import signal_builder
    monkeypatch.setattr(signal_builder,'classify_session',forbidden)
    keys=[find(data,d)['key'] for d in ('xyz','para','mkts','io')]
    report=pipeline.evaluate_catalog(work,keys,['2026-10-26','2026-10-27','2026-10-28','2026-10-29'],as_of=AT)
    assert report['mode']=='offline_only' and not report['production_publish']
    assert report['model_clock'] == 'us_dst_kr_fixed_utc'
    assert len(report['instruments'])==4
    with sqlite3.connect(report['evaluation_db']) as conn:
        assert conn.execute('SELECT count(*) FROM rolling_eval').fetchone()[0]==4*4*3
        assert conn.execute('SELECT count(*) FROM asset_scores').fetchone()[0]==16
        assert conn.execute('SELECT count(*) FROM context_features').fetchone()[0]==16
        assert not conn.execute("SELECT name FROM sqlite_master WHERE name IN ('pool_symbols','kv')").fetchall()
    assert all(not x['execution_enabled'] for x in report['bridge'])
    assert len({x['instrument_key'] for x in report['bridge']})==len(report['bridge'])
    assert all(x['underlying_id']=='ACME' for x in report['bridge'])
    assert report['cohort_scope']=='explicit_catalog_contracts_not_production_universe'
    assert report['ranking_executed']
    assert report['inputs_digest']


@pytest.mark.parametrize('code,session', [('EWY','US'),('KORU','KR')])
def test_explicit_frame_default_parity_and_market_binding(monkeypatch,code,session):
    from quant.universe import rolling_engine as rolling
    from quant.trading import signal_builder
    import pandas as pd
    start,end=bounds(92)
    raw=candles('para:ACME',start,end)
    frame=pd.DataFrame([dict(ts=pd.Timestamp(x['t'],unit='ms',tz='UTC'),
                            open=float(x['o']),high=float(x['h']),low=float(x['l']),
                            close=float(x['c']),volume=float(x['v'])) for x in raw])
    monkeypatch.setattr(rolling,'_load_1h_data',lambda _:frame.copy())
    # EWY is the existing explicit US-session exception, so no host volume detection.
    default=rolling.evaluate_symbol(code,code,'2026-10-29',cutoff_date='2026-10-29')
    explicit=rolling.evaluate_symbol(code,code,'2026-10-29',cutoff_date='2026-10-29',
                                     ohlcv=frame,session=session)
    assert [asdict(e) for e in default]==[asdict(e) for e in explicit]
    data=frame.assign(symbol='new:ACME')
    assert signal_builder.build_breakout_opening_signal('new:ACME',data,session='US') is not None
    with pytest.raises(ValueError):
        signal_builder.build_breakout_opening_signal('new:ACME',data,session='arbitrary')


def test_future_assessment_dates_rejected_before_output(setup):
    from quant.universe.catalog_pipeline import evaluate_catalog
    key=find(setup[3],'para')['key']
    with pytest.raises(ValueError,match='future'):
        evaluate_catalog(setup[4],[key],['2026-10-30'],as_of=AT)


def test_native_http_weight_budget_and_timeout_preserve_data(setup,monkeypatch):
    import requests
    history,client,state,data,work=setup
    weights=[]
    client.request_limiter=SimpleNamespace(acquire=weights.append)
    item,result=prepare(setup)
    assert weights==[20+(92*24+59)//60]
    state['candles']['para:ACME']=requests.Timeout('fixture')
    assert work.refresh(client,item['key'],as_of=AT,hours=92*24)['status']=='error'
    assert len(work.frame(item['key'],as_of=AT))==92*24
    assert not work.readiness(item['key'],cutoff='2026-10-29',as_of=AT)['ready']


def test_generation_change_isolated_even_when_spec_is_identical(setup):
    history,client,state,data,work=setup
    item,_=prepare(setup)
    from quant.hl import instruments as catalog
    state['payloads']['para'][0]['universe'][0]['isDelisted']=True
    delisted=scan(catalog,client,data,AT)
    state['payloads']['para'][0]['universe'][0]['isDelisted']=False
    relisted=scan(catalog,client,delisted,AT)
    assert find(relisted,'para')['generation']>item['generation']
    other=history.HistoryWorkspace(work.root,relisted)
    assert other.frame(item['key'],as_of=AT).empty


def test_exact_preview_does_not_register_symbols_or_write_pools(setup,monkeypatch):
    from quant.trading import pool_bridge
    history,client,state,data,work=setup
    keys=[find(data,d)['key'] for d in ('xyz','para','mkts','io')]
    def forbidden(*args,**kwargs):
        raise AssertionError('legacy pool path used')
    monkeypatch.setattr(pool_bridge,'sync_pool',forbidden)
    monkeypatch.setattr(pool_bridge,'_cfg_from_universe_table',forbidden)
    monkeypatch.setattr(pool_bridge,'_cfg_from_hl_resolver',forbidden)
    result=pool_bridge.preview_catalog_contracts(data,keys,as_of=AT)
    assert len(result)==4
    assert len({x['asset_id'] for x in result})==4
    assert all(not x['execution_enabled'] and not x['selection_enabled'] for x in result)
    assert [x['native_coin'] for x in result]==['xyz:ACME','para:ACME','mkts:ACME','io:ACME']
    with pytest.raises(ValueError):
        pool_bridge.preview_catalog_contracts(data,['hyperliquid/io/xyz:ACME'],as_of=AT)


def test_positive_actual_v2_and_preview_are_not_vacuous(setup,monkeypatch):
    from quant.universe.catalog_pipeline import evaluate_catalog
    history,client,state,data,work=setup
    start,end=bounds(96)
    raw=candles('para:ACME',start,end)
    for row in raw:
        hr=(row['t']//HOUR)%24
        if hr in (15,16,17,18,19,20):
            o=101.3+min(hr-15,3)
            c=o+.8
            row.update(o=str(o),c=str(c),h=str(c+.1),l=str(o-.1))
    state['candles']['para:ACME']=raw
    key=find(data,'para')['key']
    assert work.refresh(client,key,as_of=AT,hours=96*24)['status']=='ok'
    connect=sqlite3.connect
    def private_only(path,*args,**kwargs):
        from pathlib import Path
        text=str(path)
        if text.startswith('file:'):
            from urllib.parse import urlparse,unquote
            text=unquote(urlparse(text).path)
        assert Path(text).resolve().is_relative_to(work.root)
        return connect(path,*args,**kwargs)
    monkeypatch.setattr(sqlite3,'connect',private_only)
    report=evaluate_catalog(work,[key],['2026-10-26','2026-10-27','2026-10-28','2026-10-29'],as_of=AT)
    assert report['candidates'] and report['bridge']
    assert report['candidates'][0]['symbol']==key
    assert report['bridge'][0]['instrument_key']==key
    assert not report['bridge'][0]['execution_enabled']


def test_data_after_cutoff_cannot_change_earlier_evaluation(setup):
    from quant.universe.catalog_pipeline import evaluate_catalog
    history,client,state,data,work=setup
    item,_=prepare(setup,days=96)
    key=item['key']
    dates=['2026-10-26','2026-10-27','2026-10-28']
    first=evaluate_catalog(work,[key],dates,as_of=AT)
    end=__import__('quant.hl.history',fromlist=['cutoff_ms']).cutoff_ms(dates[-1])
    series=work.series(item)
    with work.connect() as conn:
        conn.execute('UPDATE candles SET open=open*9,high=high*9,low=low*9,close=close*9 WHERE series=? AND t>=?',
                     (series,end))
    second=evaluate_catalog(work,[key],dates,as_of=AT)
    for table in ('rolling_eval','asset_scores'):
        with sqlite3.connect(first['evaluation_db']) as a, sqlite3.connect(second['evaluation_db']) as b:
            assert a.execute('SELECT * FROM '+table+' ORDER BY symbol,eval_date').fetchall()==b.execute(
                'SELECT * FROM '+table+' ORDER BY symbol,eval_date').fetchall()


def test_run_daily_offline_dispatch_cannot_open_host_databases(setup,tmp_path):
    import subprocess,sys,json,os
    from pathlib import Path
    history,client,state,data,work=setup
    item,_=prepare(setup)
    catalog=tmp_path/'catalog.json'
    catalog.write_text(json.dumps(data))
    code = """import sys,runpy,os
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sys.argv=sys.argv[2:]
def guard(event,args):
    if event=='sqlite3.connect':
        from urllib.parse import urlparse,unquote
        text=str(args[0])
        if text.startswith('file:'):
            text=unquote(urlparse(text).path)
        path=Path(text).resolve()
        assert path.is_relative_to(root), 'host database access: '+str(path)
sys.addaudithook(guard)
runpy.run_module('quant.universe.run_daily',run_name='__main__')
"""
    # Actual module entry, dispatches before main's live lock/init_db.
    cmd=[sys.executable,'-B','-c',code,str(work.root),'run_daily','catalog-readiness',
         '--catalog',str(catalog),'--workspace',str(work.root),
         '--instrument',item['key'],'--eval-date','2026-10-29','--at',AT]
    env=dict(os.environ,PYTHON_DOTENV_DISABLED='1',PYTHONDONTWRITEBYTECODE='1')
    result=subprocess.run(cmd,cwd=Path(__file__).resolve().parents[2],env=env,text=True,
                          capture_output=True,timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
    assert json.loads(result.stdout)[item['key']]['2026-10-29']['ready']


def test_deleted_store_requires_explicit_reinitialization_and_refetch(setup):
    history,client,state,data,work=setup
    item,_=prepare(setup)
    work.path.unlink()
    with pytest.raises(sqlite3.OperationalError):
        work.frame(item['key'],as_of=AT)
    assert not work.path.exists()
    fresh=history.HistoryWorkspace(work.root,data)
    assert fresh.frame(item['key'],as_of=AT).empty
    assert fresh.refresh(client,item['key'],as_of=AT,hours=92*24)['status']=='ok'
    assert fresh.readiness(item['key'],cutoff='2026-10-29',as_of=AT)['ready']


def test_failed_evaluation_never_leaves_partial_publishable_results(setup,monkeypatch):
    from quant.universe import catalog_pipeline,context_features
    item,_=prepare(setup,days=96)
    work=setup[4]
    def broken(*args,**kwargs):
        raise RuntimeError('fixture context failure')
    monkeypatch.setattr(context_features,'compute_context_features',broken)
    with pytest.raises(RuntimeError,match='context failure'):
        catalog_pipeline.evaluate_catalog(work,[item['key']],['2026-10-28','2026-10-29'],as_of=AT)
    assert not list(work.root.glob('*evaluation-*'))

@pytest.mark.parametrize('date,reference_hour', [('2026-10-30', 13), ('2026-11-02', 14)])
def test_explicit_us_contract_uses_actual_dst_signal_window(date, reference_hour):
    import pandas as pd
    from quant.trading.signal_builder import build_breakout_opening_signal

    symbol = 'para:ACME'
    bars = [
        (100, 102, 98, 101, 100),
        (101, 106, 100.5, 105, 500),
        (105, 107, 104, 106, 200),
        (106, 106.5, 105, 105.5, 150),
    ]
    frame = pd.DataFrame(bars, columns=['open', 'high', 'low', 'close', 'volume'])
    frame['symbol'] = symbol
    frame['ts'] = pd.date_range(f'{date} {reference_hour}:00', periods=len(bars), freq='h', tz='UTC')

    result = build_breakout_opening_signal(symbol, frame, session='US')

    assert result['signal'].tolist() == [0, 1, 1, 1]
