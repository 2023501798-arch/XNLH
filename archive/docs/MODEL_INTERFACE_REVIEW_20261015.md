# 新量化模型接入边界核查（codex，2026-10-15）

## 范围与结论

- 源码基线：`36d59e906dfc8adb37c65360715b935f09e25cfe`；检查登记：2026-10-15 08:51:36 UTC。
- 用户目标：为以后增加其他量化模型留清楚接口，接入时复用现有系统。本轮不做新模型研究、业务改造、目录重构或生产操作。
- 已有 Python 可注入的选池、门禁、信号、出场算子，以及 Rust 泛型因子、Broker 和 UniversePool。无需另写一套交易系统。
- 当前生产引擎仍是单模型装配。可替换信号不等于已支持独立的模型出场、资金预算、门禁和多模型持仓归属。
- 同一频率、同一出场及资金规则的单模型替换，已有基础接口；不同交易规则或两个模型同时运行，仍有下表边界需要按需求补齐。
- 本报告是接入能力检查，不是全系统安全验收。源码观察不能升级为当前生产版本状态；没有核对今日运行版本或市场、没有接触研究盲测数据。

## 各部分实际边界

| 部分 | 现成可复用能力及源码 | 接入限制与最小建议 |
|---|---|---|
| 数据与周期 | `quant/backtest/pipeline/base.py:BacktestContext.get_ohlcv` 有频率入参；Rust `Broker.get_candles` 支持 interval | 实盘 `engine.rs:run_cycle` 请求固定最近72小时的1h行情；`main.rs:run_loop` 整点触发入场检查。因子 trait 未声明所需频率、回看长度。新模型先声明频率/回看需求与数据就绪条件；继续用1h时复用现路，实际需要更短周期才扩展调度。不能由类型声明推导已支持任意周期。 |
| 选池与评估 | `BaseUniverseOperator`、StaticUniverseOperator、Rust UniversePool 可复用；新信号不必改交易所采集接口 | `rolling_engine.py（信号生成段）` 使用突破信号和预设；`asset_score_v2.py` 使用已有策略评估结果。`universe/db.py` 的 rolling_eval/asset_scores 主键缺模型维度。当前池适合突破不自动证明适合震荡；可先固定池独立验证，真要不同模型共用评估库再引入模型归属，避免互相覆盖。管道即便固定池，也依赖 context.eval_df/评估日，当前不是任意日期自动生成器。 |
| Python信号 | `CustomSignalOperator(func)`、`BaseFactor`/`FactorRegistry`、旧入口 `backtest_window(...factor_name=...)` | CustomSignalOperator 是函数接口，BaseFactor 的批量方法是另一接口；并非注册一个类后所有入口自动接入。主CLI `run_modular_backtest.py:46-48` 只允许 breakout/planc。优先选定管道API作为新模型接入路，后续用显式白名单选择，避免动态执行任意代码；旧入口未知模型静默回退另列工单。 |
| 回测与出场 | PipelineBacktestEngine 注入四类算子；GenericSLTPExitOperator 可显式覆盖参数，ExperimentStore 保存交易/完整曲线/配置与来源签名 | 通用出场默认仍继承 BREAKOUT_V20；需要显式列全新模型实际生效配置。主链传 DataFrame 的 signal/sl_price 和 entry_allowed，不是 SignalEvent 路由。SignalEvent 声明的 limit/size/TP/TTL 等字段不能据此当作已在主链生效。特殊下单或出场需要对应算子，并验证真实消费者。 |
| Rust信号与下单 | `signal-builder/src/lib.rs:SignalFactor`；RealTradingEngine 泛型注入F，实际调用 factor.evaluate；`hl-client:Broker` 与强类型 OrderIntent 可复用 | main.rs 当前直接构造 BreakoutFactor，单引擎只有一个F。FactorOutput 提供方向/评分/置信度/建议止损，没有模型级退出、预算或调度契约；入场转成固定IOC。未来模型若沿用这些规则，只需适配因子和装配；不同执行语义须明确支持，不能把 score/confidence 当已参与仓位计算。 |
| 风控、门禁与资金 | 账户断路器、持仓可信性、交易时段、保护止损等执行保障应共用 | engine.rs 统一check_breadth_gate，统一每日信号去重；仓位 equity×WEIGHT_PER_ASSET×LEVERAGE；统一EngineConfig/3h及EOD。先区分账户硬保护、市场交易限制与模型适用条件，再决定新模型的入场/退出政策。现有Gate关闭不构成新模型可绕过门禁的授权；也不能机械把突破适用条件当所有模型条件。 |
| 归属、订单与恢复 | trades/signals 已有 alpha_name；稳定ClientOrderId、保护单校验、关键状态落盘可复用 | shadow_state 持仓/止损/去重键以symbol为主；trade_id为TRD_symbol_bar；出场账本使用当前factor.name。没有完整模型版本/预算/持仓所有权链。带旧仓切换模型或并行同标的时，需要约定谁拥有仓位、谁可撤单/平仓、恢复时用哪份出场配置；优先互斥持有同标的，不先开发复杂子账户净额账本。不得启动第二个引擎抢同一账户/锁来绕开归属。 |
| 追溯、运维与上线 | provenance记录自定义函数源码摘要、配置、数据和实际后端；实验比较有comparable；Python面板有alpha显示名映射；现有发布回滚可复用 | 源码摘要不能自动证明外部可变参数/依赖均被签名；新模型显式保存ID、版本、有效参数、输入和实际后端。compare_rust_py.py仍是突破fixture；新模型另补同输入双端对账，不能继承突破对账结论。当前15字段生产签名要与新模型版本/政策签名区分，不改旧签名语义。Go /api/engine_config 仍返回静态策略信息，另列核实/修正项。 |

