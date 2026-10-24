# 风险决定依据审计生产发布执行与验收收据

- **记录人**：agy
- **执行时间**：2026-10-24 15:35:13 UTC（北京时间 23:35）
- **状态**：`deployed_verified_pending_merge`
- **批准记录**：用户明确回复“允许 执行本批 real 部署”，独立授权了只读数据库 `.backup` 核验与生产单件替换执行。

---

## 一、发布执行事实与运行身份

1. **版本与产物绑定**：
   - 源码来源：`b5afa4e406f43ca96cce12d97e2bec2dc6156e61`（业务源码对应 `fd8d67e8863fa951b6c4c551d2869a5404792f1b`，零业务差分）
   - 新二进制 SHA256：`065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`（7,558,424 字节）
   - Gzip 传输包 SHA256：`f1f29497296ea3ec272a2c5a97391d135321642c4bf313ed398525b2350a3201`（3,570,096 字节）
2. **原子切换过程**：
   - 远端暂存目录：`/tmp/stage-risk-audit-20261024`（解压核验单件 SHA 一致后授权执行）；
   - 备份旧运行件：`/opt/xnlh/bin/xnlh-real`（`d50485aa...`）与 `xnlh-ops` 备份至 `/opt/xnlh/backup/risk-audit-20261024-b5afa4e/`；
   - 守卫回滚脚本已安装并赋权：`/opt/xnlh/backup/risk-audit-20261024-b5afa4e/rollback.sh`（回滚目标固定为 `d50485aa...`）；
   - 执行 `sudo -n systemctl stop xnlh-real`，确认进程完全退出，执行停服 SQLite 只读备份；
   - 原子替换 `/opt/xnlh/bin/xnlh-real`，核验磁盘 SHA256 确为 `065c31b3...`；
   - 执行 `sudo -n systemctl start xnlh-real`，新服务于 15:35:13 UTC 成功拉起。
3. **新进程身份与状态**：
   - 新 Main PID：`2835204`
   - 运行中二进制 SHA256 (`/proc/2835204/exe`): `065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`（运行与磁盘完全一致）；
   - 内存占用：6.2M（限制 512.0M）；
   - `xnlh-ops`、`dashboard` (PID 2637525) 与 `market_collector` (PID 1755712) 保持未动，连续运行未受扰动。

---

## 二、前后三份只读账本副本核验（零漂移）

发布前（pre）、停服时（stopped）、发布后（post）各做一次 `.backup` 并下载至本地通过两层 SHA 严格核对：
1. **副本文件哈希**：
   - `pre` 库：`0fc2da91b3cdc4dab6c592924aec66f58a4973a403f70b9b944d1f42d84a421b`（gzip: `f2af63ea...`）
   - `stopped` 库：`680e46cbcf631299f3143c86cbc8c54550b6de96504473b594353866c74412ee`（gzip: `0ad2abde...`）
   - `post` 库：`dcb97dd247bc48fdcfe737802eb106d166ed2bfae8a6c9a09f4d5443875ff7c5`（gzip: `b03b85f4...`）
2. **业务字段核对结果**：
   - 权益与本金：`785.76031`（pre/stopped/post 三份完全相等，无任何损耗或漂移）；
   - 峰值权益：`805.651642`；
   - 连亏计数：`0`；
   - 熔断开关：`kill_switch_stopped = 0`，`kill_switch_reason = ""`；
   - 日基准：`785.76031`（锚定日期 `2026-10-24`）；
   - 持仓状态：仅一条 `__FLAT__` 占位记录（size 0.0, price 0.0），真实持仓数严格为 0；
   - 交易总数：严格保持为 20 笔（最新 2026-09-28 KORU），成交表未受改写。

---

## 三、运行期实时行为验证

1. **引擎初始化日志**：
   - 5 标的设置 2x isolated 成功；
   - 自动清理 724 条超过 30 天的历史快照；
   - 同步 360 根 K 线至 `alpha_os.db`；
   - Breadth Gate 计算正确关闭：`breadth gate ON (day: 2026-10-24, b_now: Some(0.1429), drop: Some(-8.6)pp)`，符合防御预期；
   - WebSocket 实盘行情流连接成功，0ms 出场监听激活；
   - 后台 `account_collector` 成功启动，进入有序三源轮转。
2. **心跳打点**：
   - 启动后 `trading.log` 每 30 秒稳定输出心跳打点：`Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`；
   - 巡检日志 `heartbeat.log`: 15:35:01 自然周期返回 `[OK]`。

---

## 四、远端清理与回滚准备

1. **临时暂存清理**：
   - 云端 `/tmp/stage-risk-audit-20261024`（含上传的二进制及临时 `.db` 文件）已全部物理删除，远端零垃圾残留。
2. **守卫回滚准备**：
   - 回滚脚本：`/opt/xnlh/backup/risk-audit-20261024-b5afa4e/rollback.sh`
   - 回滚命令：`sudo -n bash /opt/xnlh/backup/risk-audit-20261024-b5afa4e/rollback.sh`
   - 未执行回滚。

---

## 五、保留边界

- 普通平仓退出的分步写入崩溃窗口客观保留；
- 资金费（Funding）归属、净 PnL 连亏政策与现金流中性 NAV 政策本批未启用；
- 待用户批准后将本验收记录随分支合入 `main`。
