# T-OPS-32 Python xyz 修复最终验收（codex）

- 登记时点：2026-10-15 09:14:18 UTC；主干基线36d59e906dfc8adb37c65360715b935f09e25cfe；agy候选eee8b50ff0ec598376c5d78114220074d1bb1ed2。
- 结论：符号最小修复与既有完整门禁证据验收通过；本候选只追加证据校准文档，业务代码不变，主干合入仍待用户批准，未部署。
- 统一候选codex/T-OPS-32-python-xyz-acceptance，移植agy的01e480c、eee8b50后追加本次文档；旧审阅分支c022b87保留历史，不单独合入。

## 代码与验证范围

- from_hl_symbol仅新增前导XYZ:识别，保留原有XYZ-/USDT处理及权威别名；非xyz下级小写形态沿用原行为。并非新建通用全namespace解析器，不把旧行为保护描述为任何大小写组合均不改写。
- 候选symbols.py及两个测试模块与6a955c3逐字节相同；此前codex在独立worktree实跑hardening/auditor/broker/signer四模块36 passed/3.71s，原收据scratch/ops32-review/review-6a955c3.json。本轮用源码等同性复用结果，不冒称新跑了这36项。
- 直接检查agy原始task-84412.log：13/13 PASS、367 passed/5 skipped、总465.96s，与看板逐项一致。原始task-84362.log为12/13，失败OPS_PARITY；补齐私有trading_log.db后下一轮通过。没有改96/135笔断言、门禁代码、阈值、时间或Rust/Go源码。
- 外层退出码0为agy报告；该原始日志文件只保存门禁输出，无独立外层退出码收据。13项结果本身已直接核对，不用摘要代替日志。
- Rust业务源码与此前生产来源1cb52f6在本候选无差异；门禁复用主树target中的产物。本轮没有独立重建，不补写构建绑定证明；L3独立环境/release证据缺口仍保留。

## 输入来源与准确性校准

- 原始task-84309.log记载：复制原alpha_os.db到scratch/fresh_data，private hyperliquid_1h.db链接同目录alpha_os.db，公开API获取104标的，返回20,899条、按两个名称写41,798行（包含覆盖），failed=0。
- 20,899不是去重后新增行数，更不能证明全部闭合。当前私有副本379,691行；其mtime为08:15:39 UTC，198行ts为08:00。这一路FeedWatcher.fetch_candles只检查open_time<=now，refresh_stock_perp直接写入；08:00开盘的1h bar在08:15尚未闭合。收窄为真实公开原始行情刷新，不改数据或时钟来重新做绿门禁。
- DATA门禁只检查其既有格式/重复/数量/MAX(ts)新鲜度；本次通过不能证明所有标的连续、全部bar闭合或新模型可用于研究。此输入用于既有代码门禁，不开展盲测集研究。
- DATA与ops使用XNLH_DATA_DIR私有新鲜库；pytest conftest改写环境为临时目录，再由历史测试回退读旧输入。原worktree曾链接root/data、复制universe.db；不能把conftest视为所有路径均严格隔离的证明。本轮未对原门禁每个子进程追踪实际库/Parquet命中；路径问题仍在bd4ff36独立计划中，未批准改造。
- 下方文件SHA/统计是09:14事后只读核对，不是门禁运行时的前后清单。所有受检WAL均为空，探针以mode=ro&immutable=1并query_only读取主文件，前后size/mtime一致；不据此声称agy全过程没有触碰过原库。
- 私有trading_log.db物理SHA与当前原trading_log.db不同，本轮未做逻辑逐表比较，不把简单cp描述为永久逐字节相同或新生产取证。
- 历史93笔本轮未复现，具体根因未定位。当前96/135断言通过是门禁记录，不是对旧93的排他归因。

## 状态与停止条件

- 停止于本子项代码与证据验收。T-OPS-32总项保持未完成；路径计划、符号表示范围及Rust绑定/独立构建缺口不因此完成。
- 当前只读取本地报告、代码、日志与库元数据；没有网络行情请求、生产连接/数据库读取或写入，没有部署、回滚、重启、Gate操作或试单。
- 本轮差异校准仅文档，检查Markdown/链接/差分；复用已核实门禁，不再次无差别跑全量。

## 附录

### 事后元数据收据（非运行时输入清单）