主要源码：Python `quant/backtest/pipeline/{base,engine,types,provenance,storage}.py`、`operators/{signal,exit,universe}.py`、`quant/universe/{rolling_backtest,rolling_engine,asset_score_v2,db}.py`；Rust `quant-rs/bins/xnlh-real/src/{main,engine,config,db}.rs`、`quant-rs/crates/{signal-builder,hl-client,quant-core}/src/`；运维 `quant-go/pkg/serve/{api,server}.go`、`quant/dashboard/app.py`。归档/Python旧交易引擎接口不视为Rust生产接入证明。

## 已证实问题与后续条件

### F-MODEL-01：旧回测入口未知模型名会调用突破模型（P1，离线结果身份）

- 位置：`quant/universe/rolling_backtest.py:386-390`，FactorRegistry.get不存在就进入build_breakout_opening_signal；本轮基线仓内代码已确认，未查生产部署状态。
- 触发：使用旧API/rolling入口，factor_name拼错、漏注册或名称不在该注册表；已有足够历史及窗口数据时可进入回退分支。
- 独立复现：只用合成OHLCV，传`review_unregistered_model`，确认注册表无此名；用spy替代突破函数，实际命中一次，不抛未知模型错误。spy返回None，所以本次只证明调度错误，没有据此声称实测了错误模型的完整交易收益。
- 影响：调用者要求的模型与实际计算模型可能不同，研究结果可能被误解；当前Rust固定BreakoutFactor路径不经过此Python回退，未证明影响实盘。
- 测试缺口：现有自定义因子验收覆盖正确注册/正确函数、方向、落库和复跑；本轮未发现此旧入口对未知名必须报错的反向用例。
- 最小修复候选：先盘点旧入口调用者；保留默认dual_mode_1h的明确兼容分支，其他显式未知名抛带名称的错误。若注册因子无批量实现，也明确报“不支持该入口”，不悄悄换模型；不要借机重写注册系统。
- 验收：默认突破与历史结果不变；正确注册的自定义批量因子确实被调用；拼错/未注册/不支持批量接口分别明确失败；未知名路径不得调用突破函数。
- 审批边界：这是后续离线代码工单，当前只登记；代码主干候选按AGENTS全量门禁与合入审批，不涉及生产写入。

