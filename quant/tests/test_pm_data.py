"""Recorder files read back in order, within the window, and survive a damaged tail."""
import gzip
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('pm_data', ROOT / 'quant/research/pm_data.py')
pd_ = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pd_)

T0 = 1794114000000  # 2026-11-08 05:00 UTC


def write(path, records, tail=b''):
    path.parent.mkdir(parents=True, exist_ok=True)
    body = b''.join(gzip.compress((json.dumps(r) + '\n').encode()) for r in records)
    path.write_bytes(body + tail)


def test_books_across_hours_come_back_sorted_with_mid(tmp_path):
    d = tmp_path / 'book' / 'o278250'
    write(d / '20261108_06.jsonl.gz', [{'ts': T0 + 3_600_500, 'bids': [['0.40', '10', 1]], 'asks': [['0.42', '5', 1]]}])
    write(d / '20261108_05.jsonl.gz', [{'ts': T0 + 1000, 'bids': [['0.30', '10', 1]], 'asks': [['0.34', '5', 1]]}])
    df = pd_.load('book', '#278250', pd_.utc(2026, 11, 8, 5), pd_.utc(2026, 11, 8, 7), tmp_path)
    assert list(df['ts']) == [T0 + 1000, T0 + 3_600_500]
    assert [round(m, 10) for m in df['mid']] == [0.32, 0.41]


def test_window_bounds_and_a_damaged_tail(tmp_path):
    d = tmp_path / 'trade' / 'xyz_XYZ100'
    recs = [{'ts': T0 + i * 1000, 'px': str(100 + i), 'sz': '1'} for i in range(5)]
    write(d / '20261108_05.jsonl.gz', recs, tail=gzip.compress(b'{"ts": 1}\n')[:-6])
    df = pd_.load('trade', 'xyz:XYZ100', pd_.utc(2026, 11, 8, 5, 0, 1), pd_.utc(2026, 11, 8, 5, 0, 4), tmp_path)
    assert list(df['px']) == [101.0, 102.0, 103.0]


def test_missing_hours_give_an_empty_frame(tmp_path):
    assert pd_.load('ctx', 'BTC', pd_.utc(2026, 11, 8, 5), pd_.utc(2026, 11, 8, 6), tmp_path).empty
