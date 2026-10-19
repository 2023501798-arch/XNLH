# MON01–03 返工集中复核（codex）

- 候选：agy/T-FIX-20261019-MONITOR-01-03，8d68077609193c34bb11e9d0933ce1c574a0e425；主干基线 bca404a。
- 结论：R1–R3 本轮限定复核通过，进入最终全量门禁；本记录不是主干合入或生产发布批准。
- 范围：审阅相对主干全部 heartbeat.rs 业务/测试改动、120958f 后返工差分与报告；未改业务代码，未连接生产。

## 本轮独立验证

从候选源码运行 `cargo test --manifest-path quant-rs/Cargo.toml -p xnlh-ops --bin xnlh-ops heartbeat::tests -- --nocapture`，9 passed / 77 filtered out，测试执行 0.84s；Cargo 编译 35.50s。测试进程显式 TELEGRAM_BOT_TOKEN/CHAT_ID 为空，XNLH_OPS_BIN 指定候选 release 绝对路径。没有把执行方的 86 项全套结果写成本轮独立执行。

真实 CLI 离线探针固定 release SHA256 `16dc92b6bb629d82db6f9f39828cf6a0092f9da1746f2f7173a25cfa9b2d6680`。私有 CWD、私有 SQLite、明确 pool_symbols、空 Telegram 变量；缺库场景 CWD 也隔离，避免回退宿主宇宙库。九种场景各执行两次：

| 场景 | 两次数字退出码 | 现场断言 |
|---|---|---|
| 健康普通状态 | 0 / 0 | 输出 OK |
| 缺库、陈旧 bar、未来 bar | 各 1 / 1 | 不输出 OK |
| 循环、悬空链接 | 各 1 / 1 | 原链接保持，不走健康通知 |
| 合法链接 | 0 / 0 | 输出 OK，链接保持 |
| 坏 JSON、零字节状态 | 各 1 / 1 | 原件字节保持，不走健康通知 |

原始 JSON：主仓 scratch/monitor-recheck-codex.json；全文驱动与结果见附录。执行方 release 已与报告 SHA 相符，本轮未独立重建 release，不能升格独立环境/构建复现证明。候选源码单测编译及 release 黑盒证据分别记录。

独立 `cargo fmt --manifest-path quant-rs/Cargo.toml --all -- --check` 和 `cargo clippy --manifest-path quant-rs/Cargo.toml -p xnlh-ops --bin xnlh-ops --all-targets -- -D warnings` 均退出 0。契约审计退出 0：实盘 ERROR 0 / WARN 16，回测/豁免域记录 99；未改阈值与资金/交易路径，不重复双引擎对账或全量 pytest。

## 三项意见的处置

- R1：symlink_metadata 区分真正缺失与已存在异常目录项，循环/悬空 Err；保存合法链接解析真实目标，同目录原子替换目标，异常链接原件保留。连续两次真实 CLI 反例通过。
- R2：删除测试进程内直接进入真实 dotenv/Telegram 的用例。内部假 sender，CLI 子进程私有 CWD/data 与空通知变量；本轮检查该接线并独立执行。没有在并行测试进程修改全局环境/CWD。
- R3：实际 save 路径的 rename 注入失败及只读目录创建失败回归通过，保留旧状态并清理临时文件。不宣称验证真实断电、磁盘所有故障或多进程互斥。

## 保留局限（不扩大本轮完成条件）

1. 正式 CLI 单测的 get_xnlh_ops_bin 有环境变量及现存 debug/release 回退，`cargo test` 本身不能保证自动找到的普通二进制与测试源码同版本。因此本轮用明确候选产物及完整 SHA 另行取证；最终门禁/收据继续记录后端真实路径与 SHA，不以文件存在冒称干净构建。长期测试可改为 Cargo 集成测试的 CARGO_BIN_EXE 绑定，不能将当前回退机制描述为已解决产物版本绑定。
2. 坏状态普通文件的 `.corrupt` 复制为 best-effort，复制错误被忽略；当前仍报告原始状态错误、退出非零并保留原件，未导致健康放行。但不能承诺备份必定生成或备份错误具有独立诊断；这比工单“备份失败明确报错”弱。允许在最终收尾时最小增加备份失败的路径/原因诊断及对应定向断言，再运行全量，不改坏状态失败策略或自动恢复。
3. `git diff --check origin/main..候选` 报归档报告与看板 Markdown 行尾双空格；不属于逻辑缺陷。最终文档提交一并清除，无需单独返工轮次。
4. 健康检查下通知失败的独立告警通道、Go 日志误标 OK、跨进程状态互斥仍是既有范围外事项，不因本批通过勾完成。