```json
{
  "recorded_utc": "2026-10-15 09:14:18",
  "candidate": "eee8b50ff0ec598376c5d78114220074d1bb1ed2",
  "baseline": "36d59e906dfc8adb37c65360715b935f09e25cfe",
  "metadata_time_scope": "Post-run inspection; not a pre/post gate manifest",
  "databases": {
    "data/alpha_os.db": {
      "sha256": "439a49b6321c80db8941c794b66cba00e0146dc0c840fd797c511b056e3f37c5",
      "bytes": 111247360,
      "mtime_utc": "2026-10-08 06:54:07",
      "ohlcv_summary": [
        344333,
        212,
        "2026-01-28 14:00:00",
        "2026-10-08 06:00:00"
      ],
      "rows_at_08h": 0
    },
    "quant/universe/universe.db": {
      "sha256": "1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d",
      "bytes": 4673536,
      "mtime_utc": "2026-10-13 05:25:46"
    },
    "data/trading_log.db": {
      "sha256": "376a9b9a04d4fd543d394678f73d2907059e1d7803c3a9265ee74c1bad8bd490",
      "bytes": 11333632,
      "mtime_utc": "2026-10-15 07:41:43"
    },
    "scratch/fresh_data/alpha_os.db": {
      "sha256": "a50df0e115eb2e0f93d33eeb6a85f26dd805176811839a656a98109c5beb0df1",
      "bytes": 122482688,
      "mtime_utc": "2026-10-15 08:15:39",
      "ohlcv_summary": [
        379691,
        212,
        "2026-01-28 14:00:00",
        "2026-10-15 08:00:00"
      ],
      "rows_at_08h": 198
    },
    "scratch/fresh_data/trading_log.db": {
      "sha256": "4d3f9029f9b47d32879f7061895209469e1707b541f4c9c3f16c37346e89808b",
      "bytes": 11333632,
      "mtime_utc": "2026-10-15 08:38:42"
    }
  },
  "private_alias": "/mnt/d/XNLH/scratch/fresh_data/alpha_os.db",
  "same_code_and_tests_as_independent_36_test_review": true,
  "task_84309_sha256": "b356451a110412808ee17dd0465a7c56dbdf535fe0521848e0fad96d1fbf0220",
  "task_84362_sha256": "1a7798e9e4cb66b4cd2d64ca514ec91aafe4becd8baaaf71969ccb1f8a84ad56",
  "task_84412_sha256": "66e0f24b2f21fdc5f6a1606fb9ed7cafe94199de9a240aab5d4c8e40dc0ba455",
  "gate_log_matches_report": true
}
```

### 原始日志 task-84309

```text
1. Copying /mnt/d/XNLH/data/alpha_os.db -> /mnt/d/XNLH/scratch/fresh_data/alpha_os.db...
2. Symlinked /mnt/d/XNLH/scratch/fresh_data/hyperliquid_1h.db -> alpha_os.db
3. Fetching real public candles via refresh_stock_perp...
  [HL Refresh] 开始同步 104 只 Hyperliquid 标的 1H K线...
  [HL Refresh] 25/104 标的已拉取 (25 只有新数据)
  [HL Refresh] 50/104 标的已拉取 (50 只有新数据)
  [HL Refresh] 75/104 标的已拉取 (75 只有新数据)
  [HL Refresh] 100/104 标的已拉取 (100 只有新数据)
  [HL Refresh] 104/104 标的已拉取 (104 只有新数据)
  [HL Refresh] 落库完成: 41798 行 / 104 标的 (单事务)
Fetch finished in 120.12s: total_new=20899, failed=0
Updated DB Stats: count=379691, symbols=212, max_ts=2026-10-15 08:00:00, age=0.01 days
```

