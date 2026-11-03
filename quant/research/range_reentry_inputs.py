"""Prepare historical minute-data requests and verify a separate market-data fixture."""

import argparse
import csv
import gzip
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

UTC = timezone.utc
STUDY_CUTOFF = datetime(2026, 9, 29, tzinfo=UTC)
SAMPLE_DAY = datetime(2026, 7, 1, tzinfo=UTC)
SAMPLE_SYMBOL = "xyz:NBIS"
SAMPLE_NAME = "tardis-xyz-nbis-20260701"
FIELDS = ("open", "high", "low", "close", "volume")


def checked_bytes(directory, filename, digest):
    blob = (directory / filename).read_bytes()
    if hashlib.sha256(blob).hexdigest() != digest:
        raise ValueError(f"SHA256 mismatch: {filename}")
    return blob


def utc_time(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def request_windows(trades):
    windows = []
    for trade in trades:
        symbol = trade["symbol"]
        if not symbol.startswith("XYZ-"):
            raise ValueError(f"Unexpected contract {symbol}")
        entry, exit_time = (utc_time(trade[key]) for key in ("entry_time", "exit_time"))
        start = entry.replace(minute=entry.minute // 5 * 5, second=0)
        # Hourly exits may be stamped at the bar start. Include the full exit
        # hour and the first following 5-minute bar for coverage checks.
        end = exit_time.replace(minute=0, second=0) + timedelta(hours=1, minutes=5)
        if not start <= entry <= exit_time < end <= STUDY_CUTOFF:
            raise ValueError(f"Unsafe or inverted request window for trade {trade['trade_idx']}")
        windows.append((f"xyz:{symbol[4:]}", start, end, trade["trade_idx"]))

    merged = []
    for coin, start, end, idx in sorted(windows):
        if merged and coin == merged[-1]["coin"] and start <= merged[-1]["end"]:
            previous = merged[-1]
            previous["end"] = max(previous["end"], end)
            previous["trade_ids"].append(idx)
        else:
            merged.append({"coin": coin, "start": start, "end": end, "trade_ids": [idx]})
    return merged


def sample_ticks(payload):
    day_us = int(SAMPLE_DAY.timestamp()) * 1_000_000
    ticks, ids = [], set()
    with gzip.open(io.BytesIO(payload), "rt", newline="") as source:
        for row in csv.DictReader(source):
            time = int(row["timestamp"])
            receipt = int(row["local_timestamp"])
            price, size = Decimal(row["price"]), Decimal(row["amount"])
            if (row["exchange"] != "hyperliquid" or row["symbol"].upper() != SAMPLE_SYMBOL.upper()
                    or not day_us <= time < day_us + 86_400_000_000
                    or not row["id"] or row["id"] in ids
                    or not price.is_finite() or price <= 0
                    or not size.is_finite() or size <= 0):
                raise ValueError(f"Invalid or duplicate sample trade {row['id']}")
            ids.add(row["id"])
            ticks.append((time, receipt, price, size))
    if not ticks:
        raise ValueError("Trade sample is empty")
    # Source order breaks ties between identical exchange/receipt timestamps.
    return sorted(ticks, key=lambda row: row[:2])


def rollup(ticks, seconds):
    bars = {}
    interval = seconds * 1_000_000
    for time, _, price, size in ticks:
        bucket = time // interval * seconds
        bar = bars.setdefault(bucket, [price, price, price, price, Decimal(0)])
        bar[1] = max(bar[1], price)
        bar[2] = min(bar[2], price)
        bar[3] = price
        bar[4] += size
    return bars


def hour_check(hourly, local_payload):
    observed = {}
    for row in csv.DictReader(io.StringIO(local_payload.decode())):
        if row["experiment_symbol"] == "XYZ-NBIS" and row["ts"].startswith("2026-07-01"):
            timestamp = int(utc_time(row["ts"]).timestamp())
            if timestamp in observed:
                raise ValueError("Duplicate local hourly sample")
            observed[timestamp] = [Decimal(row[field]) for field in FIELDS]

    return compare_hours(hourly, observed)


def compare_hours(hourly, reference):
    shared = sorted(hourly.keys() & reference.keys())
    return {
        "matched_hours": len(shared),
        "matching_fields": {field: sum(hourly[t][i] == reference[t][i] for t in shared)
                            for i, field in enumerate(FIELDS)},
        "largest_absolute_differences": {
            field: str(max(abs(hourly[t][i] - reference[t][i]) for t in shared))
            for i, field in enumerate(FIELDS)
        } if shared else {},
        "missing_reference_hours": len(hourly.keys() - reference.keys()),
    }


def official_hours(raw, trades):
    manifest = json.loads((raw / "hl-historical-1h-manifest.json").read_text())
    payload = checked_bytes(raw, "hl-historical-1h.json", manifest["sha256"])
    catalog = json.loads(payload)["symbols"]
    hours = {}
    for coin, item in catalog.items():
        for bar in item["bars"]:
            timestamp = datetime.fromtimestamp(bar["t"] / 1000, UTC)
            key = (coin, int(timestamp.timestamp()))
            if (coin != bar["s"] or bar["i"] != "1h" or timestamp >= STUDY_CUTOFF
                    or bar["t"] % 3600000 or key in hours):
                raise ValueError(f"Invalid official hourly key: {key}")
            hours[key] = [Decimal(bar[field]) for field in ("o", "h", "l", "c", "v")]
    missing = []
    for trade in trades:
        coin = "xyz:" + trade["symbol"][4:]
        keys = [(coin, int(utc_time(trade[name]).timestamp()) // 3600 * 3600)
                for name in ("entry_time", "exit_time")]
        if not all(key in hours for key in keys):
            missing.append({"trade_idx": trade["trade_idx"], "coin": coin,
                            "entry_time": trade["entry_time"],
                            "missing_entry_hour": keys[0] not in hours,
                            "missing_exit_hour": keys[1] not in hours})
    sample = {t: bar for (coin, t), bar in hours.items()
              if coin == SAMPLE_SYMBOL and int(SAMPLE_DAY.timestamp()) <= t < int(SAMPLE_DAY.timestamp()) + 86400}
    return sample, {
        "bars": len(hours),
        "complete_entry_exit_pairs": len(trades) - len(missing),
        "missing_trade_hours": missing,
    }


def run(root):
    inputs, raw, outputs = (root / part for part in ("inputs", "raw", "outputs"))
    manifest = json.loads((inputs / "manifest.json").read_text())
    trade_file, hourly_file = "legacy-experiment.json", "local-1h-bars.csv"
    legacy = json.loads(checked_bytes(inputs, trade_file, manifest["inputs"][trade_file]["sha256"]))
    local = checked_bytes(inputs, hourly_file, manifest["inputs"][hourly_file]["sha256"])
    trades = legacy["trades"]
    if len(trades) != manifest["trades"] or len(trades) != len({r["trade_idx"] for r in trades}):
        raise ValueError("Trade inventory differs from the sealed baseline")
    windows = request_windows(trades)
    info = json.loads((raw / f"{SAMPLE_NAME}-manifest.json").read_text())
    ticks = sample_ticks(checked_bytes(raw, f"{SAMPLE_NAME}-trades.csv.gz", info["sha256"]))
    five = rollup(ticks, 300)
    if set(five) != set(range(int(SAMPLE_DAY.timestamp()), int(SAMPLE_DAY.timestamp()) + 86400, 300)):
        raise ValueError("Minute QA fixture has missing buckets")

    hourly = rollup(ticks, 3600)
    official_sample, official_coverage = official_hours(raw, trades)

    with (outputs / "historical-minute-requests.json").open("w", encoding="utf-8") as file:
        json.dump(windows, file, default=datetime.isoformat, indent=2)
        file.write("\n")
    with (outputs / "nbis-sample-5m.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("ts_utc", "coin", *FIELDS))
        writer.writerows((datetime.fromtimestamp(ts, UTC).isoformat(), SAMPLE_SYMBOL, *bar)
                         for ts, bar in five.items())
    report = {
        "trades": len(trades),
        "symbols": len({window["coin"] for window in windows}),
        "entry_days": len({trade["entry_time"][:10] for trade in trades}),
        "request_windows": len(windows),
        "sample_trades": len(ticks),
        "sample_five_minute_bars": len(five),
        "sample_vs_local_hourly": hour_check(hourly, local),
        "sample_vs_official_hourly": compare_hours(hourly, official_sample),
        "official_hour_coverage": official_coverage,
    }
    (outputs / "input-qa.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    run(parser.parse_args().root.resolve())