## 交 agy 的下一步

保持本批范围。若补上述备份失败诊断，仅改错误打印/上下文并跑对应定向测试；不是另开功能批次。随后固定最终业务 SHA，在同一 worktree 执行一次 `code_check.py --full`，直接捕获数字退出码、完整原始日志和 SHA；保留失败旧收据。明确解释器、数据目录及实际 Rust 后端路径/SHA，CLI 验证显式指定已构建候选。不要为过门禁调阈值、放宽断言或同步无关变更；不要再单独跑全套 pytest。记录 skipped 范围，完成后交 codex 终验；本条不授权合 main、读取生产库、部署或重启，也不要合入此审阅分支。

## 附录：独立驱动与原始输出

```python
import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path('/mnt/d/XNLH')
BIN = Path('/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/xnlh-ops')
EXPECTED = '16dc92b6bb629d82db6f9f39828cf6a0092f9da1746f2f7173a25cfa9b2d6680'
assert hashlib.sha256(BIN.read_bytes()).hexdigest() == EXPECTED
results = {'candidate': '8d68077609193c34bb11e9d0933ce1c574a0e425', 'binary_sha256': EXPECTED, 'cases': {}}
with tempfile.TemporaryDirectory(dir=ROOT / 'scratch', prefix='monitor-recheck-') as temp:
    for case in ('healthy', 'missing_db', 'stale', 'future', 'loop', 'dangling', 'valid_link', 'corrupt', 'empty'):
        d = Path(temp) / case
        d.mkdir()
        now = datetime.datetime.now(datetime.timezone.utc)
        stamp = now.strftime('%Y-%m-%d %H:%M:%S')
        bar = (now + datetime.timedelta(hours=2) if case == 'future' else now - datetime.timedelta(hours=4) if case == 'stale' else now).strftime('%Y-%m-%d %H:%M:%S')
        if case != 'missing_db':
            with sqlite3.connect(d / 'alpha_os.db') as con:
                con.execute('create table ohlcv_1h(ts text, symbol text)')
                con.execute('insert into ohlcv_1h values (?, ?)', (bar, 'CRWV'))
            with sqlite3.connect(d / 'trading_log.db') as con:
                con.execute('create table equity(ts text)')
                con.execute('insert into equity values (?)', (stamp,))
                con.execute('create table pool_symbols(symbol text, config text)')
                con.execute('insert into pool_symbols values (?, ?)', ('CRWV', '{"active":true}'))
                con.execute('create table shadow_state(key text, value text)')
                con.execute('insert into shadow_state values (?, ?)', ('breadth_gate_state', json.dumps({'asof': stamp})))
        state = d / 'real_heartbeat_state.json'
        initial = None
        if case in ('loop', 'dangling'):
            state.symlink_to(state.name if case == 'loop' else 'missing-target.json')
        elif case == 'valid_link':
            (d / 'target.json').write_text('{"fail_count":3,"last_ok":100,"last_alert":0}')
            state.symlink_to('target.json')
        elif case in ('corrupt', 'empty'):
            initial = b'{"fail_count":' if case == 'corrupt' else b''
            state.write_bytes(initial)
        runs = []
        for repeat in range(2):
            env = os.environ.copy()
            env.update(TELEGRAM_BOT_TOKEN='', TELEGRAM_CHAT_ID='', XNLH_DATA_DIR=str(d))
            proc = subprocess.run([str(BIN), 'heartbeat', '--data-dir', str(d)], cwd=d, env=env, text=True, capture_output=True, timeout=20)
            expected = 0 if case in ('healthy', 'valid_link') else 1
            assert proc.returncode == expected, (case, proc.stdout, proc.stderr)
            assert ('[OK]' in proc.stdout) == (expected == 0), (case, proc.stdout)
            if case in ('loop', 'dangling', 'valid_link'):
                assert state.is_symlink(), case
            if initial is not None:
                assert state.read_bytes() == initial, case
            if case in ('loop', 'dangling', 'corrupt', 'empty'):
                assert 'daily ping sent' not in proc.stdout and 'telegram not configured' not in proc.stdout
            runs.append({'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr, 'is_symlink': state.is_symlink()})
        results['cases'][case] = runs
out = ROOT / 'scratch/monitor-recheck-codex.json'
out.write_text(json.dumps(results, ensure_ascii=False, indent=2))
print(json.dumps({'binary_sha256': EXPECTED, 'results': {k: [x['returncode'] for x in v] for k,v in results['cases'].items()}, 'receipt': str(out)}, ensure_ascii=False, indent=2))
```

