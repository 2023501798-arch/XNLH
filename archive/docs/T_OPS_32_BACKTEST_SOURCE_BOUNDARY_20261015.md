# T-OPS-32 离线回测数据源边界修复与审阅返工验证报告

- **日期**: 2026-10-15
- **执行人**: agy
- **验收人**: codex
- **分支基线**: 基于 `origin/main @ 2eb4818` 建立独立分支 `agy/T-OPS-32-backtest-source-boundary-rework`
- **执行环境**: WSL (Ubuntu-24.04), Python 3.12.3

---

## 一、审阅意见与四项返工实施 (R1 ~ R4)

依据 `codex/T-OPS-32-backtest-source-review @ e697a2e`，本轮对前版候选进行定向返工与补齐：

### 1. R1: 环境变量与入参优先级统一，严禁跨目录回退旧库
- **规则契约**: 路径优先级为 `显式文件入参 > 入参 data_dir > os.environ['XNLH_DATA_DIR'] > 未配置时向后兼容自动发现`。
- **修复**: 在 `quant/backtest/pipeline/base.py::resolve_valid_db_path` 中统一定义 `specified_dir = data_dir if data_dir is not None else os.environ.get('XNLH_DATA_DIR')`。
- **边界**: 若 `specified_dir` 存在，`candidate_dirs` 严格收敛为 `[Path(specified_dir)]`。若指定目录下缺少所需数据库：
  - `required=True` 时立即抛出带具体上下文与目标路径的 `FileNotFoundError`；
  - `required=False` 时返回 `None`；
  - **绝对禁止跨目录回退读取 `PROJECT_ROOT/data` 或 `QUANT_DIR/data`**。

### 2. R2: universe.db 评估库遵守同边界约束，保留显式文件覆盖
- **修复**: 在 `BacktestContext.__init__` 中：
  - `self.data_dir = data_dir if data_dir is not None else os.environ.get("XNLH_DATA_DIR")`；
  - `self.db_path_universe` 优先使用入参显式文件覆盖（`db_path_universe`）；
  - 若未显式传入且存在 `self.data_dir`，则严格锚定在 `self.data_dir / "universe.db"`（`required=False`），**缺库时绝不回退至外部全局 `quant.universe.config._DB_PATH`**；
  - 真正消费 `self.db_path_universe` 的算子（如 `MomentumV2UniverseOperator`）或函数在缺失时明确抛出 `FileNotFoundError`。

### 3. R3: 解决 None 路径导致指纹崩溃，跑通真实 engine.run catalog 注入入口
- **修复**:
  - `quant/backtest/pipeline/provenance.py`: `source_versions` 与 `input_manifest` 增加 `if source is None: continue` 防御，避免 `os.fspath(None)` 抛出 `TypeError`；
  - `quant/backtest/pipeline/engine.py`: `source_paths` 仅收录实际存在的物理文件；纯 catalog 模式下将 catalog 目录真实记录进 `data_manifest['sources']['catalog']`，生成规范 provenance 指纹；
  - 缺少必需输入时抛出明确携带角色与目标路径的 `FileNotFoundError`；
  - 在提供完整合成 catalog 与必要输入时，真实 `PipelineBacktestEngine(...).run()` 完整回测零崩溃跑通，生成有效 metrics 与 manifest。

### 4. R4: 恢复三个关键对账单测，消除缺库 skip
- **修复**:
  - `quant/tests/test_duckdb_parquet_pipeline.py`: 新增 `duckdb_baseline_dbs` module fixture，从候选基准路径发现源文件并原子复制至私有临时目录，彻底恢复三个关键对账单测（实测 12/12 PASS，0 skipped）：
    - `test_backtest_context_duckdb_hit_and_parity` (PASS)
    - `test_pipeline_duckdb_baseline_parity` (PASS)
    - `test_pipeline_rust_backend_baseline_parity` (PASS)
