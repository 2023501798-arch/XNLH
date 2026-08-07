# CLEANUP_PROPOSAL — 孤儿数据库与清理建议

> 日期: 2026-08-04
> 状态: 仅建议, 不执行删除

## 1. 孤儿数据库 (建议归档或删除)

| 数据库 | 大小 | 说明 | 建议 |
|--------|------|------|------|
| `server_pull/orderbook_20260712.db` | 525 MB | 一次性拉取的盘口快照 | 删除 (已无研究价值) |
| `server_pull/ws_realtime_20260712.db` | 922 MB | 一次性拉取的实时数据 | 删除 (已无研究价值) |
| `orderbook_local.db` | 333 MB | 本地盘口快照 | 归档 (研究恢复时可能需要) |
| `trading.db` | 2 MB | 旧交易数据库 | 删除 (已被 trading_log.db 替代) |
| `binance_ls_ratio.db` | 1 MB | 大户多空比 | 删除 (已含在 binance_metrics.db) |
| `binance_realtime.db` | 0.1 MB | 实时快照 | 删除 |
| `clean_data.db` | 0 KB | 空数据库 | 删除 |
| `factor_memory.db` | 0 KB | 空数据库 | 删除 |
| `feature_metadata.db` | 0 KB | 空数据库 | 删除 |
| `feature_registry.db` | 0 KB | 空数据库 | 删除 |
| `ohlcv_small_tf.db` | 0 KB | 空数据库 | 删除 |
| `open_interest.db` | 0 KB | 空数据库 | 删除 |

**可释放空间: ~1783 MB** (其中 server_pull 占 1447 MB)

## 2. 孤儿 .pyc 文件

扫描结果: **0 个孤儿 .pyc**

所有 `.pyc` 文件均在 `__pycache__/` 目录中 (18个目录)。无源码丢失的孤儿 `.pyc`。

## 3. quant/data/ 目录

| 数据库 | 大小 | 说明 | 建议 |
|--------|------|------|------|
| `agent_system.db` | 0.1 MB | Agent Hub 通信 | 保留 (活跃使用) |
| `all_3_july.db` | 0.2 MB | 7月数据快照 | 删除 |
| `alpha_os.db` | 42 MB | 本地副本 (与 data/alpha_os.db 重复) | 删除 (使用 data/ 的版本) |
| `clean_data.db` | 0 KB | 空数据库 | 删除 |
| `full_july_data.db` | 0.1 MB | 7月全量数据快照 | 删除 |
| `trading_log.db` | 0 KB | 空数据库 | 删除 |

## 4. 执行方式

```bash
# 本地清理 (确认后执行)
rm data/server_pull/orderbook_20260712.db
rm data/server_pull/ws_realtime_20260712.db
rm data/trading.db
rm data/binance_ls_ratio.db
rm data/binance_realtime.db
rm data/clean_data.db
rm data/factor_memory.db
rm data/feature_metadata.db
rm data/feature_registry.db
rm data/ohlcv_small_tf.db
rm data/open_interest.db

rm quant/data/all_3_july.db
rm quant/data/alpha_os.db
rm quant/data/clean_data.db
rm quant/data/full_july_data.db
rm quant/data/trading_log.db

# 服务器清理 (需 SSH)
# ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84
# 检查服务器上是否有相同孤儿文件
```

## 5. 注意事项

- **不删除生产必需的 3 个数据库**: alpha_os.db, trading_log.db, funding_binance.db
- **不删除研究活跃数据库**: binance_metrics.db, features.db
- 服务器上的数据库路径: `/opt/xnlh/data/`
- 删除前先备份: `cp data/*.db data/backup/`
