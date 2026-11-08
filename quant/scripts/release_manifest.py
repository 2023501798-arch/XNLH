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
    *_python_files('quant/config'),
    *_python_files('quant/core'),
    *_python_files('quant/hl'),
    'contracts/manifest.json',
    'contracts/asset-identity.rules.json',
    'contracts/asset-identity.cases.json',
    'contracts/market-calendar.rules.json',
    'contracts/market-calendar.sessions.json',
    'quant/data/hl_meta.json',
    'quant/scripts/market_collector.py',
    'quant/scripts/onchain_recorder.py',
    'quant/scripts/sync_candles_1m.py',
    'quant/scripts/watch.py',
    'quant/dashboard/app.py',
    'quant/dashboard/status.py',
    'quant/dashboard/gunicorn.conf.py',
    'quant/dashboard/templates/terminal_v6.html',
    'quant/dashboard/static/css/panel.css',
    'quant/dashboard/static/js/panel.js',
    'quant/dashboard/static/manifest.json',
    'quant/dashboard/static/img/wallpaper.jpg',
    'quant/dashboard/static/fonts/fredoka.woff2',
    'quant/dashboard/static/fonts/zcool-kuaile-sub.woff2',
    'quant/requirements.txt',
})


if __name__ == '__main__':
    print('\n'.join(FILES))
