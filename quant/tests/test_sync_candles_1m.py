"""A minute the exchange has dropped cannot be fetched again, so a gap must not pass silently."""
import csv
import gzip
import io
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from quant.scripts import sync_candles_1m as sync

NOW = datetime(2026, 11, 7, 8, 0, tzinfo=timezone.utc)
DAY = date(2026, 11, 6)
DAY_START = sync.day_start_ms(DAY)


def bar(at, close='188.04'):
    return {'t': at, 'T': at + 59_999, 's': 'xyz:NVDA', 'i': '1m', 'o': '188.00', 'h': '188.10',
            'l': '187.90', 'c': close, 'v': '0.49', 'n': 3}


class Exchange:
    def __init__(self, coins=('xyz:NVDA',), fail=None, minutes=range(sync.MINUTES_PER_DAY)):
        self.coins, self.fail, self.asked, self.minutes = coins, fail or {}, [], minutes

    def __call__(self, payload):
        if payload['type'] == 'meta':
            return {'universe': [{'name': name} for name in self.coins]
                    + [{'name': 'xyz:GONE', 'isDelisted': True}]}
        coin = payload['req']['coin']
        self.asked.append(payload['req'])
        if coin in self.fail:
            raise self.fail[coin]
        start = payload['req']['startTime']
        days = (payload['req']['endTime'] + 1 - start) // sync.DAY_MS
        return [bar(start + i * sync.DAY_MS + m * 60_000) for i in range(days) for m in self.minutes]


def rows_of(path):
    return list(csv.reader(io.StringIO(gzip.decompress(path.read_bytes()).decode())))


def run(base, ask):
    return sync.run(base, NOW, ask=ask, pause=lambda _: None)


def test_closed_days_are_kept_exactly_as_the_exchange_sent_them(tmp_path):
    assert run(tmp_path, Exchange()) == []
    rows = rows_of(tmp_path / 'NVDA' / '20261106.csv.gz')
    assert tuple(rows[0]) == sync.HEADER
    assert rows[1] == [str(DAY_START), '188.00', '188.10', '187.90', '188.04', '0.49', '3']
    assert len(rows) == sync.MINUTES_PER_DAY + 1
    assert sorted(p.name for p in (tmp_path / 'NVDA').iterdir()) == ['20261104.csv.gz', '20261105.csv.gz', '20261106.csv.gz']


def test_today_is_never_written_because_it_is_not_closed(tmp_path):
    exchange = Exchange()
    run(tmp_path, exchange)
    assert not (tmp_path / 'NVDA' / '20261107.csv.gz').exists()
    assert exchange.asked[0]['endTime'] == DAY_START + sync.DAY_MS - 1


def test_a_second_run_asks_for_nothing(tmp_path):
    run(tmp_path, Exchange())
    again = Exchange()
    assert run(tmp_path, again) == []
    assert again.asked == []


def test_a_missed_day_is_made_up_with_one_request(tmp_path):
    run(tmp_path, Exchange())
    (tmp_path / 'NVDA' / '20261105.csv.gz').unlink()
    exchange = Exchange()
    assert run(tmp_path, exchange) == []
    assert (tmp_path / 'NVDA' / '20261105.csv.gz').exists()
    assert exchange.asked[0]['startTime'] == sync.day_start_ms(date(2026, 11, 5))


def test_one_bad_coin_costs_only_that_coin_and_is_reported(tmp_path):
    exchange = Exchange(coins=('xyz:BAD', 'xyz:NVDA'), fail={'xyz:BAD': OSError('reset')})
    problems = run(tmp_path, exchange)
    assert problems == ['xyz:BAD: OSError']
    assert (tmp_path / 'NVDA' / '20261106.csv.gz').exists()


def test_rate_limit_stops_the_run_because_the_engine_shares_it(tmp_path):
    exchange = Exchange(coins=('xyz:A', 'xyz:B'), fail={'xyz:A': sync.RateLimited()})
    problems = run(tmp_path, exchange)
    assert problems == ['rate limited at xyz:A, stopped']
    assert [req['coin'] for req in exchange.asked] == ['xyz:A']