### 5. R5: 补齐缺 alpha 消费者边界与默认选池隔离 (二轮审阅返工)
依据 `codex/T-OPS-32-source-rework-review @ a72f868`，前版候选在指定目录 A 缺 `alpha_os.db` 时将 `context.db_path_alpha` 置为 `None`，导致 `MomentumV2UniverseOperator` 经 `select_pool_v2` -> `build_vol_percentile_map` 回退到全局 `XNLH_DATA_DIR` 或根目录旧库 `B/alpha_os.db`，且 manifest 漏记外部库：
- **修复**:
  - `quant/backtest/pipeline/base.py`: `BacktestContext.__init__` 中统一定义：若指定 `data_dir`，`self.db_path_alpha` 严格锚定 `os.path.join(self.data_dir, 'alpha_os.db')`，缺库时绝不置 `None` 重新打开全局默认库发现；
  - `quant/backtest/pipeline/operators/universe.py`: `MomentumV2UniverseOperator.select` 在消费前进行前置校验，若 `context.db_path_alpha` 不存在直接抛出 `FileNotFoundError(f"MomentumV2 选池所需 alpha 数据库不存在: {target}")`；
  - `quant/backtest/pipeline/operators/gate.py`: `BreadthGateOperator.evaluate` 校验 `alpha_db`，未配置或缺失时抛出携带目标路径的 `RuntimeError(f"门禁输入无效: source={target}, asof=...")`，杜绝内部连接全局库；
  - 不消费 alpha 的纯 catalog、Static + PassThrough 模式完全不受影响，保持可用；显式 `db_path_alpha` 覆盖依然生效；
  - `quant/tests/test_backtest_source_boundary.py`: 补齐 5 项反向边界单测（单模块实测 19 passed，0 skipped），真实跟踪 SQLite 连接，断言绝不读取外部 B 库亦不触发 `_STOCK_PERP_DB_PATH` 兜底。

---

## 二、修改清单与单一职责

1. `quant/backtest/pipeline/base.py`:
   - `resolve_valid_db_path`: 严格分层统一 `specified_dir`，阻断跨目录回退；
   - `BacktestContext.__init__`: 统一 `self.data_dir`、`self.db_path_universe` 与 `self.db_path_alpha` 目录隔离，保留显式覆盖；
   - `get_ohlcv`: 针对 0 字节空库、损坏库及缺表抛出携带调用上下文与参数的 `ValueError`，只读连接不创建新库。
2. `quant/backtest/pipeline/operators/universe.py`:
   - `MomentumV2UniverseOperator.select`: 消费前校验 `context.db_path_alpha` 物理存在性，缺失明确抛出 `FileNotFoundError`，禁止回退全局或历史库。
3. `quant/backtest/pipeline/operators/gate.py`:
   - `BreadthGateOperator.evaluate`: 严格校验 `alpha_db`，未配置或缺库时抛出带目标路径的 `RuntimeError`，杜绝静默回退。
4. `quant/backtest/adapter/duckdb_catalog.py`:
   - `__init__`: 优先级对齐 `base_dir` > `data_dir/parquet/ohlcv` > `XNLH_DATA_DIR/parquet/ohlcv` > 根目录默认路径。
5. `quant/backtest/pipeline/provenance.py`:
   - 过滤 `None` 路径，避免 `os.fspath(None)` 触发 `TypeError`。
6. `quant/backtest/pipeline/engine.py` & `quant/scripts/run_modular_backtest.py`:
   - 接受并透传 `data_dir` 参数至 `BacktestContext`，增加 CLI `--data-dir` 选项；
   - 在 manifest 中正确登记 catalog 来源；缺少必需输入抛出具象 `FileNotFoundError`。
7. 测试文件加固:
   - `quant/tests/test_backtest_source_boundary.py`: 19 项边界用例全部 PASS (0 skipped)；
   - `quant/tests/test_duckdb_parquet_pipeline.py`: 12 项全部 PASS (0 skipped)；
   - `quant/tests/test_modular_backtest_pipeline.py`: 5 项全部 PASS (0 skipped)，96 笔成交与 +26.95% 收益 100% 对齐；
   - `quant/tests/test_backtest_audit_regressions.py`: autouse 私有临时目录解除隐式依赖，31 passed, 1 skipped。

---

## 三、历史 93 笔成交量差异定性收窄

- **定性收窄**: 撤回“已确认数据污染”或单方断言，更正表述为：“本轮未复现，历史根因未定位”。
- **可复现机制记录**: 独立 clean worktree 在缺少行情库时，`session_detect.detect_by_volume` 退化为美盘导致 `XYZ-ZHIPU` 7 笔变 4 笔的对照现象保留在技术附注供查，不扩大为定论。
- **断言契约不变**: 本轮全量门禁与所有基准单测严格保持 96 笔成交与 135 笔消融断言不变。