### F-MODEL-02：Go配置接口不能作为实际模型配置证据（P2，运维显示）

- 位置：`quant-go/pkg/serve/api.go:404-433` 的HandleEngineConfig；server.go:69注册`/api/engine_config`。
- 静态事实：返回固定BREAKOUT_V20/dual_mode_1h、固定池、wick0.35/body0.40/enable_sweep=true；与本基线Rust config.rs中的0.38/0.55/false不同。处理器并未加载运行引擎的有效配置，修改传入Config也不会改变这些策略常量。
- 本轮仅源码核对，没有启动Go服务或核实该Go端点是否在生产对外使用；不得升级为“生产面板现在显示错误”。Python生产面板是另一路，不能混同。
- 最小下一步：确认实际消费者，随后让显示取可追溯有效配置；拿不到就明确未提供/未知，禁止旧常量冒充当前配置。不要为此新建面板。
- 验收候选：私有httptest下两份不同有效配置显示匹配；配置缺失时明确不可用；当前版本/池/参数不靠硬编码兜底。合入与上线分别按原审批。

### 条件性接入工作（不是当前单模型故障）

当真实新模型规格确定后，再做小范围“模型配置与装配”：ID/版本/显式有效参数；数据需求；选池/门禁；入场执行类型；出场策略；预算与账户上限关系；持仓及保护单归属。已有接口够用的部分直接复用，不另造插件服务、动态加载平台或第二套交易账本。

多模型并行在单模型接入验收之后。开始前先定同标的互斥、模型启停不停止旧仓退出、重启按原归属恢复、模型预算之和与账户敞口上限；没有这些契约，不把“两个因子都能算信号”标成可并行上线。

## 本轮验证与限制

- 独立worktree；所有项目命令在WSL运行；只写scratch内私有SQLite与测试临时文件，无原库读取/复制或修改，无交易所网络/凭据/生产访问。
- 选跑`test_custom_factor_acceptance.py`中七个合成/纯计算用例，运行时将模块SRC_ALPHA/SRC_UNIVERSE改指向私有桩库；OHLCV来自既有确定性_synth_ohlcv，评估日期是两个显式桩日期。未运行真实行情或读取真实历史的前视用例。
- 结果：`7 passed in 8.35s`，进程退出0；覆盖自定义信号多空成交、止损方向、错误止损反例、复跑曲线/交易一致、落库签名及现有净值/费用断言。费用测试只覆盖已有断言，不能外推为任意新模型的成交精度或摩擦已验证。
- 另以spy核实F-MODEL-01未知名回退一次。没有新模型Rust实现、没有构建/Rust实跑或新模型双端对账；Rust/Go接口结论来自上述源码。
- 没有业务代码改动，不跑全量门禁；文档检查diff、链接/代码围栏及复现脚本语法。主干合入和任何改造保持待批准。

## 复现入口

在上述固定基线的独立worktree，把附录存为`scratch/check_model_interfaces.py`，执行：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python scratch/check_model_interfaces.py
```

以下探针仅用于接口验收，不是因子研究/绩效计算脚本；测试源码沿用基线仓内文件。收工删除临时探针和私有测试文件，保留本附录及原始输出。

### 附录：完整探针

```python
"""Isolated interface review; no historical market input or live connections."""
import json
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / 'quant')]
private = root / 'scratch' / 'model-interface-data'
private.mkdir(parents=True, exist_ok=True)
os.environ['XNLH_DATA_DIR'] = str(private)
os.environ['PYTHON_DOTENV_DISABLED'] = '1'
for key in list(os.environ):
    if any(word in key for word in ('PRIVATE_KEY', 'API_KEY', 'BOT_TOKEN', 'MASTER_ADDRESS', 'ACCOUNT_ADDRESS')):
        os.environ.pop(key)
alpha = private / 'alpha.db'
universe = private / 'universe.db'
with sqlite3.connect(alpha) as conn:
    conn.execute('CREATE TABLE probe (value INTEGER)')