def test_requests_are_spaced_out(tmp_path):
    pauses = []
    sync.run(tmp_path, NOW, ask=Exchange(coins=('xyz:A', 'xyz:B', 'xyz:C')), pause=pauses.append)
    assert pauses == [sync.REQUEST_GAP_S] * 2


def test_delisted_coins_are_not_asked_for(tmp_path):
    exchange = Exchange()
    run(tmp_path, exchange)
    assert {req['coin'] for req in exchange.asked} == {'xyz:NVDA'}


@pytest.mark.parametrize('bad', [
    bar(DAY_START + 30_000),
    bar(DAY_START + sync.DAY_MS * 5),
    bar(DAY_START, close='nan'),
    {'t': DAY_START},
])
def test_a_malformed_bar_refuses_the_day_and_leaves_no_file(tmp_path, bad):
    with pytest.raises((ValueError, KeyError)):
        sync.clean_rows([bad], DAY_START)


def test_a_malformed_response_is_reported_without_a_file(tmp_path):
    class Broken(Exchange):
        def __call__(self, payload):
            if payload['type'] == 'meta':
                return super().__call__(payload)
            return [bar(sync.day_start_ms(date(2026, 11, 6)), close='nan')]

    problems = run(tmp_path, Broken())
    assert problems == ['xyz:NVDA: ValueError']
    assert not (tmp_path / 'NVDA' / '20261106.csv.gz').exists()


def test_a_name_that_is_not_a_plain_symbol_cannot_reach_the_filesystem(tmp_path):
    problems = run(tmp_path / 'data', Exchange(coins=('xyz:../../evil',)))
    assert problems == ['xyz:../../evil: unusable name']
    assert not any(Path(tmp_path).rglob('*.gz'))


def test_all_coins_coming_back_empty_is_a_problem_not_a_quiet_success(tmp_path):
    class Empty(Exchange):
        def __call__(self, payload):
            return super().__call__(payload) if payload['type'] == 'meta' else []

    assert run(tmp_path, Empty()) == ['1 coins wanted data and none came back']


def test_listing_failure_is_reported(tmp_path):
    def down(_payload):
        raise OSError('down')

    assert run(tmp_path, down) == ['cannot list coins: OSError']


def test_a_partial_day_is_fetched_again_and_replaced(tmp_path):
    assert run(tmp_path, Exchange(minutes=[1439])) == []
    assert len(rows_of(tmp_path / 'NVDA' / '20261106.csv.gz')) == 2
    exchange = Exchange()
    assert run(tmp_path, exchange) == []
    assert exchange.asked
    assert len(rows_of(tmp_path / 'NVDA' / '20261106.csv.gz')) == sync.MINUTES_PER_DAY + 1


def test_a_damaged_day_file_is_fetched_again(tmp_path):
    run(tmp_path, Exchange())
    path = tmp_path / 'NVDA' / '20261106.csv.gz'
    path.write_bytes(b'half')
    exchange = Exchange()
    assert run(tmp_path, exchange) == []
    assert exchange.asked
    assert len(rows_of(path)) == sync.MINUTES_PER_DAY + 1


def test_a_retry_never_replaces_more_minutes_with_fewer(tmp_path):
    run(tmp_path, Exchange(minutes=range(100)))
    path = tmp_path / 'NVDA' / '20261106.csv.gz'
    before = path.read_bytes()
    assert run(tmp_path, Exchange(minutes=range(10))) == []
    assert path.read_bytes() == before


def test_a_day_that_stays_short_is_logged_but_is_not_an_alert(tmp_path, capsys):
    # A coin listed mid-day never reaches 1440 minutes, and that is not a fault.
    run(tmp_path, Exchange(minutes=range(100)))
    capsys.readouterr()
    assert run(tmp_path, Exchange(minutes=range(100))) == []
    assert 'day files 0, still short 3, problems 0' in capsys.readouterr().out
