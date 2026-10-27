# 本地与云端实物边界核对（2026-10-27）

阶段一 4f696bb 完成文档入口，阶段二核对实际资产。这里只读元数据/服务、指定源码与二进制摘要、筛选后的计划任务名称；
不读数据库内容/凭据，不使用 sudo，不上传、不重启、不删除。当前清单是核对结果，不是已完成实物清理。

10-27 正式调查补充：[调用/数据/防护报告](SYSTEM_SURVEY_20261027.md)。补充现场来自本会话只读返回，独立原始日志留存边界见报告。

后续C批已形成[逐项保留与点名去重清单](ASSET_RETENTION_CODEX_20261027.md)。下文数字保留原观察时点；C批另核元数据，准备完成不等于已执行删除。

## 已查明的核心事实

- 本地 scratch 有 131 个直接条目（包括本次调查目录）；其中多份是历史收据与交付，不能整体当垃圾删。
- 本地 quant-rs/target 是构建缓存入口；release 产物不等于“本地最新源码已全部部署”。
- 本地 real 的 ad5ec661 与云端运行/磁盘一致；本地 ops 为 37e74926，云端 ops 为 d8df08e5，应分别登记而非互相覆盖。
- 本地 Windows .venv 与规定的 WSL /home/man_shan_ji/xnlh-venv 是两套环境。
- 云端 bin 共 23 项，其中现役名称只有 xnlh-real 与 xnlh-ops；另 21 项为备份/旧暂存/压缩包。
- 云端 backup 有 47 个直接条目；其中 4 个目录受权限保护，未提权读取。
- 云端 data/backup 另有18个条目，含按星期命名的账本/选股备份及旧 Binance 快照文件。
- 云端还留有 /tmp/xnlh-rotation-20261013-file-update/data_refresh.before.py；另有 run_daily 锁文件，锁文件不能按“临时”直接删。
- /opt/xnlh/logs 与 reports 当时为空；真正运行日志在 /opt/xnlh/data/logs。
- 三个服务在 2026-10-27T05:20:55.847903+00:00 的元数据均 active/running、Result=success、NRestarts=0，未因本轮改变。

## 本地根层：每项归属

| 条目 | 身份 | 当前处置 |
|---|---|---|
| .claude | 配置/模板/工具设施 | 保留并明确用途，未删除 |
| .env | 凭据文件，仅登记元数据 | 保留并明确用途，未删除 |
| .env.dashboard.example | 配置/模板/工具设施 | 保留并明确用途，未删除 |
| .env.example | 配置/模板/工具设施 | 保留并明确用途，未删除 |
| .gitattributes | 配置/模板/工具设施 | 保留并明确用途，未删除 |
| .gitignore | 配置/模板/工具设施 | 保留并明确用途，未删除 |
| .pytest_cache | 可再生缓存 | 保留并明确用途，未删除 |
| .ruff_cache | 可再生缓存 | 保留并明确用途，未删除 |
| .venv | Windows Python环境，不是WSL规定解释器 | 保留并明确用途，未删除 |
| AGENTS.md | 正式源码/契约 | 保留并明确用途，未删除 |
| CLAUDE.md | 正式源码/契约 | 保留并明确用途，未删除 |
| GEMINI.md | 正式源码/契约 | 保留并明确用途，未删除 |
| README.md | 正式源码/契约 | 保留并明确用途，未删除 |
| archive | 历史证据/退役材料 | 保留并明确用途，未删除 |
| assets | 正式源码/契约 | 保留并明确用途，未删除 |
| data | 离线数据/基线/实验 | 保留并明确用途，未删除 |
| quant | 正式源码/契约 | 保留并明确用途，未删除 |
| quant-go | 正式源码/契约 | 保留并明确用途，未删除 |
| quant-rs | 正式源码/契约 | 保留并明确用途，未删除 |
| scratch | 临时调查与交付留存 | 保留并明确用途，未删除 |

.git 是版本控制设施，本轮不遍历内部对象；它没有出现在上表。
本地 data/hyperliquid_1h.db 仍指向 alpha_os.db；quant/universe/universe.db 仍是独立选股状态入口。
quant-rs/data/real_heartbeat_state.json 是旧本地状态文件，不能当作当前云端健康度。
挂载显示的本地 mode=777 不直接等同于 Windows ACL 或云端凭据权限结论。

## 云端正式运行区

