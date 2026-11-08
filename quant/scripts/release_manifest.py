#!/usr/bin/env python3
"""The repository files a production server needs, relative to the repository root.

Binaries, databases and credentials are not listed. Printing the list lets a restore pack exactly this:

    python3 quant/scripts/release_manifest.py | tar -czf payload.tgz -T -
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _python_files(folder, skip=()):
    return [path.relative_to(ROOT).as_posix() for path in (ROOT / folder).glob('*.py') if path.name not in skip]


FILES = sorted({
    *_python_files('quant/trading'),
    *_python_files('quant/trading/factors'),
    *_python_files('quant/config'),
    'quant/core/sessions.py',
    'quant/core/alert.py',
    # rotation_driver is an offline experiment and imports a selector the server does not have.
    *_python_files('quant/hl', skip=('rotation_driver.py',)),
    'contracts/manifest.json',
    'contracts/strategy-profiles.rules.json',
    'contracts/strategy-profiles.cases.json',
    'contracts/asset-identity.rules.json',
    'contracts/asset-identity.cases.json',
    'contracts/market-calendar.rules.json',
    'contracts/market-calendar.sessions.json',
    'quant/data/market_store.py',
    'quant/data/hl_meta.json',
    'quant/data/market_calendar.py',
    'quant/scripts/check_breadth.py',
    'quant/scripts/init_trading_db.py',
    'quant/scripts/backfill_hl_history.py',
    'quant/scripts/market_collector.py',
    'quant/scripts/onchain_recorder.py',
    'quant/scripts/sync_candles_1m.py',
    'quant/dashboard/app.py',
    'quant/dashboard/runtime_status.py',
    'quant/dashboard/gunicorn.conf.py',
    'quant/dashboard/templates/terminal_v6.html',
    'quant/dashboard/static/css/panel.css',
    'quant/dashboard/static/js/panel.js',
    'quant/dashboard/static/manifest.json',
    'quant/dashboard/static/img/wallpaper.jpg',
    'quant/dashboard/static/fonts/fredoka.woff2',
    'quant/dashboard/static/fonts/zcool-kuaile-sub.woff2',
    'quant/universe/config.py',
    'quant/universe/asset_score_v2.py',
    'quant/universe/rolling_backtest.py',
    'quant/universe/rolling_engine.py',
    'quant/universe/run_daily.py',
    'quant/universe/data_refresh.py',
    'quant/universe/db.py',
    'quant/universe/context_features.py',
    'quant/universe/quality_scorer.py',
    'quant/universe/registry.py',
    'quant/universe/momentum_selector.py',
    'quant/universe/models.py',
    'quant/universe/report.py',
    'quant/backtest/__init__.py',
    'quant/backtest/engine.py',
    'quant/backtest/presets.py',
    'quant/backtest/strategy_profiles_generated.py',
    'quant/requirements.txt',
})

if __name__ == '__main__':
    print('\n'.join(FILES))
