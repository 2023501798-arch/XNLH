"""Local, read-only calendar preview. No network, database or control commands."""
import argparse
import json
from datetime import datetime, timezone

from quant.config.market_calendar import market_clock


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--at', help='UTC YYYY-MM-DD HH:MM:SS; defaults to current UTC')
    args = parser.parse_args(argv)
    try:
        now = datetime.strptime(args.at, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc) if args.at else datetime.now(timezone.utc)
    except ValueError:
        parser.error('--at must be UTC YYYY-MM-DD HH:MM:SS')
    report = market_clock(now)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if all(r['valid'] for r in report['markets'].values()) else 1


if __name__ == '__main__':
    raise SystemExit(main())