### 原始日志 task-84362

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (41.84s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.75s) — 核心 [('SNDK', 4580), ('SPCX', 3533)], universe 175 标的, hyperliquid_1h 212 标的 (最新 0.0 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.98s) — 140 files
  [PASS] F821             ( 0.25s) — all clean
  [PASS] PARAM_AUDIT      ( 2.72s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (363.21s) — 367 passed, 5 skipped in 361.45s (0:06:01)
  [PASS] PARITY_CONTRACT  ( 3.39s) — 2 passed, 20 deselected in 2.62s
  [PASS] INTEGRATION      (18.58s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 4.27s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.92s) — 汇总: 实盘域 ERROR 0 / WARN 14   ｜   回测域记录 91 处（豁免）
  [FAIL] OPS_PARITY       (19.32s) — PS PARITY CHECK FAILED
========================================================

  [PASS] GO               (31.96s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.32s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 12/13 PASS [总耗时: 491.50s]  FAILED: ['OPS_PARITY']
===========================================================================
```

### 原始日志 task-84412

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (40.76s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.84s) — 核心 [('SNDK', 4580), ('SPCX', 3533)], universe 175 标的, hyperliquid_1h 212 标的 (最新 0.0 天前), 格式统一无重复
  [PASS] SYNTAX           ( 1.05s) — 140 files
  [PASS] F821             ( 0.16s) — all clean
  [PASS] PARAM_AUDIT      ( 2.78s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (367.40s) — 367 passed, 5 skipped in 365.99s (0:06:05)
  [PASS] PARITY_CONTRACT  ( 3.35s) — 2 passed, 20 deselected in 2.59s
  [PASS] INTEGRATION      (18.02s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 4.55s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.96s) — 汇总: 实盘域 ERROR 0 / WARN 14   ｜   回测域记录 91 处（豁免）
  [PASS] OPS_PARITY       (16.52s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 6.23s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.34s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 465.96s]
===========================================================================
```

### 事后核查脚本（依赖上述原本地日志路径；未再次执行门禁）

```python
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

root = Path('/mnt/d/XNLH')
wt = Path(__file__).resolve().parents[1]
tasks = Path('/mnt/c/Users/Man Shan Ji/.gemini/antigravity/brain/aac6fe61-35db-402c-a150-c28d589f02d4/.system_generated/tasks')
receipt = {'recorded_utc': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
           'candidate': subprocess.check_output(['git', 'rev-parse', 'origin/agy/T-OPS-32-python-xyz-final-verify'], cwd=wt).decode().strip(),
           'baseline': '36d59e906dfc8adb37c65360715b935f09e25cfe',
           'metadata_time_scope': 'Post-run inspection; not a pre/post gate manifest',
           'databases': {}}
for rel in ['data/alpha_os.db', 'quant/universe/universe.db', 'data/trading_log.db',
            'scratch/fresh_data/alpha_os.db', 'scratch/fresh_data/trading_log.db']:
    path = root / rel
    wal = Path(str(path) + '-wal')
    assert not wal.exists() or wal.stat().st_size == 0, f'nonempty WAL: {path}'
    before = path.stat()
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True) as conn:
        conn.execute('PRAGMA query_only=ON')
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        row = {'sha256': digest, 'bytes': before.st_size,
               'mtime_utc': datetime.fromtimestamp(before.st_mtime, timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}
        if 'ohlcv_1h' in tables:
            row['ohlcv_summary'] = conn.execute('SELECT COUNT(*), COUNT(DISTINCT symbol), MIN(ts), MAX(ts) FROM ohlcv_1h').fetchone()
            row['rows_at_08h'] = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts='2026-10-15 08:00:00'").fetchone()[0]
    after = path.stat()
    assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
    receipt['databases'][rel] = row
receipt['private_alias'] = str((root / 'scratch/fresh_data/hyperliquid_1h.db').resolve())
for filename in ['quant/hl/symbols.py', 'quant/tests/test_hl_infra_hardening.py', 'quant/tests/test_hl_signal_auditor.py']:
    left = subprocess.check_output(['git', 'show', '6a955c3:' + filename], cwd=wt)
    right = (wt / filename).read_bytes()
    assert left == right, filename
receipt['same_code_and_tests_as_independent_36_test_review'] = True
for n in [84309, 84362, 84412]:
    path = tasks / f'task-{n}.log'
    text = path.read_text()
    receipt[f'task_{n}_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    if n == 84412:
        assert text.count('[PASS]') == 14 and 'RESULT: 13/13 PASS' in text
        assert '367 passed, 5 skipped' in text and '465.96s' in text
        (wt / 'scratch/gate-84412.txt').write_text(text)
        receipt['gate_log_matches_report'] = True
(wt / 'scratch/release-review-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(receipt, ensure_ascii=False, indent=2))
```
