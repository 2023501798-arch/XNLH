"""Explicit offline catalog workflow; shares evaluators, never calls rotation/publish."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import asdict
import hashlib
import json
import math
import sqlite3
from pathlib import Path
import tempfile
import uuid

from quant.hl.history import HistoryWorkspace, cutoff_ms
from quant.hl.instruments import canonical, checksum, now_utc, read_catalog, require, utc



def report_numbers(value):
    """PF can legitimately be infinite when there are no losing trades; retain it as text."""
    if isinstance(value, dict):
        return {k:report_numbers(v) for k,v in value.items()}
    if isinstance(value, (list, tuple)):
        return [report_numbers(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        require(not math.isnan(value), 'undefined numeric evaluation metric')
        return 'Infinity' if value > 0 else '-Infinity'
    return value


def evaluate_catalog(workspace, keys, dates, *, as_of=None):
    """Rebuild a private chronological replay. It is not production/Shadow admission."""
    from quant.universe import db, context_features, quality_scorer, rolling_engine
    from quant.universe.asset_score_v2 import compute_asset_scores, _percentile_rank
    from quant.universe.models import SymbolInfo
    from quant.trading.pool_bridge import preview_catalog_contracts
    import numpy as np

    at = as_of or now_utc()
    require(bool(keys) and len(set(keys)) == len(keys), 'explicit unique instrument keys required')
    require(bool(dates) and len(set(dates)) == len(dates), 'explicit unique evaluation dates required')
    dates = sorted(dates)
    keys = sorted(keys)
    for date in dates:
        require(cutoff_ms(date) <= int(utc(at).timestamp()*1000), 'evaluation date is in the future')
    frames, inputs, checks = {}, {}, {}
    # Hold the refresh lock while copying all input frames, so this run has one coherent snapshot.
    with workspace.lock():
        for key in keys:
            item = workspace.item(key, at)
            checks[key] = {d: workspace.readiness(key,cutoff=d,as_of=at) for d in dates}
            frame = workspace.frame(key,as_of=at)
            frames[key] = frame
            # Same full key within a fresh DB; generation/spec/classification retained in the manifest.
            inputs[key] = {**workspace.binding(item), 'classification': item['classification'],
                           'frame_sha256': hashlib.sha256(
                               frame.to_csv(index=False).encode()).hexdigest(),
                           'bars': len(frame)}
    root = Path(__file__).resolve().parents[2]
    source_paths = [
        'quant/hl/history.py', 'quant/hl/instruments.py', 'quant/universe/catalog_pipeline.py',
        'quant/trading/signal_builder.py', 'quant/universe/rolling_engine.py',
        'quant/universe/context_features.py', 'quant/universe/quality_scorer.py',
        'quant/universe/asset_score_v2.py', 'quant/universe/config.py',
        'quant/backtest/engine.py', 'quant/backtest/presets.py',
        'quant/trading/pool_bridge.py', 'contracts/strategy-profiles.rules.json']
    evaluator_sources = {p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in source_paths}
    report = {'schema': 1, 'evaluator_sources': evaluator_sources, 'mode': 'offline_only', 'as_of': at, 'dates': dates,
              'cohort_scope': 'explicit_catalog_contracts_not_production_universe',
              'production_publish': False, 'selection_enabled': False, 'execution_enabled': False,
              'catalog_digest': workspace.catalog['digest'], 'inputs': inputs,
              'inputs_digest': checksum(inputs), 'instruments': checks,
              'profile': 'selection_hl', 'model_clock': 'us_dst_kr_fixed_utc',
              'evaluation_kind': 'historical_replay_not_live_observation',
              'ranking_executed': False, 'candidates': [], 'bridge': [],
              'infinite_metric_encoding': 'Infinity_or_minus_Infinity_text',
              'assessment_status': 'complete' if all(c[d]['ready'] for c in checks.values() for d in dates) else 'incomplete'}
    final = workspace.root / ('evaluation-' + uuid.uuid4().hex)
    # Any exception removes the incomplete evaluation; completed runs never borrow prior scores.
    with tempfile.TemporaryDirectory(prefix='.evaluation-', dir=workspace.root) as temp:
        temp = Path(temp)
        path = temp / 'universe.sqlite'
        db.init_db(str(path))
        context_features.init_context_table(str(path))
        for key in keys:
            item = workspace.item(key,at)
            db.upsert_symbol(SymbolInfo(symbol=key,base_asset=key,stock_code=item['native_coin'],
                                        market=item['classification'].get('market','unreviewed'),
                                        state='UNSEEN'),str(path))
        eligible_at_final = []
        volumes = {}
        for date in dates:
            ready_keys = []
            for key in keys:
                if not checks[key][date]['ready']:
                    continue
                item = workspace.item(key,at)
                frame = frames[key]
                evals = rolling_engine.evaluate_symbol(
                    key,item['native_coin'],date,cutoff_date=date,ohlcv=frame,
                    session=item['classification']['market'])
                from quant.universe.config import ROLLING_WINDOWS
                require({e.window for e in evals} == set(ROLLING_WINDOWS),
                        f'rolling evaluator did not produce all windows: {key}')
                for result in evals:
                    db.save_rolling_eval(result,str(path))
                score = quality_scorer.compute_quality_score(
                    key,[asdict(e) for e in evals],[],date,db_path=str(path))
                db.save_quality_score(score,str(path))
                features = context_features.compute_context_features(key,date,ohlcv=frame)
                require(features is not None, f'context evaluator missing data: {key}')
                context_features.save_context_features(features,str(path))
                ready_keys.append(key)
            if date == dates[-1]:
                eligible_at_final = ready_keys
                for key in ready_keys:
                    frame = frames[key]
                    times = frame['ts'].astype('int64') // 10**6
                    end = cutoff_ms(date)
                    day = frame[(times >= end-86_400_000) & (times < end)]
                    amount = float((day['close'] * day['volume']).sum())
                    require(np.isfinite(amount) and amount >= 0, 'invalid 24H notional volume')
                    volumes[key] = amount
        # Exact full keys only; never expand XYZ aliases or read host alpha_os.db.
        volume_keys = list(volumes)
        ranks = _percentile_rank(np.array([volumes[k] for k in volume_keys],dtype=float))
        volume_map = {k: float(v) for k,v in zip(volume_keys,ranks)}
        report['volume_percentiles'] = volume_map
        report['candidates'] = compute_asset_scores(
            dates[-1],symbols=eligible_at_final,db_path=str(path),
            vol_percentile_map=volume_map,context_before=dates[-1],read_only=True)
        report['ranking_executed'] = True
        candidate_keys = [row['symbol'] for row in report['candidates']]
        report['bridge'] = preview_catalog_contracts(workspace.catalog,candidate_keys,as_of=at)
        report['evaluation_db'] = str(final / path.name)
        with closing(sqlite3.connect(path)) as conn:
            from quant.universe.config import ASSET_SCORE_V2
            counts = dict(conn.execute(
                'SELECT symbol,count(*) FROM asset_scores WHERE eval_date<? GROUP BY symbol', (dates[-1],)))
            report['evaluation_counts_before_final'] = {k:counts.get(k,0) for k in keys}
            report['required_prior_evaluations'] = ASSET_SCORE_V2['min_evals']
            conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            conn.execute('PRAGMA journal_mode=DELETE')
            conn.execute('CREATE TABLE offline_catalog_inputs(instrument_key TEXT PRIMARY KEY, manifest_json TEXT NOT NULL)')
            conn.executemany('INSERT INTO offline_catalog_inputs VALUES(?,?)',
                             [(k,canonical(v)) for k,v in inputs.items()])
            conn.commit()
        report = report_numbers(report)
        (temp/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
        temp.rename(final)
    return report


def run_cli(argv=None):
    parser = argparse.ArgumentParser(description='Explicit isolated catalog history/offline evaluation (no pool publishing)')
    sub = parser.add_subparsers(dest='command',required=True)
    for name in ('catalog-prepare','catalog-readiness','catalog-evaluate'):
        cmd = sub.add_parser(name)
        cmd.add_argument('--catalog',required=True)
        cmd.add_argument('--workspace',required=True)
        cmd.add_argument('--instrument',action='append',required=True,help='full hyperliquid/dex/native_coin key')
        cmd.add_argument('--at')
        if name == 'catalog-prepare':
            cmd.add_argument('--hours',type=int,default=5000)
        else:
            cmd.add_argument('--eval-date',action='append',required=True)
    args = parser.parse_args(argv)
    at = args.at or now_utc()
    catalog = read_catalog(args.catalog)
    # Validate every requested identity before creating any workspace.
    from quant.hl.instruments import resolve_instrument
    require(len(args.instrument)==len(set(args.instrument)), 'duplicate instrument')
    for key in args.instrument:
        require(key in catalog['instruments'], 'instrument not in catalog')
        item = catalog['instruments'][key]
        resolve_instrument(catalog,item['dex'],item['native_coin'],as_of=at)
    workspace = HistoryWorkspace(args.workspace,catalog)
    if args.command == 'catalog-prepare':
        from quant.hl.client import HyperliquidClient
        from quant.hl.history import CandleBudget
        client = HyperliquidClient(request_limiter=CandleBudget(),max_retries=2)
        rows = []
        try:
            for key in args.instrument:
                result = workspace.refresh(client,key,as_of=at,hours=args.hours)
                rows.append(result)
                if result['status']=='error':
                    break  # Protect the request budget after a transport or validation failure.
        finally:
            client._session.close()
        output = {'mode':'offline_only','refresh':rows}
        code = 0 if len(rows)==len(args.instrument) and all(r['status']=='ok' for r in rows) else 1
    elif args.command == 'catalog-readiness':
        output = {k:{d:workspace.readiness(k,cutoff=d,as_of=at) for d in args.eval_date}
                  for k in args.instrument}
        code = 0 if all(v['ready'] for item in output.values() for v in item.values()) else 1
    else:
        output = evaluate_catalog(workspace,args.instrument,args.eval_date,as_of=at)
        code = 0 if output['assessment_status']=='complete' else 1
    print(json.dumps(output,ensure_ascii=False,indent=2,allow_nan=False))
    return code


if __name__ == '__main__':
    raise SystemExit(run_cli())
