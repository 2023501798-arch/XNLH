"""Deterministically generate the offline calendar. --check never writes."""
import argparse
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
import importlib.resources as resources
from pathlib import Path
from zoneinfo import ZoneInfo, TZPATH

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT/'contracts/market-calendar.rules.json'
OUTPUT = ROOT/'contracts/market-calendar.sessions.json'


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate key: {key}')
        result[key] = value
    return result


def timezone_digest(zone):
    # Prefer the cross-platform `tzdata` package so Windows and Linux pin identical TZif bytes.
    try:
        tz_root = resources.files('tzdata.zoneinfo')
        tz_file = tz_root.joinpath(*zone.split('/'))
        if tz_file.is_file():
            return hashlib.sha256(tz_file.read_bytes()).hexdigest()
    except ModuleNotFoundError:
        pass
    for base in TZPATH:
        path = Path(base)/zone
        if path.is_file():
            return hashlib.sha256(path.read_bytes()).hexdigest()
    raise ValueError(f'no pinned timezone source available: {zone}')


def generate(raw):
    rules = json.loads(raw, object_pairs_hook=unique_pairs)
    if rules['schema'] != 1 or set(rules['markets']) != {'US','KR'}:
        raise ValueError('unsupported calendar schema/markets')
    start, end = date.fromisoformat(rules['start']), date.fromisoformat(rules['end'])
    if end < start or (end-start).days > 3660:
        raise ValueError('invalid coverage')
    days, zone_hashes = {}, {}
    for market, rule in rules['markets'].items():
        zone = ZoneInfo(rule['timezone'])
        zone_hashes[rule['timezone']] = timezone_digest(rule['timezone'])
        for day in set(rule['holidays']) | set(rule['early_closes']):
            if not start <= date.fromisoformat(day) <= end:
                raise ValueError(f'override outside coverage: {day}')
        if set(rule['holidays']) & set(rule['early_closes']):
            raise ValueError('holiday and early-close conflict')
        rows = {}
        for offset in range((end-start).days+1):
            day = start+timedelta(days=offset)
            key = day.isoformat()
            reason = rule['holidays'].get(key, 'weekend' if day.weekday() >= 5 else 'regular')
            row = dict(trading_day=False, reason=reason, open_utc=None, close_utc=None, regular_close_utc=None)
            if day.weekday() < 5 and key not in rule['holidays']:
                stamp = lambda value: datetime.combine(day,time.fromisoformat(value),zone).astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                opening = stamp(rule['opening'])
                regular = stamp(rule['closing'])
                closing = stamp(rule['early_closes'].get(key,rule['closing']))
                if not opening < closing <= regular:
                    raise ValueError(f'invalid session: {market} {key}')
                row.update(trading_day=True,reason='early_close' if key in rule['early_closes'] else 'regular',open_utc=opening,close_utc=closing,regular_close_utc=regular)
            rows[key] = row
        days[market] = rows
    payload = dict(schema=1,version=rules['version'],start=rules['start'],end=rules['end'],
                   rules_sha256=hashlib.sha256(raw).hexdigest(),timezone_sha256=zone_hashes,days=days)
    # One row per date keeps generated diffs reviewable without large pretty-print expansion.
    header = {k:v for k,v in payload.items() if k!='days'}
    text = json.dumps(header,ensure_ascii=False,sort_keys=True)[:-1]+', "days": {\n'
    chunks = []
    for market, rows in sorted(days.items()):
        chunks.append(json.dumps(market)+': {\n'+',\n'.join(json.dumps(key)+': '+json.dumps(row,ensure_ascii=False,sort_keys=True) for key,row in rows.items())+'\n}')
    return (text+',\n'.join(chunks)+'\n}}\n').encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--check',action='store_true')
    mode.add_argument('--write',action='store_true')
    args = parser.parse_args(argv)
    expected = generate(RULES.read_bytes())
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes()!=expected:
            parser.exit(1,'calendar generated artifact differs; review rules/timezone and regenerate\n')
    else:
        OUTPUT.write_bytes(expected)
    print(hashlib.sha256(expected).hexdigest())
    return 0


if __name__=='__main__':
    raise SystemExit(main())
