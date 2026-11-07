# 历史实盘对账入口收敛（任务4）
codex；固定基点a50177185525d936c6e7094ccfb127d28f207619。

## 选择和改动
保留compare_trades.py作为正式本地CLI，不删除。quick_check_20261107.py还承担其他封存前研究，保留其研究职责，但删除它独立的逐笔贪心匹配实现，复用compare_trades.match_trade_entries。没有合并成本/模型口径。
增加配套--start/--end UTC半开区间：entry>=start、exit<end，使用julianday比较混合ISO/空格时间。显式区间默认展示全部，原无区间默认15笔/最近7天回测不变，--limit可继续限制。
默认配对容差保持120秒。--max-entry-delay-s 3600为显式研究小时容差，绝不偷偷放宽。重复生命周期或多候选匹配拒绝武断选择。行情和账本都以mode=ro打开，缺库不会创建文件；无SSH路径。
输出研究费用/滑点参数，注明高于实盘配置费率、不等于实付费用。未改策略、门禁、费率和成交价格。

## 实跑与口径
账本原件仅执行封存前WHERE查询；按原trades schema重建最小本地副本，只插入2026-09-12起、exit<2026-09-29 12:00的20行，未复制封存后行。该副本仅有trades表，不用于恢复生产。
行情只读/home/man_shan_ji/xnlh-sealed2。CLI与研究函数均实际执行。
- 默认120秒：13/20。
- 显式3600秒：14/20。差的1笔是09-18 SNDK 15:40:37补记，小时回放不能把40分钟差距冒称正常执行延迟。
- quick_check.live_replay使用共用匹配器也得到14/20；同标的同期回放35笔。
- 未匹配六笔：09-14 SAMSUNG04:00 SHORT、ARM15:00 SHORT、MRVL15:00 SHORT、SNDK16:00 SHORT、NBIS17:00 LONG，另09-28 KORU03:00 SHORT。
- 五笔09-14差异已由任务2确认可用旧Sweep复现；KORU本任务只报告未匹配，没有补造原因。
- 两种CLI实跑均退出1：这些历史记录确实未全部匹配，不应为满足预期而返回成功。工具回归/门禁通过与历史交易全部匹配是两件事。
- 研究匹配14笔中ARM09-22和SNDK09-18价差分别1.65%、1.49%，其他差距<=0.09%。没有用来调参。

## 可复现命令
PYTHON_DOTENV_DISABLED=1 XNLH_DATA_DIR=/home/man_shan_ji/xnlh-sealed2 python quant/scripts/compare_trades.py --live-db /home/man_shan_ji/scratch/codex-20261107/r4-input/ledger-preseal.db --start 2026-09-12 --end '2026-09-29 12:00' --max-entry-delay-s 3600
移除最后选项即恢复120秒比较。输出存D:/XNLH/scratch/codex-20261107/r4/，historical-comparison.log / historical-hourly.log / research-shared.log。

## 验证
首批10项历史窗口测试在旧实现实测失败，实现后通过；随后补4项容差测试，共14项。连同control与risk_review共61通过。
独立ext4工作树和另一份逐文件摘要核对的门禁输入：12/12 PASS，761 passed / 2 skipped / 1 warning，门禁64.77s。
子进程直接退出0；外部耗时65.65s；日志SHA256 05ec9d8f556a482940949f38b57d00dcb50e6b2d2f10a04a4c049e8cddd4f73e。
门禁后仅添加本报告与任务状态。没有连接生产、改run_daily、修改核心风控、合main或部署。
