# T-BT-20261015-unknown-model-dispatch 实验模型名分发与回退守卫修复报告

- **执行角色**: agy
- **审阅角色**: codex
- **基线主干**: `origin/main @ 4244367fb85c82c677f1843a6b5d531987b060a1`
- **工作分支**: `agy/T-BT-20261016-unknown-model-dispatch`
- **执行时间**: 2026-10-16

---

## 一、问题背景与根因

在 `quant/universe/rolling_backtest.py` 的 `backtest_window` 函数中，旧实现：
```python
factor = FactorRegistry.get(factor_name)
if factor is not None and hasattr(factor, 'compute_signals_df'):
    sig_df = factor.compute_signals_df(base_symbol, full, params=BREAKOUT_V20_SIGNAL)
else:
    sig_df = build_breakout_opening_signal(base_symbol, full, **BREAKOUT_V20_SIGNAL)
```
存在三处静默回退漏洞（F-MODEL-01）：
1. **未知/拼错模型名静默回退**: 当传入未注册的 `factor_name='typo_model'` 时，`FactorRegistry.get` 返回 `None`，直接跌入 `else` 分支调用 `build_breakout_opening_signal`，赋予回测结果错误模型身份。
2. **已注册但无批量接口模型静默回退**: 因子（如 `TemplateMomentumFactor`）仅实现了单步 `compute_signal`，未实现批量 `compute_signals_df`，旧实现也静默回退突破模型，偷偷换模型执行。
3. **短数据掩盖错误模型名**: 回测窗口长度不足（`len(df) < 24` 或 `len(warmup) < 50`）在模型合法性检查之前提前返回 `None`，掩盖调用方传入的非法模型名。

---

## 二、复现过程与证据 (合成行情)

在私有合成行情（300 bars）下运行旧实现的复现探针：
```text
=== 探针 1: 未知模型名 typo_model ===
typo_model 调用 build_breakout_opening_signal 次数: 1
是否静默返回回测结果而不是报错: True

=== 探针 2: 已注册但无批量接口的模型 template_momentum ===
template_momentum 调用 build_breakout_opening_signal 次数: 1
是否静默回退突破并返回回测结果: True

=== 探针 3: 短数据是否掩盖了未知模型名 ===
短数据下未知模型名是否未报错直接返回 None: True
```

---

## 三、修复方案与架构边界

遵循最小修改原则，不重写注册系统、不新增模型、不改变信号及撮合参数：

1. **抽离统一解析与契约检查**:
   - `_supports_batch_signals(factor)`: 严格核验是否具备可调用的 `compute_signals_df` 且非 `BaseFactor` 默认桩；
   - `_get_factor_from_registry(name)`: 统一查询已加载的 `trading.factor_base` 与 `quant.trading.factor_base` 注册表空间；不吞掉查询异常；
   - **Codex R1 返工约束 (对象身份去重与歧义拦截)**:
     - 收集两空间返回的模型实例，按对象 `id` 去重；
     - 若两侧仅有一侧注册或注册为同一对象实例（`id` 相同），正常返回该唯一对象；
     - 若两侧存在同名但不同对象实例，明确抛出 `ValueError`，列出模型名及各来源命名空间，禁止首命中选择；
   - `resolve_backtest_factor(factor_name)`:
     - 默认 `dual_mode_1h`: 保持原有突破模型行为；
     - 非默认未知名称: 抛出 `ValueError(f"未知的策略因子模型: '{factor_name}'，未在 FactorRegistry 中注册")`；
     - 已注册但不支持批量接口: 抛出 `ValueError(f"策略因子模型: '{factor_name}' 未实现批量接口 compute_signals_df，无法在滚动回测中使用")`。
2. **提前参数校验 (Fail-Fast)**:
   - 在 `backtest_window` 首行调用 `resolve_backtest_factor(factor_name)`，保证在短数据提前返回前识别参数错误及命名空间同名冲突；
   - 在 `run_rolling_backtest` 顶部入口进行防御性校验，杜绝非法模型进入耗时计算循环。
3. **数据格式健壮性**:
   - `backtest_window` 对信号 DataFrame 索引做 `pd.DatetimeIndex` 防御性规范化，无缝兼容返回字符串时间戳的因子。

---

## 四、Codex 预审与返工记录 (R1)

- **预审证据**: `git show f07632c:archive/docs/T_BT_20261016_MODEL_DISPATCH_PREREVIEW_CODEX.md`
- **问题定位**: `_get_factor_from_registry` 旧实现先查 legacy 注册表再回退 public 注册表，当两空间注册不同实现时，public 注册的模型会被 legacy 抢先命中并静默执行。
- **返工实现**:
  - `quant/universe/rolling_backtest.py`: 遍历命名空间并按 `id(fac)` 去重，存在歧义时抛出 `ValueError(f"策略因子模型: '{name}' 在多个注册表命名空间存在冲突的不同实现: [{conflict_desc}]，禁止歧义分发")`；
  - `quant/tests/test_model_dispatch_regressions.py`: 补齐 5 项双命名空间专项测试，并为有效模型断言添加 `assert res is not None`。

---

## 五、定向测试验证

在 `quant/tests/test_model_dispatch_regressions.py` 建立 11 项定向回归测试：
1. `test_unknown_model_raises_value_error_with_name_and_no_breakout_call`: 未知模型抛出异常且突破函数未被调用。
2. `test_registered_model_without_batch_interface_raises_value_error`: 无批量接口模型（`template_momentum` 及测试桩）明确报错且突破函数未被调用。
3. `test_short_data_does_not_mask_invalid_model_parameter`: 短数据下优先暴露非法模型名。
4. `test_default_dual_mode_1h_retains_breakout_behavior`: 默认突破模型行为不变，且在注册表清空下保底可用。
5. `test_registered_batch_factor_is_dispatched_and_breakout_not_called`: 合法批量因子被正确调用，断言 `res is not None` 且突破函数调用计数为 0。
6. `test_run_rolling_backtest_entry_fast_fails_on_invalid_factor`: 滚动回测入口快速防御失败。
7. `test_only_public_registered_factor_is_dispatched`: 仅在 `quant.trading` 注册的模型被正常分发调用，突破函数未被调用。
8. `test_only_legacy_registered_factor_is_dispatched`: 仅在 `trading` 注册的模型被正常分发调用，突破函数未被调用。
9. `test_same_object_registered_in_both_namespaces_resolves_cleanly`: 两侧注册表引用同一对象实例时，按对象身份去重后正常分发，结果非空。
10. `test_different_objects_same_name_in_both_namespaces_raises_conflict_error`: 两侧同名不同对象抛出冲突异常，两模型与突破函数均不执行。
11. `test_conflicting_models_fail_early_on_short_data_without_execution`: 短数据下两侧同名不同对象在首行拦截，两模型与突破函数均不执行。

测试运行结果：
```text
quant/tests/test_model_dispatch_regressions.py ...........               [100%]
============================== 11 passed in 3.10s ==============================
```

关联因子与回测测试套件全部通过：
- `quant/tests/test_factor_pluggable.py`
- `quant/tests/test_template_factor.py`
- `quant/tests/test_crypto_session_decouple.py`
- `quant/tests/test_parquet_input_identity.py`
**总计 19 passed, 0 failed, 0 skipped (9.75s)**。

---

## 六、未验证项与边界

1. **未运行全量门禁**: 按照工单要求，本轮完成 R1 返工定向测试后提交，交 codex 复核；复核通过后再安排最终 `code_check.py --full`。
2. **未连接生产 / 未部署 / 未合入 main**: 代码保持在独立分支 `agy/T-BT-20261016-unknown-model-dispatch`。