with sqlite3.connect(universe) as conn:
    conn.execute('CREATE TABLE asset_scores (symbol TEXT, eval_date TEXT, expectancy_30d REAL, lifecycle TEXT, quality_score REAL)')
    conn.executemany('INSERT INTO asset_scores VALUES (?, ?, ?, ?, ?)', [
        ('SYNTHA', '2026-06-23', 1.0, 'ACTIVE', 1.0),
        ('SYNTHA', '2026-07-07', 1.0, 'ACTIVE', 1.0),
    ])

import pytest

class PrivateInputs:
    def pytest_collection_modifyitems(self, items):
        for item in items:
            item.module.SRC_ALPHA = str(alpha)
            item.module.SRC_UNIVERSE = str(universe)

names = [
    'test_synthetic_market_produces_both_long_and_short_trades',
    'test_synthetic_stop_direction_is_correct',
    'test_legacy_wrong_stop_would_fail_this_check',
    'test_engine_gap_guard_rejects_wrong_side_short_entries',
    'test_synthetic_result_persists_and_reruns_identically',
    'test_fee_and_equity_accounting_is_consistent',
    'test_result_persists_with_full_signature',
]
code = pytest.main(['-q', '-p', 'no:cacheprovider', '--basetemp', str(private / 'pytest'), *[
    'quant/tests/test_custom_factor_acceptance.py::' + name for name in names
]], plugins=[PrivateInputs()])
if code:
    raise SystemExit(code)

sample = next(module for module in sys.modules.values()
              if getattr(module, '__name__', '').endswith('test_custom_factor_acceptance'))
from quant.universe import rolling_backtest as rb
assert rb.FactorRegistry.get('review_unregistered_model') is None
frame = sample._synth_ohlcv()
with patch.object(rb, 'build_breakout_opening_signal', return_value=None) as fallback:
    start = sample.pd.Timestamp('2026-06-23', tz='UTC').value // 10**6
    end = sample.pd.Timestamp('2026-07-07', tz='UTC').value // 10**6
    result = rb.backtest_window('SYNTHA', frame, start, end,
                                factor_name='review_unregistered_model')
    assert fallback.call_count == 1
    assert result is None
    receipt = {'source_commit': '36d59e906dfc8adb37c65360715b935f09e25cfe',
               'synthetic_test_exit': int(code), 'selected_tests': names,
               'unknown_factor_breakout_fallback_calls': fallback.call_count,
               'scope': 'Python synthetic pipeline and legacy dispatch only; no Rust execution'}
    (private / 'receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(receipt, ensure_ascii=False))
```

### 原始输出

```text
.......                                                                  [100%]
7 passed in 8.35s
{"source_commit": "36d59e906dfc8adb37c65360715b935f09e25cfe", "synthetic_test_exit": 0, "selected_tests": ["test_synthetic_market_produces_both_long_and_short_trades", "test_synthetic_stop_direction_is_correct", "test_legacy_wrong_stop_would_fail_this_check", "test_engine_gap_guard_rejects_wrong_side_short_entries", "test_synthetic_result_persists_and_reruns_identically", "test_fee_and_equity_accounting_is_consistent", "test_result_persists_with_full_signature"], "unknown_factor_breakout_fallback_calls": 1, "scope": "Python synthetic pipeline and legacy dispatch only; no Rust execution"}
```

## 2026-10-16 状态补记（不覆盖历史证据）

- 本报告F-MODEL-01为发现时的旧版本证据；未知模型分派与双注册表歧义已在efeb5cb验收，本批统一候选含该修复，尚待用户批准合main。原输出保留用于历史反例，不把它当最终源码仍有该缺陷。
- F-MODEL-02已完成Go来源/消费者限定核查，手动Go面板旧显示缺陷延期；未验证实时生产是否启用。见T_OPS_20261016_ENGINE_CONFIG_EVIDENCE.md。
- 用户明确当前突破模型冻结；本次恢复接口地图仅供未来维护，不启动新模型/因子研究或多模型平台，不因秘书问题/前三根K线讨论更改信号、过滤条件、参数或窗口。