---

## 四、验证结果

### 1. 定向测试结果
运行命令：
```bash
python -m pytest quant/tests/test_backtest_source_boundary.py \
  quant/tests/test_duckdb_parquet_pipeline.py::test_backtest_context_duckdb_hit_and_parity \
  quant/tests/test_duckdb_parquet_pipeline.py::test_pipeline_duckdb_baseline_parity \
  quant/tests/test_duckdb_parquet_pipeline.py::test_pipeline_rust_backend_baseline_parity -rs -q
```
- **结果**: **22 passed in 29.98s (0 skipped, exit code 0)**。

### 2. 全量发布门禁 (13/13 PASS)
运行命令：
```bash
XNLH_DATA_DIR=/mnt/d/XNLH/scratch/fresh_data python quant/scripts/code_check.py --full
```
- **退出码**: 0
- **总耗时**: 208.93s
- **逐项结果**:
  - `[PASS] BLIND` (34.69s) — Total Return: +14.55% | U-1 guard ON
  - `[PASS] DATA` ( 3.22s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 0.1 天前), 格式统一无重复
  - `[PASS] SYNTAX` ( 0.86s) — 141 files
  - `[PASS] F821` ( 0.15s) — all clean
  - `[PASS] PARAM_AUDIT` ( 2.39s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  - `[PASS] TESTS` (125.69s) — 381 passed, 10 skipped in 124.53s (0:02:04)
  - `[PASS] PARITY_CONTRACT` ( 2.87s) — 2 passed, 20 deselected in 2.24s
  - `[PASS] INTEGRATION` (14.75s) — RESULT: 6 PASS / 0 FAIL
  - `[PASS] RUST_PARITY` ( 3.78s) — RESULT: 0 discrepancies
  - `[PASS] RUST_CONTRACT` ( 0.82s) — 汇总: 实盘域 ERROR 0 / WARN 14 ｜ 回测域记录 91 处（豁免）
  - `[PASS] OPS_PARITY` (14.50s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  - `[PASS] GO` ( 4.99s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  - `[PASS] DOCS_AUDIT` ( 0.22s) — README/依赖清单/环境模板 100% 同源无过时残留

### 3. TESTS 套件中全部 10 项 Skip 清单与原因
| 序号 | 测试用例与位置 | 跳过原因说明 |
|---|---|---|
| 1 | `quant/tests/test_backtest_audit_regressions.py:298` | `alpha_os.db 不存在`（该历史用例硬编码查找 root/quant/data 物理库，worktree 无软链） |
| 2 | `quant/tests/test_engine_fixes_20260816.py:187` | `环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x` |
| 3 | `quant/tests/test_engine_fixes_20260816.py:322` | `环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x` |
| 4 | `quant/tests/test_engine_fixes_20260816.py:431` | `环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x` |
| 5 | `quant/tests/test_pyo3_acceleration.py:48` | `数据文件不存在 (alpha_os.db 或池子快照)` |
| 6 | `quant/tests/test_pyo3_acceleration.py:87` | `数据文件不存在 (alpha_os.db 或池子快照)` |
| 7 | `quant/tests/test_pyo3_acceleration.py:131` | `数据文件不存在 (alpha_os.db 或池子快照)` |
| 8 | `quant/tests/test_system_audit_remaining.py:255` (case 1) | `Node unavailable: frontend behaviour not verified in this environment` |
| 9 | `quant/tests/test_system_audit_remaining.py:255` (case 2) | `Node unavailable: frontend behaviour not verified in this environment` |
| 10 | `quant/tests/test_system_audit_remaining.py:338` | `fresh release binary unavailable; smoke not verified` |

*注：回测数据源相关单测（`test_backtest_source_boundary.py`、`test_duckdb_parquet_pipeline.py`、`test_modular_backtest_pipeline.py`）**0 skipped**。*

---

## 五、实际输入路径与数据源指纹

1. **DATA 新鲜度检查输入**:
   - 路径: `/mnt/d/XNLH/scratch/fresh_data/alpha_os.db`
   - SHA256: `401c50b8503f9c512a4f0fc456e4326f64b7a1c77cd7eebc882e2455c7db4a3e`
   - 最新 bar 距离运行时刻 0.1 天。
2. **基准回测与对账输入**:
   - `quant/universe/universe.db`: `1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d`
   - 基准行情原冻结输入。

---

## 六、停止与未验证事项

1. **未合入 main**: 分支保持独立为 `agy/T-OPS-32-backtest-source-boundary-rework`，严禁自审自合；
2. **未连接/操作生产**: 零线上写操作、未部署二进制；
3. **未扩大范围**: 未修改全局 `quant/config/paths.py`、选股 `quant/universe/config.py`、Go/Rust 源码，未拔除现有软链；
4. **总项状态保留**: 整个 `T-OPS-32` 路径整理总项继续保留 `phase1_partial_evidence_accepted_path_plan_pending`，不勾完成。


## codex最终限定验收（2026-10-15 14:25:56 UTC）

- 对象：12729fb8b30f8c3931c922a8c8e950c71aadd9e2；基线2eb4818；统一候选codex/T-OPS-32-backtest-source-acceptance。
- 结论：本次用户批准的四条离线回测目录边界验收通过；不将T-OPS-32其余方向或生产状态一起标为通过。代码来自agy三提交0613668/87383bc/12729fb，统一候选保存同样业务源码及测试逻辑，另补验收文档与看板并规范化测试末尾空行。
- 独立运行19边界+3关键SQLite/Parquet/Rust基线，22 passed/37.76s、0skip，退出0。旧阻塞R1/R2/R3/R4及缺alpha消费者越界已在限定范围关闭；不需要再让agy反复修同一单。
- 额外真实入口探针：环境全局B有效alpha，显式data_dir=A缺alpha，A有行情/评估桩库。Context保留A/alpha_os.db意图；真实Engine→Momentum消费前抛FileNotFoundError，评分函数未进入；Breadth仅尝试A的只读连接并抛带A路径的RuntimeError。未连接B或stock_perp。探针全部使用合成数据，完整脚本/源码指纹/收据在下方，不冒称生产复现或历史收益验证。
- code-reviewer独立静态核查新增diff，确认缺alpha不再以None传给默认库发现，未发现新增可确认阻塞；该静态结果不代替上述实际运行。
- 直接读取agy原始task-86131.log，13/13、381passed/10skipped、208.93s逐项匹配；不再重复全量。原始外层退出码0为agy报告，日志文件本身只有门禁输出。独立运行时各业务与测试文件按git对象逐字节绑定12729fb；最终提交仅规范化test_backtest_source_boundary.py末尾空行，rstrip字节及AST与已测版本一致，所有业务源码仍逐字节一致。该格式整理不改变测试逻辑或回测code_manifest；不重复全量门禁。
- 10项skip清单保留agy正文：完整sleeves、三项数据依赖PyO3、三项归档环境、两项Node、一项干净release smoke。未因为总体13/13就把这些升级为验证通过；不是所有同源性/生产执行已验收。
- 表述校准：Breadth新增的是未配置路径检查；物理缺库由既有load_breadth(mode=ro)失败后带路径包装，未新增isfile检查。指定目录A缺alpha时不消费它的模式可运行；不宣称所有纯Parquet默认装配/数据可用性组合都已经覆盖。
- 本轮未改业务、策略/风控或全局选股配置；未连接生产、读取生产库、拉取网络行情、部署/重启/回滚或合入main。现有本地基线测试由既有fixture只读备份到私有目录执行，探针临时产物已清理；独立worktree按规则清理。

### 保留的独立后续工单

T-BT-20261015-parquet-input-identity仍待修：主干2eb4818和87383bc分别真实engine.run→save→compare已复现，两个合成Parquet帧SHA c269eee2…/48afc1c6…及manifest指纹不同，仍标comparable=True。storage.py只比较sources的sha/WAL并只计入source=in-memory的帧，未核对Parquet内容。12729fb未修改该逻辑；不算本次补丁回归，也不夹带修复。

完整私有复现与源码绑定收据可由Git追溯：git show a72f868:archive/docs/T_OPS_32_SOURCE_REWORK_REVIEW_20261015.md。后续最小修复应核对真实输入内容，验证不同内容同/不同路径、同内容换路径、纯catalog/混合输入、参数变化而输入相同以及旧记录缺证据；不新建平台。当前无生产影响实证。

### 独立定向命令

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python -m pytest -q -p no:cacheprovider quant/tests/test_backtest_source_boundary.py quant/tests/test_duckdb_parquet_pipeline.py::test_backtest_context_duckdb_hit_and_parity quant/tests/test_duckdb_parquet_pipeline.py::test_pipeline_duckdb_baseline_parity quant/tests/test_duckdb_parquet_pipeline.py::test_pipeline_rust_backend_baseline_parity -rs
```

### 独立定向输出

```text
......................                                                   [100%]
22 passed in 37.76s
```

### 缺alpha关闭与业务源码绑定收据

```json
{
  "utc": "2026-10-15 14:25:56",
  "candidate": "12729fb8b30f8c3931c922a8c8e950c71aadd9e2",
  "source_sha256": {
    "quant/backtest/adapter/duckdb_catalog.py": "74ae5e4bbbc0b8c3e7bf46651899792920301662ab12a35cb73d7d0a18bf3250",
    "quant/backtest/pipeline/base.py": "1578344a65fc1e734e44e5f109b29f477a614884d8cc3d23bfd0d3cf31672233",
    "quant/backtest/pipeline/engine.py": "94cb5cc08433f3c29d481a43444a1f522629fba46f3758d4b0fdec4e9a0556cc",
    "quant/backtest/pipeline/operators/gate.py": "f810d570c51d2816d3486e0194b3660b7f0401f36da89bb164e0ed5b15a8834f",
    "quant/backtest/pipeline/operators/universe.py": "70de2b9074c0911d8093b181ae7f2b2f89c6c299acd4516c7b6b03d73c346ee5",
    "quant/backtest/pipeline/provenance.py": "a2612c1f4f9c888f854e246c3a4ad419d4fc900551f378e0f1b264541d084419",
    "quant/scripts/run_modular_backtest.py": "8fc1e94d57bd36fec5e451b97336fdeada0ed4b39802b6a2e056a7e7ea79a023",
    "quant/tests/test_backtest_audit_regressions.py": "7a42f731e2b332887f1575c3e4986f471c00e1ef60bc69916cd70c13633fcc27",
    "quant/tests/test_backtest_source_boundary.py": "670f21a2f8f95da914b63ff3bfde2fecb2d60bbca22d5c226afdbcf7854f1399",
    "quant/tests/test_duckdb_parquet_pipeline.py": "5d862dcc495ce473c748202e42283750907719a6a6275569e9fdba8151dad5cd",
    "quant/tests/test_modular_backtest_pipeline.py": "beeefa85ef1bc0f18d87f0df8b8d6013313454e11e42e4e41a8380994a163256"
  },
  "selected_alpha": "/mnt/d/XNLH-wt/codex-T-OPS-32-backtest-source-acceptance/scratch/tmp5kftm0bz/selected_A/alpha_os.db",
  "momentum_error": "MomentumV2 选池所需 alpha 数据库不存在: /mnt/d/XNLH-wt/codex-T-OPS-32-backtest-source-acceptance/scratch/tmp5kftm0bz/selected_A/alpha_os.db",
  "breadth_error": "门禁输入无效: source=/mnt/d/XNLH-wt/codex-T-OPS-32-backtest-source-acceptance/scratch/tmp5kftm0bz/selected_A/alpha_os.db, asof=2026-01-05T00:00:00+00:00: unable to open database file",
  "sql_targets": [
    "file:/mnt/d/XNLH-wt/codex-T-OPS-32-backtest-source-acceptance/scratch/tmp5kftm0bz/selected_A/alpha_os.db?mode=ro"
  ],
  "foreign_or_historical_reads": false,
  "scope": "private synthetic DBs; actual Context/Engine/Momentum/Breadth entry points; score function not entered"
}
```

### 独立完整探针

```python
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from unittest.mock import patch
import sys

root = Path(__file__).resolve().parents[1]
candidate = '12729fb8b30f8c3931c922a8c8e950c71aadd9e2'
sources = {}
for relative in subprocess.check_output(['git', 'diff', '--name-only', '2eb4818', candidate], cwd=root).decode().splitlines():
    if relative.endswith('.md'):
        continue
    blob = subprocess.check_output(['git', 'show', candidate + ':' + relative], cwd=root)
    assert (root / relative).read_bytes() == blob, relative
    sources[relative] = hashlib.sha256(blob).hexdigest()
with tempfile.TemporaryDirectory(dir=root / 'scratch') as temporary:
    private = Path(temporary)
    selected, foreign = private / 'selected_A', private / 'global_B'
    selected.mkdir()
    foreign.mkdir()
    for filename in ['hyperliquid_1h.db', 'universe.db']:
        with sqlite3.connect(selected / filename) as conn:
            conn.execute('CREATE TABLE marker(value INTEGER)')
    with sqlite3.connect(foreign / 'alpha_os.db') as conn:
        conn.execute('CREATE TABLE ohlcv_1h(symbol TEXT, ts TEXT, close REAL, volume REAL)')
        conn.execute("INSERT INTO ohlcv_1h VALUES ('AAA', '2026-01-04 23:00:00', 100, 999)")
    os.environ['XNLH_DATA_DIR'] = str(foreign)
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    sys.path[:0] = [str(root), str(root / 'quant')]
    import pandas as pd
    from quant.backtest.pipeline.base import BacktestContext
    from quant.backtest.pipeline.engine import PipelineBacktestEngine
    from quant.backtest.pipeline.operators import MomentumV2UniverseOperator, PassThroughGateOperator, BreadthGateOperator, BreakoutSignalOperator, PlanCExitOperator
    from quant.backtest.pipeline.types import UniverseAsset
    from quant.universe import asset_score_v2
    ctx = BacktestContext(data_dir=selected)
    assert ctx.db_path_alpha == str(selected / 'alpha_os.db')
    ctx.eval_df = pd.DataFrame({'symbol': ['AAA'], 'eval_date': [pd.Timestamp('2026-01-05', tz='UTC')]})
    original = sqlite3.connect
    with patch.object(sqlite3, 'connect', wraps=original) as connections, patch.object(asset_score_v2, 'compute_asset_scores') as scoring:
        try:
            PipelineBacktestEngine(universe=MomentumV2UniverseOperator(), gate=PassThroughGateOperator(), signal=BreakoutSignalOperator(), exit=PlanCExitOperator(), context=ctx, pool_size=1).run()
        except FileNotFoundError as exc:
            momentum_error = str(exc)
            assert ctx.db_path_alpha in momentum_error
        else:
            raise AssertionError('Momentum must reject selected missing alpha')
        assert not scoring.called
        try:
            BreadthGateOperator().evaluate(pd.Timestamp('2026-01-05', tz='UTC'), [UniverseAsset('AAA')], ctx)
        except RuntimeError as exc:
            breadth_error = str(exc)
            assert ctx.db_path_alpha in breadth_error
        else:
            raise AssertionError('Breadth must reject selected missing alpha')
        targets = [str(call.args[0]) for call in connections.call_args_list]
        assert all(str(foreign) not in target and 'stock_perp' not in target for target in targets)
    receipt = {'utc': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
               'candidate': candidate, 'source_sha256': sources, 'selected_alpha': ctx.db_path_alpha,
               'momentum_error': momentum_error, 'breadth_error': breadth_error,
               'sql_targets': targets, 'foreign_or_historical_reads': False,
               'scope': 'private synthetic DBs; actual Context/Engine/Momentum/Breadth entry points; score function not entered'}
    (root / 'scratch/alpha-closed-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
```

### agy原始全量日志

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (34.69s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.22s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 0.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.86s) — 141 files
  [PASS] F821             ( 0.15s) — all clean
  [PASS] PARAM_AUDIT      ( 2.39s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (125.69s) — 381 passed, 10 skipped in 124.53s (0:02:04)
  [PASS] PARITY_CONTRACT  ( 2.87s) — 2 passed, 20 deselected in 2.24s
  [PASS] INTEGRATION      (14.75s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.78s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.82s) — 汇总: 实盘域 ERROR 0 / WARN 14   ｜   回测域记录 91 处（豁免）
  [PASS] OPS_PARITY       (14.50s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 4.99s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.22s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 208.93s]
===========================================================================
```

原始门禁日志SHA256：c07ced9215e47f10198a5800459a0bbbc47f3f28449d7b4f3ae4b8f12a70b376
