"""Shared offline artifact identity, generation and failure boundaries."""
import importlib.util
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import quant.config.market_calendar as calendar

ROOT=Path(__file__).resolve().parents[2]


def generator():
    spec=importlib.util.spec_from_file_location('calendar_generator',ROOT/'quant/scripts/generate_market_calendar.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generation_is_deterministic_and_current():
    module=generator()
    raw=module.RULES.read_bytes()
    assert module.generate(raw)==module.generate(raw)==module.OUTPUT.read_bytes()
    assert module.main(['--check'])==0


def test_all_days_have_complete_rows_and_shared_identity():
    table=json.loads(calendar.SESSIONS_PATH.read_bytes())
    digest=hashlib.sha256(calendar.SESSIONS_PATH.read_bytes()).hexdigest()
    day,end=date.fromisoformat(table['start']),date.fromisoformat(table['end'])
    while day<=end:
        for market in ('US','KR'):
            row=calendar.session_schedule(market,day)
            assert row['valid'] and row['calendar_sha256']==digest
            assert row['trading_day']==table['days'][market][day.isoformat()]['trading_day']
        day+=timedelta(days=1)
    assert not calendar.session_schedule('US',date(2028,1,1))['valid']


@pytest.mark.parametrize('mutation', ['identity','missing_day','closed_with_time','bad_time','missing_bool','wrong_day'])
def test_bad_artifact_never_looks_like_success(tmp_path,monkeypatch,mutation):
    table=json.loads(calendar.SESSIONS_PATH.read_bytes())
    row=table['days']['US']['2026-11-02']
    if mutation=='identity': table['rules_sha256']='0'*64
    elif mutation=='missing_day': del table['days']['US']['2026-11-02']
    elif mutation=='closed_with_time': row['trading_day']=False
    elif mutation=='bad_time': row['close_utc']='invalid'
    elif mutation=='wrong_day':
        for key in ('open_utc','close_utc','regular_close_utc'):
            row[key]=row[key].replace('2026-11-02','2026-11-03')
    else: del row['trading_day']
    path=tmp_path/'calendar.json';path.write_text(json.dumps(table))
    calendar._calendar.cache_clear()
    monkeypatch.setattr(calendar,'SESSIONS_PATH',path)
    try:
        with pytest.raises(ValueError):calendar.session_schedule('US',date(2026,11,2))
    finally:calendar._calendar.cache_clear()


def test_bad_rules_rejected():
    module=generator()
    rules=json.loads(module.RULES.read_bytes())
    rules['markets']['US']['early_closes']['2026-11-26']='13:00'
    with pytest.raises(ValueError,match='conflict'):module.generate(json.dumps(rules).encode())
    with pytest.raises(ValueError,match='duplicate'):module.generate(b'{"schema":1,"schema":1}')


def test_both_release_manifests_include_calendar_files():
    for path in ['quant/scripts/deploy.py','quant-go/pkg/ops/deploy.go']:
        text=(ROOT/path).read_text()
        for name in ['contracts/manifest.json','contracts/market-calendar.rules.json','contracts/market-calendar.sessions.json']:
            assert name in text