```json
{
  "candidate": "8d68077609193c34bb11e9d0933ce1c574a0e425",
  "binary_sha256": "16dc92b6bb629d82db6f9f39828cf6a0092f9da1746f2f7173a25cfa9b2d6680",
  "cases": {
    "healthy": [
      {
        "returncode": 0,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:29:20\n",
        "stderr": "",
        "is_symlink": false
      },
      {
        "returncode": 0,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:29:20\n",
        "stderr": "",
        "is_symlink": false
      }
    ],
    "missing_db": [
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n[FAIL 1] alpha_os.db not found; trading_log.db not found\n",
        "stderr": "Error: heartbeat check failed (2 problems): alpha_os.db not found; trading_log.db not found\n",
        "is_symlink": false
      },
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n[FAIL 2] alpha_os.db not found; trading_log.db not found\n",
        "stderr": "Error: heartbeat check failed (2 problems): alpha_os.db not found; trading_log.db not found\n",
        "is_symlink": false
      }
    ],
    "stale": [
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 1] CRWV: bar stale 240min\n",
        "stderr": "Error: heartbeat check failed (1 problems): CRWV: bar stale 240min\n",
        "is_symlink": false
      },
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 2] CRWV: bar stale 240min\n",
        "stderr": "Error: heartbeat check failed (1 problems): CRWV: bar stale 240min\n",
        "is_symlink": false
      }
    ],
    "future": [
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 1] CRWV: bar timestamp in future (120.0min ahead)\n",
        "stderr": "Error: heartbeat check failed (1 problems): CRWV: bar timestamp in future (120.0min ahead)\n",
        "is_symlink": false
      },
      {
        "returncode": 1,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 2] CRWV: bar timestamp in future (120.0min ahead)\n",
        "stderr": "Error: heartbeat check failed (1 problems): CRWV: bar timestamp in future (120.0min ahead)\n",
        "is_symlink": false
      }
    ],
    "loop": [
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json): Too many levels of symbolic links (os error 40)\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json\n\nCaused by:\n    状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json): Too many levels of symbolic links (os error 40)\n",
        "is_symlink": true
      },
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json): Too many levels of symbolic links (os error 40)\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json\n\nCaused by:\n    状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/loop/real_heartbeat_state.json): Too many levels of symbolic links (os error 40)\n",
        "is_symlink": true
      }
    ],
    "dangling": [
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json): No such file or directory (os error 2)\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json\n\nCaused by:\n    状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json): No such file or directory (os error 2)\n",
        "is_symlink": true
      },
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json): No such file or directory (os error 2)\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json\n\nCaused by:\n    状态文件为异常符号链接（悬空或循环）(/mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/dangling/real_heartbeat_state.json): No such file or directory (os error 2)\n",
        "is_symlink": true
      }
    ],
    "valid_link": [
      {
        "returncode": 0,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:29:21\n",
        "stderr": "",
        "is_symlink": true
      },
      {
        "returncode": 0,
        "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:29:21\n",
        "stderr": "",
        "is_symlink": true
      }
    ],
    "corrupt": [
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件反序列化失败: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json: EOF while parsing a value at line 1 column 14\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json\n\nCaused by:\n    0: 状态文件反序列化失败: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json\n    1: EOF while parsing a value at line 1 column 14\n",
        "is_symlink": false
      },
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件反序列化失败: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json: EOF while parsing a value at line 1 column 14\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json\n\nCaused by:\n    0: 状态文件反序列化失败: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/corrupt/real_heartbeat_state.json\n    1: EOF while parsing a value at line 1 column 14\n",
        "is_symlink": false
      }
    ],
    "empty": [
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为空: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\n\nCaused by:\n    状态文件为空: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\n",
        "is_symlink": false
      },
      {
        "returncode": 1,
        "stdout": "",
        "stderr": "[FAIL] 状态文件损坏或不可读: 状态文件为空: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\nError: 状态文件不可用: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\n\nCaused by:\n    状态文件为空: /mnt/d/XNLH/scratch/monitor-recheck-7ohal2wz/empty/real_heartbeat_state.json\n",
        "is_symlink": false
      }
    ]
  }
}
```
