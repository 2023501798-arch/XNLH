# 未知模型分派草稿预审（codex）

- 基线：main@4244367fb85c82c677f1843a6b5d531987b060a1。
- 对象：agy/T-BT-20261016-unknown-model-dispatch@a0dba101e36891cb8956a8d17b2b822f4a2ce93a。
- 日期：2026-10-16；仅本地离线预审，无生产操作。
- 结论：原工单的未知名/无批量接口/短数据提前失败已按方向修复；双注册表兼容新引入同名歧义，须最小返工后复核。

## 独立验证

在基于最新远程main的独立worktree中，取候选rolling_backtest.py及新增测试精确副本。以下命令得到19 passed/5.16s、无跳过：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python -m pytest -q -p no:cacheprovider quant/tests/test_model_dispatch_regressions.py quant/tests/test_factor_pluggable.py quant/tests/test_template_factor.py quant/tests/test_crypto_session_decouple.py -rs
```

未独立重跑agy所报其他套件，不把其28项自报当本轮复测。静态交叉审阅未发现另外的已确认阻塞。

## R1：双注册表同名不同实现仍静默选错模型（P1，候选新增）

位置：rolling_backtest.py的_get_factor_from_registry。当前先从trading.factor_base.FactorRegistry取第一个命中，再回退quant.trading注册表。两个模块对象及其注册表实际不同；同一名称可分别绑定不同实现。用户使用公共quant.trading注册表注册所需模型后，本入口仍可调用另一空间的旧同名模型并正常返回结果。

下面私有合成行情探针调用真实backtest_window，两个BaseFactor子类分别注册同名模型；实测public未命中、legacy执行一次、无异常且返回回测结果。本反例针对两个合法入口在同一进程的组合，不声称当前Rust实盘使用这些注册表。

### 最小返工

- 收集已加载两个namespace中的同名对象，按对象身份去重；只找到一个对象时兼容使用；同名存在不同对象时抛出含模型名与来源namespace的明确错误，禁止首命中选择。
- 保留默认dual_mode_1h明确突破兼容。无需全局sys.modules别名、不搬目录、不重写注册系统、不修改其他生产import闭包。
- 注册表查询失败不能吞掉后误报成未注册或继续选其他模型；错误保留来源上下文。
- 定向覆盖：仅public注册、仅legacy注册、两边引用同一对象、两边不同对象同名；冲突在短数据下仍失败，且两模型与突破函数均不执行。测试前后恢复两注册表。
- 有效自定义批量模型现有用例补assert res is not None，避免只调用函数但未得到回测结果也通过；这是测试补强，不新增业务功能。
- 定向通过后推送原分支，交codex复核，再安排最终全量门禁。本轮不合main、不部署。

## 探针源与实际输出

命令（候选源码及新增测试文件环境；scratch目录须已存在）：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python scratch/registry_probe.py
```

```python
import os
import sys
import tempfile
import runpy
import json

sys.path[:0] = ['.', 'quant']
with tempfile.TemporaryDirectory(dir='scratch', prefix='model-input-') as private:
    os.environ['XNLH_DATA_DIR'] = os.path.abspath(private)
    os.environ['PYTHON_DOTENV_DISABLED'] = '1'
    helpers = runpy.run_path('quant/tests/test_model_dispatch_regressions.py')
    rb = helpers['rb']
    from trading.factor_base import FactorRegistry as Legacy, BaseFactor as LegacyBase
    from quant.trading.factor_base import FactorRegistry as Public, BaseFactor as PublicBase

    calls = []

    class LegacyFactor(LegacyBase):
        name = 'same_name_model'
        def compute_signal(self, *args, **kwargs):
            return None
        def compute_signals_df(self, symbol, frame, params=None):
            calls.append('legacy')
            result = frame.copy()
            result['signal'] = 0
            result['sl_price'] = float('nan')
            return result

    class PublicFactor(PublicBase):
        name = 'same_name_model'
        def compute_signal(self, *args, **kwargs):
            return None
        def compute_signals_df(self, symbol, frame, params=None):
            calls.append('public')
            result = frame.copy()
            result['signal'] = 0
            result['sl_price'] = float('nan')
            return result

    Legacy.register(LegacyFactor())
    wanted = PublicFactor()
    Public.register(wanted)
    frame = helpers['_synth_test_ohlcv']()
    returned = rb.backtest_window('BTC', frame, frame['ts'].iloc[220], frame['ts'].iloc[260], factor_name=wanted.name)
    print(json.dumps({'separate_registries': Legacy is not Public,
                      'requested_public_model_is_resolved': rb.resolve_backtest_factor(wanted.name) is wanted,
                      'actual_model_calls': calls,
                      'returned_backtest_without_error': returned is not None}, indent=2))

```

```json
{
  "separate_registries": true,
  "requested_public_model_is_resolved": false,
  "actual_model_calls": [
    "legacy"
  ],
  "returned_backtest_without_error": true
}

```
