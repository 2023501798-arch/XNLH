"""The watch reports what is wrong once, repeats it slowly, says when it is over, and treats any position as a surprise."""
from quant.scripts import watch

TODAY = '20261108'


def healthy():
    return {
        'account': {'ok': True, 'configured': True, 'equity': 752.69, 'perp_positions': 0, 'outcome_positions': 0, 'open_orders': 0},
        'recorder': {'ok': True, 'outcomes_live': 111, 'last_write_age_s': 12, 'today_files': 900, 'today_mb': 19.5},
        'outcomes': {'ok': True, 'count': 111, 'rows': []},
        'data': {'ok': True, 'candles_1m_day': '20261107', 'collector_age_s': 5, 'server_backup_age_s': 3600, 'local_pull_age_s': 7200},
        'services': {'ok': True, 'units': {'xnlh-dashboard': 'active', 'xnlh-market-collector': 'active', 'xnlh-onchain-recorder': 'active'}},
    }


def test_a_healthy_system_has_nothing_to_say():
    assert watch.problems(healthy(), 0.3, TODAY) == []


def test_each_failure_is_named():
    o = healthy()
    o['services']['units']['xnlh-onchain-recorder'] = 'failed'
    o['recorder']['last_write_age_s'] = 3600
    o['data'].update(candles_1m_day='20261104', local_pull_age_s=None)
    o['account'].update(outcome_positions=1, open_orders=2)
    o['outcomes'] = {'ok': False, 'error': 'FileNotFoundError: 还没有合约清单'}
    found = watch.problems(o, 0.9, TODAY)
    text = '\n'.join(found)
    for words in ('链上录制器没在运行', '录制器超过 10 分钟', '1m K 线最新一天是 20261104', '没拉回本机',
                  '1 个持仓、2 笔挂单', '结果市场读不到', '磁盘用了 90%'):
        assert words in text, words


def test_alerts_once_repeats_slowly_and_says_when_it_is_over():
    text, state = watch.decide({}, ['a'], now=1000)
    assert text and state == {'problems': ['a'], 'alerted_at': 1000}
    assert watch.decide(state, ['a'], now=1000 + 3600) == (None, state), 'same problem within 6 hours stays quiet'
    text, state2 = watch.decide(state, ['a'], now=1000 + watch.REPEAT_S)
    assert text, 'repeated after 6 hours'
    text, state3 = watch.decide(state2, ['a', 'b'], now=1000 + watch.REPEAT_S + 60)
    assert 'b' in text, 'a changed set is sent at once'
    text, state4 = watch.decide(state3, [], now=1000 + watch.REPEAT_S + 120)
    assert '恢复' in text and state4['problems'] == []
    assert watch.decide(state4, [], now=99999) == (None, state4)


def test_a_failed_send_keeps_the_old_state_so_the_next_run_retries(tmp_path, monkeypatch):
    monkeypatch.setenv('XNLH_DATA_DIR', str(tmp_path))
    o = healthy()
    o['services']['units']['xnlh-dashboard'] = 'inactive'
    monkeypatch.setattr(watch.status, 'overview', lambda *a, **k: o)

    class Down:
        def send(self, text):
            return False
    monkeypatch.setattr(watch, 'TelegramAlert', Down)
    assert watch.main([]) == 1 and not (tmp_path / 'watch_state.json').exists()

    class Up:
        sent = []

        def send(self, text):
            self.sent.append(text)
            return True
    monkeypatch.setattr(watch, 'TelegramAlert', Up)
    assert watch.main([]) == 0 and '面板没在运行' in Up.sent[-1]
    assert (tmp_path / 'watch_state.json').exists()
    assert watch.main([]) == 0 and len(Up.sent) == 1, 'nothing new, nothing sent'


def test_only_the_address_is_taken_from_the_panel_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv('XNLH_ACCOUNT_ADDRESS', raising=False)
    f = tmp_path / '.env.dashboard'
    f.write_text('DASHBOARD_PASS=secret\nXNLH_ACCOUNT_ADDRESS="0xabc"\n', encoding='utf-8')
    assert watch.account_address(f) == '0xabc'
    assert 'DASHBOARD_PASS' not in __import__('os').environ
    assert watch.account_address(tmp_path / 'missing') == ''


def test_the_daily_summary_reads_well():
    text = watch.summary(healthy())
    assert '权益 $752.69' in text and '在售合约 111 份' in text and '服务都在运行' in text