| 位置 | 角色 | 处理边界 |
|---|---|---|
| /opt/xnlh/bin/xnlh-real | 唯一实盘主进程；运行与磁盘摘要同 ad5ec661 | 保留；更新走批准发布 |
| /opt/xnlh/bin/xnlh-ops | 定时运维工具，当前 d8df08e5 | 保留；不是 Go CLI |
| /opt/xnlh/quant | 发布的 Python 模块/页面 | collector、app、Gunicorn配置、paths、trading init 与本地对应文件字节一致 |
| /opt/xnlh/.venv | 云端 Python 依赖环境 | 保留，不因本地环境不同而替换 |
| /opt/xnlh/data | 正式运行库、日志、L2/逐笔文件与锁 | 保留；库内容未读取 |
| /opt/xnlh/quant/universe | Python选股实现及状态入口 | 保留，和根 data 的逻辑角色分开 |
| /opt/xnlh/.env、.env.dashboard | 引擎/面板配置边界 | 只登记存在性与元数据，未读内容 |
| /etc/systemd/system/xnlh-*.service | 三个现役服务的 unit 来源 | 无 drop-in 记录；不修改 |
| /opt/xnlh/backup、data/backup | 发布回退与数据备份，两类用途 | 保留；保留政策及可清理范围待定 |
| /opt/xnlh/archive | 历史脚本/退役服务材料 | 未因名称旧就认定可以删除 |

## 定时作业（云端实际 crontab，只提取时间和已识别入口）

| UTC 时间 | 作业 |
|---|---|
| */5 * * * * | heartbeat |
| 15 7 * * * | breadth |
| 30 * * * * | doctor |
| 0 13 * * * | fills |
| 0 21 * * * | report |
| 15 12 * * 2 | run_daily |
| 10 21 * * * | signals |
| 45 0 * * * | preflight |
| 45 12 * * * | preflight |

后续只读核对已辨明：每日03:00为 trading_log.db、03:10为 universe.db 的 SQLite .backup、gzip 和过期清理。
原始 metadata 里的未归属记录保留原时点，不回写成当时已知；本轮未检查备份内容或恢复成功。
服务存活与 cron 存在只证明这些元数据，不能替代作业实际成功、行情新鲜度或告警收件验收。

## 待处置清单：一个有限整理批次，尚未执行

| 项 | 实际对象 | 已知归属 | 先做什么 / 何时才能动 |
|---|---|---|---|
| P01 | 本地 scratch 历史交付/日志、少量一次性脚本 | 多数是过去验收与交接，不是正式源码 | 对照文档引用与已有归档，列逐项可移除清单；本次调查临时文件自行清除 |
| P02 | 云端 bin 的旧 .bak / .new / .gz | 历史发布残留，非现役文件名 | 先区分当前有效回退锚点和历史包；具体归档/删除清单获批后再执行 |
| P03 | 云端 backup 与 data/backup | 发布回退、滚动数据备份、旧快照混在不同位置 | 确认保留政策；四个受保护目录保持未核查，不借整理提权 |
| P04 | 旧 rotation 临时目录、空 logs/reports | 已定位的历史/空目录 | 查引用与归属后给精确处置，生产写入仍单独批准 |
| P05 | 两条备份 cron（03:00/03:10 UTC） | 已辨明账本与选股库的每日备份/压缩/过期清理 | 入口归属已完成；实际备份质量/恢复未验，不删任务 |
| P06 | 本地 Windows .venv 与旧 heartbeat 文件 | 不属于规定 WSL 开发入口 | 确认是否仍供IDE/手动工具使用；没有 import 不能作为删除依据 |

P01–P06 是同一整理范围的子项，不是六张紧急缺陷工单。
没有证据表明这些旧备份正在替换实盘进程；也没有把“保留历史文件”自动定性为资损漏洞。
本轮没有完成整体清理或运行可见性开发。

## 核对材料

- [本地资产](system-boundaries-20261027/physical/local.json)：根层/关键目录、逻辑库别名、忽略资产、构建摘要。
- [云端资产](system-boundaries-20261027/physical/production.json)：目录元数据、服务/运行摘要、筛选作业。
- [补充目录](system-boundaries-20261027/physical/production-extra.json)：数据备份、空目录、旧临时目录及未归属作业。
- [源码比对](system-boundaries-20261027/physical/comparisons.json)：五个Python文件字节一致，Rust ops产物不同。
