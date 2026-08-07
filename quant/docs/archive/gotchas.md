# 历史已修复坑点归档 (Gotchas Archive)

> 本文件记录已通过代码修复的历史坑点, 仅供历史参考。
> 活跃坑点请查看 agent_hub/HANDOFF_GUIDE.md

---

### 坑点 4：CCXT `openInterestValue` 字段语义变化 (OI 数据 Bug)
- **状态**: ✅ 已修复 (2026-08-03)
- **修复方式**: 修正 `live_data.py` 字段映射, 增加 `oi_val<=0` 校验, SQL 修复历史数据
- **历史描述**: CCXT `fetch_open_interest()` 返回的 `openInterestValue` 字段在某些版本返回代币数量而非 USDT 价值。7/12 起导致因子输入完全错误, 实盘 45 笔交易胜率仅 31%。

---

### 坑点 5：ZEC OI 数据列互换
- **状态**: ✅ 已修复 (2026-08-03)
- **修复方式**: 服务器 `alpha_os.db` 上执行 SQL swap 修复 28,381 行, 备份在 `/opt/xnlh/data/alpha_os.db.bak_zec_fix_20260803_205522`
- **历史描述**: ZEC 历史数据 (7/13 之前) 的 `oi` 和 `oi_value` 列曾写反。

---

### 坑点 6：验证系统与实盘参数不同步
- **状态**: ✅ 已修复 (2026-08-04, V14)
- **修复方式**: v1.2 回测方法论审计修复, 统一调用 `trading/signal_builder.build_signal`, 参数对齐 `strategy_config.py`
- **历史描述**: 验证系统用 `binance_metrics.db`, 实盘用 `alpha_os.db`, 参数全部对不上, 验证形同虚设。

---

### 坑点 8：日志每 10 秒刷屏
- **状态**: ✅ 已修复 (2026-08-04, V13)
- **修复方式**: `signals` 表、`decision_log`、`event_log.signal_generated` 做 6H 级别去重; `capital_updated` 保持每 10 秒 (用户要求)
- **历史描述**: 旧代码每 10 秒写入所有事件, 导致日志膨胀和数据库性能下降。
